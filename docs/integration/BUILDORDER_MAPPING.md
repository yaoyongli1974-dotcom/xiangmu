# 筑序集成映射治理设计（设计草案）

> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[集成架构](./BUILDORDER_INTEGRATION_ARCHITECTURE.md) · [API 契约草案](./BUILDORDER_API_CONTRACT.md) · [失败处理与可靠性](./INTEGRATION_FAILURE_HANDLING.md) · [多租户与授权](../architecture/TENANCY_AND_AUTHORIZATION.md) · [领域模型与边界](../architecture/DOMAIN_MODEL.md)

## 0. 文档说明（设计草案）

> **重要声明**：本文为 **Design Draft（设计草案）**。筑序 BuildOrder 代码仓库在本轮环境中**不可访问**。本文出现的所有「筑序侧字段」均为**建议占位符 / 待验证**，**不代表筑序真实字段或已实现能力**。映射须在筑序仓库审查与联调后确认。不得将占位字段当作真实字段写入实现。

- **假设**：双方以稳定业务标识互引，平台持有映射数据，筑序持有自身标识（设计约束）。
- **待验证**：筑序侧租户/项目/文档/身份的真实字段名、基数关系、ID 稳定性均需核验。
- **禁止**：不得共享数据库表；不得以数据库直连代替 API；不得在平台复制筑序内部编制数据。

## 1. 映射总览与所有权原则

| 映射类型 | 平台侧 | 筑序侧（建议字段，待验证） | 基数（建议） | 所有权 |
| --- | --- | --- | --- | --- |
| 身份映射 | 成员 ID | `operator_ref` | 1:1 或 N:1 | 平台 |
| 租户映射 | `tenant_id` | `external_tenant_ref` | 1:1 | 平台 |
| 项目映射 | `project_id` | `external_project_ref` | 1:1（待验证） | 平台 |
| 文档映射 | `DocumentTask` / `ExternalDocumentReference` | `external_task_id` / `external_document_ref` | 1:N（建议） | 平台 |
| 业务标识映射 | `business_event_id` | 由筑序回传/关联 | 1:1 | 平台 |

**所有权原则**：
1. 映射数据由**平台持有、维护、审计**；筑序仅持有自身标识，不读平台映射表。
2. 双方通过公开 API 传递「映射引用」，不传数据库主键，不直连对方库。
3. 映射变更 append-only，支持重建（见第 13 节）。
4. 平台不存筑序内部编制数据（模板内容、规则集、文档正文）。

## 2. 身份映射

- **目的**：确定 Webhook 事件触发者、审计署名、协同操作归属。
- **平台侧字段**：`member_id`（成员）、`tenant_id`、`role_ref`。
- **筑序侧建议字段（待验证）**：`operator_ref`、`display_name`、`external_tenant_ref`。
- **建议规则**：同一平台成员在同一租户下至多一个有效身份映射；跨平台成员不共享映射。
- **待验证**：筑序是否有对应「成员」概念，或仅以服务账号操作；映射基数需确认。

## 3. 租户映射

- **目的**：实现多租户隔离与跨产品租户边界对齐。
- **平台侧字段**：`tenant_id`（租户主键）。
- **筑序侧建议字段（待验证）**：`external_tenant_ref`（或「组织标识」）。
- **建议规则**：一个平台租户对应一个筑序租户引用（1:1，待验证）；映射按租户隔离，禁止跨租户复用。
- **隔离**：任何调用必须先解析租户映射，未映射则拒绝并审计；TenantContext + RLS 双重防线（见 [多租户与授权](../architecture/TENANCY_AND_AUTHORIZATION.md)）。
- **待验证**：筑序是否以「租户」还是「组织」为顶层隔离单位；字段名待核验。

## 4. 项目映射

- **目的**：资料任务创建与查询时定位筑序侧项目。
- **平台侧字段**：`tenant_id`、`project_id`。
- **筑序侧建议字段（待验证）**：`external_project_ref`、`external_tenant_ref`。
- **建议规则**：项目映射必先于任务创建；一个平台项目对应一个筑序项目引用（待验证），支持多对一场景需联调确认。
- **待验证**：项目编码稳定性、是否允许一个平台项目对应多个筑序项目。

## 5. 文档映射

