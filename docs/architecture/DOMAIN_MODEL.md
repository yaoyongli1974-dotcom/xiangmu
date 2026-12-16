# 领域模型与边界划分（Strategic Baseline）
> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[核心 ER 图](./ERD.md) | [数据所有权矩阵](./DATA_OWNERSHIP.md) | [数据完整性](./DATA_INTEGRITY.md) | [多租户与授权](./TENANCY_AND_AUTHORIZATION.md) | [业务能力地图](./BUSINESS_CAPABILITY_MAP.md)

## 1. 目的与适用范围

本文定义平台的限界上下文、聚合根、实体归并/拆分决策、实体归属与跨模块引用规则。它服务于后端 Service 层、数据库迁移脚本与跨模块协作，是 BCP-STRATEGY-001 战略基线的领域语言基线。

首期业务定位为**弱电/建筑智能化施工**。因此工程专业域的建模权重高于通用施工：系统（EngineeringSystem）、系统类型目录（SystemType）、设备链路（DeviceCategory/DeviceModel/EquipmentBatch/DeviceInstance/InstallationLocation）与点位（EngineeringPoint）是一等公民，不能被通用"材料/资产"视图吞并。

本文刻意**不做"一表一名"的机械映射**：候选实体先经过归并或拆分决策，再落到物理表。凡未单独建表的候选名，均在本文第 4 节给出归并去向与理由；凡被拆开的候选名，均给出拆分维度。

> 假设：团队规模与交付周期有限，采用"模块化单体 + Service 层"即可承载边界约束，无需引入独立微服务、CQRS 或事件溯源仓储等重型设施。
> 待验证：当 reporting/integration 的读取压力显著上升时，是否需要拆出只读服务需重新评估。

### 1.1 不复制筑序内部模型

筑序（Zhuxu）为**独立外部产品**。平台通过 API 映射其资料文件、编制状态与版本，仅保存 `ExternalDocumentReference` 与 `IntegrationJob` 及同步状态字段；**禁止复制其内部 DB 模型**（编制数据表、模板结构、签章流水等一律不在本平台建表）。详见 [数据所有权矩阵](./DATA_OWNERSHIP.md) 第 5 节。

## 2. 轻量 DDD 取用原则

我们只借用三个概念，不引入框架：

- **限界上下文（Bounded Context）**：以 21 个模块为边界，明确"谁拥有、谁能改、谁只能读"。
- **聚合根（Aggregate Root）**：一次事务只修改一个聚合根及其本地子实体，保证一致性边界。
- **领域事件（Domain Event）**：跨模块只能显式查询接口读取或经 Outbox + Celery 异步感知，禁止跨模块直接改表。

### 2.1 通用列约定（所有业务表隐含）

| 列 | 约定 | 说明 |
| --- | --- | --- |
| `id` | UUIDv4 | 全局主键，非业务编号 |
| `tenant_id` | UUIDv4 | 租户隔离列，参与唯一约束与 RLS |
| `biz_no` | 文本 | 租户内业务序列生成，例如 `HT-2026-000123` |
| `version` | bigint | 乐观锁，每次更新 +1 |
| `created_at` / `updated_at` | timestamptz | 创建/更新时间 |
| `deleted_at` | timestamptz nullable | 软删除标记 |
| `created_by` / `updated_by` | UUID | 操作人（append-only 审计另见 audit 模块） |

> 注：`biz_no` 与 `id` 分离。`id` 是技术主键，`biz_no` 才是用户可见、租户内唯一、可公布的编号。业务编号规则见 [数据完整性](./DATA_INTEGRITY.md)。

## 3. 领域边界图

