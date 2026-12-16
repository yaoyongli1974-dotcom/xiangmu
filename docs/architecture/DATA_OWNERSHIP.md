# 模块数据所有权矩阵
> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[领域模型与边界划分](./DOMAIN_MODEL.md) | [核心 ER 图](./ERD.md) | [数据完整性](./DATA_INTEGRITY.md) | [多租户与授权](./TENANCY_AND_AUTHORIZATION.md)

## 1. 目的与原则

本文定义 21 个模块的数据 ownership：每个模块拥有哪些表、可读哪些表、禁止写哪些表、对外暴露哪些 API、发出/消费哪些事件。它是"谁能改什么"的唯一裁决依据，防止跨模块直接改表造成隐性耦合。

核心原则：

1. **写权唯一**：一张业务表只有一个归属模块拥有写权；其他模块只读或通过 API 间接修改，且变更最终由归属模块落库。
2. **读权受控**：跨模块读走显式查询 API 或只读投影；不得跨模块 join 物理表（共享内核 `tenant_id` 除外）。
3. **口径隔离**：经营口径（合同额/产值/收入/回款/利润）归 commercial/contract；成本口径（预算/承诺/实际/支付）归 cost；reporting 只读投影，不写口径字段。
4. **外部数据引用化**：筑序数据仅由 integration 通过 API 映射为引用与同步状态，平台不复制其内部模型。
5. **审计独立**：audit 拥有 append-only 审计表，所有模块只写事件、不改审计。

> 假设：模块化单体部署，模块以 Python 包 + Service 类划分，ownership 通过代码评审与数据库权限双重约束。
> 待验证：是否需要为每个模块配置独立数据库角色以实现数据库级写权隔离，视运维复杂度决定。

## 2. 21 模块数据所有权矩阵

下表中"拥有的表"为写权归属；"可读表"为允许跨模块只读的表；"禁止写入表"明示越界红线；"对外 API"为公开读取接口；"事件"为发出/消费的领域事件（命名见第 4 节）。

