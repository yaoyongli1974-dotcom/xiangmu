# API 约定

> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[技术架构](TECHNICAL_ARCHITECTURE.md) | [模块边界](MODULE_BOUNDARIES.md) | [安全架构](SECURITY_ARCHITECTURE.md) | [文件存储设计](FILE_STORAGE.md) | [ADR 日志](../adr/ADR_LOG.md)

## 0. 文档说明

本文定义平台对外与对内的 HTTP API 约定，覆盖 REST 规范、版本策略、资源命名、HTTP 语义、统一错误结构、分页、排序过滤、幂等、请求追踪、认证授权（RBAC + 项目 scope + 数据范围）、OpenAPI、限流、外部集成接口与 Webhook、批量与异步任务、字段与日期格式、租户上下文传递与请求流程时序。所有模块 API 须遵循本约定，并通过 OpenAPI 自动校验。

- 假设：所有对外接口经 Nginx 反向代理，统一前缀 `/api/v1`。
- 待验证：外部集成接口是否单独暴露域名，需在私有化网络方案中确认。
- 假设：请求体与响应体统一为 `application/json; charset=utf-8`。
- 标记约定：「假设」为未确认的设计前提；「待验证」为需原型/压测/访谈确认的结论。

## 1. REST 规范与资源命名

1. 资源名使用复数小写英文名词，连字符分隔，如 `/api/v1/contracts`、`/api/v1/approval-tasks`、`/api/v1/point-test-records`。
2. 子资源用层级表达：`/api/v1/projects/{project_id}/members`。
3. 路径参数使用资源 ID（UUIDv4 字符串），业务编号通过查询参数过滤。
4. 动词不使用在路径中，动作通过 HTTP 方法或子资源表达；无法 REST 化的动作以 `/actions/{action}` 结尾，如 `POST /api/v1/contracts/{id}/actions/submit`。
5. 查询参数使用 snake_case，与 JSON 字段一致。
6. 层级深度不超过 3 层，过深关系通过过滤参数表达。

资源示例：

| 资源 | 集合路径 | 单体路径 | 所属模块 |
| --- | --- | --- | --- |
| 项目 | `/api/v1/projects` | `/api/v1/projects/{id}` | project |
| 合同 | `/api/v1/contracts` | `/api/v1/contracts/{id}` | contract |
| 系统类型 | `/api/v1/system-types` | `/api/v1/system-types/{id}` | engineering |
| 点位 | `/api/v1/points` | `/api/v1/points/{id}` | equipment |
| 调试记录 | `/api/v1/commissioning-records` | `/api/v1/commissioning-records/{id}` | commissioning |
| 资料任务 | `/api/v1/document-tasks` | `/api/v1/document-tasks/{id}` | documents |
| 审批实例 | `/api/v1/workflow-instances` | `/api/v1/workflow-instances/{id}` | workflow |
| 文件 | `/api/v1/files` | `/api/v1/files/{id}` | documents |

## 2. 版本策略与兼容

- 版本置于路径：`/api/v1/...`。v1 为首个稳定版本。
- 破坏性变更（删字段、改类型、改语义）必须升版本为 `/api/v2`，v1 至少保留一个维护周期。
- 非破坏性变更（增可选字段、增枚举值、增接口）可在 v1 内发布，客户端须忽略未知字段。
- 废弃字段通过响应头 `Deprecation: true` 与 `Sunset` 提示，并在 OpenAPI 标注 `deprecated`。
- 假设：私有化客户升级节奏滞后，需保证 v1 长期兼容；待验证：确定最小支持版本矩阵。
- 筑序集成走独立版本化路径 `/api/v1/external/...`，其版本变更不直接影响内部 API（见第 13 节）。

## 3. HTTP 语义

| 方法 | 语义 | 成功状态 | 说明 |
| --- | --- | --- | --- |
| GET | 查询，安全且幂等 | 200 | 不改变资源状态 |
| POST | 创建资源或触发动作 | 201（创建）/200（动作） | 创建须返回 `Location` 头 |
| PUT | 全量更新 | 200 | 需带 version 乐观锁 |
| PATCH | 部分更新 | 200 | 仅更新提供字段 |
| DELETE | 软删除 | 204 | 服务端设 `deleted_at`，不物理删除 |

