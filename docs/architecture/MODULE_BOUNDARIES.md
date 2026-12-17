# 模块边界设计

> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[技术架构](TECHNICAL_ARCHITECTURE.md) | [API 约定](API_CONVENTIONS.md) | [领域模型](DOMAIN_MODEL.md) | [数据完整性](DATA_INTEGRITY.md) | [ADR 日志](../adr/ADR_LOG.md)

## 0. 文档说明

本文定义平台 21 个模块的边界：逐模块的业务职责、数据所有权、API 边界、事务边界、对外依赖、禁止依赖、交互方式与关键业务对象；并给出模块依赖图、跨模块调用规则，以及三组易混淆边界（engineering/equipment/commissioning、integration/documents）的划分。

- 假设：所有模块运行在同一应用进程（模块化单体），模块是逻辑边界而非部署单元。
- 假设：首期不引入微服务，模块边界为后续可能的拆分预留，但不提前拆分。
- 待验证：成本归集与库存流水的事件频率对 Outbox 吞吐的影响，需在压测阶段确认。
- 标记约定：「假设」为未确认的设计前提；「待验证」为需原型/压测/访谈确认的结论。

依赖方向约定：下文中 `A --> B` 表示「A 依赖/调用 B」；禁止反向依赖与循环依赖。

## 1. 模块清单与职责边界

### 1.1 identity（身份与认证）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 用户账号、登录认证、JWT 签发与刷新、密码策略、登录限流 |
| 数据所有权 | `user`、`credential`、`refresh_token`、`login_attempt` |
| API 边界 | `/api/v1/auth/*`、`/api/v1/users/*` |
| 事务边界 | 单用户写操作独立事务；登录审计事件随认证流程写入 Outbox |
| 对外依赖 | tenancy（租户上下文）、audit（认证审计） |
| 禁止依赖 | project、cost、workflow 等业务模块；不得持有业务数据或凭据外泄 |
| 交互方式 | 通过 `IdentityService` 暴露当前用户与角色；其他模块只读用户标识，不读凭据 |
| 关键业务对象 | User、Credential、RefreshToken、LoginAttempt |

### 1.2 tenancy（租户管理）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 租户生命周期、租户配置、单/多租户模式切换、业务序列、TenantContext 建立 |
| 数据所有权 | `tenant`、`tenant_config`、`business_sequence` |
| API 边界 | `/api/v1/tenants/*`（平台管理面） |
| 事务边界 | 租户创建独立事务；业务序列生成需短事务并加锁 |
| 对外依赖 | identity（管理员身份）、audit |
| 禁止依赖 | 任何业务模块数据表；不得反向依赖业务 Service |
| 交互方式 | 请求入口建立 TenantContext，RLS 与 Service 双重校验租户 |
| 关键业务对象 | Tenant、TenantConfig、BusinessSequence |

### 1.3 organization（组织与人员）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 公司组织架构、部门、岗位、人员档案、项目成员归属（Membership） |
| 数据所有权 | `department`、`position`、`employee`、`membership` |
| API 边界 | `/api/v1/org/*` |
| 事务边界 | 组织调整独立事务；人员归属变更发领域事件 |
| 对外依赖 | identity（账号关联）、tenancy |
| 禁止依赖 | contract、cost 等财务与业务表 |
| 交互方式 | 提供 `OrganizationService.get_members(scope)` 供授权与通知使用 |
| 关键业务对象 | Department、Position、Employee、Membership |

### 1.4 project（项目管理）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 项目台账、项目状态、项目维度 scope、项目成员与权限基线 |
| 数据所有权 | `project`、`project_member`、`project_meta` |
| API 边界 | `/api/v1/projects/*` |
| 事务边界 | 项目级写操作独立事务；状态变更发事件 |
| 对外依赖 | organization、tenancy、identity |
| 禁止依赖 | 直读写 quality/safety/cost/equipment 明细表 |
| 交互方式 | 作为项目 scope 的权威来源，供 RBAC 与报表过滤 |
| 关键业务对象 | Project、ProjectMember、ProjectMeta |