- **目的**：将平台 `DocumentTask`/`DocumentMetadata` 与筑序外部任务/文档引用双向关联。
- **平台侧字段**：`document_task_id`、`business_event_id`、`external_task_id`、`external_document_ref`。
- **筑序侧建议字段（待验证）**：`external_task_id`、`external_document_ref`、`document_version_label`。
- **建议规则**：一个资料任务可对应多个外部文档引用（1:N）；引用仅保存标识与元数据，不保存正文。
- **回写边界**：Webhook 完成后由集成层写 `DocumentMetadata`/`DocumentVersion`（仅引用与元数据）与 `ExternalDocumentReference`；状态由平台维护。
- **待验证**：外部文档引用是否可下载、是否需在平台缓存元数据子集。

## 6. 业务标识映射表（平台侧字段 ↔ 筑序侧建议字段）

| 平台实体/字段 | 筑序侧建议字段（待验证） | 用途 | 备注 |
| --- | --- | --- | --- |
| `tenant_id` | `external_tenant_ref` | 租户隔离 | 1:1（建议） |
| `project_id` | `external_project_ref` | 项目定位 | 基数待验证 |
| `member_id` | `operator_ref` | 身份署名 | 待验证 |
| `DocumentTask.id` | `external_task_id` | 任务关联 | 创建后回写 |
| `DocumentTask.business_event_id` | 由筑序关联/回传 | 幂等与去重 | 平台生成 |
| `ExternalDocumentReference.external_document_ref` | `external_document_ref` | 文档引用 | 不存正文 |
| `DocumentMetadata.version_label` | `document_version_label` | 版本对齐 | 建议字段 |
| `DocumentVersion.checksum` | `document_checksum` | 完整性校验 | 建议字段 |
| `ArchiveRecord.status` | （不由筑序写入） | 归档状态 | 平台独占 |

> **强调**：右列全部为**建议占位符**，筑序真实字段以仓库审查为准；本表不构成字段存在性证明。

## 7. 映射生命周期

| 阶段 | 状态（平台侧建议） | 触发 | 动作 |
| --- | --- | --- | --- |
| 创建 | `DRAFT` | 配置新筑序实例/新租户 | 写入映射草稿，待校验 |
| 校验 | `VALIDATING` | 管理员发起校验 | 经 API 探测外部引用是否存在（建议契约，待验证） |
| 生效 | `ACTIVE` | 校验通过 | 可用于调用与解析 |
| 挂起 | `SUSPENDED` | 筑序不可用/契约不兼容 | 暂停调用，走降级 |
| 失效 | `INVALIDATED` | 外部引用删除/变更 | 停止使用，触发重建 |
| 重建 | `REBUILDING` | 人工/自动重建 | 重新校验并生效 |

## 8. 冲突处理

| 冲突类型 | 判定 | 处置 |
| --- | --- | --- |
| 重复映射 | 同一 (tenant, 平台ID) 已有 ACTIVE 映射 | 幂等收敛，返回既有映射；新映射作废并审计 |
| 外部引用被占用 | 同一外部引用映射到不同平台对象 | 拒绝，告警，人工核对 |
| 状态冲突 | 平台与外部状态不一致 | 以平台为业务真相源，触发对账/补偿 |
| 版本冲突 | 字段语义随版本变化 | 走场景 E 兼容验证，必要时重建映射 |
| 失效引用 | 外部引用查询返回 404 | 标记 `INVALIDATED`，触发重建 |

> **原则**：业务真相源在平台；映射冲突不得通过「直接改库」解决，必须经集成层 API 与审计流程。

## 9. 映射数据所有权

- 平台映射表归属平台 `integration` 模块，随平台数据库迁移与备份；**不共享给筑序**。
- 筑序侧标识归属筑序，平台仅保存引用值，不复制其业务含义。
- 映射变更需审批与审计；禁止前端直接修改映射（后端授权，禁止前端隐藏）。
- **待验证**：映射数据的保留周期、脱敏规则需与合规对齐。

## 10. ExternalDocumentReference 与 IntegrationJob 模型

### 10.1 ExternalDocumentReference（平台侧建议模型）

