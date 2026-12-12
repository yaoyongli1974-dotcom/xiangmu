# 多租户隔离与授权模型
> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[领域模型与边界划分](./DOMAIN_MODEL.md) | [核心 ER 图](./ERD.md) | [数据所有权矩阵](./DATA_OWNERSHIP.md) | [数据完整性](./DATA_INTEGRITY.md)

## 1. 核心原则

1. **双重防线**：PostgreSQL RLS（数据库层）+ 应用层 TenantContext（服务层）；任一层失效，另一层仍应阻止越权。
2. **共享库 + 共享 schema + `tenant_id`**：所有业务表带 `tenant_id`，所有查询带租户上下文与授权边界。
3. **服务端判定**：按钮/菜单隐藏只改善体验，不能作为授权手段；每个 API、查询、文件下载、集成回调都必须在服务端判定。
4. **私有化 = 单租户模式**：同一代码库，Tenant 固定为单值，不另起分支。
5. **默认拒绝**：未显式授权的数据范围、功能、操作一律拒绝。

> 假设：目标客户为中小型施工企业，租户数量可控，共享 schema 的成本优势大于分库/分 schema 复杂度。
> 待验证：头部客户若要求独立 schema 或独立库，需评估兼容层（TenantContext 接口保持不变）。

## 2. 租户、组织、项目与成员关系

| 概念 | 含义 | 层级 | 是否可跨 |
| --- | --- | --- | --- |
| Tenant | 隔离与订阅边界，通常为一个客户企业 | 最外层 | 不可跨租户 |
| Organization | Tenant 内组织树（公司/部门/班组），`node_type` 区分 | Tenant 内 | 同租户多节点 |
| Department | Organization 的 `node_type=department` | 同上 | 同上 |
| User | 身份主体，属于一个 Tenant | Tenant 内 | 不可跨租户 |
| Membership | 用户-组织-角色的有效关联，带生效区间 | 关联实体 | 用户可多 Membership |
| Project | 交付主干，属于一个 Tenant | Tenant 内 | 不跨租户 |
| ProjectMember | 用户-项目的项目角色，保留退出历史 | 关联实体 | 同租户多项目 |

- 一个 Tenant 下通常一棵 Organization 树；多法人集团可有 `node_type=company` 多根节点。
- 私有化：Tenant 固定单值（如 `00000000-0000-0000-0000-000000000001`），组织树照常使用。
- Tenant 停用后其下全部资源不可访问，但不物理删除。

```mermaid
graph TD
    T[Tenant A] --> O1[Organization 公司总部]
    O1 --> O2[Organization 工程部]
    O1 --> O3[Organization 弱电项目部]
    T --> U1[User 张三]
    T --> U2[User 李四]
    T --> U3[User 外部协作王工]
    U1 --> M1[Membership 工程部/项目经理]
    U2 --> M2[Membership 弱电项目部/施工员]
    U3 --> M3[Membership 协作单位/外部角色]
    M1 --> R1[Role 项目经理]
    M2 --> R2[Role 施工员]
    M3 --> R5[Role 外部协作人员]
    T --> P1[Project 某智能化工程]
    P1 --> PM1[ProjectMember 张三/项目负责人]
    P1 --> PM2[ProjectMember 李四/施工员]
    P1 --> PM3[ProjectMember 王工/外部协作]
```

## 3. 项目角色与授权

### 3.1 项目角色

| 项目角色 | 数据范围 | 典型权限 |
| --- | --- | --- |
| 项目负责人 | 本项目全部数据 | 进度、成本、合同 read/write、审批发起 |
| 技术负责人 | 本项目工程/调试数据 | 系统、点位、调试、技术资料 write |
| 施工员 | 本项目施工/进度数据 | 任务、日志、工作量 write |
| 质量员 | 本项目质量数据 | 质检、问题、整改 write |
| 安全员 | 本项目安全数据 | 安全检查、隐患 write |
| 资料员 | 本项目资料数据 | 资料元数据/版本、归档 write |
| 采购员 | 本项目采购数据（跨项目按组织范围） | 采购申请/订单 write |
| 成本员 | 本项目成本数据 | 预算、成本流水 write |
| 只读观察员 | 本项目只读 | 全部 read，无 write |
| 外部协作人员 | 指定项目指定模块最小集 | 限定 read + 极少数受控 write |

### 3.2 授权五维模型

授权 = 租户 + 数据范围 + 功能 + 操作 + 审批 + 管理员例外，逐维判定：

