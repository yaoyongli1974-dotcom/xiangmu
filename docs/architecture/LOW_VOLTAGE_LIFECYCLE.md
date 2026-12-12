# 弱电工程全生命周期阶段模型

> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[垂直业务架构](VERTICAL_BUSINESS_ARCHITECTURE.md) · [系统-设备-点位模型](SYSTEM_DEVICE_POINT_MODEL.md) · [调试与验收](COMMISSIONING_AND_ACCEPTANCE.md) · [项目全生命周期模型](PROJECT_LIFECYCLE.md) · [业务流程目录](BUSINESS_PROCESS_CATALOG.md)

## 1. 文档目的与范围

本文档定义弱电/建筑智能化工程从商机到保修关闭的全生命周期阶段模型，逐阶段给出准入条件、准出条件、输入/活动/输出、责任角色、关键业务实体与阶段状态，并给出含阶段门与回退的 Mermaid 生命周期流程图、弱电特有分支、以及 `ProjectLifecycleEvent` 的业务语义。

本文档描述业务阶段与状态语义，不描述阶段工期，也不承诺任何交付时间。阶段顺序表达依赖与先后关系，不代表日历长度。

范围外事项：房地产/物业、监理、设计院、一般制造业务；大型集团多层级管控、超大型项目集群、海外多语言场景不在首期覆盖范围。

> 假设：弱电项目普遍具备「点多、设备多、系统联动、资料密集」特征，阶段模型需为此强化设备与调试环节。
> 待验证：试点客户实际阶段划分与本文模型的差异。

## 2. 通用约定

- 模块化单体 21 模块、多租户 RLS + `TenantContext` 双重防线、UUIDv4 主键、租户内业务编号、`deleted_at` 软删除、append-only 审计、`version` 乐观锁、Outbox + Celery 异步、JSONB 仅扩展属性，均继承[垂直业务架构](VERTICAL_BUSINESS_ARCHITECTURE.md)第 2 节，本文不再重复。
- 审批统一由 `workflow` 服务端状态机实现；阶段门推进不得由前端状态切换替代。
- 所有阶段推进产生 `ProjectLifecycleEvent`，经 Outbox 异步发布，写入 append-only 审计。
- 阶段状态是 `Project` 对象的单一事实字段；阶段推进只能通过 Service 层完成。
- 工程系统与设备状态机引用[系统-设备-点位模型](SYSTEM_DEVICE_POINT_MODEL.md)，调试状态引用[调试与验收](COMMISSIONING_AND_ACCEPTANCE.md)。

## 3. 阶段模型总览

| 序号 | 阶段 | 状态枚举 | 核心目标 | 主责模块 |
| --- | --- | --- | --- | --- |
| 1 | 商机 | `OPPORTUNITY` | 登记并评估市场线索 | `commercial` |
| 2 | 投标 | `BIDDING` | 组织投标并记录结果 | `commercial` |
| 3 | 合同 | `CONTRACTED` | 签约并锁定合同范围与额 | `contract` |
| 4 | 立项 | `ESTABLISHED` | 中标/签约后正式确立实施项目 | `project` |
| 5 | 深化 | `DETAIL_DESIGN` | 轻量技术管理与文件版本关联 | `engineering` |
| 6 | 采购 | `PROCUREMENT` | 采购订单与设备材料到货 | `procurement` / `inventory` |
| 7 | 施工安装 | `CONSTRUCTION` | 安装、点位施工与进度填报 | `construction` / `equipment` |
| 8 | 调试 | `COMMISSIONING` | 单机/点位/系统/联动测试 | `commissioning` |
| 9 | 整改复测 | `RECTIFICATION` | 问题整改与复测闭环 | `commissioning` / `quality` |
| 10 | 验收 | `ACCEPTANCE` | 竣工与系统设备点位联动验收 | `project` / `commissioning` |
| 11 | 资料归档 | `ARCHIVING` | 资料齐套、筑序编制与归档 | `documents` |
| 12 | 结算交付 | `SETTLEMENT` | 竣工结算、收款对账与移交 | `contract` / `project` |
| 13 | 保修关闭 | `WARRANTY_CLOSED` | 保修期满并关闭项目 | `project` |

