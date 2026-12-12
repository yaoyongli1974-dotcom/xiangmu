# 垂直业务架构：弱电智能化施工业务能力基线

> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[弱电工程全生命周期](LOW_VOLTAGE_LIFECYCLE.md) · [系统-设备-点位模型](SYSTEM_DEVICE_POINT_MODEL.md) · [调试与验收](COMMISSIONING_AND_ACCEPTANCE.md) · [业务能力地图](BUSINESS_CAPABILITY_MAP.md) · [产品战略](../product/PRODUCT_STRATEGY.md)

## 1. 文档目的与范围

本文档是 BCP-STRATEGY-001 v1.0 Strategic Baseline 的垂直业务架构基线，回答「面向弱电/建筑智能化施工这一垂直切入场景，平台必须具备哪些业务能力、这些能力归哪些角色与模块、以何种优先级落地」。

本文档是业务蓝图与架构基线文件，不描述技术实现细节，不承载工期承诺，也不构成财务软件或设计软件的功能替代声明。范围遵循以下约定：

- 平台是施工企业的**管理辅助系统**，不是财务软件、不是资料编制引擎、不是 CAD/BIM 或造价设计软件。
- 首期客户严格限定为：弱电/建筑智能化施工、系统集成及专业承包、中小型工程项目管理、多项目专业施工企业。
- 明确排除：房地产、物业管理、工程监理、设计院、一般制造业。
- 垂直切入口为弱电智能化施工；工程系统目录通过 `SystemType` 数据目录可配置，不得在代码中写死系统类型枚举。
- 筑序（BuildOrder）为独立产品，双方仅通过公开版本化 API 集成；禁止共享数据库、合并代码或直连对方数据库；平台不复制专业资料编制引擎。

> 假设：首期客户具备基础网络条件与电脑操作能力，能够接受 SaaS 形态。
> 待验证：试点客户的实际设备台账现状、系统分类口径与调试资料合规要求。

## 2. 通用约定（继承）

以下约定在全文所有章节一致生效，任何能力描述不得与之矛盾：

- 模块化单体固定 21 模块：`identity`、`tenancy`、`organization`、`project`、`commercial`、`contract`、`engineering`、`equipment`、`schedule`、`construction`、`quality`、`safety`、`commissioning`、`procurement`、`inventory`、`cost`、`documents`、`workflow`、`integration`、`reporting`、`audit`。禁止初期拆分为微服务。
- 业务逻辑一律在 Service 层；模块之间只通过显式接口或领域事件协作，禁止跨模块直接改表。
- 多租户采用共享库 + 共享 schema + `tenant_id` + PostgreSQL RLS + 应用层 `TenantContext` 双重防线；私有化部署为同源单租户模式；禁止用前端隐藏充当权限控制。
- 主键为 UUIDv4；业务编号为租户内序列（如 `PRJ-2026-0001`）；软删除 `deleted_at`；审计 append-only；实体用 `version` 做乐观锁；异步通过 Outbox + Celery。
- JSONB 只用于扩展属性，不替代核心关系建模。
- 审批由 `workflow` 服务端状态机实现，禁止用前端状态切换替代审批。
- 经营口径与成本口径必须分离：合同额/产值/收入/回款/利润分离；预算/承诺/实际/支付分离。平台为管理辅助，不作会计账务替代。
- 优先级定义：`P0` = MVP 核心、`P1` = 商业化试点、`P2` = 规模化专业化、`P3` = 远期；不因技术新颖自动列为 P0。
- 本文所有权限均为**服务端授权**；「权限」栏描述角色可操作范围，前端只做呈现，不承担控制职责。

## 3. 阅读方法

第 4 章按 4.1–4.15 逐节覆盖全业务能力地图，每节统一给出七个维度：能力项、责任角色、业务对象、状态、权限、优先级、关联模块。第 5 章给出能力-模块矩阵，第 6 章给出可配置系统目录设计原则，第 7 章给出商机-投标-合同-项目转换机制，第 8 章明确深化设计边界。

"「假设」与「待验证」"用于标记尚需客户确认的开放判断，集中列于第 9 节。

