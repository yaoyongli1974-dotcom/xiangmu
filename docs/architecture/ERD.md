# 核心实体关系图（ERD）
> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[领域模型与边界划分](./DOMAIN_MODEL.md) | [数据所有权矩阵](./DATA_OWNERSHIP.md) | [数据完整性](./DATA_INTEGRITY.md) | [多租户与授权](./TENANCY_AND_AUTHORIZATION.md)

## 1. 说明与公共约定

本文给出核心 ER 结构与库级约定。图中列名为关键字段示意，完整字段以迁移脚本为准。按限界上下文分块展示，便于阅读。

所有业务表**隐含公共列**，图中不再逐一重复：

| 公共列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | UUIDv4，技术主键 |
| `tenant_id` | uuid | 租户隔离，参与唯一约束与 RLS |
| `biz_no` | text | 租户内业务编号，租户内唯一 |
| `version` | bigint | 乐观锁，更新 +1 |
| `created_at` / `updated_at` | timestamptz | 时间戳 |
| `deleted_at` | timestamptz null | 软删除 |
| `created_by` / `updated_by` | uuid | 操作人 |

> 假设：采用共享库 + 共享 schema，`tenant_id` + PostgreSQL RLS + 应用层 TenantContext 双重防线保证隔离。
> 待验证：高增长表（`audit_events`、`outbox_events`、`inventory_transaction`、`cost_transaction`）是否按租户做分区，需结合数据量评估。

### 1.1 候选实体覆盖对照

归并/拆分决策详见 [领域模型](./DOMAIN_MODEL.md) 第 4 节。下表为候选名到图中实体的落点（含归并去向）。

| 候选实体 | 图中实体 | 决策 |
| --- | --- | --- |
| Tenant | TENANT | 独立 |
| Organization | ORGANIZATION | 独立（组织树） |
| Department | ORGANIZATION | 归并，`node_type=department` |
| User | USER | 独立 |
| Membership | MEMBERSHIP | 独立 |
| Role | ROLE | 独立 |
| Permission | PERMISSION / ROLE_PERMISSION | 拆分 |
| Project | PROJECT | 独立 |
| ProjectMember | PROJECT_MEMBER | 独立 |
| Opportunity | OPPORTUNITY | 独立 |
| Tender | TENDER | 独立 |
| Contract | CONTRACT | 独立 |
| ContractItem | CONTRACT_ITEM | 独立 |
| ContractChange | CONTRACT_CHANGE | 独立 |
| PaymentPlan | PAYMENT_PLAN | 与流水拆分 |
| PaymentRecord | PAYMENT_RECORD | 与计划拆分 |
| Settlement | SETTLEMENT | 独立 |
| EngineeringSystem | ENGINEERING_SYSTEM | 独立（聚合根） |
| SystemType | SYSTEM_TYPE | 独立（可配置目录） |
| DeviceCategory | DEVICE_CATEGORY | 独立（五类设备之一） |
| DeviceModel | DEVICE_MODEL | 独立（五类设备之一） |
| DeviceInstance | DEVICE_INSTANCE | 独立（五类设备之一） |
| EquipmentBatch | EQUIPMENT_BATCH | 独立（五类设备之一） |
| InstallationLocation | INSTALLATION_LOCATION | 独立（五类设备之一） |
| EngineeringPoint | ENGINEERING_POINT | 独立（点位不强制 1:1） |
| SystemConfiguration | SYSTEM_CONFIGURATION | 独立（版本化） |
| TechnicalDocument | TECHNICAL_DOCUMENT | 独立（引用绑定） |
| WBSNode | TASK | 归并，`node_type=wbs` |
| Task | TASK | 独立（承载 WBS 角色） |
| TaskDependency | TASK_DEPENDENCY | 独立 |
| ScheduleBaseline | SCHEDULE_BASELINE | 独立 |
| Milestone | TASK | 归并，`is_milestone=true` |
| ProgressReport | PROGRESS_REPORT | 独立 |
| ConstructionLog | CONSTRUCTION_LOG | 独立 |
| WorkTeam | WORK_TEAM | 独立 |
| WorkRecord | WORK_RECORD | 独立 |
| QualityInspection | QUALITY_INSPECTION | 独立 |
| QualityIssue | QUALITY_ISSUE | 独立 |
| Rectification | RECTIFICATION | 独立 |
| CommissioningPlan | COMMISSIONING_PLAN | 独立 |
| CommissioningTask | COMMISSIONING_TASK | 独立 |
| TestCase | TEST_CASE | 独立 |
| TestExecution | TEST_EXECUTION | 独立 |
| TestResult | TEST_RESULT | 拆分自执行 |
| RetestRecord | RETEST_RECORD | 独立（append-only） |
| AcceptanceRecord | ACCEPTANCE_RECORD | 独立 |
| Budget | BUDGET | 独立（聚合根） |
| CostItem | COST_ITEM | 独立 |
| CostTransaction | COST_TRANSACTION | 独立（append-only） |
| PurchaseRequest | PURCHASE_REQUEST | 独立 |
| PurchaseOrder | PURCHASE_ORDER | 独立 |
| Supplier | SUPPLIER | 独立（参考数据） |
| InventoryTransaction | INVENTORY_TRANSACTION | 独立（append-only） |
| Material | MATERIAL | 独立 |
| Equipment | EQUIPMENT | 与 DeviceInstance 拆分 |
| DocumentTask | DOCUMENT_TASK | 独立 |
| DocumentMetadata | DOCUMENT_METADATA | 独立 |
| DocumentVersion | DOCUMENT_VERSION | 独立（版本链） |
| ArchiveRecord | ARCHIVE_RECORD | 独立 |
| IntegrationJob | INTEGRATION_JOB | 独立 |
| ExternalDocumentReference | EXTERNAL_DOC_REFERENCE | 独立（不存外部正文） |

