# 筑序 BuildOrder 集成 API 契约草案（设计草案）

> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[集成架构](./BUILDORDER_INTEGRATION_ARCHITECTURE.md) · [失败处理与可靠性](./INTEGRATION_FAILURE_HANDLING.md) · [映射治理](./BUILDORDER_MAPPING.md) · [API 约定](../architecture/API_CONVENTIONS.md) · [安全架构](../architecture/SECURITY_ARCHITECTURE.md)

## 0. 文档说明（建议契约，待筑序仓库审查后确认）

> **重要声明**：本文为**建议契约草案（Design Draft）**。筑序 BuildOrder 代码仓库在本轮环境中**不可访问**。下文所有接口（方法、路径、请求、响应、错误、幂等、权限、版本）、字段、事件类型、错误码均为**建议契约 / 待验证**，**不代表筑序已实现、已冻结或已承诺**。任何接口都须在「筑序仓库审查」与双方联调后逐项确认，确认前不得据此开发或对外承诺。

- **建议契约，待筑序仓库审查后确认**：这是本文每个接口的默认状态。
- **待验证**：筑序是否采用 REST、路径前缀、认证方式、错误结构、Webhook 规范，均未核验。
- **禁止**：不得臆断筑序内部实现、版本号、SLA、字段名；不得将本文占位字段当作真实字段写入代码。

本文沿用平台侧已采纳约定（见 [API 约定](../architecture/API_CONVENTIONS.md)）：前缀 `/api/v1`、统一错误结构 `{ code, message, details, trace_id }`、`Idempotency-Key`、`X-Trace-Id`、租户上下文、版本化、Webhook、后端授权（禁止前端隐藏）。

## 1. 通用约定（建议契约，待验证）

| 项目 | 建议约定 | 状态 |
| --- | --- | --- |
| 前缀 | `/api/v1/...` | 建议契约，待筑序仓库审查后确认 |
| 传输 | `application/json; charset=utf-8` | 建议契约，待验证 |
| 认证 | 服务凭据（API Key / OAuth2 client credentials，建议二选一） | 待验证：筑序实际方式未知 |
| 签名 | 出站签名 + 时间戳 + nonce；头字段建议 `X-Signature`/`X-Timestamp`/`X-Nonce` | 建议契约，待验证 |
| 追踪 | 请求头 `X-Trace-Id`，全链路透传 | 建议契约，待验证 |
| 幂等 | 请求头 `Idempotency-Key`，同动作固定键 | 建议契约，待验证 |
| 租户 | 建议头 `X-Tenant-Mapping-Id` 或 body `tenant_ref`（映射引用，非真实 tenant_id 直传） | 建议契约，待验证 |
| 版本 | 建议头 `X-Contract-Version` 或路径版本 | 建议契约，待验证 |
| 错误 | `{ "code": "...", "message": "...", "details": {...}, "trace_id": "..." }` | 建议契约，待验证 |

> **假设**：筑序能够接受平台传递的「映射引用」而非平台内部 ID；若不能，需在映射层完成转换。
> **待验证**：签名 canonical 串规则、nonce 有效期、凭据 scopes 粒度均需双方确认。

## 2. 接口能力盘点表（五类区分，不可臆断）

> 本表是**盘点框架**，用于将来的分类归位。**当前所有行均为「本轮无法核验，待筑序仓库审查」**。任何「已存在」判断都必须在审查筑序仓库后作出，本轮不作既成事实声明。

