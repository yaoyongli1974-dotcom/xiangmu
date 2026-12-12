# 租户隔离设计
> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[多租户与授权](../architecture/TENANCY_AND_AUTHORIZATION.md)、[RLS 设计](./RLS_DESIGN.md)、[RBAC](./RBAC.md)、[威胁模型](./THREAT_MODEL.md)、[ERD](../architecture/ERD.md)

## 1. 目标与不可退让约束

v0.1.0 的租户隔离必须同时满足四条：

1. **应用层**：每个受保护请求都有显式 `TenantContext`；缺失、过期、成员失效一律拒绝，不降级为全局查询。
2. **数据库层**：所有租户表启用 `ENABLE ROW LEVEL SECURITY` 与 `FORCE ROW LEVEL SECURITY`；`app_runtime` 非超级用户、无 `BYPASSRLS`。
3. **绑定层**：每个事务以 `set_config('app.tenant_id', $1, true)` 与 `set_config('app.user_id', $1, true)` 建立上下文；连接归还池前回滚并 `RESET ALL`。
4. **证据层**：跨租户读、写、删、文件下载、直连数据库均有负面测试；不以"前端看不到"作为隔离证据。

> 与既有文档的差异：[TENANCY_AND_AUTHORIZATION](../architecture/TENANCY_AND_AUTHORIZATION.md) 第 2 节将 User 描述为属于单一 Tenant。本轮固定为**全局 User + 租户成员关系**：一个用户可凭不同 `tenant_memberships` 进入多个租户。该差异已登记为 [V010_BASELINE](../implementation/V010_BASELINE.md) DEV-04，发布前需补 ADR。

## 2. 租户边界模型

| 对象 | 归属 | 唯一性 | 跨租户规则 |
| --- | --- | --- | --- |
| `tenants` | 平台级 | `code` 全局唯一 | 平台表，仅平台管理员与受控服务访问 |
| `users` | 全局身份 | `email` 全局唯一 | 不含 `tenant_id`；可加入多个租户 |
| `tenant_memberships` | 租户 | `(tenant_id, user_id)` 唯一 | 用户进入租户的唯一凭据；停用即失去全部租户权限 |
| `organizations` | 租户 | `(tenant_id, code)` 唯一 | 父节点必须同租户；禁止跨租户挂接 |
| `projects` | 租户 | `(tenant_id, code)` 唯一 | 必属一个租户；项目编号（`code`）仅租户内唯一 |
| `project_memberships` | 租户 + 项目 | `(project_id, user_id)` 唯一 | 加入前必须是有效租户成员；停用/软删除保留历史 |
| `roles` | 租户 | `(tenant_id, code)` 唯一；`scope ∈ {tenant, project}` | 角色不得跨租户复用；内置角色每租户独立实例 |
| `file_objects` | 租户（可挂项目） | `(tenant_id, storage_key)` 唯一 | 下载需租户 + 项目双重授权 |
| `audit_events` | 租户 | 无业务唯一键 | 租户审计仅本租户可见；v0.1.0 不写平台级事件 |

### 2.1 关系图

```mermaid
erDiagram
    TENANTS ||--o{ TENANT_MEMBERSHIPS : "包含"
    USERS ||--o{ TENANT_MEMBERSHIPS : "加入"
    TENANTS ||--o{ ORGANIZATIONS : "拥有"
    TENANTS ||--o{ PROJECTS : "拥有"
    PROJECTS ||--o{ PROJECT_MEMBERSHIPS : "包含"
    USERS ||--o{ PROJECT_MEMBERSHIPS : "参与"
    TENANT_MEMBERSHIPS ||--o{ MEMBERSHIP_ROLES : "授予"
    ROLES ||--o{ MEMBERSHIP_ROLES : "被授予"
    PROJECT_MEMBERSHIPS ||--o{ MEMBERSHIP_ROLES : "授予"
    PROJECTS ||--o{ FILE_OBJECTS : "挂载"
    TENANTS ||--o{ AUDIT_EVENTS : "记录"
```

### 2.2 边界判定规则