```mermaid
graph TB
    subgraph 身份与租户平面
        TEN[tenancy: Tenant]
        ORG[organization: Organization / Department / Membership]
        IDN[identity: User / Role / Permission]
    end
    subgraph 项目与商务平面
        PRJ[project: Project / ProjectMember]
        COM[commercial: Opportunity / Tender]
        CTR[contract: Contract / ContractItem / ContractChange / PaymentPlan / PaymentRecord / Settlement]
    end
    subgraph 工程专业平面
        ENG[engineering: EngineeringSystem / SystemType / EngineeringPoint / SystemConfiguration / TechnicalDocument]
        EQU[equipment: DeviceCategory / DeviceModel / EquipmentBatch / DeviceInstance / InstallationLocation]
    end
    subgraph 施工与进度平面
        SCH[schedule: WBSNode / Task / TaskDependency / ScheduleBaseline / Milestone / ProgressReport]
        CON[construction: ConstructionLog / WorkTeam / WorkRecord]
    end
    subgraph 质量调试平面
        QUA[quality: QualityInspection / QualityIssue / Rectification]
        SAF[safety: 安全检查 / 隐患 / 事故]
        CMS[commissioning: CommissioningPlan / CommissioningTask / TestCase / TestExecution / TestResult / RetestRecord / AcceptanceRecord]
    end
    subgraph 采购成本资料平面
        PRO[procurement: PurchaseRequest / PurchaseOrder / Supplier]
        INV[inventory: Material / Equipment / InventoryTransaction]
        COST[cost: Budget / CostItem / CostTransaction]
        DOC[documents: DocumentTask / DocumentMetadata / DocumentVersion / ArchiveRecord]
        INT[integration: IntegrationJob / ExternalDocumentReference]
    end
    subgraph 支撑平面
        WF[workflow: 定义 / 实例 / 任务 / 审批记录]
        RPT[reporting: 指标 / 投影 / 报表]
        AUD[audit: AuditEvent append-only]
    end

    TEN --> ORG
    TEN --> IDN
    TEN --> PRJ
    ORG --> IDN
    IDN --> PRJ
    PRJ --> COM
    COM --> CTR
    PRJ --> ENG
    ENG --> EQU
    ENG --> CMS
    PRJ --> SCH
    SCH --> CON
    SCH --> QUA
    CON --> QUA
    QUA --> SAF
    CMS --> QUA
    PRJ --> PRO
    PRO --> INV
    PRO --> COST
    CTR --> COST
    ENG --> DOC
    EQU --> DOC
    DOC --> INT
    QUA --> WF
    CMS --> WF
    CTR --> WF
    DOC --> WF
    WF --> AUD
    PRJ --> RPT
    RPT --> AUD
```

### 3.1 平面职责说明

1. **身份与租户平面**：定义"谁在系统里"与"属于哪个租户/组织"。是其他所有平面的共享内核（Shared Kernel）。
2. **项目与商务平面**：从商机到合同的价值链。经营口径（合同额/产值/回款）在此平面产生，但**不做财务记账**。
3. **工程专业平面**：以弱电/智能化系统为主干，向下展开设备与点位。是首期差异化核心。
4. **施工与进度平面**：WBS/任务/依赖/基线/日志/班组/工作量，承载进度与现场记录。
5. **质量调试平面**：质检、问题、整改、调试计划与测试执行闭环；调试结果反向影响工程系统与设备状态。
6. **采购成本资料平面**：采购、库存、成本、预算与资料归档；资料域对外仅暴露引用，不复制外部产品数据。
7. **支撑平面**：工作流、报表投影、append-only 审计，横切所有平面。

## 4. 实体归并/拆分决策表

本表是实现级决策依据。归并 = 多个候选名共用一个物理表；拆分 = 一个候选名展开为多表或多实体。"图中实体名"与 ERD 保持一致。

### 4.1 基础域

| 候选实体 | 决策 | 图中实体 | 理由 |
| --- | --- | --- | --- |
| Tenant | 独立 | `TENANT` | 隔离边界，不可与组织合并（跨租户禁止） |
| Organization | 归并 | `ORGANIZATION` | 组织树节点，`node_type` 区分 company/department/team |
| Department | 归并入 Organization | `ORGANIZATION` | 部门是组织树的一类节点，不是独立生命周期；`node_type=department` |
| User | 独立 | `USER` | 身份主体，可多 Membership |
| Membership | 独立 | `MEMBERSHIP` | 用户-组织-角色的有效关联，带生效区间 |
| Role | 独立 | `ROLE` | 可配置角色，租户内唯一 |
| Permission | 拆分 | `PERMISSION` + `ROLE_PERMISSION` | 权限点与角色-权限关联分离，便于动态授权 |
| Project | 独立 | `PROJECT` | 项目聚合根，交付主干 |
| ProjectMember | 独立 | `PROJECT_MEMBER` | 项目成员与项目角色，保留退出历史 |

### 4.2 经营域与合同域

| 候选实体 | 决策 | 图中实体 | 理由 |
| --- | --- | --- | --- |
| Opportunity | 独立 | `OPPORTUNITY` | 商机漏斗，状态机独立 |
| Tender | 独立 | `TENDER` | 投标是独立流程，可与商机 1:N |
| Contract | 独立 | `CONTRACT` | 合同聚合根，金额口径源头 |
| ContractItem | 独立 | `CONTRACT_ITEM` | 合同清单行，与成本行分属不同口径 |
| ContractChange | 独立 | `CONTRACT_CHANGE` | 变更单审批后影响合同额，append 风格 |
| PaymentPlan | 拆分（与 PaymentRecord 分离） | `PAYMENT_PLAN` | 计划/承诺回款节点，非实际流水 |
| PaymentRecord | 拆分（与 PaymentPlan 分离） | `PAYMENT_RECORD` | 实际回款流水；计划与实际必须分表以守住口径分离 |
| Settlement | 独立 | `SETTLEMENT` | 结算单，关联合同与回款 |

