# 筑序 BuildOrder 集成 API 契约草案（设计草案）

> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[集成架构](./BUILDORDER_INTEGRATION_ARCHITECTURE.md) · [失败处理与可靠性](./INTEGRATION_FAILURE_HANDLING.md) · [映射治理](./BUILDORDER_MAPPING.md) · [API 约定](../architecture/API_CONVENTIONS.md) · [安全架构](../architecture/SECURITY_ARCHITECTURE.md)

## 0. 文档说明（建议契约；筑序现状已部分核验）

> **重要声明**：本文第 2 节"现状核验"部分基于对公开仓库 `github.com/yaoyongli1974-dotcom/BuildOrder`（master，pushed_at 2026-12-08，v1.4 代码与 `docs/api.md`）的只读审查，属**已核验事实**。第 3 节起的"建议契约"仍为**设计草案 / 待验证**：其字段、幂等头、Webhook、租户映射、版本头均**不代表筑序已实现或已承诺**，须双方联调逐项确认后才能据此开发。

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

## 2. 筑序现状核验（只读审查公开仓库，已核验事实）

> 依据：`grep`/`git clone --depth 1` 审查 `yaoyongli1974-dotcom/BuildOrder@master`（2026-12-08 push）的 `docs/api.md` 与 `backend/app/api/*.py`。以下为**实际存在**的能力；与平台建议契约不一致处已标注。

| 事实 | 筑序实际 | 与平台建议契约的差异 |
| --- | --- | --- |
| 技术栈 | Python + FastAPI（非 Node） | 一致（同为 Python），但路由组织不同 |
| 前缀 | `/api/v1`（`API_PREFIX` 可配），健康 `/health` | 前缀一致 |
| 认证 | `Authorization: Bearer <access_token>`（JWT）；`POST /auth/login {username,password}`；refresh 轮换 | 平台建议"服务凭据/API Key"——**不匹配**，需改用服务账号 JWT 或双方协商 |
| 角色 | `system_admin` + 项目内 `owner/editor/viewer`；归档只读 | 无"租户"维度，仅用户+项目成员 |
| 租户映射 | **无 tenant 概念**（单组织部署） | 平台多租户需在映射层落到筑序 users/projects |
| 项目管理 | `GET/POST /projects`、`/projects/{id}`、`archive/unarchive`、`members` 增删改 | 可作为项目映射锚点（按 code 或 id） |
| 资料（文档） | `GET/POST /projects/{project_id}/documents`、`GET/PATCH/DELETE /documents/{id}`、`/documents/{id}/save`（乐观锁 version，409 回传最新）、`/documents/{id}/validate`（统一校验）、`/documents/{id}/versions`、`/documents/{id}/migrations*`、`/restore/{version_id}` | **无独立"DocumentTask"对象**——编制即创建 document，需平台任务→创建 document 映射 |
| 模板引擎 | `GET /templates`、`/templates/meta`、`/templates/{id}`（含版本/专业/地区/标准版本） | 资料编制引擎确在筑序，平台不复制 |
| 错误格式 | `{"error":{"code","message","details","request_id","status_code"}}` | 平台为顶层 `{code,message,details,request_id}`——**需适配层转换** |
| 分页 | `{"items","total","page","page_size","pages"}` | 与平台分页兼容 |
| 幂等 | **未见 `Idempotency-Key` 通用实现**（仅支付适配器出现 idempotency_key） | 平台建议幂等头——**筑序资料 API 未提供**，需平台侧去重或新增 |
| Webhook 出站 | **未见资料状态出站回调**（仅支付 webhook 入站） | 场景 B 需筑序新增出站事件或平台轮询 |
| 版本标识 | API 版本在路径；无 `X-Contract-Version` 能力探测 | 场景 E 需新增能力探测或冻结版本 |
| 审计 | `/api/v1/audit` 存在 | 可读取，但无跨产品统一 trace |

> **结论（已核验）**：筑序是真实可用的 FastAPI 服务，具备项目、资料、模板、版本、校验能力；但**没有租户维度、没有 DocumentTask 对象、没有通用幂等头、没有资料状态出站 Webhook**。上述四点决定了平台集成层必须承担：租户→筑序用户/项目映射、任务→document 创建映射、幂等去重、状态同步（轮询或要求筑序新增出站事件）。

## 2.1 接口能力盘点表（基于核验结果，五类归位）

> 与上文一致：每一行均以只读审查为据，禁止臆断。

| 能力 | 归类 | 说明 | 依据 |
| --- | --- | --- | --- |
| 项目创建/查询/成员管理 | **已存在接口，可复用** | `POST /projects`、`GET /projects/{id}`、`members` | docs/api.md §工程项目 |
| 创建资料（编制任务落地） | **已存在接口，需映射** | `POST /projects/{id}/documents` 即"创建编制任务" | docs/api.md §资料 |
| 资料保存/校验/版本 | **已存在接口，可复用** | `/save`（乐观锁）、`/validate`、`/versions`、`/restore` | docs/api.md §资料 |
| 模板与元数据查询 | **已存在接口，可复用** | `/templates`、`/templates/meta` | docs/api.md §模板 |
| 资料状态查询 | **已存在接口（拉取）** | `GET /documents/{id}` 返回 status；平台可轮询 | 待联调确认字段 |
| 外部任务 ID 稳定回传 | **需扩展接口** | 筑序无独立 task_id，仅 document_id | 建议以 document_id 作为外部标识 |
| 资料状态出站 Webhook | **需新开发接口（筑序侧）** | 现无出站事件 | 场景 B 依赖 |
| 通用幂等头 | **需新开发接口（筑序侧）** | 现无 `Idempotency-Key` | 平台侧可先去重 |
| 租户/项目映射引用 | **需新开发接口（筑序侧）/平台侧映射表** | 筑序无 tenant | 平台映射层承担 |
| 契约版本能力探测 | **需新开发接口** | 无版本头 | 场景 E 依赖 |
| 读写筑序内部编制数据库 | **暂不可实现（禁止）** | 硬约束 | 永不实现 |
| 合并代码库/共享表 | **暂不可实现（禁止）** | 硬约束 | 永不实现 |
| 平台自建资料编制引擎 | **暂不可实现（禁止）** | 硬约束 | 永不实现 |
| 筑序直改平台归档状态 | **暂不可实现（禁止）** | 硬约束 | 永不实现 |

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