约定：

- 更新操作要求请求体携带 `version` 字段用于乐观锁，版本不匹配返回 409 + `CONFLICT`。
- 软删除后资源默认从列表过滤，按 `include_deleted=true` 可查（需相应权限）。
- 动作类 POST 需在响应体返回动作结果摘要。
- 批量点位/调试记录写入须携带 `Idempotency-Key`（见第 7 节）。

## 4. 统一错误结构

所有非 2xx 响应使用统一结构，包含 `code`、`message`、`details`、`trace_id`：

```json
{
  "code": "VALIDATION_ERROR",
  "message": "请求参数校验失败",
  "details": [
    { "field": "contract_amount", "reason": "必须大于 0" },
    { "field": "start_date", "reason": "日期格式须为 YYYY-MM-DD" }
  ],
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736"
}
```

错误码约定：

| code | HTTP | 含义 |
| --- | --- | --- |
| `VALIDATION_ERROR` | 400 | 参数校验失败 |
| `UNAUTHENTICATED` | 401 | 未认证或令牌失效 |
| `FORBIDDEN` | 403 | 已认证但无权限（含项目 scope 越界） |
| `NOT_FOUND` | 404 | 资源不存在或不可见 |
| `METHOD_NOT_ALLOWED` | 405 | 方法不支持 |
| `CONFLICT` | 409 | 版本冲突/幂等冲突 |
| `RATE_LIMITED` | 429 | 触发限流 |
| `INTERNAL_ERROR` | 500 | 服务端错误 |
| `DEPENDENCY_ERROR` | 503 | 依赖服务不可用 |

约定：

- `message` 为面向用户的中文简述，不泄露堆栈或内部细节。
- `details` 仅在有明确字段或上下文时返回，数组或对象均可。
- `trace_id` 与日志、`X-Request-ID` 一致，便于排障。
- 403 与 404 的语义：为避免信息泄露，越权访问他人资源可统一返回 404；待验证：在客户审计要求下是否需要区分。

## 5. 分页

同时支持页码分页与游标分页。

**页码分页**：参数 `page`（从 1 开始）、`page_size`（默认 20，最大 200）。响应：

```json
{
  "items": [],
  "page": 1,
  "page_size": 20,
  "total": 128,
  "total_pages": 7
}
```

**游标分页**：参数 `cursor`（不透明字符串）、`page_size`，用于点位台账等大数据量或实时追加场景。响应：

```json
{
  "items": [],
  "next_cursor": "eyJpZCI6IjUxZm...",
  "has_more": true
}
```

约定：

- `total` 为可选，游标分页可不返回总数。
- 游标基于排序键编码，客户端不得解析或构造。
- `page_size` 超限返回 400 而非截断。
- 待验证：页码分页总量统计在点位大表的性能，必要时点位接口默认游标分页。

## 6. 排序与过滤

- 排序：`sort=-created_at,code`，前缀 `-` 表示降序，默认升序。
- 过滤：普通字段用等值 `status=active`，范围用后缀 `start_date_gte`、`amount_lt`，多值用逗号 `status=active,pending`。
- 全文检索：`q=关键字`，由后端限定字段范围，禁止直接透传 SQL。
- 允许的 sort/filter 字段白名单由各模块声明，未知字段返回 400，避免任意字段排序导致慢查询。
- 过滤始终叠加租户与项目 scope、数据范围约束，不允许绕过。
- 点位/调试记录支持按 `system_type_id`、`project_id`、`equipment_id` 过滤（对应模块只读引用）。

## 7. 幂等键

- 所有 POST 创建与动作类请求支持幂等键，头：`Idempotency-Key: <client-generated-uuid>`。
- 服务端以 `(tenant_id, idempotency_key, endpoint)` 为唯一键，首次请求执行并缓存响应；重复请求在有效期内返回首次结果，不重复创建。
- 有效期假设为 24 小时；待验证：按业务确认是否延长。
- 并发相同幂等键：数据库行锁串行化，后到者等待并复用结果。
- 缺失幂等键不报错，但网络重试场景强烈建议携带；批量点位/调试写入强制要求。
- 异步任务与 Outbox 消费复用 Outbox 行 ID 作为幂等键（见第 14 节）。