> 口径纪律：合同额/产值/收入/回款/利润属于经营口径，存放于 commercial/contract；预算/承诺/实际/支付属于成本口径，存放于 cost。二者不共用字段、不互相覆盖，平台管理辅助而非财务软件。

### 4.3 工程专业域

| 候选实体 | 决策 | 图中实体 | 理由 |
| --- | --- | --- | --- |
| EngineeringSystem | 独立（聚合根） | `ENGINEERING_SYSTEM` | 弱电/智能化系统的主干实体 |
| SystemType | 独立（目录） | `SYSTEM_TYPE` | **可配置目录**，不硬编码枚举；客户可扩展系统分类 |
| DeviceCategory | 独立 | `DEVICE_CATEGORY` | 设备分类树（参考数据），与型号分离 |
| DeviceModel | 独立 | `DEVICE_MODEL` | 厂商型号规格模板，与分类/批次分离 |
| EquipmentBatch | 独立 | `EQUIPMENT_BATCH` | 采购批次（序列号段/到货批），与实例分离 |
| DeviceInstance | 独立 | `DEVICE_INSTANCE` | 唯一序列号的安装实例，聚合根 |
| InstallationLocation | 独立 | `INSTALLATION_LOCATION` | 物理位置（楼/层/房间/机柜/点位位），与设备分离 |
| EngineeringPoint | 独立 | `ENGINEERING_POINT` | 工程点位，见 4.3.1 适用范围论证 |
| SystemConfiguration | 独立 | `SYSTEM_CONFIGURATION` | 系统配置快照/拓扑参数，版本化 |
| TechnicalDocument | 独立（关联实体） | `TECHNICAL_DOCUMENT` | 工程域对资料引用的绑定，不存文档正文 |

#### 4.3.1 为什么五类设备实体不合并

`DeviceCategory`、`DeviceModel`、`EquipmentBatch`、`DeviceInstance`、`InstallationLocation` 分别回答五个不同问题，生命周期与基数均不同，合并会造成不可恢复的语义丢失：

| 实体 | 回答的问题 | 基数 | 生命周期 | 合并后果 |
| --- | --- | --- | --- | --- |
| DeviceCategory | "这是什么类型的设备" | 一棵分类树 | 长期稳定，平台/客户维护 | 与型号合并则无法跨型号统计同类型设备 |
| DeviceModel | "具体哪款型号、规格参数" | 每型号一条 | 随产品目录更新 | 与分类合并则丢失厂商/规格维度 |
| EquipmentBatch | "哪一采购批次、序列号段、质保期" | 每批一条 | 随采购发生 | 与实例合并则无法追溯批次召回与质保 |
| DeviceInstance | "这一台唯一序列号的设备在哪、状态如何" | 每台一条 | 安装→调试→运行→报废 | 与批次合并则多台实例无法独立追踪 |
| InstallationLocation | "物理空间位置是什么" | 每个位置一条 | 相对固定，可复用 | 与实例合并则位置无法被多设备/多点位共享 |

一句话：分类是**语义维**，型号是**规格维**，批次是**供应链维**，实例是**资产维**，位置是**空间维**；五者正交，不可合并。对应 DDL 以真实外键列表达链路，JSONB 只承载扩展属性。

#### 4.3.2 点位适用范围论证（不强制一设备一位置）

点位是"工程功能/信号采集或输出的 locus"，它不是设备的附属属性。理由：

1. **一台设备对应多点位**：一台 16 路录像机产生 16 个视频点位；一台多回路控制器产生若干控制点位。若强制 1:1 将丢失通道维度。
2. **一个点位由多设备协同**：冗余/主备场景下，一个点位可能由两台设备共同实现（主+备）。
3. **设计阶段点位可无实体设备**：深化设计阶段的点位是占位，设备尚未采购安装；点位必须能独立存在。
4. **位置可被多点位共享**：同一机房/机柜承载大量点位；点位与位置是 N:1，不是 1:1。
5. **点位跨系统**：一个点位归属一个 EngineeringSystem，但可被多个系统配置引用。

决策：`ENGINEERING_POINT` 必填 `system_id`，可选 `location_id`，并通过关联表 `POINT_DEVICE_BINDING`（`point_id` + `device_instance_id` + `binding_role` + `channel_no`）表达多对多可选绑定。即"点位可无设备、可多设备、可共享位置"，明确**不强制一设备一位置**。

### 4.4 施工域