### 1.5 commercial（商务管理）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 经营立项、商机、投标、报价、中标结果、商务指标 |
| 数据所有权 | `opportunity`、`bid`、`quotation`、`bid_result` |
| API 边界 | `/api/v1/commercial/*` |
| 事务边界 | 投标提交独立事务；中标发事件驱动项目立项 |
| 对外依赖 | project、organization、documents（投标文件）、workflow |
| 禁止依赖 | 直写 contract 表；自行生成合同 |
| 交互方式 | 中标事件驱动 project/contract 创建；审批走 workflow，附件走 documents |
| 关键业务对象 | Opportunity、Bid、Quotation、BidResult |

### 1.6 contract（合同管理）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 合同台账、变更、签证、收付款计划、合同相对方 |
| 数据所有权 | `contract`、`contract_change`、`contract_party`、`payment_plan` |
| API 边界 | `/api/v1/contracts/*` |
| 事务边界 | 合同及变更同事务；金额变更发成本事件 |
| 对外依赖 | project、commercial、organization、documents（附件）、workflow（审批） |
| 禁止依赖 | 直写 cost 汇总表；绕过 workflow 自行改审批状态 |
| 交互方式 | 通过领域事件通知 cost，通过 Service 调用 workflow 发起审批 |
| 关键业务对象 | Contract、ContractChange、ContractParty、PaymentPlan |

### 1.7 engineering（工程与技术目录）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 系统类型可配置目录（SystemType）、分部分项/WBS、图纸清单、技术交底、施工组织设计 |
| 数据所有权 | `system_type`、`wbs_item`、`drawing_list`、`technical_disclosure`、`construction_org_plan` |
| API 边界 | `/api/v1/engineering/*`、`/api/v1/system-types/*` |
| 事务边界 | 目录与 WBS 维护独立事务；已引用目录禁止删除，仅软删除 |
| 对外依赖 | project、tenancy |
| 禁止依赖 | 拥有设备/点位/调试数据；直写 equipment/commissioning 表 |
| 交互方式 | 提供 SystemType 与 WBS 只读引用给 equipment/schedule/commissioning/construction |
| 关键业务对象 | SystemType、WbsItem、Drawing、TechnicalDisclosure |

### 1.8 equipment（设备与点位）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 设备五类分离台账、设备目录/型号、点位（Point）、设备-点位多对多关联（不强制一设备一位置） |
| 数据所有权 | `equipment`、`equipment_catalog`、`point`、`equipment_point` |
| API 边界 | `/api/v1/equipment/*`、`/api/v1/points/*` |
| 事务边界 | 设备/点位写独立事务；批量点位导入独立事务 + 幂等键 |
| 对外依赖 | engineering（SystemType 只读）、project、inventory（设备来源） |
| 禁止依赖 | 直写调试记录；强制设备-点位一对一；直改库存余额 |
| 交互方式 | 提供设备/点位只读 Service 给 commissioning/construction/reporting |
| 关键业务对象 | Equipment、EquipmentCatalog、Point、EquipmentPoint |

### 1.9 schedule（进度计划）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 里程碑、施工计划、进度填报、计划与实际对比 |
| 数据所有权 | `milestone`、`schedule_task`、`progress_record` |
| API 边界 | `/api/v1/schedules/*` |
| 事务边界 | 计划版本独立事务；进度填报发事件 |
| 对外依赖 | project、engineering（WBS 只读）、reporting |
| 禁止依赖 | 直写 quality/safety 检查表；直改施工日志 |
| 交互方式 | 向 construction 提供计划节点，向 reporting 输出进度指标 |
| 关键业务对象 | Milestone、ScheduleTask、ProgressRecord |

### 1.10 construction（施工过程）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 施工日志、班组、工序、现场记录、施工过程资料任务触发 |
| 数据所有权 | `construction_log`、`crew`、`process_record` |
| API 边界 | `/api/v1/construction/*` |
| 事务边界 | 日志写入独立事务；关联文档与资料任务通过事件异步 |
| 对外依赖 | project、schedule、engineering、documents、workflow |
| 禁止依赖 | 直写 documents 文件字节；自行决定资料归档状态 |
| 交互方式 | 通过 Outbox 触发资料任务与关联，保留业务标识 |
| 关键业务对象 | ConstructionLog、Crew、ProcessRecord |