## 4. 业务能力分层与逐节展开

### 4.0 能力分层图（L0 业务域 → L1 能力组 → L2 垂直能力）

```mermaid
graph TD
    L0A[L0 经营域] --> C11[4.1 经营立项]
    L0A --> C12[4.2 合同履约]
    L0A --> C115[4.15 企业经营]
    L0B[L0 垂直工程域] --> C13[4.3 深化设计轻量]
    L0B --> C14[4.4 工程系统]
    L0B --> C15[4.5 设备全生命周期]
    L0B --> C16[4.6 点位]
    L0B --> C112[4.12 调试联动]
    L0C[L0 资源履约域] --> C17[4.7 采购材料]
    L0C --> C18[4.8 计划进度]
    L0C --> C19[4.9 现场]
    L0C --> C110[4.10 质量]
    L0C --> C111[4.11 安全]
    L0D[L0 协同交付域] --> C113[4.13 资料]
    L0D --> C114[4.14 竣工交付]
```

### 4.1 经营立项

- **能力项**：商机登记与跟进、投标授权决策、立项评审、投标/中标转正式项目、项目主数据初始化。
- **责任角色**：商务负责人（商机/投标）、经营负责人（立项评审）、项目经理（项目初始化）。
- **业务对象**：`Opportunity`（商机）、`Bid`（投标）、`Project`（项目）、`ProjectMember`。
- **状态**：商机 `NEW/FOLLOWING/WON/LOST/ABANDONED`；投标 `DRAFT/SUBMITTED/OPENED/WON/LOST`；项目 `ESTABLISHED`。
- **权限**：商务人员可维护商机与投标；立项评审由 `workflow` 审批；仅授权角色可创建正式项目；跨租户不可见。
- **优先级**：商机/立项 P0，投标评审 P1。
- **关联模块**：`commercial`、`project`、`organization`、`workflow`、`audit`。

### 4.2 合同履约

- **能力项**：合同台账、合同条款与范围、变更签证索赔、付款节点、履约预警、结算收款对账。
- **责任角色**：商务负责人、项目经理、经营负责人。
- **业务对象**：`Contract`、`ContractChange`、`PaymentTerm`、`Settlement`。
- **状态**：合同 `DRAFT/ACTIVE/CHANGED/SETTLED/CLOSED`；变更 `DRAFT/APPROVED/REJECTED`。
- **权限**：合同编辑限商务与授权角色；变更须服务端审批；合同额口径只读引用，不得前端改写。
- **优先级**：合同台账与四区口径 P0，变更索赔 P1，结算 P1。
- **关联模块**：`contract`、`commercial`、`cost`、`workflow`、`reporting`。

### 4.3 深化设计轻量

- **能力项**：深化任务登记、技术核定与版本关联、图纸/清单文件版本挂载、深化问题跟踪。
- **责任角色**：技术负责人、项目经理、资料员。
- **业务对象**：`DesignTask`、`TechnicalQuery`、`DocumentVersion`（引用）。
- **状态**：`DRAFT/IN_REVIEW/APPROVED/ISSUED`。
- **权限**：技术负责人可提交与修订；审批由 `workflow` 完成；文件实体由 `documents`/对象存储持有。
- **优先级**：P1（轻量技术管理）。
- **关联模块**：`engineering`、`documents`、`workflow`、`integration`。
- **边界声明**：首期只做轻量技术管理与文件版本关联，不建 CAD/BIM 系统，不做图纸在线绘制与碰撞检查（详见第 8 节）。

### 4.4 工程系统

- **能力项**：系统分类目录配置、工程系统实例台账、系统层级（系统/子系统）、系统状态、系统与设备点位关联。
- **责任角色**：技术负责人、项目经理。
- **业务对象**：`SystemType`（可配置目录）、`EngineeringSystem`、`EngineeringSystemNode`。
- **状态**：`DESIGN/PROCURED/INSTALLED/COMMISSIONED/ACCEPTED/HANDED_OVER/WARRANTY`。
- **权限**：`SystemType` 目录由平台管理员按租户配置；系统实例限项目成员维护；目录变更需审计。
- **优先级**：P0（垂直切入核心）。
- **关联模块**：`engineering`、`equipment`、`commissioning`、`documents`。