| 模块 | 拥有的表（写权） | 可读表（跨模块只读） | 禁止写入表 | 对外 API | 发出 / 消费事件 |
| --- | --- | --- | --- | --- | --- |
| identity | USER, ROLE, PERMISSION, ROLE_PERMISSION | TENANT, ORGANIZATION | 除拥有表外全部 | `users.get`, `roles.resolve_permissions` | 发 `UserDisabled`, `RoleChanged` |
| tenancy | TENANT | 全部（共享内核基准） | 除 TENANT 外全部 | `tenants.get`, `tenants.settings` | 发 `TenantSuspended`, `TenantActivated` |
| organization | ORGANIZATION, MEMBERSHIP | USER, ROLE, TENANT | USER, ROLE, PROJECT | `org.tree`, `membership.resolve` | 发 `MembershipChanged`, `OrgMoved` |
| project | PROJECT, PROJECT_MEMBER | TENANT, ORGANIZATION, USER | 除拥有表外全部 | `projects.get`, `projects.members` | 发 `ProjectCreated`, `ProjectClosed`；消费 `OpportunityWon` |
| commercial | OPPORTUNITY, TENDER | PROJECT, USER | CONTRACT 及成本表 | `opportunities.get`, `tenders.get` | 发 `OpportunityWon`, `TenderAwarded` |
| contract | CONTRACT, CONTRACT_ITEM, CONTRACT_CHANGE, PAYMENT_PLAN, PAYMENT_RECORD, SETTLEMENT | OPPORTUNITY, TENDER, PROJECT, BUDGET（只读金额） | COST_TRANSACTION, BUDGET, PAYMENT 以外成本表 | `contracts.get`, `contracts.amounts`, `payments.list` | 发 `ContractSigned`, `ContractChanged`, `PaymentReceived`, `SettlementDone`；消费 `TenderAwarded` |
| engineering | ENGINEERING_SYSTEM, ENGINEERING_POINT, SYSTEM_CONFIGURATION, TECHNICAL_DOCUMENT, POINT_DEVICE_BINDING, SYSTEM_TYPE（目录维护，见第 5 节） | DEVICE_*, INSTALLATION_LOCATION, PROJECT, DOCUMENT_METADATA, EXTERNAL_DOC_REFERENCE | DEVICE_* 实例表（只读），DOCUMENT_* | `systems.get`, `points.by_system`, `config.latest` | 发 `SystemActivated`, `PointStatusChanged`, `SystemConfigVersioned`；消费 `DeviceInstalled` |
| equipment | DEVICE_CATEGORY, DEVICE_MODEL, EQUIPMENT_BATCH, DEVICE_INSTANCE, INSTALLATION_LOCATION | ENGINEERING_SYSTEM, ENGINEERING_POINT, MATERIAL, EQUIPMENT（库存态） | ENGINEERING_POINT, DOCUMENT_*, COST_* | `devices.by_serial`, `devices.by_system`, `locations.tree` | 发 `DeviceInstalled`, `DeviceStatusChanged`；消费 `EquipmentIssued`(inventory) |
| schedule | TASK, TASK_DEPENDENCY, SCHEDULE_BASELINE, PROGRESS_REPORT | PROJECT, ENGINEERING_POINT, USER | CONSTRUCTION_LOG, QUALITY_* | `tasks.tree`, `tasks.baseline`, `progress.list` | 发 `TaskCompleted`, `BaselineFrozen`；消费 `PointStatusChanged` |
| construction | CONSTRUCTION_LOG, WORK_TEAM, WORK_RECORD | TASK, PROJECT, USER | TASK, QUALITY_* | `logs.list`, `teams.get`, `workrecords.list` | 发 `WorkRecorded`, `LogCreated` |
| quality | QUALITY_INSPECTION, QUALITY_ISSUE, RECTIFICATION | ENGINEERING_POINT, TASK, DEVICE_INSTANCE, USER | 除拥有表外全部 | `inspections.get`, `issues.list`, `rectifications.get` | 发 `QualityIssueRaised`, `RectificationClosed`；消费 `TestFailed` |
| safety | SAFETY_INSPECTION, HAZARD, SAFETY_RECTIFICATION | TASK, PROJECT, USER | QUALITY_RECTIFICATION, 除拥有表外全部 | `safety.inspections`, `hazards.list` | 发 `HazardRaised`, `SafetyRectificationClosed` |
| commissioning | COMMISSIONING_PLAN, COMMISSIONING_TASK, TEST_CASE, TEST_EXECUTION, TEST_RESULT, RETEST_RECORD, ACCEPTANCE_RECORD | ENGINEERING_SYSTEM, ENGINEERING_POINT, DEVICE_INSTANCE, QUALITY_ISSUE | 除拥有表外全部 | `commissioning.plan`, `tests.results`, `acceptance.get` | 发 `TestPassed`, `TestFailed`, `SystemAccepted`, `PointAccepted`；消费 `DeviceStatusChanged` |
| procurement | PURCHASE_REQUEST, PURCHASE_ORDER, SUPPLIER | PROJECT, BUDGET, MATERIAL, EQUIPMENT | INVENTORY_TRANSACTION, COST_TRANSACTION | `purchaseorders.get`, `suppliers.get` | 发 `PurchaseOrderIssued`, `SupplierChanged`；消费 `BudgetApproved` |
| inventory | MATERIAL, EQUIPMENT, INVENTORY_TRANSACTION | PURCHASE_ORDER, DEVICE_INSTANCE | PURCHASE_ORDER, COST_* | `inventory.stock`, `equipment.by_asset` | 发 `EquipmentIssued`, `StockMoved`；消费 `PurchaseOrderIssued` |
| cost | BUDGET, COST_ITEM, COST_TRANSACTION | CONTRACT（只读金额）, PURCHASE_ORDER, PROJECT | CONTRACT 及经营口径表 | `budgets.get`, `costs.by_item`, `costs.fourway` | 发 `BudgetApproved`, `CostRecorded`；消费 `ContractSigned`, `ContractChanged`, `PurchaseOrderIssued` |
| documents | DOCUMENT_TASK, DOCUMENT_METADATA, DOCUMENT_VERSION, ARCHIVE_RECORD | PROJECT, ENGINEERING_SYSTEM, EXTERNAL_DOC_REFERENCE, FILE_OBJECT（只读元数据） | EXTERNAL_DOC_REFERENCE, INTEGRATION_JOB | `documents.get`, `documents.latest`, `archives.get` | 发 `DocumentArchived`, `DocumentVersionAdded`；消费 `ExternalDocSynced` |
| workflow | WORKFLOW_DEFINITION, WORKFLOW_INSTANCE, WORKFLOW_TASK, APPROVAL_RECORD | USER, ROLE, TENANT | 业务实体表（全部禁止） | `workflow.start`, `workflow.tasks` | 发 `ApprovalPassed`, `ApprovalRejected`；消费 `ContractChanged`(触发审批) |
| integration | INTEGRATION_JOB, EXTERNAL_DOC_REFERENCE, OUTBOX_EVENT | 全部（只读以完成同步） | 全部业务表（禁止，仅可写自己所有权表 + 同步状态字段） | `integration.jobs`, `externaldocs.get` | 发 `ExternalDocSynced`, `IntegrationFailed`；消费 `OutboxEvent` |
| reporting | REPORT_DEFINITION, REPORT_SNAPSHOT, PROJECTION_*（只读投影表） | 全部（只读） | 全部业务源表 | `reports.query`, `metrics.get` | 消费全部领域事件用于投影；不写源表 |
| audit | AUDIT_EVENT（append-only） | 全部（只读） | 全部业务表；AUDIT_EVENT 自身禁止 UPDATE/DELETE | `audit.query` | 消费所有服务的 `AuditEvent`（仅 INSERT） |