1. `User` 是全局身份，不能凭 `users.id` 直接访问任何租户数据；必须先解析出该用户在该租户的有效 `tenant_memberships`。
2. `TenantMembership` 是"进入租户"的唯一开关；`status != active` 即拒绝。
3. `Organization`、`Project` 必须带 `tenant_id`；创建时由服务端从上下文写入，禁止客户端指定。
4. `ProjectMembership` 必须同时满足：租户成员有效、项目属于同一租户、项目成员记录为 `status=active`。
5. 角色分 `scope=tenant|project`；租户角色不能绑定到项目成员，项目角色不能绑定到租户成员。数据库触发器兜底。
6. 任何对象按 ID 查询时，先按租户过滤，再按项目成员/权限过滤；不存在与无权限统一返回 404，避免枚举。

## 3. 上下文建立链路

### 3.1 登录与租户选择

登录必须**先确定租户，再校验成员**，避免在无租户上下文时跨租户扫描 `tenant_memberships`。

1. 登录请求包含 `tenant_code`、`email`、`password`。`tenant_code` 可由私有化部署固定预填，或由工作区域名映射，不由用户任意切换。
2. 服务端先从全局 `tenant` 表按 `code` 解析租户，确认状态为 active；不存在或停用时返回统一的认证失败，不泄露租户是否存在。
3. 绑定 `app.tenant_id` 后，在 RLS 下查询该用户的 `tenant_memberships`，要求 `status=active`；无成员关系直接拒绝。
4. 校验 Argon2id 哈希、账户状态、锁定状态；成功后签发该租户的 access token。
5. 用户在多个租户有成员关系时，需分别以对应 `tenant_code` 登录；登录响应**不返回**跨租户成员列表。已登录用户可调用 `POST /api/v1/auth/switch-tenant`，服务端绑定目标租户后重新校验成员关系与权限，失败即拒绝。
6. 切换租户必须重新计算权限；不得复用旧租户的权限快照。access token 15 分钟，refresh token 7 天；刷新令牌仅通过 `HttpOnly`、`Secure`、`SameSite=Strict`、路径 `/api/v1/auth` 的 Cookie 传递，服务端存哈希。每次刷新轮换并撤销旧会话行，同一登录共享 `family_id`；旧刷新令牌重放会触发家族撤销。登出撤销当前 `jti` 对应会话。

> 该设计刻意不提供"登录前列出我的所有租户"接口：那需要跨租户读取成员表，必然引入 RLS 例外或受控绕过。v0.1.0 选择更小的攻击面。

### 3.2 请求链路

逻辑链路固定为：**JWT → 租户解析 → membership 校验 → TenantContext → set_config → Service**。物理执行上，由于 `tenant_memberships` 受 RLS 保护，必须先建立事务级 `set_config` 才能读到该表；因此顺序为 JWT → 解析 `tenant_code` → `set_config` → 校验 membership → 构造 TenantContext。若 membership 校验失败，立即回滚，不进入 Service，语义上等价于"先校验后放行"。

```mermaid
sequenceDiagram
    participant C as 客户端
    participant MW as 认证中间件
    participant DB as PostgreSQL(RLS)
    participant S as Service
    C->>MW: Authorization: Bearer <access>
    MW->>MW: 校验签名/exp/jti/type
    MW->>DB: BEGIN; set_config(app.tenant_id,true); set_config(app.user_id,true)
    MW->>DB: 查询 users 状态
    MW->>DB: 校验 tenant_memberships(tenant_id,user_id)=active
    MW->>MW: 解析权限集合，构造 TenantContext
    MW->>S: 调用 Service(ctx)
    S->>DB: SELECT/INSERT/UPDATE（RLS 强制租户过滤）
    S->>DB: 同事务写 audit_events
    MW->>DB: COMMIT; RESET ALL; 归还连接
    MW-->>C: 2xx + X-Request-ID
```

### 3.3 JWT claims

| claim | 必填 | 说明 |
| --- | --- | --- |
| `sub` | 是 | `users.id` |
| `tenant_id` | 是（租户作用域 token） | 当前激活租户；必须与成员关系一致 |
| `membership_id` | 是 | 当前租户成员记录 ID，便于审计与权限解析 |
| `jti` | 是 | 会话/令牌唯一标识，用于撤销 |
| `type` | 是 | `access` 或 `refresh` |
| `iat` / `exp` | 是 | 签发与过期时间 |
| `pwd_ver` | 是 | 密码版本；改密后旧 token 失效 |