终止状态（非主链）：`BID_LOST`（未中标）、`ABANDONED`（弃标/流标/放弃商机）、`BID_ARCHIVED`（投标归档）。这些状态只读归档，保留查询与审计能力。

## 4. 生命周期流程图（含阶段门与回退）

```mermaid
flowchart TD
    S0([起点]) --> G0{阶段门 G0<br/>商机登记完成?}
    G0 -->|通过| S1[1 商机 OPPORTUNITY]
    G0 -->|放弃| X0([终止 ABANDONED])
    S1 --> G1{阶段门 G1<br/>投标授权决策?}
    G1 -->|授权投标| S2[2 投标 BIDDING]
    G1 -->|不投标| X1([终止 ABANDONED])
    S2 --> G2{开标结果门 G2}
    G2 -->|中标| S3[3 合同 CONTRACTED]
    G2 -->|未中标| X2([终止 BID_LOST])
    G2 -->|弃标或流标| X3([终止 ABANDONED])
    S3 --> G3{阶段门 G3<br/>合同生效/立项条件齐备?}
    G3 -->|通过| S4[4 立项 ESTABLISHED]
    G3 -->|回退| S2
    S4 --> G4{阶段门 G4<br/>深化技术文件就绪?}
    G4 -->|通过| S5[5 深化 DETAIL_DESIGN]
    G4 -->|回退| S4
    S5 --> G5{阶段门 G5<br/>采购清单与到货计划确认?}
    G5 -->|通过| S6[6 采购 PROCUREMENT]
    G5 -->|清单变更/回退| S5
    S6 --> G6{阶段门 G6<br/>开工条件齐备?}
    G6 -->|通过| S7[7 施工安装 CONSTRUCTION]
    G6 -->|到货延迟/回退| S6
    S7 --> G7{阶段门 G7<br/>安装完成且点位就绪?}
    G7 -->|通过| S8[8 调试 COMMISSIONING]
    G7 -->|安装缺陷/回退| S7
    S8 --> G8{阶段门 G8<br/>测试结果判定?}
    G8 -->|存在不合格| S9[9 整改复测 RECTIFICATION]
    G8 -->|全部通过| S10[10 验收 ACCEPTANCE]
    S9 --> G9{阶段门 G9<br/>复测通过?}
    G9 -->|通过| S10
    G9 -->|联动失败/回退| S7
    S10 --> G10{阶段门 G10<br/>验收与资料齐套?}
    G10 -->|通过| S11[11 资料归档 ARCHIVING]
    G10 -->|资料补正/回退| S9
    S11 --> G11{阶段门 G11<br/>结算确认与移交完成?}
    G11 -->|通过| S12[12 结算交付 SETTLEMENT]
    G11 -->|争议/回退| S10
    S12 --> G12{阶段门 G12<br/>保修期满?}
    G12 -->|通过| S13[13 保修关闭 WARRANTY_CLOSED]
    G12 -->|保修问题/回退| S9
    S13 --> Z([终点])
```

## 5. 逐阶段定义

### 5.1 商机（OPPORTUNITY）

- **准入**：市场线索登记，具备客户、项目类型、预估范围等基本信息。
- **输入**：客户线索、招标预告、历史客户信息。
- **活动**：登记、跟进、资格评估、价值初判。
- **输出**：`Opportunity` 记录、跟进记录。
- **角色**：商务负责人。
- **实体**：`Opportunity`、`CustomerInfo`。
- **状态**：`NEW/FOLLOWING/WON/LOST/ABANDONED`。
- **准出**：完成资格评估并经授权决策进入投标，或标记放弃。

### 5.2 投标（BIDDING）

- **准入**：商机授权投标。
- **输入**：招标文件、工程量清单、图纸清单。
- **活动**：编制投标、评审、提交、开标记录。
- **输出**：`Bid`、投标文件版本、开标结果。
- **角色**：商务负责人、技术负责人、经营负责人。
- **实体**：`Bid`、`BidVersion`、`BidResult`。
- **状态**：`DRAFT/SUBMITTED/OPENED/WON/LOST`。
- **准出**：中标（进入合同）或未中标/弃标（终止归档）。