### 4.5 设备全生命周期

- **能力项**：设备类别/型号/到货批次/实例/安装位置五类实体管理、序列号与设备编码、链路追溯、状态流转。
- **责任角色**：采购员（批次）、仓库/材料员（到货）、施工员（安装）、技术负责人（调试）。
- **业务对象**：`DeviceCategory`、`DeviceModel`、`EquipmentBatch`、`DeviceInstance`、`InstallationLocation`。
- **状态**：设备实例 `DESIGN/ORDERED/ARRIVED/INSTALLED/COMMISSIONED/ACCEPTED/HANDED_OVER/WARRANTY`。
- **权限**：分批分角色维护；序列号与设备编码唯一性由服务端校验；跨模块只读引用。
- **优先级**：P0（垂直切入核心）。
- **关联模块**：`equipment`、`procurement`、`inventory`、`construction`、`commissioning`。
- **约束**：五类实体严格区分，不得把型号当实例；链路为 采购订单→到货批次→实例→安装位置→系统→调试→验收→交付（详见[系统-设备-点位模型](SYSTEM_DEVICE_POINT_MODEL.md)）。

### 4.6 点位

- **能力项**：点位登记、点位编码、点位与设备/系统的关联、点位变更、点位进度统计。
- **责任角色**：技术负责人、施工员、调试工程师。
- **业务对象**：`EngineeringPoint`、`PointRule`（可配置规则）。
- **状态**：`DESIGN/INSTALLED/TESTED/ACCEPTED`。
- **权限**：点位规则按租户/系统目录配置；点位数据限项目成员维护；不得强制一设备一位置。
- **优先级**：P0（弱电场景高价值）。
- **关联模块**：`engineering`、`equipment`、`commissioning`、`reporting`。
- **约束**：点位适用范围需论证，采用可配置规则（摄像机可一设备一点位、逻辑点位可多设备、桥架/管线类可无点位）。

### 4.7 采购材料

- **能力项**：采购计划、采购订单、到货管理、材料/设备台账、领用出库、供应商管理。
- **责任角色**：采购员、材料员、项目经理。
- **业务对象**：`PurchaseOrder`、`PurchaseOrderLine`、`EquipmentBatch`、`Material`、`Supplier`。
- **状态**：订单 `DRAFT/APPROVED/PARTIAL/RECEIVED/CLOSED`；批次 `EXPECTED/ARRIVED/INSPECTED`。
- **权限**：采购订单须服务端审批；到货与批次由材料员登记；成本数据只读引用 `cost` 口径。
- **优先级**：采购/到货 P0，出库 P1，供应商 P1。
- **关联模块**：`procurement`、`inventory`、`equipment`、`cost`。

### 4.8 计划进度

- **能力项**：阶段与 WBS、任务与依赖、进度基线、填报审核、偏差预警、点位/设备进度联动。
- **责任角色**：项目经理、施工员、计划员。
- **业务对象**：`WBSNode`、`Task`、`TaskDependency`、`ProgressBaseline`、`ProgressReport`。
- **状态**：任务 `PLANNED/IN_PROGRESS/DONE/BLOCKED`；基线 `BASELINE/CURRENT`。
- **权限**：任务填报由责任人提交、项目经理审核；基线锁定后修改须审批。
- **优先级**：P0。
- **关联模块**：`schedule`、`project`、`construction`、`reporting`。

### 4.9 现场

- **能力项**：施工日志、现场记录、设备安装记录、隐蔽工程记录、现场照片/附件、任务完工触发资料任务。
- **责任角色**：施工员、项目经理、资料员。
- **业务对象**：`ConstructionLog`、`InstallationRecord`、`Attachment`、`DocumentTask`（触发）。
- **状态**：记录 `DRAFT/SUBMITTED/APPROVED`；任务完工触发下游事件。
- **权限**：现场记录由施工员填报；附件走对象存储；事件经 Outbox 异步发布。
- **优先级**：P0。
- **关联模块**：`construction`、`equipment`、`documents`、`integration`。