### 1.11 quality（质量管理）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 质量检查、验收批、整改通知、质量资料 |
| 数据所有权 | `quality_check`、`inspection_batch`、`rectification` |
| API 边界 | `/api/v1/quality/*` |
| 事务边界 | 检查结果独立事务；整改闭环发事件 |
| 对外依赖 | project、construction、engineering、documents、workflow |
| 禁止依赖 | 跨模块直写 safety 表；绕过审批 |
| 交互方式 | 发起审批走 workflow，附件走 documents Service |
| 关键业务对象 | QualityCheck、InspectionBatch、Rectification |

### 1.12 safety（安全管理）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 安全检查、隐患、教育培训、应急预案、安全资料 |
| 数据所有权 | `safety_check`、`hazard`、`training_record` |
| API 边界 | `/api/v1/safety/*` |
| 事务边界 | 检查与隐患独立事务；闭环发事件 |
| 对外依赖 | project、construction、documents、workflow |
| 禁止依赖 | 直写 quality 表；自行切换审批状态 |
| 交互方式 | 与 quality 平级，均经 workflow 与 documents |
| 关键业务对象 | SafetyCheck、Hazard、TrainingRecord |

### 1.13 commissioning（调试管理）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 系统调试、单机调试、联动调试、点位调试记录、调试问题闭环、调试报告 |
| 数据所有权 | `commissioning_task`、`commissioning_record`、`point_test_record`、`commissioning_issue` |
| API 边界 | `/api/v1/commissioning/*` |
| 事务边界 | 调试记录独立事务；批量记录幂等；问题闭环发事件 |
| 对外依赖 | engineering（SystemType 只读）、equipment（点位只读）、project、workflow、documents |
| 禁止依赖 | 直写 equipment 点位/设备表；自行改审批状态 |
| 交互方式 | 引用点位快照只读；问题闭环走 workflow；完成发事件驱动 documents 资料任务 |
| 关键业务对象 | CommissioningTask、CommissioningRecord、PointTestRecord、CommissioningIssue |

### 1.14 procurement（采购管理）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 采购计划、供应商、采购订单、到货接收 |
| 数据所有权 | `supplier`、`purchase_plan`、`purchase_order`、`goods_receipt` |
| API 边界 | `/api/v1/procurement/*` |
| 事务边界 | 订单独立事务；到货发事件驱动 inventory 入库 |
| 对外依赖 | project、contract、inventory、documents、workflow |
| 禁止依赖 | 直写 inventory 库存余额；直连 ERP |
| 交互方式 | 到货事件经 Service 调用 inventory 创建入库单 |
| 关键业务对象 | Supplier、PurchasePlan、PurchaseOrder、GoodsReceipt |

### 1.15 inventory（库存管理）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 入库、出库、库存、盘点、库存流水 |
| 数据所有权 | `stock_item`、`stock_transaction`、`stock_balance`、`stocktake` |
| API 边界 | `/api/v1/inventory/*` |
| 事务边界 | 出入库独立事务，需并发控制（version/行锁）；库存变动发成本事件 |
| 对外依赖 | project、procurement、cost、equipment |
| 禁止依赖 | 直写 cost 明细；直接与 ERP 同步 |
| 交互方式 | 通过事件向 cost 推送实际成本，向 equipment 提供设备来源 |
| 关键业务对象 | StockItem、StockTransaction、StockBalance、Stocktake |

### 1.16 cost（成本管理）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 预算、目标成本、实际成本归集、成本四区、成本分析（辅助非财务） |
| 数据所有权 | `budget`、`cost_item`、`cost_record`、`cost_analysis` |
| API 边界 | `/api/v1/cost/*` |
| 事务边界 | 成本归集独立事务；合同变更/库存事件驱动重算 |
| 对外依赖 | contract、procurement、inventory、project、reporting |
| 禁止依赖 | 对接财务总账/ERP（初期不做）；直接改合同金额 |
| 交互方式 | 消费合同变更与库存事件，向 reporting 输出分析数据；定位为平台管理辅助 |
| 关键业务对象 | Budget、CostItem、CostRecord、CostAnalysis |