## 2. 租户、组织与身份

```mermaid
erDiagram
    TENANT ||--o{ ORGANIZATION : "包含组织树"
    TENANT ||--o{ USER : "拥有用户"
    TENANT ||--o{ PROJECT : "包含项目"
    TENANT ||--o{ ROLE : "定义角色"
    ORGANIZATION ||--o{ ORGANIZATION : "父子节点"
    USER ||--o{ MEMBERSHIP : "有效关联"
    ORGANIZATION ||--o{ MEMBERSHIP : "组织成员"
    ROLE ||--o{ MEMBERSHIP : "授予角色"
    ROLE ||--o{ ROLE_PERMISSION : "包含权限"
    PERMISSION ||--o{ ROLE_PERMISSION : "被引用"

    TENANT {
        uuid id PK
        text name
        text code UK
        text status
        jsonb settings_ext
    }
    ORGANIZATION {
        uuid id PK
        uuid tenant_id FK
        uuid parent_id FK
        text node_type
        text name
        int sort_no
    }
    USER {
        uuid id PK
        uuid tenant_id FK
        text username UK
        text display_name
        text status
    }
    MEMBERSHIP {
        uuid id PK
        uuid tenant_id FK
        uuid user_id FK
        uuid org_id FK
        uuid role_id FK
        timestamptz valid_from
        timestamptz valid_to
    }
    ROLE {
        uuid id PK
        uuid tenant_id FK
        text code UK
        text name
    }
    PERMISSION {
        uuid id PK
        text code UK
        text module
        text action
    }
    ROLE_PERMISSION {
        uuid id PK
        uuid tenant_id FK
        uuid role_id FK
        uuid permission_id FK
    }
```

## 3. 项目、商务与合同

