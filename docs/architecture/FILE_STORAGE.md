# 文件存储设计

> 基线说明：本文件为上一轮通用文件管理留存文档；其技术约束继续有效，首期业务归属以 [SYSTEM_DEVICE_POINT_MODEL.md](SYSTEM_DEVICE_POINT_MODEL.md) 与 [BUILDORDER_INTEGRATION_ARCHITECTURE.md](../integration/BUILDORDER_INTEGRATION_ARCHITECTURE.md) 为准。

> 状态：草稿（待评审） | 版本：v1.0 | 日期：2026-12-12
> 所属阶段：第五阶段 | 负责人：产品战略专项
> 关联文档：[技术架构](TECHNICAL_ARCHITECTURE.md)、[安全架构](SECURITY_ARCHITECTURE.md)、[API 约定](API_CONVENTIONS.md)、[ADR 日志](../adr/ADR_LOG.md)

## 0. 文档说明

本文定义平台文件与附件的存储方案，核心是**元数据与文件字节分离**：PostgreSQL 存储文件元数据、版本、权限、哈希与业务关联，对象存储（S3 兼容）或本地 FS 适配器存储不可变字节。业务代码通过统一抽象访问，不感知底层实现。

- 假设：单个文件上限 200 MB，单租户总量上限按合同配置；待验证：大图纸/扫描件是否需要更大上限。
- 假设：私有化客户无 S3 服务，采用本地 FS 适配器；SaaS 用 S3 兼容对象存储。
- 假设：文件字节写入后不可变，更新产生新版本，旧版本保留。

## 1. 总体模型

### 1.1 元数据与字节分离

| 存储位置 | 内容 | 说明 |
| --- | --- | --- |
| PostgreSQL | `file_metadata`、`file_version`、`file_permission`、`archive_record` 关联 | 事务内强一致，承载权限、版本、哈希、业务标识 |
| 对象存储/FS | 文件字节（不可变 blob） | 以随机对象键寻址，无业务语义，支持流式读写 |

优势：元数据事务化、权限可控；字节存储可横向扩展、迁移与去重；两者通过 `file_id` + `version_no` 关联，业务记录禁止存裸路径。

### 1.2 对象键设计

对象键格式（不含用户文件名，防穿越与信息泄露）：

```
{tenant_id}/{year}/{month}/{file_id}/{version_no}.{ext}
```

- `file_id` 为 UUIDv4，`version_no` 为递增整数，`ext` 为校验后的安全扩展名。
- 用户原始文件名仅存元数据 `original_name`，展示时转义。
- 不同版本对应不同对象键，旧版本对象保留直至生命周期策略清理。

## 2. 上传流程

```mermaid
sequenceDiagram
    participant C as 客户端
    participant A as API 路由
    participant S as documents Service
    participant DB as PostgreSQL
    participant OS as 对象存储/FS
    participant V as 校验器/扫描扩展点
    participant Q as Outbox/Celery
    C->>A: POST /api/v1/files (multipart, +Idempotency-Key)
    A->>A: 认证/RBAC/项目 scope/租户上下文
    A->>S: 提交文件流+元数据
    S->>S: 大小/扩展名/MIME/Magic Number 校验
    alt 校验失败
        S-->>C: 400 VALIDATION_ERROR
    else 校验通过
        S->>DB: 创建 file_metadata(PENDING)+file_version(PENDING)
        S->>OS: 写入临时对象键(流式)
        OS-->>S: 对象键+ETag
        S->>V: 提交病毒扫描(扩展点)
        V-->>S: 扫描结果(CLEAN/INFECTED/UNAVAILABLE)
        alt INFECTED
            S->>OS: 删除临时对象
            S->>DB: 标记 REJECTED
            S-->>C: 400 + 审计
        else CLEAN 或 扫描降级策略
            S->>DB: 计算哈希,版本标记 AVAILABLE,元数据提交
            S->>Q: 写 Outbox(索引/关联/通知事件)
            S-->>C: 201 + file_id/version/trace_id
            Q->>Q: Worker 异步关联业务对象/归档
        end
    end
```