### 1.17 documents（文档与资料）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 文件元数据、文件版本、权限、资料任务、归档状态、筑序边界对接 |
| 数据所有权 | `file_metadata`、`file_version`、`document_task`、`archive_record` |
| API 边界 | `/api/v1/files/*`、`/api/v1/documents/*` |
| 事务边界 | 元数据写入独立事务；字节上传经对象存储，最终一致 |
| 对外依赖 | 文件存储基础设施、workflow（审批）、各业务模块（来源）、integration（筑序通道） |
| 禁止依赖 | 拥有资料模板/专业表格编制/规则校验/文档生成（归筑序）；直改业务模块表 |
| 交互方式 | 平台拥有业务对象/资料任务/归档状态；筑序拥有模板与生成；经稳定 API + 业务标识异步重试 + 同步状态 |
| 关键业务对象 | FileMetadata、FileVersion、DocumentTask、ArchiveRecord |

### 1.18 workflow（工作流与审批）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 审批定义、审批实例、服务端状态机、任务分派、流转记录 |
| 数据所有权 | `workflow_def`、`workflow_instance`、`approval_task`、`transition_log` |
| API 边界 | `/api/v1/workflows/*`、`/api/v1/approvals/*` |
| 事务边界 | 状态流转强一致，单事务内写实例与流转日志 |
| 对外依赖 | identity（审批人）、organization、tenancy |
| 禁止依赖 | 接受前端直接改状态；依赖具体业务模块表结构 |
| 交互方式 | 业务模块通过 Service 发起审批并回调结果；审批状态由服务端状态机唯一裁决 |
| 关键业务对象 | WorkflowDef、WorkflowInstance、ApprovalTask、TransitionLog |

### 1.19 integration（集成）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 外部系统对接、筑序集成网关、Webhook、API Key 管理、同步状态 |
| 数据所有权 | `integration_config`、`api_credential`、`sync_record`、`webhook_log` |
| API 边界 | `/api/v1/integrations/*`、对外 `/api/v1/external/*` |
| 事务边界 | 同步记录独立事务；重试与幂等由 Outbox 保障 |
| 对外依赖 | identity（凭据）、audit |
| 禁止依赖 | 绕过 gateway 直接暴露内部模块接口；硬编码密钥；与筑序共享 DB/直连/内部代码调用 |
| 交互方式 | 唯一外部出入口，统一鉴权、限流、审计、重试与同步状态 |
| 关键业务对象 | IntegrationConfig、ApiCredential、SyncRecord、WebhookLog |

### 1.20 reporting（报表与看板）

| 项 | 内容 |
| --- | --- |
| 业务职责 | 指标聚合、看板、报表导出、统计口径管理 |
| 数据所有权 | `report_def`、`report_snapshot`、`metric_cache` |
| API 边界 | `/api/v1/reports/*` |
| 事务边界 | 快照生成独立事务；允许最终一致 |
| 对外依赖 | 各业务模块只读 Service/视图、documents（导出文件） |
| 禁止依赖 | 直写业务模块明细表；跨模块 JOIN 核心业务表 |
| 交互方式 | 通过只读投影或事件汇总，避免耦合业务表结构 |
| 关键业务对象 | ReportDef、ReportSnapshot、MetricCache |

### 1.21 audit（审计）

| 项 | 内容 |
| --- | --- |
| 业务职责 | append-only 审计日志、操作留痕、审计查询与导出 |
| 数据所有权 | `audit_log`、`export_audit` |
| API 边界 | `/api/v1/audit/*` |
| 事务边界 | append-only 仅插入；与业务事务同提交或经 Outbox 异步落库 |
| 对外依赖 | identity、tenancy |
| 禁止依赖 | 修改或删除历史审计记录；依赖业务模块内部状态 |
| 交互方式 | 通过横切切面收集审计事件，独立存储、不可变 |
| 关键业务对象 | AuditLog、ExportAudit |

## 2. 模块依赖图

下图展示 21 模块的依赖方向（`A --> B` 表示 A 依赖/调用 B），依赖单向、无环。

