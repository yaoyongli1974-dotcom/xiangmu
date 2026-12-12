# 项目全生命周期模型

> 基线说明：本文件为上一轮通用生命周期留存文档。首期弱电智能化项目的权威阶段模型以 [LOW_VOLTAGE_LIFECYCLE.md](LOW_VOLTAGE_LIFECYCLE.md) 为准；本文件仅作过程参考，不作为首期开发依据。

> 状态：草稿（待评审） | 版本：v1.0 | 日期：2026-12-12
> 所属阶段：第1阶段（业务蓝图与架构基线） | 负责人：产品战略专项
> 关联文档：[业务能力地图](BUSINESS_CAPABILITY_MAP.md)、[业务流程目录](BUSINESS_PROCESS_CATALOG.md)

## 1. 文档目的与范围

本文档定义单个项目从市场机会到保修关闭的全生命周期阶段模型，逐阶段给出输入、活动、输出、角色、关键实体、准入准出条件与状态，并给出阶段门与回退分支、投标转正式项目的状态转换、跨阶段数据继承关系，以及生命周期事件 `ProjectLifecycleEvent` 的业务语义。

本文档描述业务阶段与状态语义，不描述阶段工期，也不承诺任何交付时间。阶段顺序表达依赖与先后关系（投标转立项的转换机制见第 6 节），不代表日历长度。

范围外事项：大型集团多层级管控、超大型项目集群、海外多语言场景不在 MVP 覆盖范围。

## 2. 通用约定

- 技术栈与模块化单体约束、模块集合、多租户 RLS + `TenantContext` 双重防线、UUIDv4 主键、租户内业务编号、`deleted_at` 软删除、append-only 审计、`version` 乐观锁、Outbox + Celery 异步、JSONB 仅作扩展属性，均继承[业务能力地图](BUSINESS_CAPABILITY_MAP.md)第 2 节，本文不再重复。
- 审批统一由 `workflow` 服务端状态机实现，阶段门推进不得由前端状态切换替代。
- 所有阶段推进产生 `ProjectLifecycleEvent`，经 Outbox 异步发布，写入 append-only 审计。
- 阶段状态是项目对象的单一事实字段，阶段推进只能通过服务端 Service 层完成。

## 3. 阶段模型总览

| 序号 | 阶段 | 状态枚举 | 核心目标 | 主责模块 |
| --- | --- | --- | --- | --- |
| 1 | 机会 | `OPPORTUNITY` | 登记并评估市场线索 | `project` |
| 2 | 投标 | `BIDDING` | 组织投标并记录结果 | `project` |
| 3 | 立项 | `ESTABLISHED` | 中标后正式确立实施项目并完成转换 | `project` |
| 4 | 启动 | `KICKOFF` | 明确组织、授权与交底 | `project` / `organization` |
| 5 | 计划 | `PLANNING` | 建立阶段、WBS、任务与进度基线 | `schedule` |
| 6 | 施工 | `CONSTRUCTION` | 现场执行与进度填报 | `construction` / `schedule` |
| 7 | 质量安全 | `QUALITY_SAFETY` | 质量安全检查与整改闭环 | `quality` / `safety` |
| 8 | 竣工 | `COMPLETION` | 竣工条件检查与验收 | `project` |
| 9 | 结算 | `SETTLEMENT` | 竣工结算与收款对账 | `contract` |
| 10 | 归档 | `ARCHIVED` | 资料齐套归档 | `documents` |
| 11 | 保修关闭 | `WARRANTY_CLOSED` | 保修期满并关闭项目 | `project` |

终止状态（非主链）：`BID_LOST`（未中标）、`ABANDONED`（弃标/流标/放弃机会）、`BID_ARCHIVED`（投标归档）。「假设」：未中标项目归档后不再进入实施主链，但保留查询与审计能力。

## 4. 生命周期流程图（含阶段门与回退分支）