| 能力 | 建议归类 | 说明 | 核验状态 |
| --- | --- | --- | --- |
| 创建编制任务（接收资料任务委托） | 已存在接口（本轮无法核验，待筑序仓库审查） | 场景 A 依赖；若筑序已有则可复用 | 待筑序仓库审查确认 |
| 查询编制任务状态 | 已存在接口（本轮无法核验，待筑序仓库审查） | 场景 B/C 依赖 | 待筑序仓库审查确认 |
| 查询文档元数据/文档引用 | 可复用接口（待评估） | 可能已有通用文档查询能力 | 待评估是否可复用 |
| 规则校验结果查询 | 可复用接口（待评估） | 可能与既有资料工作流耦合 | 待评估 |
| 外部任务 ID 回传与业务标识关联 | 需扩展接口 | 若仅有内部 ID，需扩展稳定业务标识 | 待评估扩展成本 |
| Webhook 事件推送（完成/校验/状态变更） | 需扩展接口 | 若筑序无出站回调，需扩展 | 待评估 |
| 契约版本标识与能力探测 | 需新开发接口 | 支撑场景 E 兼容验证 | 建议新增 |
| 租户/项目映射引用查询 | 需新开发接口 | 支撑映射治理对账 | 建议新增 |
| 幂等键语义对齐 | 需扩展接口 | 取决于筑序现有幂等能力 | 待评估 |
| 平台内凭据托管与签名网关 | 需新开发接口（平台侧） | Integration Layer 内部能力 | 平台侧设计，待实现 |
| 直接读写筑序内部编制数据库 | 暂不可实现（禁止） | 硬约束禁止数据库直连 | 永不实现 |
| 跨平台合并代码库/共享表 | 暂不可实现（禁止） | 硬约束 | 永不实现 |
| 平台自建专业资料编制引擎 | 暂不可实现（禁止） | 硬约束，平台不得复制引擎 | 永不实现 |
| 筑序直接修改平台归档状态 | 暂不可实现（禁止） | 硬约束，归档状态仅平台维护 | 永不实现 |

> **结论**：在筑序仓库审查完成前，本表**不构成任何接口存在性的证明**。落地的 API 清单与分类由审查结论覆盖本文。

## 3. 接口调用全景（建议契约，待验证）

```mermaid
flowchart LR
    IL["平台 Integration Layer"] -->|"POST /api/v1/document-tasks"| T["文档任务 API（创建）"]
    IL -->|"GET /api/v1/document-tasks/{external_task_id}"| Q["文档任务 API（查询/状态）"]
    IL -->|"GET /api/v1/document-status"| DS["文档状态 API"]
    IL -->|"GET /api/v1/document-metadata"| DM["文档元数据 API"]
    IL -->|"GET /api/v1/document-references"| DR["文档引用 API"]
    BO["筑序 Webhook（建议契约）"] -->|"document.completed 等事件"| IL
    IL -->|"Tenant/Project Mapping（平台侧管理）"| MAP[("映射表")]
    IL -->|"Authentication + Sign + Trace + Idempotency + Retry"| ALL[全部出站调用]
```

## 4. Authentication（建议契约，待验证）

- **方法 / 路径**：`POST /api/v1/auth/token`（仅当筑序采用 client credentials 时建议；待验证）。
- **请求**：`{ "client_id": "...", "client_secret_ref": "...", "scope": "document.task.write document.document.read" }`（Secret 以引用传递，禁止明文）。
- **响应**：`{ "access_token": "...", "token_type": "Bearer", "expires_in": 建议值, "scope": "..." }`。
- **错误**：`401 AUTH_INVALID_CLIENT`、`403 AUTH_SCOPE_INSUFFICIENT`（均为建议错误码，待验证）。
- **幂等**：不适用（凭据获取）；缓存令牌直至过期前刷新。
- **权限**：仅平台集成服务身份可申请；最小 scopes；禁止下发前端。
- **版本**：随契约版本；建议契约，待筑序仓库审查后确认。
- **待验证**：筑序可能用 API Key 而非 token，本接口可能不存在。

## 5. Tenant Mapping（建议契约，待验证）

### 5.1 平台侧映射管理（平台 Integration Layer 内部，建议契约）

- **方法 / 路径**：`POST /api/v1/integration/tenant-mappings`（平台侧；建议契约）。
- **请求**：`{ "tenant_id": "平台租户", "external_tenant_ref": "筑序侧建议引用", "status": "ACTIVE" }`。
- **响应**：`{ "mapping_id": "...", "tenant_id": "...", "external_tenant_ref": "...", "status": "ACTIVE" }`。
- **错误**：`409 TENANT_MAPPING_CONFLICT`（同一租户重复映射）、`404 TENANT_NOT_FOUND`。
- **幂等**：`Idempotency-Key` = `tenant-mapping:{tenant_id}`。
- **权限**：平台租户管理员；后端校验 TenantContext。
- **版本**：平台内部 v1；建议契约。