> 说明：`OUTBOX_EVENT` 为基础设施表，所有权归 integration（Relay 投递）；`FILE_OBJECT` 文件对象元数据由 documents 只读引用，物理文件存储由文件存储服务管理（见 [FILE_STORAGE.md](./FILE_STORAGE.md)）。

### 2.1 v0.6.0 实际交付表归属（commissioning 模块，以真实代码为准）

> 本小节为增量登记：上表 commissioning 行的战略规划表名（`COMMISSIONING_PLAN`/`TEST_CASE` 等）仍属规划；
> 下列为迁移 `0014_v060_commissioning` 实际创建的表。全部表以 `tenant_id + project_id` 表示所有权
> （复合外键 `(id, project_id, tenant_id)` 引用同项目同租户父行），ENABLE+FORCE RLS +
> `p_<t>_tenant_isolation` 策略 + `tenant_id` 不可变触发器。

| 表 | 写权归属模块 | 跨模块读 | 关键归属约束 | 说明 |
| --- | --- | --- | --- | --- |
| `commissioning_tasks` | commissioning | workbench/reporting 只读聚合 | `(project_id, tenant_id)`→projects；`system_id`/`point_id`/`equipment_id`/`wbs_node_id`/`construction_task_id`/`issue_id` 均为同 project+tenant 复合外键 | 调试任务主表；`(tenant_id, project_id, task_code)` 唯一；FAIL 必须带 `issue_id`（DB CHECK） |
| `commissioning_items` | commissioning | 同上 | `(task_id, project_id, tenant_id)`→commissioning_tasks（RESTRICT） | 检查项；`(task_id, seq)` 唯一；`required` 必检项 |
| `commissioning_history` | commissioning | 同上 | `(task_id, project_id, tenant_id)`→commissioning_tasks（RESTRICT） | **append-only**：`app_runtime` 仅 `SELECT, INSERT`（REVOKE UPDATE/DELETE/TRUNCATE），`restore_operator` 同样被收权 |
| `acceptances` | commissioning | 同上 | `(project_id, tenant_id)`→projects；`system_id`/`point_id`/`equipment_id` 三选一（DB CHECK）、`wbs_node_id` 复合外键 | 分项验收；`(tenant_id, project_id, acceptance_code)` 唯一；`version` 乐观锁 |

**`project_issues` 三个新列（v0.6.0，写权仍归 `issues` 模块）**：

| 列 | 类型 | 归属说明 |
| --- | --- | --- |
| `system_id` | UUID NULL | 复合外键 `(system_id, project_id, tenant_id)` → `engineering_systems`，带索引 |
| `point_id` | UUID NULL | 复合外键 `(point_id, project_id, tenant_id)` → `location_points`，带索引 |
| `equipment_id` | UUID NULL | 复合外键 `(equipment_id, project_id, tenant_id)` → `equipment`，带索引 |

- 用途：质量问题可直接挂到被验收/被调试的对象；`commissioning` 不获得 `project_issues` 的写权
  （FAIL 同事务登记经 `issues` 模块既有服务函数完成）。