### 4.10 质量

- **能力项**：质量检查、质量问题、整改闭环、复测、质量验收记录。
- **责任角色**：质量员、施工员、项目经理。
- **业务对象**：`QualityCheck`、`QualityIssue`、`Rectification`、`Reinspection`。
- **状态**：问题 `OPEN/ASSIGNED/RECTIFIED/REINSPECTED/CLOSED/REJECTED`。
- **权限**：整改由责任人执行、质量员验证；状态机服务端控制；附件与责任人可追溯。
- **优先级**：P1。
- **关联模块**：`quality`、`construction`、`commissioning`、`workflow`。

### 4.11 安全

- **能力项**：安全检查、隐患登记、整改闭环、事故记录、安全教育交底。
- **责任角色**：安全员、项目经理。
- **业务对象**：`SafetyCheck`、`Hazard`、`SafetyRectification`、`Incident`。
- **状态**：隐患 `OPEN/RECTIFYING/CLOSED/OVERDUE`。
- **权限**：隐患整改由安全员验证关闭；逾期自动提醒（Outbox + Celery）。
- **优先级**：P1。
- **关联模块**：`safety`、`construction`、`workflow`、`reporting`。

### 4.12 调试联动

- **能力项**：调试计划、调试任务、测试方案/用例、单机/点位/系统功能/联动测试、执行与结果、问题整改与复测、调试报告、调试验收。
- **责任角色**：调试工程师、技术负责人、项目经理、业主/监理（外部确认）。
- **业务对象**：`CommissioningPlan`、`TestTask`、`TestScheme`、`TestCase`、`TestExecution`、`TestResult`、`Rectification`、`Retest`、`CommissioningReport`。
- **状态**：任务 `PLANNED/RUNNING/PASS/FAIL/BLOCKED`；问题 `OPEN/RECTIFIED/RETESTED/CLOSED`。
- **权限**：测试执行与结果由调试工程师录入；整改由责任人执行；调试验收须服务端审批；附件/责任人/版本可追溯。
- **优先级**：P0（垂直切入核心）。
- **关联模块**：`commissioning`、`engineering`、`equipment`、`quality`、`documents`。
- **约束**：链路为 系统→设备→点位→测试用例→测试执行→结果→整改→复测→验收（详见[调试与验收](COMMISSIONING_AND_ACCEPTANCE.md)）。

### 4.13 资料

- **能力项**：资料任务、资料目录、归档状态、资料完整性检查、与筑序同步状态。
- **责任角色**：资料员、项目经理。
- **业务对象**：`DocumentTask`、`DocumentFolder`、`ArchiveStatus`、`BuildOrderSyncStatus`。
- **状态**：任务 `PENDING/COMPILING/SUBMITTED/ARCHIVED`；同步 `PENDING/SYNCED/FAILED/RETRYING`。
- **权限**：资料任务由业务事件自动生成或资料员认领；归档状态由平台维护；失败经 Outbox 异步重试。
- **优先级**：P1。
- **关联模块**：`documents`、`integration`、`workflow`、`audit`。
- **边界声明**：平台持有业务对象、施工过程、资料任务与归档状态；筑序持有模板、专业表格编制、规则校验与文档生成；仅通过公开版本化 API 集成（见第 6 节与[产品战略](../product/PRODUCT_STRATEGY.md)）。

### 4.14 竣工交付

- **能力项**：竣工条件检查、系统/设备/点位联动验收、资料完整性核验、移交清单、保修登记。
- **责任角色**：项目经理、技术负责人、资料员、业主代表（外部）。
- **业务对象**：`CompletionCheck`、`AcceptanceRecord`、`HandoverList`、`Warranty`。
- **状态**：竣工 `IN_PROGRESS/READY/ACCEPTED/HANDED_OVER`；保修 `ACTIVE/CLOSED`。
- **权限**：竣工验收须服务端审批；移交清单确认后锁定；保修关闭需审批。
- **优先级**：P1。
- **关联模块**：`project`、`commissioning`、`documents`、`contract`、`quality`。

### 4.15 企业经营