| 候选实体 | 决策 | 图中实体 | 理由 |
| --- | --- | --- | --- |
| WBSNode | 归并 | `TASK` | WBS 是任务的树形结构角色，`node_type=wbs` |
| Task | 独立（承载 WBS 角色） | `TASK` | 统一任务表，兼作 WBS 节点与执行任务 |
| TaskDependency | 独立 | `TASK_DEPENDENCY` | 前置依赖关系，FS/SS 等类型 |
| ScheduleBaseline | 独立 | `SCHEDULE_BASELINE` | 进度基线快照，与当前计划分离 |
| Milestone | 归并入 Task | `TASK` | 里程碑是任务的 `is_milestone=true`，不单独建表 |
| ProgressReport | 独立 | `PROGRESS_REPORT` | 进度填报，按周期聚合 |
| ConstructionLog | 独立 | `CONSTRUCTION_LOG` | 施工日志，现场事实记录 |
| WorkTeam | 独立 | `WORK_TEAM` | 班组主数据 |
| WorkRecord | 独立 | `WORK_RECORD` | 工作量/工时记录，关联任务与班组 |

> 归并说明：WBSNode 与 Milestone 归并入 `TASK`，但 `TASK` 同时保留 `wbs_code`、`parent_id`、`is_milestone` 三类字段以还原树形与里程碑语义。这是"先决策后落表"，而非机械映射。

### 4.5 质量调试域

| 候选实体 | 决策 | 图中实体 | 理由 |
| --- | --- | --- | --- |
| QualityInspection | 独立 | `QUALITY_INSPECTION` | 质检批次 |
| QualityIssue | 独立 | `QUALITY_ISSUE` | 质检发现的问题 |
| Rectification | 独立 | `RECTIFICATION` | 整改单，质量/安全共用类型字段但同表管理 |
| CommissioningPlan | 独立 | `COMMISSIONING_PLAN` | 调试计划，按系统组织 |
| CommissioningTask | 独立 | `COMMISSIONING_TASK` | 调试任务，可执行单元 |
| TestCase | 独立 | `TEST_CASE` | 测试用例定义，可复用 |
| TestExecution | 独立 | `TEST_EXECUTION` | 测试执行实例，一次运行 |
| TestResult | 独立（拆分自执行） | `TEST_RESULT` | 用例级结果，与执行头分离便于复测留痕 |
| RetestRecord | 独立 | `RETEST_RECORD` | 复测记录，append-only，不覆盖原结果 |
| AcceptanceRecord | 独立 | `ACCEPTANCE_RECORD` | 验收记录，系统/点位/合同验收 |

> 拆分说明：`TestExecution`（一次执行头）与 `TestResult`（每条用例结果）拆分，因为一次执行包含多条用例结果，且复测需保留原结果链。

### 4.6 采购成本域

| 候选实体 | 决策 | 图中实体 | 理由 |
| --- | --- | --- | --- |
| Budget | 独立（聚合根） | `BUDGET` | 预算头，成本口径 |
| CostItem | 独立 | `COST_ITEM` | 预算/成本行，区分预算行与实际行 |
| CostTransaction | 独立 | `COST_TRANSACTION` | 成本流水（承诺/实际），append-only |
| PurchaseRequest | 独立 | `PURCHASE_REQUEST` | 采购申请 |
| PurchaseOrder | 独立 | `PURCHASE_ORDER` | 采购订单 |
| Supplier | 独立（参考数据） | `SUPPLIER` | 供应商主数据 |
| InventoryTransaction | 独立 | `INVENTORY_TRANSACTION` | 库存出入库流水，append-only |
| Material | 独立 | `MATERIAL` | 消耗性材料台账 |
| Equipment | 拆分（与 DeviceInstance 分离） | `EQUIPMENT` | 可采购设备资产（库存态），与已安装实例 DeviceInstance 分表 |

> 关键拆分：`Equipment`（采购/库存态资产）与 `DeviceInstance`（安装在现场的验收实例）不同。采购入库的是 Equipment，领用安装并分配序列号/位置后才生成 DeviceInstance。二者不可合并，否则供应链态与现场态混淆。

### 4.7 资料域

| 候选实体 | 决策 | 图中实体 | 理由 |
| --- | --- | --- | --- |
| DocumentTask | 独立 | `DOCUMENT_TASK` | 资料编制任务分派 |
| DocumentMetadata | 独立 | `DOCUMENT_METADATA` | 资料元数据，正文在文件存储 |
| DocumentVersion | 独立 | `DOCUMENT_VERSION` | 版本链，历史不可覆盖 |
| ArchiveRecord | 独立 | `ARCHIVE_RECORD` | 归档记录，状态机独立 |
| IntegrationJob | 独立 | `INTEGRATION_JOB` | 外部集成任务与同步状态 |
| ExternalDocumentReference | 独立 | `EXTERNAL_DOC_REFERENCE` | 筑序资料引用，不复制外部正文 |