服务端**不信任**客户端传入的 `X-Tenant-ID`、请求体 `tenant_id` 或查询参数 `tenant_id` 作为权威。若出现，仅用于一致性校验：与 token 不一致即 403，且记录审计。

### 3.4 租户切换流程（已实现）

已登录用户可通过 `GET /api/v1/auth/memberships` 读取本人可加入的租户（仅返回 ID、code、name 与成员关系，不返回其他业务数据），再调用 `POST /api/v1/auth/switch-tenant`：

1. `bind_user_tx(session, user_id)`：先以 `app.user_id` 建立用户级上下文，不绑定目标租户。
2. 在 `p_tenant_memberships_self_lookup` 下校验 `(tenant_id, user_id)` 的 `tenant_memberships` 记录，要求 `status=active`。
3. 在用户级上下文下读取当前 `sessions` 行（`jti` 对应行），确认未撤销。
4. `bind_tenant_tx(session, tenant_id, user_id)`：绑定目标租户与用户。
5. 校验目标 `tenants` 为 active 且未软删除。
6. 就地重指向会话：复用同一 `jti`，更新 `sessions.tenant_id` 与过期时间；`p_sessions_self_manage` 保证只能改本人行，`p_sessions_tenant_isolation` 保证切换后读写在目标租户内。
7. 写审计 `auth.switch_tenant`，`resource_type=tenant`、`resource_id=目标租户`，`metadata.jti` 记录会话标识。
8. 重新计算目标租户权限并签发新的 access token；刷新 Cookie 同步重签。旧 access token 的 `jti` 虽未变，但会话行已重指向目标租户，旧 token 携带的 `tenant_id` 与 `sessions.tenant_id` 不一致，下一次请求即因会话租户不匹配而失效，无法继续以旧租户身份访问。

切换失败（非成员、成员停用、租户停用、会话已撤销）返回 403/401，原租户绑定保持不变。该流程依赖 `p_sessions_self_manage` 与 `sessions` 不参与 `tenant_id` 不可变触发器，两者均已由迁移 `0003` 实现。

## 4. 缺失上下文即拒绝

| 场景 | 期望结果 | 实现点 |
| --- | --- | --- |
| 无 Authorization | 401 `UNAUTHENTICATED` | 认证依赖 |
| token 过期/签名错误/类型错误 | 401 | 令牌校验 |
| token 无 `tenant_id` 访问租户端点 | 403 | `require_tenant` |
| `tenant_memberships` 不存在或非 active | 403 | 成员校验 |
| `project_memberships` 不存在/非 active | 404 | 项目授权依赖 |
| 数据库 `app.tenant_id` 未设置 | 查询零行；写入被 WITH CHECK 拒绝 | RLS 策略 |
| `app.tenant_id` 非法 UUID | 查询报错，事务失败；不返回他租户数据 | `app_current_tenant()` 的 `::uuid` 转换；应用层绑定前校验 UUID |
| 跨租户 ID 猜测 | 404 | 租户过滤 + RLS |
| 平台管理员 impersonate | v0.1.0 不提供 | 无接口即无风险 |

> 原则：宁可返回 404/403，也不返回空列表伪装成功；不得在日志中记录 token、密码、文件字节。

## 5. 权限解析与项目范围

权限解析分两层：

1. **租户层**：`tenant_memberships -> membership_roles -> role_permissions -> permissions`，得到租户级权限集合，例如 `project.create`、`tenant.member.invite`、`audit.read`。
2. **项目层**：请求带 `project_id` 时，校验 `project_memberships` 有效，再经 `membership_roles -> role_permissions` 得到项目级权限，例如 `project.update`、`document.upload`。

有效权限 = 租户权限 ∪ 该项目权限；但 `tenant_admin` 不自动获得所有项目业务权限，避免"租户管理员即项目全权"。项目内写操作必须同时具备租户成员资格与项目角色。细则见 [RBAC](./RBAC.md)。

