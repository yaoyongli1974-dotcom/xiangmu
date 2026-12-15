# 附件生命周期与安全 GC 设计（v0.5.0）

> 状态：已实现。对应实现：`backend/app/modules/gc/`、`backend/app/modules/documents/`、迁移 `0013_v050_project_execution`、CLI `backend/scripts/gc_admin.py`、HTTP 管理 API `/api/v1/gc/*`（`gc.admin`）。
> 前置文档：`docs/releases/v0.5.0/ARCHITECTURE_DECISIONS.md`（ADR-004/005）、`docs/architecture/DOMAIN_INVARIANTS.md`（文件生命周期节）。

## 一、生命周期模型

```
上传 → FileObject(存储对象, 元数据) → EntityAttachment(业务引用)
     → 业务使用 → 解除关联(detach, 软删除) / 文档删除(metadata-only)
     → 引用核验(无活动关联) → 宽限期 → GC 候选(candidate)
     → 入队(pending) → 领取(leased) → 物理删除(deleting) → deleted
```

核心原则（ADR-004）：

1. **业务关联删除 ≠ 物理文件删除**。`DELETE /documents/{id}` 与 `DELETE /attachments/{id}` 只写元数据/软删除，物理对象由 GC 在核验后回收。
2. **默认 dry-run**。扫描/入队/执行分离；真实删除需要显式授权路径（CLI `--confirm` 或 owner 调用 `POST /gc/execute`）。
3. **普通业务角色永远不能触发全局 GC**。所有 `/gc/*` 端点要求 `gc.admin` 权限（仅 tenant_owner / tenant_admin 内置持有）。

## 二、GC 数据模型（file_gc_jobs）

单表状态机（不为拆分而拆分）：

| 列 | 说明 |
| --- | --- |
| tenant_id / file_object_id | 租户 + 文件对象（复合外键，租户内唯一 `uq_file_gc_jobs_tenant_file`） |
| project_id | 可选，用于范围限定与审计 |
| candidate_reason | 发现原因（`soft_deleted_past_grace` 等） |
| eligible_at | 满足宽限期的时间点 |
| status | 状态机（下节） |
| attempt_count / next_retry_at | 重试计数与下次重试时间 |
| lease_owner / lease_expires_at | worker 租约（默认 300s） |
| last_error_code / last_error_summary | 最近一次失败分类与摘要（不含敏感内容/凭证） |
| created_at / updated_at / completed_at | 时间戳 |

RLS：与其他租户表一致启用 `FORCE ROW LEVEL SECURITY` + 租户隔离策略 + tenant_id 不可变触发器。

## 三、状态机

```
candidate → pending → leased → deleting → deleted
                ↑          │
                │          ├─ failed_retryable（可重试，指数退避）
                │          └─ failed_terminal（永久失败，不再重试）
                └──────── cancelled / protected
```

- `candidate`：`discover_candidates` 产出（只满足候选条件，未入队）。
- `pending`：已入队等待 worker 领取。
- `leased`：worker 原子领取（`FOR UPDATE SKIP LOCKED`），持有租约；租约过期后任务自动回到 `failed_retryable`（`lease_expired`），可被重新领取。
- `deleting → deleted`：物理删除成功（幂等：对象不存在且无活动关联时同样落 `deleted`，错误分类 `gc_object_missing`）。
- `failed_retryable`：暂时性 IO / 网络错误，按 `2^n × 30s + jitter(0~15s)`（上限 3600s、最多 5 次）重试。
- `failed_terminal`：路径非法、权限拒绝、策略永久违规等，不再重试。
- `cancelled`：管理员取消（`POST /gc/jobs/{id}/cancel`）。

## 四、候选发现规则（数据库事实，不依赖缓存/前端）

文件对象成为候选必须同时满足：