```mermaid
erDiagram
    TENANT ||--o{ PROJECT : "包含"
    PROJECT ||--o{ PROJECT_MEMBER : "成员"
    USER ||--o{ PROJECT_MEMBER : "参与"
    PROJECT ||--o{ OPPORTUNITY : "商机"
    OPPORTUNITY ||--o{ TENDER : "投标"
    TENDER ||--o| CONTRACT : "中标转合同"
    PROJECT ||--o{ CONTRACT : "合同"
    CONTRACT ||--o{ CONTRACT_ITEM : "清单行"
    CONTRACT ||--o{ CONTRACT_CHANGE : "变更"
    CONTRACT ||--o{ PAYMENT_PLAN : "回款计划"
    CONTRACT ||--o{ PAYMENT_RECORD : "回款流水"
    CONTRACT ||--o{ SETTLEMENT : "结算"

    PROJECT {
        uuid id PK
        uuid tenant_id FK
        text biz_no UK
        text name
        uuid org_id FK
        text status
        timestamptz start_date
        timestamptz end_date
    }
    PROJECT_MEMBER {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        uuid user_id FK
        text project_role
        timestamptz exit_at
    }
    OPPORTUNITY {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        text name
        numeric amount
        text stage
    }
    TENDER {
        uuid id PK
        uuid tenant_id FK
        uuid opportunity_id FK
        text biz_no UK
        text status
        numeric bid_amount
    }
    CONTRACT {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        text biz_no UK
        numeric contract_amount
        numeric output_value
        numeric income_amount
        text status
    }
    CONTRACT_ITEM {
        uuid id PK
        uuid tenant_id FK
        uuid contract_id FK
        text item_name
        numeric qty
        numeric unit_price
        numeric amount
    }
    CONTRACT_CHANGE {
        uuid id PK
        uuid tenant_id FK
        uuid contract_id FK
        text biz_no UK
        numeric delta_amount
        text approval_status
    }
    PAYMENT_PLAN {
        uuid id PK
        uuid tenant_id FK
        uuid contract_id FK
        text node_name
        numeric plan_amount
        date plan_date
    }
    PAYMENT_RECORD {
        uuid id PK
        uuid tenant_id FK
        uuid contract_id FK
        uuid plan_id FK
        numeric received_amount
        date received_date
    }
    SETTLEMENT {
        uuid id PK
        uuid tenant_id FK
        uuid contract_id FK
        text biz_no UK
        numeric settlement_amount
        text status
    }
```

## 4. 工程专业域：系统、设备与点位（重点）

五类设备实体与点位在此集中体现。链路为：SystemType → EngineeringSystem → SystemConfiguration；DeviceCategory → DeviceModel → EquipmentBatch → DeviceInstance → InstallationLocation；EngineeringPoint 归属系统、可选位置、经绑定表多对多关联设备实例。