```mermaid
graph TD
    TEN[tenancy] --> ID[identity]
    ORG[organization] --> ID
    ORG --> TEN
    PRJ[project] --> ORG
    PRJ --> TEN
    COM[commercial] --> PRJ
    COM --> ORG
    COM --> DOC[documents]
    COM --> WF[workflow]
    CON[contract] --> COM
    CON --> PRJ
    CON --> ORG
    CON --> DOC
    CON --> WF
    ENG[engineering] --> PRJ
    ENG --> TEN
    EQU[equipment] --> ENG
    EQU --> PRJ
    EQU --> INV[inventory]
    SCH[schedule] --> PRJ
    SCH --> ENG
    CST[construction] --> SCH
    CST --> ENG
    CST --> PRJ
    CST --> DOC
    CST --> WF
    QUA[quality] --> CST
    QUA --> ENG
    QUA --> DOC
    QUA --> WF
    SAF[safety] --> CST
    SAF --> DOC
    SAF --> WF
    COMI[commissioning] --> ENG
    COMI --> EQU
    COMI --> PRJ
    COMI --> WF
    COMI --> DOC
    PRO[procurement] --> PRJ
    PRO --> CON
    PRO --> INV
    PRO --> DOC
    PRO --> WF
    INV --> PRJ
    INV --> COS[cost]
    COS --> CON
    COS --> PRJ
    DOC --> WF
    DOC --> INT[integration]
    WF --> ID
    WF --> ORG
    WF --> TEN
    INT --> AUD[audit]
    REP[reporting] --> PRJ
    REP --> COS
    REP --> SCH
    REP --> EQU
    REP --> DOC
    AUD --> ID
    AUD --> TEN
```

说明：`DOC --> INT` 表示 documents 通过 integration 网关与筑序协作；integration 不反向 import documents，回调经事件/业务标识完成，避免环。所有模块均可通过横切切面向 audit 写事件（图中仅显式画出关键审计依赖）。

## 3. 跨模块调用规则

1. **同步调用**：模块 A 需要模块 B 的能力时，只调用 `BService` 的公开方法（如 `contract_service.get_contract(id)`），禁止 import B 的 Model、Repository 或内部工具。
2. **异步协作**：跨模块状态变更通过领域事件 + Outbox + Celery；事件 envelope 必须携带 `tenant_id`、`project_id`、`trace_id` 与稳定 `business_id`；消费方按事件 ID 幂等处理。
3. **禁止直写表**：任何模块不得 INSERT/UPDATE/DELETE 他人表；不得跨模块 JOIN 核心业务表；报表统计走只读投影或事件汇总。
4. **禁止循环依赖**：依赖方向单向；若出现双向需求，改为「一方发布事件、另一方订阅」或抽取只读接口。
5. **事务边界**：单模块内强一致（例如 workflow 状态流转与流转日志同事务）；跨模块一律最终一致，禁止分布式事务。
6. **事件可靠性**：Outbox 与业务写入同事务；消费失败进入重试与死信队列；严禁应用内内存队列承载跨模块事件。
7. **禁止全局共享状态**：租户上下文经 ContextVar 传递，不放入模块级全局变量；缓存键必须含 `tenant_id`。
8. **最小权限**：外部协作人员、集成凭据均按最小权限授权；权限判定全部在服务端（见 `SECURITY_ARCHITECTURE.md`）。

## 4. engineering / equipment / commissioning 边界划分

三组模块均服务弱电垂直场景，但职责不同，边界如下：

| 维度 | engineering | equipment | commissioning |
| --- | --- | --- | --- |
| 核心问题 | 「这是什么系统/分部分项」 | 「有哪些设备与点位」 | 「系统调通了没有、证据是什么」 |
| 拥有数据 | SystemType 目录、WBS、图纸清单、技术交底 | 设备台账、设备目录、点位、设备-点位关联 | 调试任务、调试记录、点位调试记录、调试问题 |
| 引用关系 | 定义被引用目录 | 引用 SystemType（只读） | 引用 SystemType 与点位（只读快照） |
| 写入禁区 | 不得写设备/点位/调试 | 不得写调试记录 | 不得写设备/点位目录 |
| 典型事件 | SystemType 变更 | 点位批量导入完成 | 调试完成、问题闭环 |

关键约束：