## 5. 聚合根清单

一次事务只修改一个聚合根。跨聚合根通过领域事件最终一致。

| 聚合根 | 本地子实体 | 事务边界说明 |
| --- | --- | --- |
| Tenant | 无 | 租户配置单独事务 |
| Organization | Department 节点 | 组织树调整在同一聚合内 |
| User | Membership | 用户授权变更同事务 |
| Project | ProjectMember | 成员变更不触碰其他聚合 |
| Opportunity | 无 | 赢单事件触发投标/合同创建（异步） |
| Contract | ContractItem, ContractChange, PaymentPlan | 变更单审批通过后再异步影响成本 |
| EngineeringSystem | SystemConfiguration, TechnicalDocument | 系统状态变更同事务 |
| DeviceInstance | 无 | 安装/调试状态变更同事务 |
| EngineeringPoint | PointDeviceBinding | 绑定关系同事务 |
| Task | TaskDependency, Milestone(标记) | WBS 树调整同事务 |
| Budget | CostItem | 预算调整同事务 |
| CommissioningPlan | CommissioningTask, TestCase | 计划编排同事务 |
| QualityInspection | QualityIssue | 问题发现同事务 |
| DocumentMetadata | DocumentVersion | 新版本追加同事务 |
| ArchiveRecord | 无 | 归档状态变更同事务 |

## 6. 状态机

状态在服务端状态机中校验，前端只提交意图（见 [数据完整性](./DATA_INTEGRITY.md)）。以下为各核心实体状态机。

### 6.1 商机 Opportunity

```mermaid
stateDiagram-v2
    [*] --> 新建
    新建 --> 跟进中 : 指派负责人
    跟进中 --> 方案报价 : 提交方案
    方案报价 --> 赢单 : 客户确认
    方案报价 --> 输单 : 客户否决
    跟进中 --> 搁置 : 暂缓
    搁置 --> 跟进中 : 恢复
    赢单 --> [*] : 触发投标或合同创建
    输单 --> [*]
```

### 6.2 投标 Tender

```mermaid
stateDiagram-v2
    [*] --> 编制中
    编制中 --> 已提交 : 递交标书
    已提交 --> 开标中 : 开标
    开标中 --> 中标 : 评标通过
    开标中 --> 未中标 : 评标未过
    开标中 --> 废标 : 无效投标
    中标 --> [*] : 转合同
    未中标 --> [*]
    废标 --> [*]
```

### 6.3 合同 Contract

```mermaid
stateDiagram-v2
    [*] --> 草稿
    草稿 --> 审批中 : 提交审批
    审批中 --> 已生效 : 审批通过
    审批中 --> 草稿 : 驳回
    已生效 --> 履行中 : 开工
    履行中 --> 变更中 : 发起变更
    变更中 --> 履行中 : 变更生效
    履行中 --> 已完工 : 完工确认
    已完工 --> 已结算 : 结算完成
    已结算 --> 已关闭 : 归档关闭
    草稿 --> 已作废 : 作废
    已生效 --> 已作废 : 撤销
```

### 6.4 工程系统 EngineeringSystem

```mermaid
stateDiagram-v2
    [*] --> 设计
    设计 --> 已审核 : 深化设计审核
    已审核 --> 施工中 : 开工
    施工中 --> 调试中 : 设备安装完成
    调试中 --> 已验收 : 调试验收通过
    调试中 --> 施工中 : 调试不通过返工
    已验收 --> 已移交 : 移交运维
    已移交 --> 已停用 : 停用
```

### 6.5 设备实例 DeviceInstance

```mermaid
stateDiagram-v2
    [*] --> 采购中
    采购中 --> 到货 : 到货登记
    到货 --> 入库 : 验收入库
    入库 --> 安装中 : 领用安装
    安装中 --> 已安装 : 安装完成
    已安装 --> 调试中 : 进入调试
    调试中 --> 运行中 : 调试通过
    调试中 --> 已安装 : 调试失败
    运行中 --> 故障 : 报修
    故障 --> 运行中 : 修复
    运行中 --> 报废 : 退役
```

### 6.6 点位 EngineeringPoint

```mermaid
stateDiagram-v2
    [*] --> 设计
    设计 --> 已确认 : 深化确认
    已确认 --> 安装中 : 开始安装
    安装中 --> 已接线 : 接线完成
    已接线 --> 调试中 : 单点调试
    调试中 --> 合格 : 测试通过
    调试中 --> 不合格 : 测试失败
    不合格 --> 调试中 : 整改后复测
    合格 --> 停用 : 停用
```

### 6.7 任务 Task