```mermaid
flowchart TD
    S0([起点]) --> G0{阶段门 G0<br/>机会登记完成?}
    G0 -->|通过| S1[阶段1 机会 OPPORTUNITY]
    G0 -->|放弃| X0([终止 ABANDONED])
    S1 --> G1{阶段门 G1<br/>投标授权决策?}
    G1 -->|授权投标| S2[阶段2 投标 BIDDING]
    G1 -->|不投标| X1([终止 ABANDONED])
    S2 --> G2{开标结果门 G2}
    G2 -->|中标| S3[阶段3 立项 ESTABLISHED]
    G2 -->|未中标| X2([终止 BID_LOST])
    G2 -->|弃标或流标| X3([终止 ABANDONED])
    S3 --> G3{阶段门 G3<br/>启动条件齐备?}
    G3 -->|通过| S4[阶段4 启动 KICKOFF]
    G3 -->|不通过/回退| S1
    S4 --> G4{阶段门 G4<br/>计划基线已确认?}
    G4 -->|通过| S5[阶段5 计划 PLANNING]
    G4 -->|不通过/回退| S4
    S5 --> G5{阶段门 G5<br/>开工条件齐备?}
    G5 -->|通过| S6[阶段6 施工 CONSTRUCTION]
    G5 -->|不通过/回退| S5
    S6 --> G6{阶段门 G6<br/>质量安全受控?}
    G6 -->|通过| S7[阶段7 质量安全 QUALITY_SAFETY]
    G6 -->|重大隐患/回退| S6
    S7 --> G7{阶段门 G7<br/>竣工条件齐备?}
    G7 -->|通过| S8[阶段8 竣工 COMPLETION]
    G7 -->|整改/回退| S6
    S8 --> G8{阶段门 G8<br/>竣工结算确认?}
    G8 -->|通过| S9[阶段9 结算 SETTLEMENT]
    G8 -->|争议/回退| S7
    S9 --> G9{阶段门 G9<br/>资料归档齐套?}
    G9 -->|通过| S10[阶段10 归档 ARCHIVED]
    G9 -->|资料补正/回退| S7
    S10 --> G10{阶段门 G10<br/>保修期满?}
    G10 -->|通过| S11[阶段11 保修关闭 WARRANTY_CLOSED]
    G10 -->|保修问题/回退| S7
    S11 --> Z([终点])
```

阶段门一旦未通过，必须通过显式回退分支回到相应阶段并留下回退原因，不允许静默跳过。

## 5. 投标转正式项目的状态转换图

```mermaid
stateDiagram-v2
    [*] --> 机会登记
    机会登记 --> 投标中: 授权投标并提交
    投标中 --> 已中标: 开标中标
    投标中 --> 未中标: 开标未中标
    投标中 --> 弃标: 主动放弃
    投标中 --> 流标: 招标方流标
    已中标 --> 立项审批中: 发起立项申请
    立项审批中 --> 正式实施项目: 审批通过并服务端执行转换
    立项审批中 --> 投标中: 审批驳回,补充后可重提
    未中标 --> 投标归档: 归档并记原因
    弃标 --> 投标归档: 记录弃标原因
    流标 --> 投标归档: 记录流标原因
    正式实施项目 --> [*]
    投标归档 --> [*]
```

转换约束：来源投标项目唯一且未被转换过；建设单位已确定；业务编号已分配；转换由服务端 Service 层执行，复制字段并写入转换记录与来源引用。

## 6. 各阶段详细说明

### 6.1 阶段1：机会（OPPORTUNITY）

- **输入**：市场线索、建设单位信息、预估规模与专业类型、来源渠道。
- **活动**：机会登记、初筛评估、指定经营负责人。
- **输出**：机会记录与初步评估结论。
- **角色**：经营负责人、企业管理员。
- **关键实体**：`Opportunity`、`CustomerRef`（建设单位引用）。
- **准入条件**：租户有效、登记人具备经营权限。
- **准出条件**：机会信息完整（建设单位、规模、负责人非空）。
- **状态**：`OPPORTUNITY`；放弃则转 `ABANDONED`。
- **产出事件**：`OpportunityCreated`、`OpportunityAbandoned`（如放弃）。

### 6.2 阶段2：投标（BIDDING）

- **输入**：机会记录、招标文件要点、投标授权结论。
- **活动**：投标信息登记、报价构成登记、保证金与开标结果登记。
- **输出**：投标记录与开标结果。
- **角色**：经营负责人、投标负责人、审批人。
- **关键实体**：`ProjectBid`、`BidApproval`（投标评审实例）。
- **准入条件**：阶段门 G1 通过（投标授权审批通过）。
- **准出条件**：开标结果已登记（中标/未中标/弃标/流标）。
- **状态**：`BIDDING` → 中标 `BID_WON` / 未中标 `BID_LOST` / 弃标流标 `ABANDONED`。
- **产出事件**：`BidSubmitted`、`BidWon`、`BidLost`、`BidAbandoned`。

### 6.3 阶段3：立项（ESTABLISHED）