要点：

- 大文件采用直传预签名 URL（S3 场景）或分片上传；FS 适配器用流式写入临时文件 + 原子重命名。
- 元数据初始为 `PENDING`，校验/扫描通过后才转 `AVAILABLE`；未通过的文件不可被下载。
- 幂等键防止网络重试产生重复文件。

## 3. 文件校验

### 3.1 大小限制

| 层级 | 限制 | 处理 |
| --- | --- | --- |
| Nginx | `client_max_body_size` 与 API 上限一致 | 超限直接 413 |
| 应用 | 单文件 ≤ 200 MB（假设） | 超限 400 |
| 存储配额 | 租户总量/单项目配额 | 超限 409 并提示 |

分片上传按片校验，单片大小固定（如 5 MB），服务端累计校验总量。

### 3.2 扩展名与 MIME 验证

- 扩展名白名单：pdf、doc/docx、xls/xlsx、ppt/pptx、jpg/jpeg、png、dwg/dxf（图纸，待验证）、txt、csv、zip（受限）。
- 禁止可执行与脚本类：exe、bat、sh、js、php、jsp 等一律拒绝。
- MIME 校验三重：客户端声明 `Content-Type`、服务端按扩展名推断、Magic Number 实际探测；三者需一致或按白名单策略裁决，不一致拒绝。
- 禁止仅信任客户端声明的 MIME。

### 3.3 病毒扫描扩展点

- 定义 `VirusScanner` 接口（`scan(stream) -> CLEAN/INFECTED/UNAVAILABLE`），默认实现为 NoOp（标注风险），私有化可接入 ClamAV。
- 扫描在文件转 `AVAILABLE` 前执行；`UNAVAILABLE` 时按配置策略：阻断（默认）或隔离后人工放行，待验证。
-  infected 文件对象立即删除并记录审计；扫描结果写入版本元数据。

## 4. 文件版本

- 每次更新产生新 `file_version`，`version_no` 递增；业务引用可指向特定版本或「最新版本」。
- 版本记录：`version_no`、`object_key`、`size`、`mime`、`hash_sha256`、`uploader_id`、`created_at`、`status`。
- 旧版本默认保留，支持回滚（指定旧版本为当前）；清理策略按租户配置（如保留最近 N 版）。
- 版本变更写审计，记录操作人与变更摘要。

## 5. 文件权限与下载授权

### 5.1 权限模型

- 文件权限继承其所关联业务对象（项目/合同/资料任务）的 RBAC + 项目 scope。
- `file_permission` 可追加显式授权（特定用户/角色只读），默认遵循继承。
- 无权限返回 403 或 404（避免信息泄露，见安全架构待验证项）。

### 5.2 下载授权

- 下载接口 `GET /api/v1/files/{id}/content` 在服务端校验认证、RBAC、项目 scope、租户归属与文件状态（仅 AVAILABLE）。
- 下载走流式响应，设置 `Content-Disposition: attachment` 与安全 Content-Type，防浏览器直接执行。
- 每次下载写审计（谁、何时、哪个文件、版本、trace_id）。
- 批量打包下载走异步任务 + 临时链接（见 5.3）。

### 5.3 临时链接

- 临时链接通过 `POST /api/v1/files/{id}/temporary-links` 生成，含随机 token、有效期（默认 15 分钟，待验证）与访问次数上限。
- token 与 `file_id`、`version_no` 绑定，存 Redis，过期自动失效；可主动撤销。
- 仅用于受控分享（如发给外部协作方），生成与访问均审计；禁止用于绕过正常授权。
- 链接访问不携带用户身份，故权限在生成时校验并固化到 token 范围。

## 6. 文件哈希

- 上传完成后计算 SHA-256，写入版本元数据；用于完整性校验、去重与篡改检测。
- 下载或迁移时可校验哈希，不一致标记异常并告警。
- 秒传/去重：同租户相同哈希可复用对象（需业务授权隔离，不同租户不共享去重以免侧信道泄露存在性，待验证）。