```mermaid
stateDiagram-v2
    [*] --> 计划
    计划 --> 已派工 : 派工
    已派工 --> 进行中 : 开始
    进行中 --> 暂停 : 暂停
    暂停 --> 进行中 : 恢复
    进行中 --> 已完成 : 完成填报
    已完成 --> 已验收 : 验收通过
    已完成 --> 进行中 : 验收退回
    计划 --> 已取消 : 取消
```

### 6.8 调试任务 CommissioningTask

```mermaid
stateDiagram-v2
    [*] --> 未开始
    未开始 --> 进行中 : 开始调试
    进行中 --> 通过 : 全部用例通过
    进行中 --> 不通过 : 存在失败用例
    不通过 --> 复测中 : 整改后复测
    复测中 --> 通过 : 复测通过
    复测中 --> 不通过 : 复测失败
    通过 --> 已关闭 : 关闭
```

### 6.9 测试执行 TestExecution

```mermaid
stateDiagram-v2
    [*] --> 待执行
    待执行 --> 执行中 : 开始执行
    执行中 --> 通过 : 全部用例通过
    执行中 --> 失败 : 有用例失败
    失败 --> 已复测 : 生成复测记录
    通过 --> [*]
    已复测 --> [*]
```

### 6.10 整改 Rectification

```mermaid
stateDiagram-v2
    [*] --> 待整改
    待整改 --> 整改中 : 责任人接单
    整改中 --> 待复查 : 提交整改
    待复查 --> 已关闭 : 复查通过
    待复查 --> 整改中 : 复查不通过
    待整改 --> 逾期 : 超期
    整改中 --> 逾期 : 超期
    逾期 --> 整改中 : 延期批准
```

### 6.11 资料 DocumentTask / DocumentMetadata

```mermaid
stateDiagram-v2
    [*] --> 草稿
    草稿 --> 待提交 : 编制完成
    待提交 --> 待审核 : 提交
    待审核 --> 已审核 : 审核通过
    待审核 --> 驳回 : 审核驳回
    驳回 --> 草稿 : 重新编制
    已审核 --> 已归档 : 归档
    草稿 --> 作废 : 作废
```

### 6.12 归档 ArchiveRecord

```mermaid
stateDiagram-v2
    [*] --> 待归档
    待归档 --> 已归档 : 归档入库
    已归档 --> 已封存 : 封存
    已封存 --> 销毁申请 : 到期销毁申请
    销毁申请 --> 已销毁 : 审批通过销毁
    销毁申请 --> 已封存 : 审批驳回
```

### 6.13 工作流 WorkflowInstance

```mermaid
stateDiagram-v2
    [*] --> 草稿
    草稿 --> 运行中 : 提交审批
    运行中 --> 已通过 : 全部节点同意
    运行中 --> 已驳回 : 节点驳回
    已驳回 --> 草稿 : 重新提交
    运行中 --> 已撤销 : 发起人撤销
    运行中 --> 已终止 : 管理员终止
```

## 7. 跨模块引用规则

1. **按 ID 引用，不跨表 join**：模块 A 持有模块 B 实体时，仅存 `ref_id`（UUID），不直接 join 或更新 B 的物理表。读取走 B 的显式查询 API 或只读投影。
2. **共享内核例外**：所有业务表都带 `tenant_id` 并允许对 `TENANT` 作基准外键；这是共享内核，不构成跨上下文耦合。
3. **同模块内可建真实外键**：聚合根与其本地子实体之间使用数据库外键保证引用完整。
4. **跨上下文不建级联删除**：禁止 `ON DELETE CASCADE` 跨模块；删除以软删除 + 事件通知为主。
5. **金额与口径字段不跨界写入**：经营口径只由 commercial/contract 写；成本口径只由 cost 写；reporting 只读投影。
6. **事件载荷用 ID + 版本号**：领域事件携带 `entity_id`、`tenant_id`、`version`、`occurred_at`，不携带可变大字段正文，避免数据重复与陈旧读。
7. **筑序数据隔离**：integration 只存引用与同步状态；工程/资料模块需要筑序资料时通过 `ExternalDocumentReference` 的 API 映射读取，不落外部正文。

## 8. 假设与待验证

> 假设：SystemType 目录采用"平台预置 + 租户可扩展"模式；客户可在自己租户内新增系统分类，不影响平台预置项。
> 假设：点位与设备的绑定关系为可选多对多，首期弱电场景允许点位暂无设备。
> 待验证：Equipment（库存态）与 DeviceInstance（现场态）之间的转换是否需要专门的"领用安装单"实体承载审计，视实施反馈决定。
> 待验证：reporting 模块采用同步投影还是异步投影，需结合报表时效要求评估。
> 待验证：跨模块引用是否全部禁用数据库外键；若 DBA 要求强一致，可在受控白名单内放开部分只读外键。