### 5.3 合同（CONTRACTED）

- **准入**：中标且具备签约条件。
- **输入**：中标通知、合同条款、范围与报价。
- **活动**：合同起草、审批、签署、合同额录入。
- **输出**：`Contract`、合同附件版本。
- **角色**：商务负责人、经营负责人。
- **实体**：`Contract`、`ContractChange`、`PaymentTerm`。
- **状态**：`DRAFT/ACTIVE/CHANGED/SETTLED/CLOSED`。
- **准出**：合同生效且立项条件齐备（合同额写入 `contract` 口径，不写入 `cost` 实际发生）。

### 5.4 立项（ESTABLISHED）

- **准入**：合同生效或中标成立。
- **输入**：合同/中标快照引用。
- **活动**：创建正式项目、初始化组织、挂载系统目录、初始化 WBS。
- **输出**：`Project`、`ProjectMember`、`WBSNode`。
- **角色**：项目经理、组织管理员。
- **实体**：`Project`、`ProjectMember`、`EngineeringSystem`（初始）。
- **状态**：`ESTABLISHED`。
- **准出**：项目组织与系统目录就绪，可进入深化。

### 5.5 深化（DETAIL_DESIGN）

- **准入**：立项完成、技术文件输入到位。
- **输入**：合同范围、招标清单、设计文件版本。
- **活动**：深化任务、技术核定、文件版本关联、问题跟踪（轻量）。
- **输出**：`DesignTask`、`TechnicalQuery`、`DocumentVersion` 引用。
- **角色**：技术负责人、项目经理、资料员。
- **实体**：`DesignTask`、`TechnicalQuery`、`DocumentVersion`。
- **状态**：`DRAFT/IN_REVIEW/APPROVED/ISSUED`。
- **准出**：深化技术文件就绪、采购清单与到货计划确认。
- **边界**：首期不建 CAD/BIM 系统，只做轻量技术管理与文件版本关联。

### 5.6 采购（PROCUREMENT）

- **准入**：深化清单与到货计划确认。
- **输入**：设备材料清单、供应商信息、采购计划。
- **活动**：采购订单、到货登记、批次检验、入库/领用。
- **输出**：`PurchaseOrder`、`EquipmentBatch`、`Material`。
- **角色**：采购员、材料员。
- **实体**：`PurchaseOrder`、`PurchaseOrderLine`、`EquipmentBatch`、`DeviceInstance`（到货生成）。
- **状态**：订单 `DRAFT/APPROVED/PARTIAL/RECEIVED/CLOSED`；批次 `EXPECTED/ARRIVED/INSPECTED`。
- **准出**：关键设备到货且开工条件齐备。

### 5.7 施工安装（CONSTRUCTION）

- **准入**：开工条件齐备、主要设备到货。
- **输入**：到货批次、施工任务、安装位置、点位设计。
- **活动**：安装记录、点位施工、隐蔽工程、进度填报、现场附件。
- **输出**：`InstallationRecord`、`InstallationLocation`、`EngineeringPoint`、`ConstructionLog`。
- **角色**：施工员、项目经理、材料员。
- **实体**：`DeviceInstance`、`InstallationLocation`、`EngineeringPoint`、`Task`。
- **状态**：实例 `ARRIVED/INSTALLED`；点位 `DESIGN/INSTALLED`；任务 `PLANNED/IN_PROGRESS/DONE`。
- **准出**：安装完成、点位就绪、可进入调试。

### 5.8 调试（COMMISSIONING）

- **准入**：安装完成、点位就绪、测试方案批准。
- **输入**：工程系统、设备实例、点位、测试方案/用例。
- **活动**：单机测试、点位测试、系统功能测试、联动测试。
- **输出**：`CommissioningPlan`、`TestTask`、`TestExecution`、`TestResult`。
- **角色**：调试工程师、技术负责人。
- **实体**：`EngineeringSystem`、`DeviceInstance`、`EngineeringPoint`、`TestCase`、`TestResult`。
- **状态**：任务 `PLANNED/RUNNING/PASS/FAIL/BLOCKED`。
- **准出**：全部测试通过进入验收，存在不合格进入整改复测。