1. `deleted_at IS NOT NULL`（业务侧已软删除）且 `deleted_at + grace_days ≤ now`（默认宽限期 7 天，scan/dry-run 可传 0~3650）;
2. **无任何活动 `entity_attachments` 关联**（`deleted_at IS NULL` 的引用行不存在）；
3. 无既有非终态 GC 任务（避免重复入队）;
4. `stored_key` 与租户边界一致（`{tenant_id}/` 前缀校验）；
5. `storage_backend = local`（当前唯一受控后端；S3 接入后按 adapter 契约扩展）。

发现与执行前都会**重新核验**（`_recheck_eligible`）：执行时若发现活动引用已恢复，任务落 `protected`，不删除。

## 五、物理删除安全

Local storage（`documents/storage.py`）：

- key 由服务端生成（`{tenant}/{YYYY/MM}/{uuid}{ext}`），绝不拼接用户输入；
- `validate_key` 拒绝空值/反斜杠/绝对路径/`..`；`_path` 解析后必须位于存储根目录内；
- **符号链接防护（v0.5.0 新增）**：目标文件或任一父目录为 symlink 即拒绝（`ValidationError`）；
- 删除前在服务层重查状态（租约有效 + 仍无可回收障碍）；
- 删除幂等：对象已不存在且无活动引用 → 视为成功。

S3/兼容存储：bucket/key 必须来自服务端可信记录；删除请求幂等；处理版本化存储的删除语义；凭证不写入日志。当前版本仅实现 local adapter，S3 契约测试在 adapter 落地时补充。

## 六、并发与恢复

- **原子领取**：`SELECT … FOR UPDATE SKIP LOCKED`，多 worker 不重复删除同一对象。
- **租约**：`lease_owner`（`gc-cli:<host>` 或 `api:<user>`）+ `lease_expires_at`；崩溃 worker 的任务在租约过期后自动恢复为可重试。
- **事务边界**：领取（含租约写入）与状态落账各自提交；物理删除发生在持有租约期间；执行结果（deleted/failed + 错误分类 + 审计）在同一事务内落库。
- **不使用进程内锁**作为多 worker 保障；全部依赖数据库行锁与租约。

## 七、重试分类

| 错误 | 分类 | 处理 |
| --- | --- | --- |
| `GcError`（策略类） | `failed_terminal` | 不重试 |
| `FileNotFoundError` | `gc_object_missing` | 无活动引用 → 幂等 `deleted` |
| `ValidationError`（路径/边界） | `gc_invalid_path` | terminal |
| `PermissionError` | `gc_permission_denied` | terminal |
| `OSError`（IO/网络类） | `gc_transient_io` | retryable，指数退避 |

## 八、管理入口

### CLI（`backend/scripts/gc_admin.py`）

```
python -m scripts.gc_admin --tenant <uuid> scan   [--grace-days N] [--project <uuid>]
python -m scripts.gc_admin --tenant <uuid> dry-run
python -m scripts.gc_admin --tenant <uuid> report
python -m scripts.gc_admin --tenant <uuid> enqueue
python -m scripts.gc_admin --tenant <uuid> execute --confirm   # 必须显式确认
python -m scripts.gc_admin --tenant <uuid> cancel --job <uuid> --reason "..."
python -m scripts.gc_admin --tenant <uuid> inspect
```

默认 dry-run/无删除；`execute` 不带 `--confirm` 只输出提示不删除；支持 `--json` 输出候选数量、跳过原因、执行结果。

### HTTP（`/api/v1/gc/*`，全部 `gc.admin`）

`POST /gc/scan`、`POST /gc/dry-run`、`POST /gc/enqueue`、`POST /gc/execute`、`GET /gc/report`、`POST /gc/jobs/{id}/cancel`。

## 九、初次上线流程（强制）

1. `scan`（宽限期保持默认 7 天）→ 2. `report` 审查候选 → 3. `dry-run` 确认 would_delete 清单 → 4. 明确授权 → 5. 分批 `enqueue` + `execute`（batch limit）→ 6. 审计留痕（`gc.scan` / `gc.enqueue` / `gc.execute` 均写审计事件）。

迁移 `0013` **不会**自动产生任何删除状态任务；初始候选只能通过显式 scan 产生。