1. SystemType 是配置目录，由 engineering 统一维护；equipment/commissioning 只持有 `system_type_id` 引用，避免多处口径漂移。
2. 点位与设备采用多对多关联，**不强制一设备一位置**；commissioning 记录点位调试时读取点位快照，不修改点位主数据。
3. 调试问题闭环走 workflow；调试完成经 Outbox 通知 documents 生成资料任务，commissioning 不自行决定归档状态。
4. 三者均不得直写对方表；跨模块读取经只读 Service（见 `TECHNICAL_ARCHITECTURE.md` 第 9 节）。

- 待验证：五类设备的具体分类是否与客户系统划分一致；点位规模是否需要按项目分表/分区。

## 5. integration 与 documents 的边界

| 维度 | documents | integration |
| --- | --- | --- |
| 定位 | 业务资料域拥有者 | 唯一外部出入口（传输与协议层） |
| 拥有数据 | 文件元数据、版本、资料任务、归档状态 | 集成配置、API 凭据、同步记录、Webhook 日志 |
| 对筑序职责 | 拥有业务对象、施工过程、资料任务与归档状态 | 提供鉴权/签名/限流/重试/同步状态的通道 |
| 禁止事项 | 实现模板编制、专业表格生成、规则校验、文档生成 | 共享 DB/直连筑序/调用其内部代码；暴露内部模块接口 |
| 交互方式 | 经稳定 API + 业务标识发起/接收协作 | 统一网关转发，异步重试 + 同步状态回写 |

边界说明：

1. 筑序 BuildOrder 是独立产品，仅通过版本化 API 集成；禁止共享数据库、直连数据库或内部代码调用。
2. documents 通过 integration 网关与筑序交换「业务标识 + 资料任务状态 + 归档状态」；筑序拥有模板与生成能力，平台不复制该能力。
3. integration 只做传输与协议（API Key + HMAC 签名、时间戳、nonce 防重放、限流、审计、重试），不解析或拥有业务语义；回调经事件与业务标识交还 documents。
4. 双方调用均需幂等；网络失败由 Outbox 重试并回写同步状态，保证最终一致（见 `API_CONVENTIONS.md`、`SECURITY_ARCHITECTURE.md`）。

- 待验证：筑序接口版本矩阵与独立域名/证书方案（见 `DEPLOYMENT_ARCHITECTURE.md`）。

## 6. 假设与待验证汇总

- 假设：模块化单体；21 模块逻辑边界清晰；首期不拆分微服务。
- 假设：各模块以自身表为事务边界，跨模块经事件最终一致。
- 待验证：高事件频率（点位调试、库存流水、成本重算）对 Outbox 与 Worker 的压力。
- 待验证：SystemType 五类设备分类口径、点位分区必要性、筑序接口版本与独立域名。

---

# 附录 A：v0.5.0 / v0.6.0 已实现模块边界（以真实代码为准）

> 本附录记录截至 v0.6.0 的实际模块职责，与上文战略基线冲突时以本附录为准（见 `docs/releases/v0.5.0/ARCHITECTURE_DECISIONS.md`、`docs/releases/v0.6.0/ARCHITECTURE_DECISIONS.md`）。