- **输入**：中标的投标记录、建设单位、报价构成、组织预分配。
- **活动**：发起立项审批；审批通过后由服务端执行投标转正式项目转换，分配业务编号，复制来源信息。
- **输出**：正式实施项目对象与转换记录。
- **角色**：企业负责人、经营负责人、项目经理（预分配）、审批人。
- **关键实体**：`Project`、`ConversionRecord`（转换记录）、`ProjectEstimation`（立项审批实例）。
- **准入条件**：阶段门 G2 结果为中标；来源投标项目唯一未转换；建设单位已确定。
- **准出条件**：立项审批通过且转换成功，业务编号已生成。
- **状态**：`ESTABLISHED`。
- **产出事件**：`ProjectEstablished`、`BidConvertedToProject`。

### 6.4 阶段4：启动（KICKOFF）

- **输入**：正式项目对象、组织与授权草案。
- **活动**：任命项目经理、分配成员、配置项目级授权、召开启动会并记录交底。
- **输出**：项目组织、授权范围、交底记录。
- **角色**：企业管理员、项目经理、成员、交底参与人。
- **关键实体**：`ProjectMember`、`ProjectAuthorization`、`ProjectKickoff`。
- **准入条件**：阶段门 G3 通过（项目编号与建设单位齐备）。
- **准出条件**：项目经理已任命、核心成员已分配、交底记录已归档。
- **状态**：`KICKOFF`。
- **产出事件**：`ProjectKickoffCompleted`、`MemberAssigned`、`AuthorizationConfigured`。

### 6.5 阶段5：计划（PLANNING）

- **输入**：项目范围、合同工期要求（如已签合同）、交底记录。
- **活动**：划分阶段、建立 WBS、定义任务与依赖、设置里程碑、确认进度基线。
- **输出**：阶段/WBS/任务结构与已确认的进度基线。
- **角色**：项目经理、计划员、技术负责人。
- **关键实体**：`Phase`、`WbsNode`、`Task`、`TaskDependency`、`Milestone`、`ProgressBaseline`。
- **准入条件**：阶段门 G4 前置（启动完成）。
- **准出条件**：基线经审批确认；依赖图无环；里程碑已定义。
- **状态**：`PLANNING`（基线确认后推进至可开工）。
- **产出事件**：`PlanBaselined`、`MilestoneDefined`。

### 6.6 阶段6：施工（CONSTRUCTION）

- **输入**：进度基线、任务分派、现场资源。
- **活动**：任务分派、施工日志与现场记录、进度填报与审核、材料领用、偏差与延期预警。
- **输出**：已审核实际进度、现场记录、成本归集数据。
- **角色**：项目经理、施工员、班组长、材料员、审核人。
- **关键实体**：`Task`、`Assignment`、`ProgressReport`、`ProgressActual`、`SiteLog`、`SiteRecord`、`Deviation`、`Alert`。
- **准入条件**：阶段门 G5 通过（开工条件齐备）。
- **准出条件**：合同范围内任务完成、现场记录齐备、进度填报审核通过。
- **状态**：`CONSTRUCTION`。
- **产出事件**：`ConstructionStarted`、`ProgressReported`、`ProgressApproved`、`DeviationDetected`。

### 6.7 阶段7：质量安全（QUALITY_SAFETY）

- **输入**：施工产出、质量检查计划、安全隐患清单。
- **活动**：质量检查与整改复查、安全巡查与隐患闭环、责任记录留痕。
- **输出**：合格判定、隐患关闭记录、责任记录。
- **角色**：质量员、安全员、技术负责人、项目经理、整改责任人。
- **关键实体**：`QualityInspection`、`Rectification`、`ReInspection`、`Hazard`、`SafetyEducation`、`ResponsibilityRecord`。
- **准入条件**：施工已产生可检查对象。
- **准出条件**：不合格项复查合格、重大隐患关闭。
- **状态**：`QUALITY_SAFETY`。
- **产出事件**：`QualityInspectionPassed`、`HazardClosed`、`NonConformityRaised`。
- **说明**：该阶段的专业状态流转不得用普通任务替代；回退至施工阶段表示需返工或停工整改。

### 6.8 阶段8：竣工（COMPLETION）