```mermaid
erDiagram
    SYSTEM_TYPE ||--o{ ENGINEERING_SYSTEM : "系统分类"
    PROJECT ||--o{ ENGINEERING_SYSTEM : "项目系统"
    ENGINEERING_SYSTEM ||--o{ SYSTEM_CONFIGURATION : "配置版本"
    ENGINEERING_SYSTEM ||--o{ ENGINEERING_POINT : "包含点位"
    ENGINEERING_SYSTEM ||--o{ TECHNICAL_DOCUMENT : "技术资料绑定"
    DEVICE_CATEGORY ||--o{ DEVICE_MODEL : "分类下型号"
    DEVICE_MODEL ||--o{ EQUIPMENT_BATCH : "型号批次"
    EQUIPMENT_BATCH ||--o{ DEVICE_INSTANCE : "批次实例"
    INSTALLATION_LOCATION ||--o{ DEVICE_INSTANCE : "安装位置"
    INSTALLATION_LOCATION ||--o{ ENGINEERING_POINT : "点位位置"
    ENGINEERING_POINT ||--o{ POINT_DEVICE_BINDING : "绑定"
    DEVICE_INSTANCE ||--o{ POINT_DEVICE_BINDING : "被绑定"

    SYSTEM_TYPE {
        uuid id PK
        uuid tenant_id FK
        text code UK
        text name
        text parent_code
        bool is_platform_preset
    }
    ENGINEERING_SYSTEM {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        uuid system_type_id FK
        text biz_no UK
        text name
        text status
    }
    SYSTEM_CONFIGURATION {
        uuid id PK
        uuid tenant_id FK
        uuid system_id FK
        int version_no
        jsonb config_ext
        text topology_ref
    }
    DEVICE_CATEGORY {
        uuid id PK
        uuid tenant_id FK
        uuid parent_id FK
        text code UK
        text name
    }
    DEVICE_MODEL {
        uuid id PK
        uuid tenant_id FK
        uuid category_id FK
        text model_code UK
        text vendor
        text spec_ext
    }
    EQUIPMENT_BATCH {
        uuid id PK
        uuid tenant_id FK
        uuid model_id FK
        text batch_no UK
        text serial_from
        text serial_to
        date warranty_expire
    }
    DEVICE_INSTANCE {
        uuid id PK
        uuid tenant_id FK
        uuid batch_id FK
        uuid model_id FK
        uuid location_id FK
        uuid system_id FK
        text serial_no UK
        text status
    }
    INSTALLATION_LOCATION {
        uuid id PK
        uuid tenant_id FK
        uuid parent_id FK
        text building
        text floor
        text room
        text cabinet
        text full_path UK
    }
    ENGINEERING_POINT {
        uuid id PK
        uuid tenant_id FK
        uuid system_id FK
        uuid location_id FK
        text point_code UK
        text point_type
        text status
        bool has_device
    }
    POINT_DEVICE_BINDING {
        uuid id PK
        uuid tenant_id FK
        uuid point_id FK
        uuid device_instance_id FK
        text binding_role
        int channel_no
    }
    TECHNICAL_DOCUMENT {
        uuid id PK
        uuid tenant_id FK
        uuid system_id FK
        uuid doc_ref_id FK
        text doc_kind
    }
```

> 关键点：`ENGINEERING_POINT.has_device` 允许为 false（设计阶段占位）；`POINT_DEVICE_BINDING` 为多对多，故点位不强制一设备一位置。五类设备各自独立成表，链路列均为真实外键，不用 JSONB 表达核心关系。

## 5. 施工与进度

```mermaid
erDiagram
    PROJECT ||--o{ TASK : "WBS 任务树"
    TASK ||--o{ TASK : "父子"
    TASK ||--o{ TASK_DEPENDENCY : "前置依赖"
    TASK ||--o| SCHEDULE_BASELINE : "基线"
    PROJECT ||--o{ SCHEDULE_BASELINE : "基线版本"
    TASK ||--o{ PROGRESS_REPORT : "进度填报"
    PROJECT ||--o{ CONSTRUCTION_LOG : "施工日志"
    WORK_TEAM ||--o{ WORK_RECORD : "班组工作量"
    TASK ||--o{ WORK_RECORD : "任务工作量"
    TASK ||--o{ CONSTRUCTION_LOG : "任务日志"

    TASK {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        uuid parent_id FK
        text node_type
        text biz_no UK
        text name
        bool is_milestone
        date plan_start
        date plan_end
    }
    TASK_DEPENDENCY {
        uuid id PK
        uuid tenant_id FK
        uuid task_id FK
        uuid predecessor_id FK
        text dep_type
    }
    SCHEDULE_BASELINE {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        int baseline_no UK
        date frozen_at
        jsonb snapshot_ext
    }
    PROGRESS_REPORT {
        uuid id PK
        uuid tenant_id FK
        uuid task_id FK
        numeric percent
        date report_date
    }
    CONSTRUCTION_LOG {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        uuid task_id FK
        text content
        date log_date
    }
    WORK_TEAM {
        uuid id PK
        uuid tenant_id FK
        text name UK
        text leader_user_id
    }
    WORK_RECORD {
        uuid id PK
        uuid tenant_id FK
        uuid team_id FK
        uuid task_id FK
        numeric work_hours
        date work_date
    }
```