```mermaid
flowchart TD
    A[请求] --> B{JWT 有效?}
    B -->|否| X401[401]
    B -->|是| C{租户成员 active?}
    C -->|否| X403[403]
    C -->|是| D{需要项目?}
    D -->|否| E{租户权限足够?}
    E -->|否| X403
    E -->|是| H[执行]
    D -->|是| F{项目属本租户且成员有效?}
    F -->|否| X404[404]
    F -->|是| G{项目权限足够?}
    G -->|否| X403
    G -->|是| H
```

## 6. 异步任务上下文

v0.1.0 不引入 Celery/Outbox，所有写操作在请求事务内完成。为避免 v0.2 重蹈串租，先固定规则：

1. 任务载荷必须显式携带 `tenant_id`、`user_id`、`trace_id`，禁止 Worker 从"全局默认租户"推断。
2. Worker 消费前重建 `TenantContext`，并以事务级 `set_config` 绑定；处理结束回滚并 `RESET ALL`。
3. 批量任务按租户分组，逐租户一个事务；禁止单事务跨租户批处理。
4. 任务载荷中的 `tenant_id` 必须与事件来源签名/数据库记录一致；不一致丢弃并告警。
5. 定时任务若需遍历租户，必须由平台角色读取租户列表，再逐租户建上下文；不得用 `BYPASSRLS` 连接偷懒。

## 7. 文件下载授权

文件是跨租户泄漏的高危路径，规则如下：

1. 上传时服务端生成 `storage_key = tenant/<tenant_id>/<yyyy>/<mm>/<uuid>`，不采用用户文件名作为路径。
2. 元数据记录 `tenant_id`、`project_id`、`uploader_user_id`、`sha256`、`size_bytes`、`content_type`、`status`。
3. 元数据查询需租户权限；下载字节先做租户成员校验，再做项目成员与 `document.read` 校验，最后才读取字节；任一步失败返回 404。
4. 本地存储根目录不暴露为静态资源；Nginx 不挂载上传目录；下载只能经 API。
5. 路径必须 `realpath` 后确认仍在上传根目录内；拒绝 `..`、绝对路径、符号链接逃逸。
6. `Content-Disposition` 文件名做 RFC 5987 编码并去除控制字符；响应 `X-Content-Type-Options: nosniff`。
7. 软删除后元数据保留、字节延迟清理；下载返回 404，审计记录删除事件。

## 8. 跨租户批量与导出

v0.1.0 不提供跨项目经营导出，但审计查询与列表接口仍可能被滥用：

| 场景 | 规则 |
| --- | --- |
| 列表分页 | 强制叠加租户与项目范围；`total` 不得泄露范围外数量 |
| 审计查询 | 仅 `audit.read`；按租户过滤；无平台级事件入口 |
| 批量操作 | 单次仅允许同一租户、同一项目；混合 ID 整批拒绝 |
| 导出 | v0.1.0 仅允许单项目、单租户；无跨租户导出端点 |
| 排序/过滤字段 | 白名单；未知字段 400，禁止透传 SQL |
| 缓存 | v0.1.0 不启用共享缓存；未来缓存键必须含 `tenant_id` |

## 9. 威胁与测试映射

| 威胁 | 测试文件::函数 | 期望 |
| --- | --- | --- |
| 跨租户读项目 | `tests/security/test_tenant_isolation_api.py::test_cross_tenant_project_read_returns_404` | 404，零行 |
| 跨租户写项目 | `tests/security/test_tenant_isolation_api.py::test_cross_tenant_project_update_returns_404` | 404，目标不变 |
| 伪造 tenant_id | `tests/security/test_tenant_isolation_api.py::test_forged_tenant_id_in_body_is_rejected` | 以 token 为准 |
| 无成员资格 | `tests/security/test_tenant_isolation_api.py::test_user_without_membership_is_denied` | 403 |
| 非项目成员 | `tests/security/test_project_scope.py::test_non_member_project_access_denied` | 404/403 |
| 普通成员越权管理 | `tests/security/test_rbac.py::test_member_cannot_call_admin_endpoints` | 403 |
| 停用/撤销会话 | `tests/security/test_session_revocation.py::test_disabled_membership_and_revoked_session_denied` | 401/403 |
| 文件跨租户下载 | `tests/security/test_file_authz.py::test_cross_tenant_file_download_denied` | 404，无字节 |
| 直连绕过 RLS | `tests/security/test_rls_direct_db.py::test_app_runtime_cannot_bypass_rls` | 零行/权限拒绝 |
| 连接池串租 | `tests/security/test_pool_reset.py::test_pool_checkin_clears_context` | 下一请求无残留 |
| 审计篡改 | `tests/security/test_audit_immutability.py::test_audit_update_delete_rejected` | 权限/触发器拒绝 |
| 路径穿越 | `tests/security/test_file_upload_security.py::test_path_traversal_and_spoofed_mime_rejected` | 400/413 |