| 字段 | 类型（建议） | 说明 |
| --- | --- | --- |
| `id` | UUID | 平台主键 |
| `tenant_id` | UUID | 租户上下文（RLS） |
| `document_task_id` | UUID | 关联资料任务 |
| `external_task_id` | string | 筑序外部任务 ID（建议） |
| `external_document_ref` | string | 外部文档引用（建议） |
| `ref_kind` | enum（建议） | `GENERATED` / `SOURCE` |
| `metadata_ref` | UUID | 指向 `DocumentMetadata` |
| `status` | enum（建议） | `ACTIVE` / `INVALIDATED` |
| `created_at` / `updated_at` | timestamp | 时间戳 |

### 10.2 IntegrationJob（平台侧建议模型）

| 字段 | 类型（建议） | 说明 |
| --- | --- | --- |
| `id` / `tenant_id` / `project_id` | UUID | 标识与上下文 |
| `business_event_id` | string | 业务事件 ID |
| `action` | enum（建议） | `TASK_CREATE` / `SUBMIT` / `QUERY` 等 |
| `idempotency_key` | string | 唯一的幂等键 |
| `sync_status` | enum（建议） | 见失败处理状态机 |
| `attempts` / `next_retry_at` | int / timestamp | 重试进度 |
| `trace_id` | string | 追踪 ID |
| `external_task_id` | string | 外部任务 ID（获得后回写） |
| `payload_ref` | string | 请求快照引用（脱敏） |
| `error_code` / `compensation_status` | string | 失败与补偿记录 |

> 两者均为**平台侧建议模型**，须经平台内部评审与联调确认；不在平台存储筑序内部编制数据。

## 11. 映射查询与审计

- 映射查询统一经集成层，支持按租户、平台 ID、外部引用、状态过滤。
- 每次查询/写入生成审计：`trace_id`、`tenant_id`、`operator_ref`、`action`、`before/after`、`timestamp`。
- 映射解析失败（缺失/失效/冲突）必须记录审计并触发告警或补偿。
- 审计为 append-only，支持按租户导出与检索。

## 12. 多租户隔离

- 所有映射表带 `tenant_id` 并纳入 RLS；事务首句设置租户上下文（见 [多租户与授权](../architecture/TENANCY_AND_AUTHORIZATION.md)）。
- 集成层每次解析映射前校验 TenantContext 与目标外部引用归属；跨租户调用直接拒绝。
- 凭据、断路统计、失败队列按租户维度隔离，禁止跨租户复用。
- **待验证**：私有化单租户部署是否仍保留 tenant_id 维度（建议保留以同源）。

## 13. 映射失效与重建流程

```mermaid
flowchart TD
    A["检测到外部引用失效/404/契约变更"] --> B["标记映射 INVALIDATED"]
    B --> C["暂停调用 + 降级（本地任务/手工归档）"]
    C --> D{"是否可自动重建？"}
    D -->|"是：外部引用仍可探测"| E["REBUILDING：重新校验外部引用"]
    E --> F{"校验通过？"}
    F -->|"是"| G["映射 ACTIVE + 审计"]
    F -->|"否"| H["生成人工重建工单"]
    D -->|"否：需人工确认"| H
    H --> I["运维核对并确认新引用"]
    I --> E
    G --> J["补做对账：状态收敛 + 清理冲突"]
    J --> K["恢复调用 + 关闭降级"]
```

> **原则**：失效期间不丢数据，重建后通过对账收敛；全过程审计。

## 14. 待验证清单

**假设**
- A1：双方以稳定业务标识互引，映射数据归平台。
- A2：租户隔离以 `tenant_id` 为维度，RLS 强制。

**待验证**
- V1：筑序侧身份/租户/项目/文档/业务标识的真实字段名与 ID 稳定性（仓库审查）。
- V2：映射基数关系（1:1 / 1:N / N:1）。
- V3：租户隔离单位（租户 vs 组织）、私有化维度保留。
- V4：`ExternalDocumentReference`、`IntegrationJob` 字段模型的平台内部评审结论。
- V5：外部文档引用语义（是否可下载、是否缓存元数据）。
- V6：映射重建的自动化程度与人工审批层级。

## 15. 关联文档

- [集成架构](./BUILDORDER_INTEGRATION_ARCHITECTURE.md) · [API 契约草案](./BUILDORDER_API_CONTRACT.md) · [失败处理与可靠性](./INTEGRATION_FAILURE_HANDLING.md)
- [多租户与授权](../architecture/TENANCY_AND_AUTHORIZATION.md) · [领域模型与边界](../architecture/DOMAIN_MODEL.md)