## 6. 质量与调试（重点）

调试链：CommissioningPlan → CommissioningTask → TestExecution → TestResult；失败走 RetestRecord 追加，验收记入 AcceptanceRecord；问题进 QualityIssue → Rectification。

```mermaid
erDiagram
    PROJECT ||--o{ QUALITY_INSPECTION : "项目质检"
    QUALITY_INSPECTION ||--o{ QUALITY_ISSUE : "发现问题"
    QUALITY_ISSUE ||--o{ RECTIFICATION : "整改"
    ENGINEERING_SYSTEM ||--o{ COMMISSIONING_PLAN : "调试计划"
    COMMISSIONING_PLAN ||--o{ COMMISSIONING_TASK : "调试任务"
    COMMISSIONING_TASK ||--o{ TEST_EXECUTION : "执行"
    TEST_EXECUTION ||--o{ TEST_RESULT : "用例结果"
    TEST_RESULT ||--o{ RETEST_RECORD : "复测"
    TEST_CASE ||--o{ TEST_RESULT : "用例定义"
    COMMISSIONING_TASK ||--o{ ACCEPTANCE_RECORD : "验收"
    ENGINEERING_POINT ||--o{ ACCEPTANCE_RECORD : "点位验收"
    QUALITY_INSPECTION ||--o{ ACCEPTANCE_RECORD : "质检验收"

    QUALITY_INSPECTION {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        text biz_no UK
        date inspect_date
        text result
    }
    QUALITY_ISSUE {
        uuid id PK
        uuid tenant_id FK
        uuid inspection_id FK
        text description
        text severity
        text status
    }
    RECTIFICATION {
        uuid id PK
        uuid tenant_id FK
        uuid issue_id FK
        uuid owner_user_id FK
        date due_date
        text status
    }
    COMMISSIONING_PLAN {
        uuid id PK
        uuid tenant_id FK
        uuid system_id FK
        text biz_no UK
        text status
    }
    COMMISSIONING_TASK {
        uuid id PK
        uuid tenant_id FK
        uuid plan_id FK
        uuid point_id FK
        text name
        text status
    }
    TEST_CASE {
        uuid id PK
        uuid tenant_id FK
        text code UK
        text name
        text criteria
    }
    TEST_EXECUTION {
        uuid id PK
        uuid tenant_id FK
        uuid task_id FK
        text status
        timestamptz started_at
    }
    TEST_RESULT {
        uuid id PK
        uuid tenant_id FK
        uuid execution_id FK
        uuid case_id FK
        text result
        numeric measured_value
    }
    RETEST_RECORD {
        uuid id PK
        uuid tenant_id FK
        uuid result_id FK
        text result
        timestamptz retested_at
    }
    ACCEPTANCE_RECORD {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        text scope_type
        uuid scope_id
        text conclusion
    }
```

## 7. 采购、库存与成本

```mermaid
erDiagram
    PROJECT ||--o{ BUDGET : "项目预算"
    BUDGET ||--o{ COST_ITEM : "预算行"
    COST_ITEM ||--o{ COST_TRANSACTION : "成本流水"
    PROJECT ||--o{ PURCHASE_REQUEST : "采购申请"
    SUPPLIER ||--o{ PURCHASE_ORDER : "供货"
    PURCHASE_REQUEST ||--o{ PURCHASE_ORDER : "转订单"
    PURCHASE_ORDER ||--o{ INVENTORY_TRANSACTION : "入库流水"
    MATERIAL ||--o{ INVENTORY_TRANSACTION : "材料流水"
    EQUIPMENT ||--o{ INVENTORY_TRANSACTION : "设备流水"
    EQUIPMENT ||--o| DEVICE_INSTANCE : "领用安装转实例"
    CONTRACT ||--o{ COST_TRANSACTION : "合同成本归集"

    BUDGET {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        text biz_no UK
        numeric total_amount
        text status
    }
    COST_ITEM {
        uuid id PK
        uuid tenant_id FK
        uuid budget_id FK
        text category
        text kind
        numeric amount
    }
    COST_TRANSACTION {
        uuid id PK
        uuid tenant_id FK
        uuid cost_item_id FK
        text side
        numeric amount
        date occur_date
    }
    PURCHASE_REQUEST {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        text biz_no UK
        text status
    }
    SUPPLIER {
        uuid id PK
        uuid tenant_id FK
        text code UK
        text name
    }
    PURCHASE_ORDER {
        uuid id PK
        uuid tenant_id FK
        uuid request_id FK
        uuid supplier_id FK
        text biz_no UK
        numeric total_amount
    }
    MATERIAL {
        uuid id PK
        uuid tenant_id FK
        text sku UK
        text name
        numeric stock_qty
    }
    EQUIPMENT {
        uuid id PK
        uuid tenant_id FK
        text asset_no UK
        text name
        text stock_status
    }
    INVENTORY_TRANSACTION {
        uuid id PK
        uuid tenant_id FK
        uuid item_id FK
        text item_type
        text direction
        numeric qty
        date occur_date
    }
```