- **输入**：质量合格记录、隐患关闭记录、资料齐套状态、合同履约情况。
- **活动**：竣工条件检查、验收申请与审批、验收记录。
- **输出**：验收结论。
- **角色**：项目经理、建设单位代表、资料员、审批人。
- **关键实体**：`CompletionCheck`、`AcceptanceRecord`。
- **准入条件**：阶段门 G7 通过（竣工条件齐备）。
- **准出条件**：验收通过并记录完整。
- **状态**：`COMPLETION`。
- **产出事件**：`CompletionGatePassed`、`AcceptanceRecorded`。

### 6.9 阶段9：结算（SETTLEMENT）

- **输入**：验收结论、合同台账、变更签证索赔、结算与收款记录。
- **活动**：竣工结算编制与确认、应收对账、收款登记。
- **输出**：最终已结算金额与已收款金额视图。
- **角色**：成本员、合同管理员、财务对接人、审批人。
- **关键实体**：`FinalSettlement`、`ContractChange`、`Receipt`、`Receivable`。
- **准入条件**：阶段门 G8 前置（验收通过）。
- **准出条件**：竣工结算确认，应收与到账对账完成。
- **状态**：`SETTLEMENT`。
- **产出事件**：`SettlementConfirmed`、`ReceiptRecorded`。
- **约束**：沿用合同管理四金额口径，不改写原始合同金额字段。

### 6.10 阶段10：归档（ARCHIVED）

- **输入**：施工过程资料、质量安全记录、验收与结算资料、筑序同步结果。
- **活动**：资料齐套性检查、资料任务状态更新、归档登记。
- **输出**：归档记录与归档状态。
- **角色**：资料员、项目经理、集成管理员。
- **关键实体**：`ArchiveRecord`、`DocumentTask`、`BuildOrderSync`。
- **准入条件**：阶段门 G9 前置（资料齐套、同步成功且人工确认）。
- **准出条件**：归档状态置为已归档。
- **状态**：`ARCHIVED`。
- **产出事件**：`ArchiveCompleted`、`DocumentSyncSucceeded`。
- **约束**：平台拥有归档状态与业务标识，筑序拥有模板与生成文档内容；同步失败不得推进归档。

### 6.11 阶段11：保修关闭（WARRANTY_CLOSED）

- **输入**：归档记录、保修期约定、保修问题记录（如有）。
- **活动**：保修期跟踪、保修问题处理、期满关闭审批。
- **输出**：项目关闭状态。
- **角色**：项目经理、企业管理员、审批人。
- **关键实体**：`WarrantyRecord`、`ProjectClosure`。
- **准入条件**：阶段门 G10 通过（保修期满且无未关闭保修问题）。
- **准出条件**：关闭审批通过。
- **状态**：`WARRANTY_CLOSED`。
- **产出事件**：`WarrantyStarted`、`WarrantyClosed`、`ProjectClosed`。
- **说明**：保修期计算规则「待验证」，按合同约定的保修条款确定。

## 7. 跨阶段数据继承关系表

| 源阶段 | 继承数据 | 目标阶段 | 继承方式 | 约束 |
| --- | --- | --- | --- | --- |
| 机会 | 建设单位、预估规模、专业类型 | 投标 | 直接引用 | 不复制建设单位主数据 |
| 投标 | 投标范围、报价构成、组织预分配 | 立项 | 转换复制 | 写入 `ConversionRecord`，保留来源引用 |
| 立项 | 项目编号、合同范围、建设单位 | 启动 | 直接引用 | 项目编号不可变更 |
| 启动 | 项目组织、授权范围、交底结论 | 计划 | 直接引用 | 授权只收窄不放大 |
| 计划 | 阶段/WBS/任务/基线 | 施工 | 直接引用 | 基线只读，调整生成新版本 |
| 施工 | 现场记录、实际进度 | 质量安全 | 引用为证据 | 不复制现场记录内容 |
| 施工 | 任务与工程量 | 成本资金 | 汇总归集 | 经 Service 层写入 `cost` |
| 质量安全 | 合格判定、隐患关闭 | 竣工 | 汇总为条件 | 未关闭不得通过阶段门 G7 |
| 计划与施工 | 进度基线与实际 | 竣工 | 汇总为条件 | 仅读取已审核实际 |
| 竣工 | 验收结论 | 结算 | 直接引用 | 验收与结算分离不互替 |
| 投标与立项 | 合同台账、变更签证索赔 | 结算 | 直接引用 | 四金额口径一致 |
| 施工与质量安全 | 过程记录 | 归档 | 引用生成资料任务 | 通过稳定业务标识关联筑序 |
| 结算与归档 | 结算与资料 | 保修关闭 | 直接引用 | 归档状态为前置 |