### 5.9 整改复测（RECTIFICATION）

- **准入**：测试判定存在不合格项。
- **输入**：不合格测试结果、问题记录。
- **活动**：问题分派、整改执行、附件上传、复测。
- **输出**：`Rectification`、`Retest`、复测结果。
- **角色**：调试工程师、施工员、质量员、责任人。
- **实体**：`Rectification`、`Retest`、`TestResult`。
- **状态**：问题 `OPEN/RECTIFIED/RETESTED/CLOSED`。
- **准出**：复测通过回到验收主链；联动失败可回退施工安装。

### 5.10 验收（ACCEPTANCE）

- **准入**：调试与复测通过。
- **输入**：调试报告、竣工检查、系统设备点位清单。
- **活动**：竣工条件检查、系统/设备/点位联动验收、资料完整性核验。
- **输出**：`CompletionCheck`、`AcceptanceRecord`。
- **角色**：项目经理、技术负责人、业主/监理（外部确认）。
- **实体**：`CompletionCheck`、`AcceptanceRecord`、`HandoverList`（初稿）。
- **状态**：竣工 `IN_PROGRESS/READY/ACCEPTED`。
- **准出**：验收通过且资料齐套，进入资料归档。

### 5.11 资料归档（ARCHIVING）

- **准入**：验收通过。
- **输入**：业务过程记录、资料任务、竣工资料。
- **活动**：资料任务认领、筑序编制与校验、归档状态同步。
- **输出**：`DocumentTask`、`ArchiveStatus`、`BuildOrderSyncStatus`。
- **角色**：资料员、项目经理。
- **实体**：`DocumentTask`、`DocumentFolder`、`ArchiveStatus`。
- **状态**：任务 `PENDING/COMPILING/SUBMITTED/ARCHIVED`；同步 `PENDING/SYNCED/FAILED/RETRYING`。
- **准出**：资料齐套归档、结算条件具备。

### 5.12 结算交付（SETTLEMENT）

- **准入**：资料归档完成。
- **输入**：合同、变更签证、结算资料。
- **活动**：竣工结算、收款对账、移交清单确认、保修登记。
- **输出**：`Settlement`、`HandoverList`、`Warranty`。
- **角色**：商务负责人、项目经理、业主代表（外部）。
- **实体**：`Settlement`、`HandoverList`、`Warranty`。
- **状态**：结算 `IN_PROGRESS/CONFIRMED/PAID`；保修 `ACTIVE`。
- **准出**：结算确认、移交完成、保修期开始。

### 5.13 保修关闭（WARRANTY_CLOSED）

- **准入**：保修期满且无未结保修问题。
- **输入**：保修记录、保修问题处理记录。
- **活动**：期满检查、问题清零、关闭审批。
- **输出**：项目关闭结论。
- **角色**：项目经理、经营负责人。
- **实体**：`Project`、`Warranty`、`WarrantyIssue`。
- **状态**：`WARRANTY_CLOSED`。
- **准出**：审批通过，项目进入只读归档。

## 6. 弱电特有分支

### 6.1 设备到货延迟

- **触发**：采购订单到货计划与实际到货不符，关键设备延迟。
- **影响**：施工安装阶段无法开工或部分受阻；进度基线偏差。
- **处理**：`procurement` 发出到货延迟事件 → `schedule` 记录偏差预警 → 阶段门 G6 不通过，回退采购阶段；经 Outbox + Celery 触发提醒。
- **状态**：批次 `DELAYED`，任务 `BLOCKED`。

### 6.2 系统联动失败

- **触发**：子系统间联动测试未通过（如门禁与视频联动、消防与广播联动）。
- **影响**：调试无法通过，可能影响多个子系统。
- **处理**：`commissioning` 记录失败测试结果 → 生成整改问题 → 阶段门 G9 联动失败回退施工安装或深化（视根因）；保留测试版本与附件追溯。
- **状态**：测试结果 `FAIL`，问题 `OPEN/RECTIFIED/RETESTED`。