> 口径分离：`CONTRACT.contract_amount/output_value/income_amount` 为经营口径；`BUDGET/COST_ITEM/COST_TRANSACTION` 为预算/承诺/实际/支付成本口径。二者不共用列，平台管理辅助非财务软件。

## 8. 资料、集成与支撑

```mermaid
erDiagram
    PROJECT ||--o{ DOCUMENT_TASK : "资料任务"
    DOCUMENT_TASK ||--o{ DOCUMENT_METADATA : "关联资料"
    DOCUMENT_METADATA ||--o{ DOCUMENT_VERSION : "版本链"
    DOCUMENT_METADATA ||--o| ARCHIVE_RECORD : "归档"
    INTEGRATION_JOB ||--o{ EXTERNAL_DOC_REFERENCE : "同步引用"
    EXTERNAL_DOC_REFERENCE ||--o| DOCUMENT_METADATA : "映射"
    TECHNICAL_DOCUMENT ||--o{ EXTERNAL_DOC_REFERENCE : "引用外部资料"
    WORKFLOW_INSTANCE ||--o{ WORKFLOW_TASK : "审批任务"
    AUDIT_EVENT ||--o| WORKFLOW_INSTANCE : "审批留痕"

    DOCUMENT_TASK {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        text name
        text assignee_user_id
        text status
    }
    DOCUMENT_METADATA {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        text biz_no UK
        text title
        text status
        uuid file_object_id
    }
    DOCUMENT_VERSION {
        uuid id PK
        uuid tenant_id FK
        uuid doc_id FK
        int version_no UK
        uuid file_object_id
        text change_note
    }
    ARCHIVE_RECORD {
        uuid id PK
        uuid tenant_id FK
        uuid doc_id FK
        text status
        timestamptz archived_at
    }
    INTEGRATION_JOB {
        uuid id PK
        uuid tenant_id FK
        text system
        text job_type
        text sync_status
        int retry_count
    }
    EXTERNAL_DOC_REFERENCE {
        uuid id PK
        uuid tenant_id FK
        uuid job_id FK
        text external_id
        text external_version
        text external_status
        text api_endpoint
    }
    WORKFLOW_INSTANCE {
        uuid id PK
        uuid tenant_id FK
        text biz_type
        uuid biz_id
        text status
    }
    WORKFLOW_TASK {
        uuid id PK
        uuid tenant_id FK
        uuid instance_id FK
        uuid assignee_user_id
        text status
    }
    AUDIT_EVENT {
        bigint id PK
        uuid tenant_id FK
        text actor
        text action
        text entity_type
        uuid entity_id
        timestamptz occurred_at
    }
```

> 筑序隔离：`EXTERNAL_DOC_REFERENCE` 只保存 `external_id/external_version/external_status/api_endpoint` 等引用与同步态，**不保存**筑序内部编制数据、模板正文或签章流水。