### 5.2 筑序侧租户/组织查询（建议契约，待验证）

- **方法 / 路径**：`GET /api/v1/external/tenants/{external_tenant_ref}`（建议契约，待验证）。
- **响应**：`{ "external_tenant_ref": "...", "display_name": "...", "status": "..." }`。
- **错误**：`404 EXTERNAL_TENANT_NOT_FOUND`、`403 FORBIDDEN`。
- **幂等**：GET 天然幂等。
- **权限**：服务凭据 + 最小 scope。
- **版本**：建议契约，待筑序仓库审查后确认。

> **待验证**：筑序是否以「租户」还是「组织」为顶层隔离单位；字段名均为占位符。

## 6. Project Mapping（建议契约，待验证）

- **方法 / 路径**：`POST /api/v1/integration/project-mappings`（平台侧管理）；`GET /api/v1/external/projects/{external_project_ref}`（筑序侧查询，建议）。
- **请求**：平台侧 `{ "tenant_id": "...", "project_id": "...", "external_project_ref": "..." }`。
- **响应**：`{ "mapping_id": "...", "project_id": "...", "external_project_ref": "...", "status": "ACTIVE" }`。
- **错误**：`409 PROJECT_MAPPING_CONFLICT`、`404 PROJECT_NOT_FOUND`、`404 EXTERNAL_PROJECT_NOT_FOUND`。
- **幂等**：`Idempotency-Key` = `project-mapping:{project_id}:{external_project_ref}`。
- **权限**：平台项目管理员；筑序侧最小 scope。
- **版本**：建议契约，待筑序仓库审查后确认。
- **待验证**：一个平台项目是否对应一个筑序项目，或存在多对一/一对多；需筑序确认。

## 7. Document Task API（建议契约，待验证）

### 7.1 创建编制任务（场景 A）

- **方法 / 路径**：`POST /api/v1/document-tasks`（建议契约，待筑序仓库审查后确认）。
- **请求**：
  ```json
  {
    "external_project_ref": "...",
    "tenant_ref": "...",
    "business_event_id": "...",
    "document_type": "...",
    "template_ref": "...",
    "requester_ref": "...",
    "metadata": { "title": "...", "source_task_ref": "..." }
  }
  ```
  （字段均为建议占位符，待验证。）
- **响应**：`201` `{ "external_task_id": "...", "status": "ACCEPTED", "trace_id": "..." }`。
- **错误**：`400 INVALID_ARGUMENT`、`409 IDEMPOTENCY_CONFLICT`、`404 TEMPLATE_NOT_FOUND`、`403 FORBIDDEN`。
- **幂等**：`Idempotency-Key` = `document-task-create:{business_event_id}`；重试复用同键。
- **权限**：平台服务身份 + `document.task.write` scope；后端校验。
- **版本**：契约 v1（建议）；待筑序仓库审查后确认。

### 7.2 查询编制任务（场景 C）

- **方法 / 路径**：`GET /api/v1/document-tasks/{external_task_id}` 或 `GET /api/v1/document-tasks?business_event_id=...`（建议二选一，待验证）。
- **响应**：`{ "external_task_id": "...", "status": "...", "document_refs": ["..."], "updated_at": "..." }`。
- **错误**：`404 TASK_NOT_FOUND`、`403 FORBIDDEN`。
- **幂等**：GET 天然幂等。
- **权限**：服务身份 + `document.task.read`。
- **版本**：建议契约，待验证。

### 7.3 状态查询（场景 B/C）

- **方法 / 路径**：`GET /api/v1/document-tasks/{external_task_id}/status`（建议契约，待验证）。
- **响应**：`{ "external_task_id": "...", "status": "...", "status_detail": "...", "timestamp": "..." }`。
- **错误**：`404 TASK_NOT_FOUND`。
- **幂等**：GET 天然幂等。
- **权限**：服务身份 + `document.task.read`。
- **版本**：建议契约，待验证。

## 8. Document Status API（建议契约，待验证）