- 证据挂接：`entity_attachments.entity_type` CHECK 扩展至 `commissioning_task`/`commissioning_item`/
  `acceptance`（只放宽不收紧，downgrade 还原）。
- 权限种子：59 → 64（`commissioning.read/manage/execute`、`acceptance.read/manage`）。

### 2.2 v0.7.0 实际交付表归属（equipment 模块项目级主数据，以真实代码为准）

> 本小节为增量登记：迁移 `0015_v070_master_data` 实际创建的 2 张表。两表均为**项目级**主数据
> （非租户级共享目录），以 `tenant_id + project_id` 表示所有权（复合外键 `(id, project_id, tenant_id)`
> 引用同项目同租户父行），ENABLE+FORCE RLS + `p_<table>_tenant_isolation` 策略 + tenant_id 不可变触发器；
> downgrade 对称（删权限 → 删 FK/索引/列 → drop 表）。**写权均归 `equipment` 模块，未新建模块。**

| 表 | 写权归属模块 | 跨模块读 | 关键归属约束 | 说明 |
| --- | --- | --- | --- | --- |
| `equipment_models` | equipment | workbench/reporting 只读聚合 | `(project_id, tenant_id)`→projects；`uq_equipment_models_proj_code`（tenant+project+code 唯一，code 64）；status CHECK（active/archived） | 项目级设备型号**定义**（ADR-022）；被 `equipment.model_id` 引用时拒绝删除（409 `equipment_model_in_use`，details 含 `equipment_count`）；软删除 `deleted_at` |
| `locations` | equipment | 同上 | `(project_id, tenant_id)`→projects；`uq_locations_proj_code`、`uq_locations_proj_path`；复合父外键 `(parent_id, project_id, tenant_id)`→locations **ON DELETE RESTRICT**；CHECK 禁自环 | 项目级位置层级**树**（ADR-023）；物化路径 `path` 项目内唯一，移动节点同步重算自身与后代 path；软删除 `deleted_at` |

**`equipment` / `location_points` 两个新引用列（v0.7.0，写权同属 `equipment` 模块）**：

| 列 | 类型 | 归属说明 |
| --- | --- | --- |
| `equipment.model_id` | UUID NULL | 复合外键 `(model_id, tenant_id)` → `equipment_models(id, tenant_id)`，带单列索引；跨项目引用被 DB 拒绝 |
| `location_points.location_id` | UUID NULL | 复合外键 `(location_id, project_id, tenant_id)` → `locations(id, project_id, tenant_id)` |

- **引用规则**：两列均可空（可选增量链接，不收紧存量数据）；既有自由文本 `Equipment.model/brand/spec`
  与 `LocationPoint.floor/area/room/location` **保留不删**（兼容存量与导入）；被引用行软删除/归档不级联
  影响引用方，删除受引用保护（409）。
- **权限**：64 → **68**，新增 `equipment.model.read`、`equipment.model.manage`、`location.read`、
  `location.manage`；仅 `tenant_owner`/`tenant_admin`/`project_manager` 内建授予，
  `quality_inspector`/`member`/`viewer` 不授予（`tests/unit/test_rbac.py` 校验目录一致性）。
- **权限判定两层**：`/projects/{project_id}` 路由走 `project_access`，资源 id 路由走
  `project_access_by_row`（按 `(id, tenant_id)` 解析行的 project_id，跨租户与不存在统一 404）；
  项目角色权限与租户级权限**加性合并**，移除项目成员即时失效。

## 3. 所有权关系图

```mermaid
graph LR
    subgraph 主数据所有权
        TEN[tenancy: TENANT]
        IDN[identity: USER ROLE PERMISSION]
        ORG[organization: ORGANIZATION MEMBERSHIP]
    end
    subgraph 业务所有权
        PRJ[project: PROJECT MEMBER]
        COM[commercial: OPPORTUNITY TENDER]
        CTR[contract: 合同族]
        ENG[engineering: 系统点位目录]
        EQU[equipment: 五类设备]
        SCH[schedule: 任务基线]
        CON[construction: 日志班组]
        QUA[quality: 质检整改]
        SAF[safety: 安全隐患]
        CMS[commissioning: 调试验收]
        PRO[procurement: 采购供应商]
        INV[inventory: 材料库存]
        CST[cost: 预算成本]
        DOC[documents: 资料归档]
    end
    subgraph 支撑所有权
        WF[workflow]
        INT[integration: 外部引用]
        RPT[reporting: 只读投影]
        AUD[audit: append-only]
    end
    TEN --> ORG --> IDN
    TEN --> PRJ
    PRJ --> COM --> CTR
    PRJ --> ENG --> EQU
    ENG --> CMS
    PRJ --> SCH --> CON
    SCH --> QUA
    QUA --> SAF
    PRO --> INV --> CST
    CTR --> CST
    ENG --> DOC
    DOC --> INT
    WF --> AUD
    INT --> AUD
    RPT --> AUD
```