| 模块 | 职责 | 事实来源 | 禁止事项 |
| --- | --- | --- | --- |
| `project` | 项目主聚合：项目主数据、生命周期、参与人、里程碑 | `projects` 等 | 不承载工程量/进度统计事实 |
| `wbs` | 项目工程分解树（区域/楼层/施工单元） | `wbs_nodes`、`wbs_node_history` | 不复用 `engineering_systems`；不承载系统分类 |
| `quantity` | 工程量条目、审核值、完成量申报与确认、变更历史 | `quantity_items`、`quantity_revisions`、`quantity_progress_entries`、`task_quantity_links` | 不用任务 `progress` 充当完成率；不覆盖已批准量 |
| `tasks` | 施工任务执行、分配、依赖、审核流转；关联 WBS/工程量 | `project_tasks` 等 | 不复制工程量字段；完成需证据（v0.4.1） |
| `equipment` | 设备台账、点位、绑定、施工记录与工程状态历史；项目级设备型号主数据与位置层级树（v0.7.0） | `equipment`、`location_points`、`equipment_point_bindings`、`construction_records`、`equipment_models`、`locations` | 不做项目进度聚合 |
| `issues` | 质量问题/风险、整改与复检闭环 | `project_issues` 等 | 质量类不走通用状态接口 |
| `documents` | 文件对象上传/下载/软删除（不直接物理删除） | `file_objects` | 不在业务请求内物理删除 |
| `attachments` | 文件与业务对象证据关联 | `entity_attachments` | 不复制文件元数据 |
| `gc` | 附件物理回收生命周期：候选、dry-run、租约、执行、重试、审计 | `file_gc_jobs` | 默认不删除；普通项目角色不可触发 |
| `workbench` | 只读业务聚合：租户工作台、项目执行工作台、进度与风险 | 实时查询/聚合 | 不作事实数据源；不绕过 RLS；不 mock |
| `commissioning`（v0.6.0 新增） | 调试任务/检查项/执行结果与历史、分项验收、履约汇总查询 | `commissioning_tasks`、`commissioning_items`、`commissioning_history`、`acceptances` | 不新建设备/点位/整改/复测模型；不写 issues/equipment/engineering 表；不作项目总体指标聚合 |

### A.1 commissioning 模块边界（v0.6.0 实际交付，以真实代码为准）

- **职责**：调试任务与检查项的创建/执行/结果录入、append-only 执行历史、复测（新建任务行）、
  分项验收（`draft→submitted→accepted/rejected`）、项目履约汇总查询（`GET /projects/{id}/compliance`）。
- **对外依赖（只读复用既有对象，不新建平行模型）**：
  - `engineering`：`engineering_systems`（任务/验收的 `system_id` 复合外键，只读引用）；
  - `equipment`：`location_points`、`equipment`（`point_id`/`equipment_id` 复合外键，只读引用）；
  - `issues`：`project_issues`（FAIL 同事务登记问题，`issue_id` 复合外键；`project_issues` 本版新增
    `system_id`/`point_id`/`equipment_id` 三个对象关联列，列的写权仍归 `issues`）；
  - `wbs`/`tasks`：`wbs_nodes`、`project_tasks` 可选关联（复合外键，RESTRICT）。
- **禁止**：不新建设备/点位/整改/复测模型；不直写 `issues`、`equipment`、`engineering` 的表
  （问题登记经 `issues` 服务的既有函数在同事务内完成）；不自行决定资料归档状态。
- **与 `issues` 的边界**：`issues` 拥有问题本体与整改/复检闭环（v0.4 质量闭环）；
  `commissioning` 只持有 `issue_id` 引用并在任务 FAIL 时同事务触发登记；复测属于
  `commissioning`（新建调试任务行），问题的整改/复检仍属 `issues`，两侧状态机互不改写。
- **与 `workbench` 的边界**：`workbench` 是项目总体指标的只读聚合（任务完成率、工程量完成率、
  待办与风险）；`commissioning` 的 `/projects/{id}/compliance` 只输出专业履约五类分项指标且无总分。
  两套指标口径分离，不得相加或互相推导（GAP-060-006）。
- **已知限制**：project-scope 内建角色权限不进入权限判定（GAP-060-001，本版受控绕过，
  使用 tenant-scope 自定义角色），目标 v0.7.0。—— 该限制已于 **v0.7.0** 修复
  （`project_access` / `project_access_by_row` 两层机制），见 A.2。

### A.2 equipment 模块主数据边界（v0.7.0 实际交付，以真实代码为准）

> v0.7.0 新增两张**项目级**主数据表，**仍属 `equipment` 模块**：未新建模块，第 2 节模块依赖图与
> 本附录的依赖关系均不变（`equipment → engineering/project/inventory` 照旧），仅数据所有权范围扩大。