## 9. 主键、外键与唯一约束

1. **主键**：所有业务表 `id uuid PK DEFAULT gen_random_uuid()`；审计表 `AUDIT_EVENT` 用 `bigint` 自增主键便于 append-only 顺序读。
2. **租户复合唯一**：租户内唯一约束必须含 `tenant_id`，例如 `UNIQUE(tenant_id, code)`、`UNIQUE(tenant_id, biz_no)`。禁止仅对自然键作全局唯一（会跨租户冲突）。
3. **外键**：同模块聚合根-子实体使用真实外键；跨模块引用存 UUID 不加数据库级联（见 [领域模型](./DOMAIN_MODEL.md) 第 7 节）；`tenant_id` 对 `TENANT(id)` 为共享内核基准外键。
4. **版本链唯一**：`DOCUMENT_VERSION(tenant_id, doc_id, version_no)` 唯一；`SCHEDULE_BASELINE(tenant_id, project_id, baseline_no)` 唯一。
5. **设备链路唯一**：`DEVICE_INSTANCE(tenant_id, serial_no)` 唯一；`ENGINEERING_POINT(tenant_id, point_code)` 唯一；`EQUIPMENT_BATCH(tenant_id, batch_no)` 唯一。
6. **绑定唯一**：`POINT_DEVICE_BINDING(tenant_id, point_id, device_instance_id, channel_no)` 唯一，防止重复绑定。

## 10. 索引约定

| 表 | 索引 | 用途 |
| --- | --- | --- |
| 所有业务表 | `(tenant_id, id)` | RLS 下主键访问 |
| `TASK` | `(tenant_id, project_id, parent_id)` | WBS 树遍历 |
| `TASK_DEPENDENCY` | `(tenant_id, predecessor_id)` | 前置依赖反查 |
| `ENGINEERING_POINT` | `(tenant_id, system_id, status)` | 按系统/状态筛选点位 |
| `DEVICE_INSTANCE` | `(tenant_id, system_id, location_id)` | 系统设备安装视图 |
| `POINT_DEVICE_BINDING` | `(tenant_id, device_instance_id)` | 设备反查点位 |
| `TEST_RESULT` | `(tenant_id, execution_id, case_id)` | 执行结果明细 |
| `COST_TRANSACTION` | `(tenant_id, cost_item_id, occur_date)` | 成本流水按行按日 |
| `INVENTORY_TRANSACTION` | `(tenant_id, item_id, occur_date)` | 库存流水 |
| `AUDIT_EVENT` | `(tenant_id, occurred_at desc)` | 审计按租户按时间 |
| `DOCUMENT_VERSION` | `(tenant_id, doc_id, version_no desc)` | 最新版本读取 |

> 软删除列 `deleted_at` 参与部分索引：`WHERE deleted_at IS NULL` 的局部索引覆盖高频"未删除"查询。

## 11. 删除、归档与历史版本

1. **软删除**：所有业务表设 `deleted_at`；默认查询过滤 `deleted_at IS NULL`；删除操作只置位，保留历史关联。
2. **真实删除**：仅限法定/安全要求（如销毁申请通过后删除文件对象物理副本），需审批 + 审计留痕，走不可逆操作清单。
3. **归档**：`ARCHIVE_RECORD` 记录资料归档状态机；归档后正文转冷存储，元数据保留在线。
4. **历史版本**：`DOCUMENT_VERSION`、`SYSTEM_CONFIGURATION(version_no)`、`SCHEDULE_BASELINE` 以追加版本保留历史，禁止覆盖旧版本。
5. **审计 append-only**：`AUDIT_EVENT` 只 INSERT，不 UPDATE/DELETE；任何修改均被 RLS + 触发器拦截。
6. **数据生命周期**：热数据（在线业务表）→ 温数据（版本/流水表）→ 冷数据（归档/审计归档）；保留期由租户配置，到期触发销毁审批流程。

## 12. DDL 约定片段