## 9. v0.6.0 已实现：调试验收对象（实际交付）

> 本节为增量登记（已实现(v0.6.0)，以 `backend/app/modules/commissioning/models.py` 与迁移
> `0014_v060_commissioning` 为准）。第 4.5 节的 `COMMISSIONING_PLAN`/`TEST_CASE`/`TEST_EXECUTION`/
> `RETEST_RECORD` 等仍属规划对象，本节不将其改写为已交付。

### 9.1 实体与关系

| 实体（物理表） | 说明 | 与既有对象的关系 |
| --- | --- | --- |
| `CommissioningTask`（`commissioning_tasks`） | 调试任务，可执行单元 | 至少关联一个对象：`system_id`（engineering_systems）、`point_id`（location_points）、`equipment_id`（equipment），可组合；可选关联 `wbs_node_id`、`construction_task_id`、`issue_id`（失败必填），全部为同 project+tenant 复合外键 |
| `CommissioningItem`（`commissioning_items`） | 任务检查项，`(task_id, seq)` 唯一 | 属于 `CommissioningTask`（复合外键 RESTRICT）；`required` 必检项在执行前必须有结果 |
| `CommissioningHistory`（`commissioning_history`） | 执行/状态历史，append-only | 属于 `CommissioningTask`；运行时角色仅 INSERT/SELECT，历史不可改写 |
| `Acceptance`（`acceptances`） | 分项/批次验收记录 | **恰好一个**被验收对象（`system_id`/`point_id`/`equipment_id` 三选一，DB CHECK）；可选 `wbs_node_id`；与调试任务无表内硬外键，经对象与前置条件校验关联 |

`project_issues` 本版新增 `system_id`/`point_id`/`equipment_id` 三列，使质量问题可直接挂到被调试/被验收对象
（写权仍归 issues 模块）。

### 9.2 状态机与关系示意

```mermaid
flowchart LR
    ES[EngineeringSystem] --> CT[CommissioningTask 调试任务]
    LP[LocationPoint 点位] --> CT
    EQ[Equipment 设备] --> CT
    CT --> CI[CommissioningItem 检查项]
    CT --> CH[CommissioningHistory append-only]
    CT -->|result=fail 同事务| PI[ProjectIssue 问题]
    PI --> RT[复测：新建 CommissioningTask，原行不改写]
    CT --> AC[Acceptance 验收 draft→submitted→accepted/rejected]
    AC -->|恰好一个对象| OBJ[system / point / equipment 三选一]
```

- 调试任务状态机：`planned → executed → passed/failed/blocked/cancelled`（服务端裁决，`version` 乐观锁）。
- 验收状态机：`draft → submitted → accepted/rejected`；前置条件在 submit 与 decide 各校验一次；
  提交人不能签署自己的验收（422 `acceptance_self_review_forbidden`）。
- 关键不变量：任务级 FAIL 必须同事务关联问题（DB CHECK）；复测新建任务行，原结论永不覆盖。
- 履约指标（`GET /projects/{id}/compliance`）五类独立输出、无总分，与 `workbench` 项目总体指标口径分离。

## 10. v0.7.0 已实现：设备型号与位置层级（架构视角，实际交付）

> 本节为增量登记（已实现(v0.7.0)，以 `backend/app/modules/equipment/models.py` 与迁移
> `0015_v070_master_data` 为准）。第 4.3 节的 `DeviceModel`/`EquipmentBatch`/`InstallationLocation`
> 战略规划对象仍属规划；本节登记的是实际落地的 `equipment_models` 与 `locations` 两张**项目级**表，
> 不改写既有条目，也不把租户级共享型号目录写成已交付。

### 10.1 所有权与模块归属

| 物理表 | 写权归属模块 | 跨模块读 | 所有权表达 |
| --- | --- | --- | --- |
| `equipment_models` | equipment | workbench/reporting 只读聚合 | `(project_id, tenant_id)` 复合外键 → `projects`；项目级主数据，`code` 项目内唯一 |
| `locations` | equipment | 同上 | `(project_id, tenant_id)` 复合外键 → `projects`；项目级树，`code` 与 `path` 项目内唯一 |

- 两张表**仍属 equipment 模块**，未新建模块，模块依赖图与 `MODULE_BOUNDARIES` 依赖关系不变。
- `equipment.model_id`、`location_points.location_id` 两列的写权同属 equipment 模块（引用列与被引用表
  同模块，不构成跨上下文引用）。
- RLS：两表均 ENABLE+FORCE + `p_<table>_tenant_isolation` 策略 + tenant_id 不可变触发器；
  down 级联为删权限 → 删 FK/索引/列 → drop 表（downgrade 对称）。