## 8. 请求追踪

- 客户端可传 `X-Request-ID: <uuid>`；缺失时网关自动生成。
- 服务端将 `X-Request-ID` 与 `trace_id` 设为同一值，贯穿日志与错误响应。
- 跨服务/异步任务透传 `trace_id`，保证全链路可追踪。
- 外部集成与 Webhook 回调也须透传 `X-Request-ID`（见第 13 节）。

## 9. 认证

- 采用 JWT（access token）+ refresh token。
- `Authorization: Bearer <access_token>`；access token 有效期假设 15 分钟，refresh token 7 天，待验证。
- JWT claims 含 `sub`（用户 ID）、`tenant_id`、`roles`、`exp`、`iat`、`jti`、`type=access`。
- refresh 接口 `POST /api/v1/auth/refresh` 使用 refresh token 换取新 access token，并可轮换 refresh token。
- 登出将 `jti` 加入黑名单（Redis），使令牌提前失效。
- 登录失败限流与会话安全见 `SECURITY_ARCHITECTURE.md`。

## 10. 授权：RBAC + 项目 scope + 数据范围

- 三层授权：RBAC 角色权限（模块/动作级）+ 项目 scope（项目范围）+ 数据范围（ABAC 补充条件）。
- RBAC 决定「能否做某事」；项目 scope 决定「能操作哪些项目的数据」；数据范围进一步限定（金额阈值、专业类型 SystemType、项目阶段、数据归属部门、时间窗口）。
- 判定原则：允许 = (全局角色权限 ∪ 项目 scope 权限) ∩ 数据范围条件；任一显式拒绝即拒绝。
- 服务端在每个请求校验：JWT 合法性 → RBAC 权限 → 项目 scope → 数据范围 → 租户归属。
- 权限不足返回 403；越权访问非 scope 项目数据可返回 404 以避免信息泄露。
- 「权限不得靠前端隐藏」：前端隐藏仅为体验优化，所有写操作与数据读取必须在服务端强制校验，绕过前端直调 API 仍须被拒绝。
- 外部协作人员按最小权限授权，且其数据范围仅覆盖被授权项目/资料（见 `SECURITY_ARCHITECTURE.md`）。

## 11. OpenAPI 文档

- FastAPI 自动生成 OpenAPI 3.1 JSON，路径 `/api/v1/openapi.json`，文档 `/api/v1/docs`。
- 每个接口须编写摘要、描述、请求/响应 schema 示例与错误码说明。
- Pydantic 模型作为 schema 单一来源，禁止手写与代码脱节的文档。
- 私有化环境可通过配置关闭文档端点暴露。

## 12. 限流

- 网关与应用双层限流：网关按 IP+端点粗粒度，应用按用户+端点细粒度。
- 响应头：`X-RateLimit-Limit`、`X-RateLimit-Remaining`、`Retry-After`。
- 超限返回 429 + `RATE_LIMITED`。
- 登录、短信/邮件发送、导出、批量点位导入等敏感端点设更严格阈值（见 `SECURITY_ARCHITECTURE.md`）。
- 外部集成接口按凭据（API Key）单独限流，防止单一集成方耗尽资源。

## 13. 外部集成接口与 Webhook

- 所有外部系统（含筑序）经 integration 网关暴露，路径前缀 `/api/v1/external/*`。
- 认证使用 API Key + 签名（HMAC-SHA256），不使用用户 JWT；密钥由 integration 模块管理，禁止硬编码。
- 请求头含 `X-Api-Key`、`X-Timestamp`、`X-Signature`、`X-Nonce`、`X-Request-ID`。
- 签名覆盖方法、路径、时间戳、nonce 与请求体；服务端校验时间窗（防重放）与 nonce 唯一性。
- 对外接口须幂等、可重试，并返回稳定业务标识（而非内部自增 ID）。
- 筑序协作采用稳定 API + 业务标识，异步重试 + 同步状态：平台回传同步状态，筑序按业务标识幂等重试；边界见 `MODULE_BOUNDARIES.md` 与 `TECHNICAL_ARCHITECTURE.md`。
- Webhook：平台向外部推送事件时携带事件 ID、类型、业务标识与签名；外部须返回 2xx 确认，失败按退避重试；外部回调同样校验签名与时间戳。
- 待验证：外部集成是否独立域名与独立证书；Webhook 重试次数与死信处理策略。