## 7. S3 兼容与本地 FS 适配

### 7.1 统一抽象

```mermaid
graph LR
    S[documents Service] --> I[FileStore 接口]
    I --> S3[S3 兼容适配器]
    I --> FS[本地 FS 适配器]
    S3 --> O[(S3 对象存储)]
    FS --> D[(本地目录/磁盘)]
```

`FileStore` 接口约定：`put(stream, key) -> etag`、`get_stream(key)`、`delete(key)`、`exists(key)`、`presign(key, ttl)`（FS 适配器返回本地代理 URL）。所有写入采用临时键 + 原子提交，避免半成品对象。

### 7.2 S3 兼容适配器

- 标准 S3 API（PUT/GET/DELETE/Multipart），使用服务端加密（SSE-S3/SSE-KMS，待验证）。
- 预签名 URL 用于直传与限时下载，密钥不暴露客户端。
- 桶策略最小权限，禁止公共读。

### 7.3 本地 FS 适配器

- 以配置根目录 + 对象键映射路径，写入前校验键格式防穿越。
- 目录分片（按 tenant/年/月）避免单目录文件过多；文件权限由 OS 账号控制。
- 原子写：先写 `.tmp` 文件，校验后 `os.replace` 重命名；并发用独占创建。
- 备份时纳入统一备份策略（见第 10 节）。

## 8. 与业务记录的关联

| 业务对象 | 关联方式 | 说明 |
| --- | --- | --- |
| Document（资料/文件记录） | `document.file_id` + 版本引用 | 资料主记录持有文件引用，权限继承资料归属 |
| ArchiveRecord（归档记录） | `archive_record.file_ids`（多文件） | 归档锁定版本，归档后文件版本不可随意替换 |
| ConstructionLog（施工日志） | `construction_log.attachment_ids` | 日志附件，异步关联由 Outbox 完成 |

约定：

- 业务记录仅存 `file_id` 引用，禁止存裸路径或对象键。
- 关联通过 Outbox 事件异步建立，失败重试且幂等（以 file_id + 业务 ID 为键）。
- 业务软删除不物理删文件；文件清理由独立生命周期策略处理，且需检查是否仍被引用。
- 归档后版本变更须走审批（workflow）并审计。

## 9. 异常与重试

- 上传失败（网络中断）：客户端可凭幂等键重试；服务端清理孤儿临时对象（定时任务扫描 PENDING 超时记录）。
- 对象写入成功但元数据提交失败：以对象键为准，补偿任务重建元数据或删除孤儿对象（对账任务）。
- 扫描服务不可用：按降级策略阻断或隔离，禁止默认放行 infected 风险。
- 下载对象不存在：返回 404 并告警，元数据标记异常，触发对账。
- 异步关联失败：Celery 按退避重试，超过上限进入死信并记录人工处理队列。
- 失败与重试全过程写审计/日志，含 trace_id。

## 10. 存储迁移与备份恢复

### 10.1 存储迁移

- 迁移场景：FS → S3、S3 桶变更、区域迁移。
- 流程：双写过渡 → 全量拷贝（带哈希校验）→ 增量同步 → 校验一致 → 切换读取 → 保留旧存储观察期 → 清理。
- 对象键保持不变，业务引用无需修改；迁移任务可断点续传与重试。
- 迁移全程审计；切换前抽样校验哈希一致率（目标 100%）。

### 10.2 备份恢复

- 元数据随数据库备份（见安全架构备份加密）；字节按存储后端备份：S3 用版本控制/跨区复制，FS 用快照/异地同步。
- 备份静态加密，密钥独立管理；定期恢复演练验证一致性（元数据 ↔ 对象哈希）。
- 恢复顺序：先恢复对象字节 → 再恢复数据库元数据 → 校验哈希 → 开放访问。
- RTO/RPO 目标待与客户确认（假设 RPO ≤ 24 小时，RTO ≤ 4 小时）。