### 6.3 点位变更

- **触发**：深化或施工阶段点位增减、位置调整、点位与设备关联变化。
- **影响**：安装、测试方案、测试用例、资料清单联动变化。
- **处理**：`engineering` 发起点位变更并登记版本 → 领域事件通知 `construction`/`commissioning`/`documents` → 阶段门 G5 或 G7 回退；变更须服务端审批并审计。
- **状态**：点位 `CHANGED`（变更记录），系统设备点位关系版本递增。

## 7. ProjectLifecycleEvent 业务语义

`ProjectLifecycleEvent` 是阶段推进的事实记录，语义约定如下：

```mermaid
flowchart LR
    A[Service 层阶段推进] --> B[写入 Project 阶段状态]
    B --> C[生成 ProjectLifecycleEvent]
    C --> D[append-only 审计]
    C --> E[Outbox 表]
    E -->|Celery 异步投递| F[领域事件消费者]
    F --> G[通知 / 报表 / 资料任务]
```

- **产生时机**：每次阶段状态变更（含回退与终止）由 Service 层在同一事务内写入事件与 Outbox 记录。
- **字段语义**：`event_id`（UUIDv4）、`tenant_id`、`project_id`、`from_stage`、`to_stage`、`trigger`（审批/人工/系统）、`actor_id`、`version`、`occurred_at`、`reason`（回退原因）、`metadata`（JSONB 扩展属性）。
- **不可变**：事件 append-only，不可更新或删除；纠正以新增补偿事件表达。
- **幂等**：消费者按 `event_id` 去重；失败经 Outbox 重试并保留同步状态。
- **版本**：`version` 与 `Project` 乐观锁一致，防止并发阶段推进覆盖。
- **用途**：驱动通知、资料任务生成、多项目看板与经营快照、审计追溯。
- **可见性**：受 `tenant_id` 与 RLS 约束；跨租户不可读。

> 假设：事件消费者可容忍最终一致性，阶段推进以服务端状态为准。
> 待验证：回退事件在报表口径中的处理方式（是否冲销历史快照）。

## 8. 阶段与能力映射

| 阶段 | 对应能力组（见垂直业务架构） | 主要状态字段 |
| --- | --- | --- |
| 商机/投标/合同/立项 | 4.1 经营立项、4.2 合同履约 | `Opportunity.status`、`Bid.status`、`Contract.status`、`Project.stage` |
| 深化 | 4.3 深化设计轻量、4.4 工程系统 | `DesignTask.status`、`EngineeringSystem.status` |
| 采购 | 4.7 采购材料 | `PurchaseOrder.status`、`EquipmentBatch.status` |
| 施工安装 | 4.5 设备全生命周期、4.6 点位、4.9 现场、4.8 计划进度 | `DeviceInstance.status`、`EngineeringPoint.status`、`Task.status` |
| 调试/整改复测 | 4.12 调试联动、4.10 质量 | `TestTask.status`、`Rectification.status` |
| 验收 | 4.14 竣工交付 | `CompletionCheck.status`、`AcceptanceRecord.status` |
| 资料归档 | 4.13 资料 | `DocumentTask.status`、`ArchiveStatus.status` |
| 结算交付/保修关闭 | 4.14 竣工交付、4.15 企业经营 | `Settlement.status`、`Warranty.status`、`Project.stage` |

## 9. 假设与待验证汇总

| 编号 | 类型 | 内容 | 验证路径 |
| --- | --- | --- | --- |
| A-1 | 假设 | 13 阶段模型覆盖首期弱电客户主流程 | 试点客户流程跟班 |
| A-2 | 假设 | 最终一致性满足阶段事件下游消费 | 压测与对账 |
| V-1 | 待验证 | 合同与立项先后顺序在客户中的实际差异 | 商务流程访谈 |
| V-2 | 待验证 | 联动失败回退到深化还是施工的根因判定规则 | 调试工程师访谈 |
| V-3 | 待验证 | 回退事件对经营快照口径的影响 | 财务对接人核对 |