## 14. 批量操作与异步任务

**批量操作**：`POST /api/v1/{resource}/batch`，请求体含操作类型与 ID 列表，单次上限假设 100 条（待验证；点位/调试记录批量上限单独定义）。返回每项结果：

```json
{
  "total": 3,
  "succeeded": 2,
  "failed": 1,
  "results": [
    { "id": "...", "status": "success" },
    { "id": "...", "status": "failed", "error": { "code": "CONFLICT", "message": "版本冲突" } }
  ]
}
```

**异步任务**：耗时操作（报表生成、大批量导出、筑序同步）返回 202 与任务句柄：

```json
{
  "task_id": "b3f1...",
  "status": "pending",
  "poll_url": "/api/v1/tasks/b3f1...",
  "trace_id": "4bf92f..."
}
```

- 客户端通过 `poll_url` 查询状态：`pending | running | succeeded | failed`。
- 任务完成返回业务资源标识或结果摘要；失败返回错误结构。
- 异步由 Outbox + Celery 保障可靠投递与重试，任务幂等键复用 Outbox 行 ID。

## 15. 字段命名与日期时间格式

- JSON 字段名统一 snake_case。
- ID 字段为 UUIDv4 字符串；业务编号为租户内字符串（如 `HT-2026-0001`）。
- 日期：`YYYY-MM-DD`（如 `2026-12-12`）。
- 时间：ISO 8601，带时区，UTC 存储，如 `2026-12-12T10:30:00Z`。
- 金额：十进制字符串或整数分，禁止浮点；字段注明币种，如 `amount`、`currency`。
- 布尔：JSON `true/false`。
- 枚举：大写下划线字符串，如 `PENDING_APPROVAL`；SystemType 引用使用配置 ID 而非硬编码枚举值。
- 空值：缺失字段以 `null` 表示，不省略必填字段。

## 16. 租户上下文传递

- 请求经认证后由中间件建立 TenantContext（ContextVar），携带 `tenant_id`、`user_id`、`project_scope`、`roles`、`data_scope`。
- TenantContext 贯穿 Service 与 Repository；数据库事务开始时 `SET LOCAL app.current_tenant`，结束复位。
- 异步任务从 Outbox 消息携带 `tenant_id`、`project_id` 与 `trace_id`，Worker 重建 TenantContext 后再处理。
- 外部集成请求须显式携带 tenant 标识，经网关校验后建立上下文，禁止隐式默认租户。
- 缺失或非法 `tenant_id` 的请求返回 401/403，不得降级为全局查询。

## 17. 请求流程时序

```mermaid
sequenceDiagram
    participant C as 客户端
    participant N as Nginx
    participant A as API 路由
    participant M as 中间件
    participant S as Service
    participant R as Repository/DB
    participant O as Outbox/Celery
    C->>N: HTTPS 请求(+JWT, +X-Request-ID)
    N->>A: 反向代理转发
    A->>M: 认证/租户上下文/限流
    M->>M: 校验 JWT、RBAC、项目 scope、数据范围、RLS SET LOCAL
    alt 校验失败
        M-->>C: 401/403 + 统一错误结构
    else 校验通过
        M->>S: 调用 Service(带 TenantContext)
        S->>R: 事务内读写(tenant_id + scope 过滤)
        R-->>S: 领域结果
        S->>O: 写 Outbox(同事务)
        S-->>A: 结果
        A-->>C: 2xx + X-Request-ID
        O->>O: Worker 异步投递/重试
    end
```

## 18. 待验证清单

- 待验证：页码分页总量统计在点位大表的性能，必要时改默认游标分页。
- 待验证：幂等键有效期与存储清理策略。
- 待验证：越权统一返回 404 还是 403，取决于客户审计要求。
- 待验证：外部集成是否独立域名与独立证书；Webhook 重试与死信策略。
- 待验证：批量点位/调试记录单次上限与限流阈值。

本文约定由各模块接口实现遵循，偏离需通过 ADR 记录并评审（见 `../adr/ADR_LOG.md`）。