## 4. 跨模块数据访问规则

1. **写权唯一**：只有 ownership 表归属模块的 Service 可 INSERT/UPDATE/DELETE；其他模块必须调用归属模块的 API，由归属模块校验并落库。
2. **读权走 API 或投影**：跨模块读通过显式查询接口；高频报表读走 reporting 的只读投影，不直连源表。
3. **禁止跨模块 join**： Service 层不得在 SQL 中 join 非本模块拥有的表；共享内核 `TENANT` 的基准存在性校验除外。
4. **事件驱动变更**：跨模块状态传播经 Outbox + Celery 异步完成；消费方幂等处理，不回写事件源表。
5. **变更审批**：归属模块内的字段若被其他模块决策影响（如合同变更影响预算），由归属模块消费事件后自行决定是否调整，保留决策日志。
6. **数据库权限**：建议为模块配置数据库角色，写权限仅授予 ownership 表；RLS 保证租户隔离（见 [多租户与授权](./TENANCY_AND_AUTHORIZATION.md)）。
7. **筑序例外**：integration 对外部系统只写"同步状态字段"，不写任何业务源表。

## 5. 主数据与参考数据治理

### 5.1 三层治理模型

| 层级 | 数据 | 归属模块 | 写权限 | 说明 |
| --- | --- | --- | --- | --- |
| 平台预置 | SystemType 预置项、DeviceCategory 根分类 | engineering / equipment | 平台管理员（受控发布） | 只读基线，租户不可改结构，仅可引用 |
| 租户扩展 | 租户自定义 SystemType 项、自定义分类 | engineering / equipment | 租户管理员 | 在租户内新增/停用，不得改平台预置项 |
| 业务实例 | DEVICE_MODEL、EQUIPMENT_BATCH、DEVICE_INSTANCE | equipment | 业务角色 | 由采购/安装流程产生 |

### 5.2 SystemType 治理（可配置目录）

- SystemType **必须可配置**：弱电/智能化系统分类（视频监控、门禁、综合布线、消防报警、楼宇自控等）由目录维护，不硬编码枚举。
- 预置项 `is_platform_preset=true`，租户只读；租户可扩展 `is_platform_preset=false` 的目录项。
- 变更走版本化与审批：停用某类型不得删除已被 EngineeringSystem 引用的项，只能标记停用。
- 删除策略：被引用项软删除 + 停用，引用方保留历史类型编码。

### 5.3 DeviceCategory / DeviceModel 治理

- DeviceCategory 为分类树（参考数据），支持平台预置根 + 租户扩展子节点；命名唯一约束含 `tenant_id`。
- DeviceModel 为厂商型号规格（业务参考数据），由设备管理员维护；变更规格不影响已安装实例的快照（实例保留批次与型号引用）。
- 变更传播：型号停用不级联停用设备实例；通过 `DeviceModelDeprecated` 事件通知采购/库存。
- 唯一性：`DEVICE_MODEL(tenant_id, model_code)` 唯一；`DEVICE_CATEGORY(tenant_id, code)` 唯一。

> 治理纪律：主数据变更必须 append 审计事件；禁止跨租户复用自定义目录项；预置项升级由平台发布流程控制。

## 6. 筑序外部数据归属

筑序（Zhuxu）是独立产品，其内部编制数据归筑序所有。平台边界如下：

| 数据项 | 归属 | 平台是否存储 | 说明 |
| --- | --- | --- | --- |
| 筑序资料文件正文 | 筑序 | 否（经文件服务临时引用） | 通过 API 获取临时访问凭证，不落库 |
| 编制状态 / 版本 | 筑序 | 仅存同步快照字段 | 存于 `EXTERNAL_DOC_REFERENCE.external_status/external_version` |
| 编制模板结构 / 签章流水 | 筑序 | 否 | 禁止复制其内部 DB 模型 |
| 同步任务与重试状态 | 平台 | 是 | `INTEGRATION_JOB` 拥有 |
| 映射关系（外部 ID ↔ 平台引用 ID） | 平台 | 是 | `EXTERNAL_DOC_REFERENCE` 拥有 |