- **方法 / 路径**：`GET /api/v1/document-status?external_task_id=...`（建议契约，待筑序仓库审查后确认）。
- **请求**：查询参数 `external_task_id`（必填）、`tenant_ref`（建议）。
- **响应**：`{ "external_task_id": "...", "status": "...", "validation": {...}, "completed_at": "..." }`（`validation` 字段为建议占位）。
- **错误**：`404 TASK_NOT_FOUND`、`429 RATE_LIMITED`（建议码，待验证）。
- **幂等**：GET 天然幂等。
- **权限**：服务身份 + `document.status.read`；结果只读。
- **版本**：建议契约，待验证。
- **待验证**：状态枚举全集、校验结果结构均需筑序确认；平台不设具体枚举值。

## 9. Document Metadata API（建议契约，待验证）

- **方法 / 路径**：`GET /api/v1/document-metadata?external_document_ref=...`（建议契约，待验证）。
- **请求**：`external_document_ref`（来自 `ExternalDocumentReference`）。
- **响应**：`{ "external_document_ref": "...", "title": "...", "version_label": "...", "checksum": "...", "updated_at": "..." }`（均为建议字段）。
- **错误**：`404 DOCUMENT_NOT_FOUND`、`403 FORBIDDEN`。
- **幂等**：GET 天然幂等。
- **权限**：服务身份 + `document.metadata.read`。
- **版本**：建议契约，待筑序仓库审查后确认。
- **约束**：平台仅保存**元数据与引用**，**不存筑序文档正文/内部编制数据**。

## 10. Document Reference API（建议契约，待验证）

- **方法 / 路径**：`GET /api/v1/document-references?external_task_id=...`（建议契约，待验证）。
- **请求**：`external_task_id`（必填）。
- **响应**：`{ "external_task_id": "...", "references": [ { "external_document_ref": "...", "kind": "GENERATED|SOURCE", "uri": "..." } ] }`（枚举为建议）。
- **错误**：`404 TASK_NOT_FOUND`。
- **幂等**：GET 天然幂等。
- **权限**：服务身份 + `document.reference.read`。
- **版本**：建议契约，待验证。
- **待验证**：`uri` 是否为可下载链接或仅为标识符；平台不缓存正文。

## 11. Webhook（建议契约，待验证）

### 11.1 事件类型（建议，待筑序确认）

| 事件类型（建议） | 触发语义 | 平台处理 |
| --- | --- | --- |
| `document.task.accepted` | 筑序受理任务 | 更新 `IntegrationJob.sync_status` |
| `document.completed` | 编制完成 | 更新状态 + 触发资料完整性检查（场景 B） |
| `document.validation.failed` | 校验不通过 | 记录问题清单 + 通知资料员 |
| `document.status.changed` | 状态变更 | 增量同步状态 |
| `document.reference.updated` | 文档引用变化 | 更新 `ExternalDocumentReference` |

### 11.2 Payload（建议契约，待验证）

- **方法 / 路径**：筑序 → 平台 `POST /api/v1/integration/webhooks/buildorder`（平台侧接收端点，建议契约）。
- **请求**：
  ```json
  {
    "event_id": "...",
    "event_type": "document.completed",
    "occurred_at": "...",
    "external_task_id": "...",
    "tenant_ref": "...",
    "data": { "status": "...", "document_refs": ["..."] },
    "signature": "..."
  }
  ```
- **响应**：`200 { "received": true }`（确认）；验签失败 `401 INVALID_SIGNATURE`。
- **错误**：`400 INVALID_PAYLOAD`、`401 INVALID_SIGNATURE`、`409 DUPLICATE_EVENT`（建议码，待验证）。
- **幂等**：以 `event_id` 去重；重复事件返回 `200` 但不重复处理。
- **权限**：仅验签通过的筑序来源；请求体不含平台内部 ID。
- **版本**：事件 schema 随契约版本；破坏性变更走场景 E。
- **待验证**：筑序是否支持 Webhook、事件名、payload 结构、签名算法均未核验。

## 12. Retry（建议契约，待验证）