## 11. 审计

以下操作必须 append-only 审计：上传、版本新增/回滚/删除、下载、临时链接生成与撤销、权限变更、扫描结果、迁移与恢复。审计字段含 `tenant_id`、`file_id`、`version_no`、`user_id`、`action`、`trace_id`、`result`、时间。禁止修改或删除审计记录（见安全架构第 13 项）。

## 12. 待验证清单

- 待验证：图纸类大文件上限与分片策略。
- 待验证：病毒扫描不可用时的降级策略（阻断 vs 隔离）。
- 待验证：跨租户去重是否允许（存在性侧信道风险）。
- 待验证：临时链接有效期与访问次数上限。
- 待验证：RTO/RPO 具体目标与备份加密口径。

本文方案与 ADR-011（S3 兼容 + 元数据分离）一致，集成边界见 ADR-012。

---

## 13. v0.8.0 实现状态校准

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| LocalStorage（临时文件 + fsync + 原子 os.replace + 路径/symlink 防护） | IMPLEMENTED | `backend/app/modules/documents/storage.py` |
| 暂存目录租户隔离 + 上传租约 + 租户范围清理（v0.8.1） | IMPLEMENTED | `.tmp/<tenant>/<uuid>.part` + `.lease`；`cleanup_tmp(tenant_id=...)`；租户对账不跨租户清理 |
| StorageBackend Protocol | DEFINED | 仅接口，无 S3 适配器 |
| S3 / MinIO / AWS S3 适配器 | PLANNED（未实现） | 本版不引入 |
| 上传 Magic/内容特征 + MIME + 扩展名校验 | IMPLEMENTED | `content_check.py`（PDF/PNG/JPEG/WEBP/OLE2/OOXML/ZIP/UTF-8 text；拒绝 SVG/HTML/脚本/可执行/宏） |
| 单文件大小上限 / 流式读取 / 空文件拒绝 | IMPLEMENTED | `UPLOAD_MAX_BYTES`、SpooledTemporaryFile |
| 文件名仅元数据、存储键服务端生成 | IMPLEMENTED | `{tenant}/{YYYY}/{MM}/{uuid}.{ext}` |
| SHA-256 内容标识与下载响应头 | IMPLEMENTED | `X-Content-SHA256`；对账复核 |
| 文档项目级授权 | IMPLEMENTED | `documents/access.py`（见 DOCUMENT_PERMISSION_DESIGN） |
| 引用保护（409 file_in_use）/ 并发锁 | IMPLEMENTED | 锁序 FileObject → EntityAttachment |
| GC 引用保护/保护状态/运行统计/并发安全 | IMPLEMENTED | `gc/service.py`、`GET /gc/runs` |
| 存储对账（只读/修复/dry-run/租户范围） | IMPLEMENTED | `documents/reconcile.py`、`POST /gc/reconcile` |
| 历史数据只读扫描脚本 | IMPLEMENTED | `backend/scripts/scan_document_integrity.py` |
| 病毒扫描 | PLANNED（未实现） | 无接口代码 |
| 文件版本管理 / 临时链接 / 配额 | PLANNED（未实现） | 仅文档规划，无实现 |

> 本文档前述章节中 `file_metadata`/`file_version`/`file_permission`/`FILE_STORE`/`VirusScanner`/临时链接/配额/去重等为早期规划，**当前代码不存在对应实现**；以本节状态表为准。

## v0.8.1 / v0.9.0 状态说明

- v0.8.1 已完成 LocalStorage 暂存隔离：`.tmp/<tenant_scope>/<uuid>.part` + `.lease`，租户级对账仅清理本租户过期暂存，活跃上传/租约文件受保护；全局运维清理为 `tenant_id=None`；重复执行幂等。详见 `docs/releases/v0.8.1/REVIEW_REPORT.md`。
- v0.9.0 未修改文件存储/GC 基础设施；合同、收款、成本模块不包含文件字节存储，附件仍复用既有 documents/attachments 能力。