继承通则：跨阶段只通过显式 Service 接口或领域事件传递，禁止下游阶段直接改写上游阶段的表；所有继承关系可经业务编号追溯。

## 8. ProjectLifecycleEvent 业务语义

`ProjectLifecycleEvent` 是项目阶段变化的领域事件，采用 append-only 存储，经 Outbox + Celery 异步分发，供 `notification`、`reporting`、`audit`、`integration` 等模块订阅。

| 事件类型 | 业务语义 | 触发时机 | 主要订阅方 |
| --- | --- | --- | --- |
| `OpportunityCreated` | 新机会已登记 | 阶段1准入完成 | `reporting`、`audit` |
| `OpportunityAbandoned` | 机会放弃 | 阶段1终止 | `audit` |
| `BidSubmitted` | 投标已提交 | 阶段2投标授权通过 | `workflow`、`audit` |
| `BidWon` | 开标中标 | 阶段2结果登记 | `notification`、`reporting` |
| `BidLost` | 开标未中标 | 阶段2结果登记 | `reporting`、`audit` |
| `BidAbandoned` | 弃标或流标 | 阶段2终止 | `audit` |
| `ProjectEstablished` | 立项审批通过 | 阶段3准出 | `notification`、`reporting` |
| `BidConvertedToProject` | 投标转换为正式项目完成 | 阶段3转换动作完成 | `audit`、`integration` |
| `MemberAssigned` | 成员已分配 | 阶段4授权变更 | `notification`、`identity` |
| `ProjectKickoffCompleted` | 启动交底完成 | 阶段4准出 | `audit` |
| `PlanBaselined` | 进度基线已确认 | 阶段5准出 | `schedule`、`reporting` |
| `ConstructionStarted` | 项目进入施工 | 阶段6准入 | `notification` |
| `ProgressApproved` | 进度填报审核通过 | 阶段6填报审核 | `reporting`、`cost` |
| `DeviationDetected` | 检测到进度偏差 | 偏差超阈值 | `notification` |
| `QualityInspectionPassed` | 质量检查判定合格 | 阶段7复查通过 | `reporting` |
| `NonConformityRaised` | 出现不合格项 | 阶段7检查不合格 | `notification` |
| `HazardClosed` | 安全隐患关闭 | 阶段7整改复查 | `audit` |
| `CompletionGatePassed` | 竣工条件检查通过 | 阶段8准入 | `notification` |
| `AcceptanceRecorded` | 验收记录完成 | 阶段8准出 | `audit` |
| `SettlementConfirmed` | 竣工结算确认 | 阶段9准出 | `reporting`、`notification` |
| `DocumentSyncSucceeded` | 筑序同步成功 | 归档前同步回执 | `audit`、`notification` |
| `ArchiveCompleted` | 资料归档完成 | 阶段10准出 | `audit`、`reporting` |
| `WarrantyClosed` | 保修期满关闭 | 阶段11准出 | `reporting`、`audit` |
| `LifecycleStageChanged` | 通用阶段变化 | 任一阶段推进 | `reporting`、`audit` |
| `LifecycleStageRolledBack` | 阶段回退 | 阶段门未通过 | `audit`、`notification` |

事件载荷基本要素：`event_id`（UUIDv4）、`tenant_id`、`project_id`、`business_key`（业务编号）、`event_type`、`from_stage`、`to_stage`、`occurred_at`、`actor_id`、`reason`（回退/终止时必填）。载荷只含标识与语义，不复制业务对象全文。

## 9. 回退与例外管理

- 每次回退必须指定目标阶段与原因，经审批后执行，并发布 `LifecycleStageRolledBack`。
- 回退不删除既有数据，已确认的基线、结算与归档记录仅可被新增版本或冲销记录修正。
- 阶段门未通过不得静默推进；例外放行必须走审批流并留痕。
- 终止状态（未中标、弃标、放弃机会）项目只读，保留查询与审计能力。

## 10. 假设与待验证清单

- 「假设」：未中标项目归档后不进入实施主链，仅保留查询与审计。
- 「假设」：阶段7（质量安全）为施工期并行阶段，不要求施工阶段完全结束后才进入。
- 「待验证」：保修期起算点（验收日或交付日）与期限需按合同模板确认。
- 「待验证」：阶段门 G3/G5 的具体检查项清单需结合代表客户管理制度定稿。
- 「待验证」：`ProjectLifecycleEvent` 的订阅方清单需在集成设计阶段与筑序同步方案一并确认。