1. **数据范围（Data Scope）**：全局/本组织及下级/本项目/本人负责；由 Organization 树与 ProjectMember 决定。
2. **功能权限（Functional）**：能否进入某模块（如 commissioning、cost）。
3. **操作权限（Operational）**：能否 create/read/update/delete/approve/export。
4. **审批权限（Approval）**：能否审批合同变更、采购、归档销毁等工作流节点。
5. **管理员权限（Admin）**：租户管理员可配角色与主数据，但不能跨租户；平台管理员仅运营平台预置。

```mermaid
flowchart TD
    A[请求到达] --> B{租户有效且上下文匹配?}
    B -->|否| X[拒绝 403]
    B -->|是| C{数据范围包含目标?}
    C -->|否| X
    C -->|是| D{功能权限允许模块?}
    D -->|否| X
    D -->|是| E{操作权限允许动作?}
    E -->|否| X
    E -->|是| F{需审批?}
    F -->|是| G[进入工作流, 未批准前不可生效]
    F -->|否| H[放行]
    G --> H
```

## 4. 外部协作人员最小权限

1. 外部协作人员（供应商、劳务、监理）仅通过显式邀请加入指定项目，绑定"外部协作人员"角色。
2. 默认只读，且仅可见与其协作相关的模块（如供应商仅见采购订单相关字段），不得见成本、利润、其他合同。
3. 受限 write 需单列授权（如施工员外协仅可填工作量），且数据范围严格限定到项目。
4. 外部成员不继承组织树权限；Membership 的 `valid_from/valid_to` 控制有效期，到期自动失效。
5. 外部协作人员所有访问强制审计。

> 待验证：是否允许外部人员通过临时链接访问单个资料文件（带签名 token + 过期时间），需安全评审确认。

## 5. 退出项目保留历史

1. 用户退出项目：撤销当前访问权（ProjectMember 置 `exit_at`），但**保留其历史操作产生的记录**（日志、填报、审批、审计）。
2. 历史记录中的 `created_by/updated_by` 仍指向该用户 ID，不因退出而清空。
3. 已退出用户不可再读取项目数据；如需查阅历史须由管理员授予只读观察员或走审计导出。
4. 用户离职：禁用 User（`status=disabled`），其历史仍保留；Membership 失效。
5. 禁止因人员变动物理删除其产生的业务记录。

## 6. 租户上下文传递

TenantContext 必须在所有执行路径上传递，缺一即拒绝。

### 6.1 传递路径

| 路径 | 传递方式 | 要点 |
| --- | --- | --- |
| API 请求 | 认证 token 解析出 tenant_id + user_id，注入上下文 | 不接受客户端传入的 tenant_id 作为权威 |
| Service/DB | `SET LOCAL app.current_tenant` + RLS | 事务首句设置，结束释放 |
| Celery 任务 | 任务载荷携带 tenant_id + user_id，worker 重建上下文 | 禁止从队列外推断租户 |
| 文件下载 | 签名 token 绑定 tenant_id + user_id + 有效期 | 下载服务校验后再取对象，记审计 |
| 集成回调 | 外部回调携带集成标识，映射回 tenant_id | 校验来源签名，映射后建上下文 |
| Outbox 事件 | 事件载荷含 tenant_id | 消费方以事件 tenant_id 建上下文 |

```mermaid
sequenceDiagram
    participant C as Client
    participant GW as API 网关
    participant S as Service
    participant DB as DB(RLS)
    participant Q as Celery
    C->>GW: 请求 + JWT(含 tenant_id,user_id)
    GW->>S: 注入 TenantContext
    S->>DB: BEGIN; SET LOCAL app.current_tenant
    S->>DB: 查询(RLS 自动过滤 tenant_id)
    S->>Q: 发任务(载荷含 tenant_id)
    Q->>Q: Worker 重建 TenantContext
    Q->>DB: SET LOCAL app.current_tenant 后读写
```

## 7. RLS 策略示例与 ORM 风险

### 7.1 RLS 策略示例

```sql
-- 启用行级安全
ALTER TABLE engineering_point ENABLE ROW LEVEL SECURITY;
ALTER TABLE engineering_point FORCE ROW LEVEL SECURITY;

-- 租户隔离策略：仅可见当前租户行
CREATE POLICY p_tenant_isolation ON engineering_point
    USING (tenant_id = current_setting('app.current_tenant')::uuid)
    WITH CHECK (tenant_id = current_setting('app.current_tenant')::uuid);

-- 软删除过滤（可选，与应用层双重）
CREATE POLICY p_not_deleted ON engineering_point
    USING (deleted_at IS NULL);
```

```sql
-- 事务内必须设置上下文
BEGIN;
SET LOCAL app.current_tenant = '11111111-1111-1111-1111-111111111111';
SELECT * FROM engineering_point; -- 仅返回该租户数据
COMMIT;
```