> 上表部分测试函数名来自设计阶段；当前实际自动化用例见 [V010_ACCEPTANCE_MATRIX](../implementation/V010_ACCEPTANCE_MATRIX.md) 已回填的 `tests/integration` 与 `tests/security` 路径。

### 9.1 线上探针（compose prod-like 栈）

2026-12-12 在 `docker compose -p xme2e` 启动的栈上，以 `app_runtime` 直连数据库执行跨租户探针：

| 探针 | 结果 |
| --- | --- |
| 当前角色属性 | `current_user=app_runtime`，`rolbypassrls=false` |
| 未设置 `app.tenant_id` | `tenants` 0 行 |
| 设置伪造租户 UUID | `tenants` 0 行，`projects` 0 行 |
| 设置租户 A UUID | `projects` 1 行（仅 A 的数据） |
| 设置其他租户 UUID | `projects` 0 行 |

该结果与 `tests/security/test_rls_*.py` 的直连断言一致，证明运行时角色不能绕过 RLS，且缺失/伪造上下文不会返回他租户数据。

## 10. 实现检查清单

- [ ] 所有租户表均有 `tenant_id NOT NULL`（审计表允许空）与外键。
- [ ] 每张租户表 `ENABLE` + `FORCE` RLS，具备 `p_<table>_tenant_isolation` FOR ALL 策略，`pg_policies` 可验证。
- [ ] `app_runtime` 为 `NOSUPERUSER NOBYPASSRLS`，无表 owner 身份。
- [ ] 事务首句绑定两个 `set_config(..., true)`；缺失时不执行任何租户查询。
- [ ] 连接池 checkin 执行 rollback + `RESET ALL`；异常连接丢弃。
- [ ] `tenant_id` 触发器禁止 UPDATE 改写。
- [ ] 项目成员加入前校验租户成员；项目角色仅绑定 `scope=project`。
- [ ] 登录先解析 `tenant_code` 再绑定上下文，不存在预租户跨租户成员扫描。
- [ ] 文件下载三重校验（租户、项目、权限）且路径规范化。
- [ ] 跨租户负面测试不少于 12 条，全部有证据。
- [ ] 日志不含 token、密码、`storage_key` 以外的敏感路径信息。

## 11. 已知限制

1. v0.1.0 无平台管理员 impersonate 能力；排障需通过只读审计与受控数据库查询，且必须审批。
2. 无 Redis 缓存，因此不存在缓存键串租问题；未来引入缓存时须重新评审。
3. 无异步任务，因此异步上下文规则为约束性设计，尚未有运行时验证。
4. 物理备份与逻辑备份的 RLS 行为不同，备份角色策略见 [BACKUP_RESTORE](../operations/BACKUP_RESTORE.md)。
5. `app_runtime` 仍可读取全局 `users` 行以完成登录；应用层禁止将全局用户列表暴露给租户接口，后续可评估列级授权。
6. `users.email` 全局唯一，v0.1.0 不支持不同租户复用同一邮箱；私有化单租户无影响，SaaS 多租户需在 v0.2 评估租户级别名。
7. 登录限流为进程内内存计数，多 worker 部署下阈值会被分散；需要 Redis 或共享存储（P1-02，未关闭）。
8. 刷新令牌已改为 HttpOnly Cookie 并在每次刷新时轮换，复用会撤销整个 `family_id`；但轮换/撤销不追溯作废已签发的 access token，其残余有效窗口不超过 15 分钟。前端 access token 仅存内存。

## 更新记录

- 2026-12-12: 补充租户切换的会话轮换与刷新 Cookie 重签、旧 access token 立即失效说明；刷新令牌改为 HttpOnly Cookie 轮换与家族撤销；按真实测试与演练结果回填。