决策：integration 模块通过 API 映射其资料文件/编制状态/版本；engineering 的 `TECHNICAL_DOCUMENT` 与 documents 的元数据存储引用 ID，不复制外部正文。任何模块不得在平台内重建筑序的内部表结构。

> 待验证：外部资料摘要是否缓存以提升列表性能，需在一致性与性能间评估；若缓存，仍只存引用与只读摘要，不存编制模型。

## 7. 数据责任人

| 域 | 责任角色 | 职责 |
| --- | --- | --- |
| 身份与租户 | 平台管理员 | 租户开通、角色权限、组织主数据 |
| 项目与商务合同 | 商务负责人 | 商机、投标、合同金额口径与变更审批 |
| 工程与设备 | 专业总工 / 设备管理员 | 系统分类目录、设备主数据、点位语义 |
| 施工进度质量安全调试 | 项目经理 / 质量安全负责人 | 现场事实记录、状态机推进 |
| 采购库存成本 | 采购负责人 / 成本负责人 | 采购订单、库存流水、成本四区分 |
| 资料与集成 | 资料员 / 集成管理员 | 资料版本归档、外部引用同步 |
| 支撑 | 系统管理员 | 工作流、报表投影、审计、Outbox |

## 8. 冲突裁决规则

1. **owner 优先**：字段写权冲突时，ownership 表中登记的归属模块裁决胜出。
2. **口径优先**：金额/数量冲突时，经营口径以 commercial/contract 为准，成本口径以 cost 为准，报表以投影快照为准，不反向写源。
3. **事件顺序**：并发事件以 `occurred_at` + `version` 排序，消费方幂等去重（以 `event_id` 去重）。
4. **版本优先**：同一实体多版本以高 `version` 胜出；乐观锁冲突返回 409 由客户端重试。
5. **主数据争议**：预置项 vs 租户扩展项冲突时预置项只读基线优先；租户扩展项冲突由租户管理员裁决。
6. **升级路径**：跨模块无法裁决时升级到架构评审 + 数据治理委员会，结论回写本文与 [领域模型](./DOMAIN_MODEL.md)。

## 9. 假设与待验证

> 假设：每个模块以独立 Python 包实现，ownership 由 Service 层方法签名和数据库角色共同约束。
> 待验证：reporting 投影表的刷新延迟（同步/异步）需结合报表时效需求评估。
> 待验证：safety 的整改单采用独立 SAFETY_RECTIFICATION 表还是复用 quality 的 RECTIFICATION（带 source_type），需结合质量/安全流程差异最终决定；当前基线采用独立表以避免 ownership 冲突。

## v0.9.0 实际交付表归属（contracts / cost / workbench）

以下为迁移 `0017_v090_business` 实际创建的表，全部 `tenant_id` + RLS ENABLE/FORCE + `p_<table>_tenant_isolation` + `tenant_id` 不可变触发器：

| 表 | 写权归属模块 | 其他模块读取方式 | 关键归属约束 |
| --- | --- | --- | --- |
| `contracts` | contracts | workbench 经 service 只读聚合 | `(project_id,tenant_id)`→projects |
| `contract_versions` | contracts | 仅本模块；append-only GRANT | `(contract_id,tenant_id)`→contracts |
| `contract_changes` | contracts | workbench 只读聚合 | `(contract_id,tenant_id)`→contracts |
| `payment_plans` | contracts | workbench 只读聚合 | `(contract_id,tenant_id)`→contracts |
| `payment_receipts` | contracts | workbench 只读聚合 | 合同/计划同租户复合外键 |
| `cost_categories` | cost | 仅本模块 | `(tenant_id,code)` 唯一 |
| `project_cost_records` | cost | workbench 只读聚合 | 项目/合同/分类同租户复合外键 |
| `cost_record_history` | cost | 仅本模块；append-only GRANT | `(record_id,tenant_id)`→records |

workbench 不拥有业务表，只读聚合；audit 继续拥有 `audit_events`，合同/收款/成本仅通过 `record_audit` 追加事件。