### 7.2 ORM 风险

| 风险 | 说明 | 防范 |
| --- | --- | --- |
| 超级用户绕过 RLS | ORM 连接使用 superuser/表 owner 会跳过 RLS | 使用非 owner 角色 + FORCE RLS |
| 上下文未设置 | `current_setting` 为空导致策略失效或报错 | 拦截器强制每个事务设置；缺失即拒绝 |
| 连接复用污染 | 连接池复用导致 tenant_id 残留 | 用 `SET LOCAL`（事务级）+ 请求结束清理 |
| 原生 SQL 绕过 | 手写 SQL 未带 tenant_id | RLS 兜底 + 代码评审 + 慢查询审计 |
| 批量任务跨租户 | Celery 批处理未设上下文 | 任务载荷强制 tenant_id，逐租户设上下文 |
| 缓存串租户 | 缓存键未含 tenant_id | 缓存键强制前缀 tenant_id |
| 导出越权 | 报表导出未走数据范围 | 导出走 reporting 投影 + 范围校验 |

## 8. 隔离负面用例（不少于 10 条）

以下用例必须在测试中执行且应被拒绝，用于验证隔离防线：

| 编号 | 负面用例 | 期望结果 |
| --- | --- | --- |
| N01 | 租户 A 用户读取租户 B 的项目 ID | 404/403，RLS 过滤为零 |
| N02 | 请求体伪造 `tenant_id=B` 创建合同 | 拒绝，以 token 中 tenant_id 为准 |
| N03 | 跨租户更新设备实例 serial_no | 0 行影响 + 403 |
| N04 | Celery 任务载荷篡改为其他租户 | worker 校验签名/来源，拒绝 |
| N05 | 外协人员访问成本模块 | 403（功能权限不足） |
| N06 | 外协人员读取非协作项目资料 | 403（数据范围不足） |
| N07 | 已退出项目用户读取项目数据 | 403 |
| N08 | 无审批权限用户推进合同变更生效 | 工作流拒绝 + 审计 |
| N09 | 直连数据库用 superuser 查询绕过 RLS | 应用禁止该连接；审计告警 |
| N10 | 缓存键未含租户导致读到他租户数据 | 缓存键校验失败/隔离测试失败 |
| N11 | 文件下载 token 被他人使用 | 签名含 user_id 校验，拒绝 |
| N12 | 集成回调伪造来源写外部引用 | 签名校验失败，拒绝 |
| N13 | 报表导出包含无权限项目数据 | reporting 投影按范围过滤，差异检测失败 |
| N14 | 普通用户修改角色/权限 | 403，仅租户管理员可改 |
| N15 | 跨租户复用 Decimal/编号序列 | 序列按租户隔离，编号冲突被唯一约束拒绝 |

## 9. SaaS 与私有化兼容

| 面向 | SaaS | 私有化 |
| --- | --- | --- |
| Tenant | 多租户共享 schema | 固定单 Tenant |
| 隔离 | tenant_id + RLS + TenantContext | 同样机制，单值上下文 |
| 部署 | 共享实例 | 独立实例，同代码库 |
| 主数据 | 平台预置 + 租户扩展 | 单租户扩展 |
| 升级 | 平台统一发布 | 同版本发布流程 |

决策：私有化不另起分支；TenantContext 接口与 RLS 策略保持一致，仅 Tenant 数量不同。若客户要求独立 schema/库，通过配置切换连接，业务代码不变。

## 10. 权限变更审计

1. 角色权限调整、Membership 变更、项目角色变更、外部邀请、退出、租户停用均为必审计事件。
2. 审计记录含 `actor, action, target, before/after 摘要, occurred_at`，append-only（见 [数据完整性](./DATA_INTEGRITY.md)）。
3. 权限变更即时生效；对已签发 token 设短有效期 + 刷新校验，避免长期持有旧权限。
4. 定期权限复核输出报表（谁在哪些项目有什么角色），由租户管理员确认。

```mermaid
flowchart TD
    A[权限变更请求] --> B{操作者是否管理员?}
    B -->|否| X[拒绝 + 审计]
    B -->|是| C[写角色/成员表]
    C --> D[写 append-only 审计]
    D --> E[清理相关缓存与 token 授权快照]
    E --> F[即时生效]
```

## 11. 假设与待验证

> 假设：采用非 owner 数据库角色连接 + FORCE RLS，确保 RLS 不被连接身份绕过。
> 待验证：高权限管理员是否允许" impersonate 某租户排查问题"，需增加审批 + 全程审计的受控流程。
> 待验证：token 有效期与权限刷新周期需结合安全要求设定；外部协作人员建议使用更短有效期。