- **职责与写权归属**：
  - `equipment_models`（设备型号定义，ADR-022）：写权归 `equipment`，项目级主数据
    （`(project_id, tenant_id)` 复合外键 → `projects`）；`code` 项目内唯一、status active/archived、
    软删除 `deleted_at`；API `GET/POST /projects/{id}/equipment-models`、
    `GET/PATCH/DELETE /equipment-models/{model_id}`；权限 `equipment.model.read/manage`。
    **不建**租户级共享型号目录（延后）、**不建**「适用工程系统」关联表（YAGNI，后续版本候选）。
  - `locations`（位置层级树，ADR-023）：写权归 `equipment`，项目级树；`code`/`path`（物化路径）项目内
    唯一、复合父外键 `(parent_id,project_id,tenant_id)` ON DELETE RESTRICT、CHECK 禁自环；
    API `GET/POST /projects/{id}/locations`、`GET/PATCH/DELETE /locations/{location_id}`；
    权限 `location.read/manage`。
- **既有表上的引用列**：`equipment.model_id`（可空，复合外键 → `equipment_models(id,tenant_id)`）与
  `location_points.location_id`（可空，复合外键 → `locations(id,project_id,tenant_id)`）——列的写权
  同属 `equipment` 模块；自由文本 `Equipment.model/brand/spec`、`LocationPoint.floor/area/room/location`
  保留不删。
- **对外依赖不变**：只依赖既有 `project`（项目存在性与 scope）与 RLS/权限判定层
  （`app/core/tenant_dependencies.py`），不引入新的跨模块读写；`commissioning`/`issues`/`workbench`
  等对型号/位置的读取仍走只读引用或聚合，不获得写权。
- **已知限制**：`documents`、`audit`、`gc`、`organization`、`tenancy`、`identity`、`workbench` 汇总类
  端点仍为 `tenant_access`（租户级），未做行级项目权限——这些本就是租户级主数据/管理操作，
  登记为后续版本项。

## v0.9.0 实际模块边界（增量登记，以真实代码为准）

迁移 `0017_v090_business` 新增两个业务模块，均复用既有 tenancy/project/audit 基础设施，不复制租户/权限/审计实现：

### contracts（合同与收款）
- 业务职责：项目合同主数据、合同版本快照、合同变更审批、付款计划、收款登记与冲销、合同收款汇总。
- 数据所有权：`contracts`、`contract_versions`、`contract_changes`、`payment_plans`、`payment_receipts`。
- API 边界：`/api/v1/contracts*`、`/api/v1/projects/{project_id}/contracts`、`/api/v1/contract-changes*`、`/api/v1/payment-plans/*`、`/api/v1/payment-receipts/*`。
- 事务边界：合同审核、变更审核、收款登记/冲销均单事务内完成状态、金额、版本/历史与审计；合同行 `FOR UPDATE` 串行化并发修改；收款 `idempotency_key` 唯一。
- 对外依赖：project（项目归属与权限解析）、tenancy（租户上下文）、audit（append-only 审计）。
- 禁止依赖：不直接写 cost/workbench 表；不实现财务总账/发票/银行对账；不合并 BuildOrder。
- 对外只读：workbench 通过 service 聚合读取合同/收款金额口径。

### cost（项目成本基础）
- 业务职责：租户成本分类、项目成本记录草稿/提交/确认/冲销、追加式成本历史、项目成本汇总。
- 数据所有权：`cost_categories`、`project_cost_records`、`cost_record_history`。
- API 边界：`/api/v1/cost-categories*`、`/api/v1/projects/{project_id}/cost-records`、`/api/v1/cost-records/*`、`/api/v1/projects/{project_id}/cost-summary`。
- 事务边界：确认/冲销/修改单事务写记录状态、历史快照与审计；确认后不可覆盖金额。
- 对外依赖：project、contracts（可选合同关联校验同项目同租户）、tenancy、audit。
- 禁止依赖：不写合同/收款表；不实现完整 ERP/采购/库存/工资/税务。

### workbench（企业经营工作台扩展）
- 新增只读聚合：`/workbench/enterprise`、`/workbench/projects/{project_id}/business`。
- 读取范围：租户管理员全租户；其他用户 active 项目成员范围；所有指标经服务层按同一项目集合过滤，无 N+1/重复 JOIN 累计。
- 不拥有新业务表，不改写业务事实。

### v0.9.0 权限
权限目录新增 9 项（总 77）：`contract.read/manage/review`、`payment.read/manage`、`cost.read/manage/confirm`、`business.read`；由迁移 0017 授予内置角色，`catalog.py` 供新租户开通使用。