- **能力项**：多项目看板、合同额/产值/收入/回款/利润分离分析、成本四区分析、跨项目基准、经营报表。
- **责任角色**：经营负责人、企业管理层、财务对接人（只读口径核对）。
- **业务对象**：`ProjectPortfolioView`、`RevenueMetric`、`CostMetric`、`ReportSnapshot`。
- **状态**：指标快照按租户与期间生成；报表只读。
- **权限**：按组织与角色授权查看范围；口径引用契约与成本模块，禁止前端改写；报表生成异步。
- **优先级**：多项目看板 P1，企业级分析 P2。
- **关联模块**：`reporting`、`commercial`、`contract`、`cost`、`tenancy`。
- **约束**：平台为管理辅助非财务软件；经营与成本口径严格分离。

## 5. 能力-模块矩阵

下表以「主责（●）/ 参与（○）」标注 15 组能力与 21 模块的关系（仅列相关模块，空格表示无直接协作）。

| 能力组 | comm | proj | contr | eng | equip | proc | inv | sch | cons | qual | safe | commis | doc | cost | wf | integ | rpt | org | idn | ten | aud |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4.1 经营立项 | ● | ● | | | | | | | | | | | | | ○ | | ○ | ○ | ○ | ○ | ○ |
| 4.2 合同履约 | ● | ○ | ● | | | | | | | | | | | ○ | ○ | | ○ | | | ○ | ○ |
| 4.3 深化设计轻量 | | | | ● | | | | | | | | ○ | ● | | ○ | ○ | | | | ○ | ○ |
| 4.4 工程系统 | | | | ● | ○ | | | | | | | ○ | ○ | | | | | | | ○ | ○ |
| 4.5 设备全生命周期 | | | | ○ | ● | ○ | ○ | | ○ | | | ○ | | | | | | | | ○ | ○ |
| 4.6 点位 | | | | ● | ○ | | | | | | | ○ | | | | | ○ | | | ○ | ○ |
| 4.7 采购材料 | | | | | ○ | ● | ● | | | | | | | ○ | ○ | | | | | ○ | ○ |
| 4.8 计划进度 | | ○ | | | | | | ● | ○ | | | | | | ○ | | ○ | | | ○ | ○ |
| 4.9 现场 | | | | | ○ | | | ○ | ● | ○ | ○ | | ○ | | | ○ | | | | ○ | ○ |
| 4.10 质量 | | | | | | | | | ○ | ● | | ○ | ○ | | ○ | | | | | ○ | ○ |
| 4.11 安全 | | | | | | | | | ○ | | ● | | | | ○ | | ○ | | | ○ | ○ |
| 4.12 调试联动 | | | | ○ | ○ | | | | | ○ | | ● | ○ | | ○ | | | | | ○ | ○ |
| 4.13 资料 | | | | | | | | | ○ | | | ○ | ● | | ○ | ● | | | | ○ | ○ |
| 4.14 竣工交付 | | ● | ○ | ○ | ○ | | | | | ○ | | ○ | ○ | | ○ | | | | | ○ | ○ |
| 4.15 企业经营 | ○ | ○ | ○ | | | | | | | | | | | ○ | | | ● | ○ | ○ | ○ | ○ |

> 说明：`comm`=commercial，`commis`=commissioning，`integ`=integration，`aud`=audit。矩阵表达协作关系，不等同于数据所有权；写权限仍以主责模块为准。

## 6. 可配置系统目录设计原则

系统目录是弱电垂直切入的核心可配置资产，设计遵循以下原则：

1. **目录即数据，不是代码枚举**：系统类型（如视频监控、门禁一卡通、综合布线、火灾报警、楼宇自控、公共广播、机房工程等）以 `SystemType` 数据目录存储，由租户管理员按配置维护；代码中不得出现写死的系统类型枚举常量。
2. **租户隔离**：`SystemType` 带 `tenant_id`，受 RLS 与 `TenantContext` 约束；租户可启用/停用目录项，不影响其他租户。
3. **层级可配**：目录支持系统大类/子类两级或更多层级，层级关系以父子 `parent_id` 表达，不写死层数。
4. **规则可配**：点位适用性规则（一设备一点位、逻辑点位多设备、无点位类）以 `PointRule` 配置关联到 `SystemType`，不作为强制校验写死（详见[系统-设备-点位模型](SYSTEM_DEVICE_POINT_MODEL.md)）。
5. **版本与审计**：目录变更登记 `version` 与 append-only 审计；已被引用的目录项停用不影响历史系统实例。
6. **API 契约稳定**：目录项的稳定标识（如 `system_type_code`）用于集成与报表，不随显示名称变更而失效。