- 平台对**可重试失败**（网络/超时/5xx/429）按指数退避 + 抖动重试；建议参数待验证（见 [失败处理与可靠性](./INTEGRATION_FAILURE_HANDLING.md)）。
- 重试复用同一 `Idempotency-Key` 与 `X-Trace-Id`。
- 重试仍失败进入失败队列与断路统计；不可重试失败（4xx 校验类）不重试。
- 响应建议头 `Retry-After`（筑序若提供，平台遵循）；为建议，待验证。

## 13. Idempotency（建议契约，待验证）

| 动作 | 幂等键（建议） | 说明 |
| --- | --- | --- |
| 创建编制任务 | `document-task-create:{business_event_id}` | 同一业务事件只创建一次 |
| 审核/归档协同提交 | `document-action:{external_task_id}:{action}:{version}` | 防重复提交 |
| 租户/项目映射 | `tenant-mapping:{tenant_id}` / `project-mapping:{project_id}:{external_project_ref}` | 防重复映射 |
| Webhook 处理 | `event_id` | 去重 |

- 平台侧以唯一约束保证幂等；筑序侧需确认是否尊重 `Idempotency-Key`（待验证）。
- 冲突返回 `409 IDEMPOTENCY_CONFLICT`（建议码，待验证）；平台按既有结果收敛。

## 14. Error Codes（建议契约，待验证）

| 建议码 | 语义 | 可重试 | 平台处置 |
| --- | --- | --- | --- |
| `INVALID_ARGUMENT` | 请求参数错误 | 否 | 记录审计，人工修正 |
| `FORBIDDEN` / `AUTH_*` | 认证授权失败 | 否（先修复凭据） | 告警 + 凭据轮换 |
| `TASK_NOT_FOUND` / `DOCUMENT_NOT_FOUND` | 资源不存在 | 否 | 映射核对 |
| `IDEMPOTENCY_CONFLICT` / `DUPLICATE_EVENT` | 重复请求/事件 | 否 | 按既有结果收敛 |
| `RATE_LIMITED` | 限流（建议码） | 是 | 退避重试 |
| `INTERNAL_ERROR` / 5xx | 服务端错误（建议码） | 是 | 退避重试 + 断路统计 |
| `CONTRACT_INCOMPATIBLE` | 契约不兼容（平台侧判定） | 否 | 场景 E + 降级 |

> 所有错误码均为**建议**，须以筑序实际码表替换；统一结构 `{ code, message, details, trace_id }` 同样待验证。

## 15. Versioning（建议契约，待验证）

- 版本置于路径（`/api/v1`）或头（建议 `X-Contract-Version`）；需筑序确认。
- 非破坏性变更可平滑兼容；破坏性变更升版本并走场景 E 的兼容验证流程。
- 兼容矩阵由平台维护，记录可用版本区间；升级前做能力探测。
- **待验证**：筑序版本号规则、废弃策略、最小支持版本矩阵均未核验；本文不设具体版本号。

## 16. 假设与待验证清单

**假设**
- A1：筑序以 HTTP JSON API + Webhook 对外（未核验）。
- A2：平台可用映射引用代替内部 ID 参与调用。
- A3：筑序能接受幂等键或至少允许平台侧去重。

**待验证**
- V1：逐接口确认方法/路径/请求/响应/错误/幂等/权限/版本（本轮全部待验证）。
- V2：五类能力盘点的真实归类（须审查筑序仓库）。
- V3：认证方式、签名算法、Webhook 规范、错误码表。
- V4：状态枚举、校验结果、文档引用 URI 语义。
- V5：租户/项目映射基数关系与筑序侧字段名。

## 17. 关联文档

- [集成架构](./BUILDORDER_INTEGRATION_ARCHITECTURE.md) — 边界、分层与场景 A–E。
- [失败处理与可靠性](./INTEGRATION_FAILURE_HANDLING.md) — 重试、补偿、状态机与演练。
- [映射治理](./BUILDORDER_MAPPING.md) — 映射模型与生命周期。
- [API 约定](../architecture/API_CONVENTIONS.md) · [安全架构](../architecture/SECURITY_ARCHITECTURE.md)