以下片段示意建表约定，展示公共列、租户复合唯一、真实外键与 JSONB 边界。完整字段以迁移脚本为准。

```sql
-- 工程系统与点位：真实外键表达核心关系
CREATE TABLE engineering_point (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       uuid NOT NULL REFERENCES tenants(id),
    system_id       uuid NOT NULL REFERENCES engineering_system(id),
    location_id     uuid REFERENCES installation_location(id), -- 可选，点位可无位置
    point_code      text NOT NULL,
    point_type      text NOT NULL,
    status          text NOT NULL DEFAULT '设计',
    has_device      boolean NOT NULL DEFAULT false,
    version         bigint NOT NULL DEFAULT 1,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    deleted_at      timestamptz,
    -- 租户内唯一，tenant_id 参与
    CONSTRAINT uq_point_code UNIQUE (tenant_id, point_code)
);
CREATE INDEX idx_point_system_status
    ON engineering_point (tenant_id, system_id, status)
    WHERE deleted_at IS NULL;

-- 点位-设备多对多绑定：点位不强制一设备一位置
CREATE TABLE point_device_binding (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id          uuid NOT NULL REFERENCES tenants(id),
    point_id           uuid NOT NULL REFERENCES engineering_point(id),
    device_instance_id uuid NOT NULL REFERENCES device_instance(id),
    binding_role       text NOT NULL,
    channel_no         int,
    version            bigint NOT NULL DEFAULT 1,
    deleted_at         timestamptz,
    CONSTRAINT uq_point_device UNIQUE (tenant_id, point_id, device_instance_id, channel_no)
);
```

```sql
-- 设备实例：五类设备链路用真实外键，JSONB 仅扩展属性
CREATE TABLE device_instance (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    batch_id    uuid NOT NULL REFERENCES equipment_batch(id),
    model_id    uuid NOT NULL REFERENCES device_model(id),
    location_id uuid REFERENCES installation_location(id),
    system_id   uuid REFERENCES engineering_system(id),
    serial_no   text NOT NULL,
    status      text NOT NULL DEFAULT '采购中',
    -- 仅扩展属性，禁止在此存放 category/model/batch/location 外键
    attrs_ext   jsonb NOT NULL DEFAULT '{}'::jsonb,
    version     bigint NOT NULL DEFAULT 1,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    deleted_at  timestamptz,
    CONSTRAINT uq_serial_no UNIQUE (tenant_id, serial_no)
);
```

```sql
-- 审计表 append-only：RLS + 触发器禁止 UPDATE/DELETE
CREATE TABLE audit_events (
    id          bigserial PRIMARY KEY,
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    actor       text NOT NULL,
    action      text NOT NULL,
    entity_type text NOT NULL,
    entity_id   uuid,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    payload_ext jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX idx_audit_tenant_time ON audit_events (tenant_id, occurred_at DESC);

CREATE OR REPLACE FUNCTION forbid_audit_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only';
END; $$ LANGUAGE plpgsql;
CREATE TRIGGER trg_audit_append_only
    BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION forbid_audit_mutation();
```

> JSONB 纪律：`attrs_ext/settings_ext/payload_ext` 等仅用于扩展属性；核心关系（外键）、金额、状态、业务编号一律使用真实列。禁止用 JSONB 字段承载可关联实体的 ID 或关系，详见 [数据完整性](./DATA_INTEGRITY.md) 第 9 节。

## 13. 假设与待验证

> 假设：跨模块引用以应用层校验 + 事件最终一致为主，数据库外键只在同聚合内强制。
> 假设：`AUDIT_EVENT` 采用 bigserial 保证插入顺序，租户隔离仍由 `tenant_id` + RLS 保证。
> 待验证：版本表与流水表的数据量增长是否触发按租户分区或冷热分离，需以压测数据决定。
> 待验证：`EXTERNAL_DOC_REFERENCE` 是否需要缓存筑序资料的只读摘要以提升列表性能，需评估一致性代价。