### 10.2 复合外键不变量

1. **项目归属复合外键**：`(project_id, tenant_id) → projects(id, tenant_id)`，行必须属于存在且同租户的项目。
2. **型号引用复合外键**：`equipment.model_id` 上 `(model_id, tenant_id) → equipment_models(id, tenant_id)`
   ——同租户**跨项目**引用型号被数据库直接拒绝（与 v0.3.1 起的跨项目引用防线同构）。
3. **位置引用复合外键**：`location_points.location_id` 上 `(location_id, project_id, tenant_id) →
   locations(id, project_id, tenant_id)`，点位只能挂同项目同租户的位置。
4. **位置父节点复合外键**：`(parent_id, project_id, tenant_id) → locations(id, project_id, tenant_id)`
   **ON DELETE RESTRICT**——比 `engineering_systems` 的 `(parent_id, tenant_id)` 更强：跨项目父子在
   DB 层直接不可表达，应用层无需额外防线；有子节点时父行不可物理删除。
5. 两列引用均可空（可选增量链接），既有自由文本列保留，不收紧存量数据。

### 10.3 物化路径不变量（`locations.path`）

- `path` = 父路径 + `/` + 自身 `code`（形如 `B1/F1/R101`），`(tenant_id, project_id, path)` 唯一
  （`uq_locations_proj_path`），子树查询为单条 `LIKE` 前缀，无需递归 CTE。
- **移动不变量**：修改 `parent_id` 时在同一事务内重算**自身与全部后代**的 `path`；移动到自身后代
  → 422 `location_parent_invalid`（应用层校验）；CHECK 禁自环（`parent_id <> id`）兜底。
- 删除不变量：有子节点 → 409 `location_has_children`；被点位引用 → 409 `location_in_use`；
  否则软删除（`deleted_at`），历史点位引用不悬空。
- 与 WBS 正交：位置树是空间维，WBS 是工作分解维，两树独立、互不引用（详见 `docs/DOMAIN_MODEL.md` 第 7 节）。

### 10.4 软删除语义

- 两表均软删除（`deleted_at`），无物理删除业务入口；`code`/`path` 唯一约束为**完整唯一约束**（非
  partial index），软删除行仍占用其 code/path，重建同 code 由服务层转为稳定 409
  （`equipment_model_code_exists` / `location_code_exists`）。
- **引用保护**：型号被 equipment 引用时拒绝删除（409 `equipment_model_in_use`，details 含
  `equipment_count`）；位置有子节点或被点位引用时拒绝删除（409）。归档（status=archived）与删除分离：
  `PATCH` 可 archive/restore，`code` 不可变。
- 型号归档/停用**不级联**影响设备实例与点位；实例保留其 `model_id` 引用，历史可解释。

## v0.9.0 实际领域模型（合同/收款/成本/经营工作台）

> 以上战略基线中 commercial/contract/cost 的部分候选实体仍属规划；以下为 `0017_v090_business` 实际落地的模型，以真实代码为准。

```text
Tenant ── Organization ── Projects
                           ├── ProjectMembership (既有)
                           ├── Contracts (1:N per project)
                           │    ├── ContractVersion (1:N, append-only snapshot)
                           │    ├── ContractChange (1:N, amount_delta, status)
                           │    ├── PaymentPlan (1:N)
                           │    └── PaymentReceipt (1:N, optional → PaymentPlan; active|reversed)
                           └── ProjectCostRecord (1:N, optional Contract)
                                ├── CostCategory (tenant-level)
                                └── CostRecordHistory (append-only)
```

- 合同聚合规则：`current_amount = original_amount + Σ approved change.amount_delta`；审批前变更不影响当前金额；变更审批通过在一个事务中更新当前金额、写版本快照、写审计；版本不可覆盖。
- 收款规则：`received_amount = Σ active receipts`；`outstanding_amount = current_amount - received_amount`；付款计划非取消合计 ≤ 当前合同金额；收款可关联计划，单计划与合同均不得超额；冲销不删除历史。
- 成本规则：`draft → submitted → confirmed → reversed`；确认金额不可覆盖，修改通过冲销/历史追溯；confirmed 与 unconfirmed 分开统计。
- 经营指标：`登记口径毛利 = 当前合同金额 - 累计确认成本`（基础差额，不等同财务净利润）；风险指标全部由真实合同/计划/收款/成本/项目状态计算。
- 详细领域设计见 `docs/releases/v0.9.0/DOMAIN_DESIGN.md`、`docs/architecture/CONTRACT_DOMAIN.md`、`COST_DOMAIN.md`、`WORKBENCH_DOMAIN.md`。