> 假设：首批试点客户的系统分类口径可通过配置满足，无需改代码。
> 待验证：不同客户系统分类差异程度，决定是否提供目录导入模板。

## 7. 商机-投标-合同-项目转换机制

商机、投标、合同与项目之间采用显式转换而非隐式复制，保证主数据一致与可追溯：

```mermaid
flowchart TD
    O[Opportunity 商机] -->|授权投标| B[Bid 投标]
    B -->|未中标| BL[Bid LOST 终止]
    B -->|中标| D{已签合同?}
    D -->|先签合同| C[Contract 合同]
    D -->|未签合同/框架先立项| P[Project 项目]
    C -->|中标后转立项| P
    O -->|放弃| OA[ABANDONED]
    P -->|初始化| PM[ProjectMember/WBS/系统目录挂载]
```

转换规则：

- 商机到投标：经 `workflow` 授权审批后创建 `Bid`，携带商机快照引用，不复制主数据。
- 投标到合同：中标且签约后创建 `Contract`，合同额口径写入 `contract`，不得直接写入 `cost` 实际发生（口径分离）。
- 合同/中标到项目：创建 `Project` 时通过 `source_bid_id`/`source_contract_id` 稳定标识回链，保留来源可追溯。
- 每次转换产生 `ProjectLifecycleEvent`，经 Outbox 异步发布并写入 append-only 审计（详见[弱电工程全生命周期](LOW_VOLTAGE_LIFECYCLE.md)）。
- 终止分支（未中标、弃标/流标）为只读归档，保留查询与审计，不进入实施主链。

## 8. 深化设计边界声明

深化设计在本平台中的定位为**轻量技术管理 + 文件版本关联**，明确边界：

- **做**：深化任务登记、技术核定单、图纸/清单文件的版本关联、变更记录、问题跟踪、与施工/调试任务的关联。
- **不做**：不建 CAD/BIM 系统，不做在线绘图、三维建模、碰撞检查、算量造价；不替代设计院或专业深化设计工具。
- **文件实体**：图纸/文档存于 `documents` 与对象存储，平台只持有业务对象与版本引用；专业编制与签章由筑序通过 API 承担。
- **协同**：深化版本变化通过领域事件通知 `engineering`/`construction`/`commissioning`，驱动文件版本关联更新。

> 假设：轻量技术管理足以覆盖首期客户深化场景。
> 待验证：客户是否需要深化成果与筑序资料模板的深度联动。

## 9. 优先级与假设/待验证汇总

- **P0（MVP 核心）**：经营立项、合同履约台账、工程系统、设备全生命周期、点位、采购到货、计划进度、现场、调试联动。
- **P1（商业化试点）**：深化轻量、质量、安全、资料与筑序同步、竣工交付、多项目看板。
- **P2（规模化专业化）**：企业级经营分析、跨项目基准、高级报表。
- **P3（远期）**：更广集成与智能化增强。

假设与待验证清单：

| 编号 | 类型 | 内容 | 验证路径 |
| --- | --- | --- | --- |
| A-1 | 假设 | 系统分类差异可通过 `SystemType` 配置覆盖 | 试点客户目录对照 |
| A-2 | 假设 | 轻量深化技术管理满足首期需求 | 5 家深度访谈 |
| V-1 | 待验证 | 点位规则在各系统类型的实际口径 | 现场跟班调研 |
| V-2 | 待验证 | 筑序 API 冻结时间与契约范围 | 与筑序团队对齐 |
| V-3 | 待验证 | 经营口径与财务系统的核对方式 | 财务对接人访谈 |
