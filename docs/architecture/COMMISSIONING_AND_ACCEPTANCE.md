# 调试与验收专业模块

> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[垂直业务架构](VERTICAL_BUSINESS_ARCHITECTURE.md) · [弱电工程全生命周期](LOW_VOLTAGE_LIFECYCLE.md) · [系统-设备-点位模型](SYSTEM_DEVICE_POINT_MODEL.md) · [业务能力地图](BUSINESS_CAPABILITY_MAP.md) · [筑序集成验收](../roadmap/ACCEPTANCE_CRITERIA.md)

## 0. v0.6.0 实际交付范围（2026-12-16 校准）

- **已交付**：调试任务 + 检查项（`commissioning_tasks`/`commissioning_items`）与执行结果
  （`planned→passed/failed/blocked/cancelled`，append-only `commissioning_history`）；
- **已交付**：FAIL 同事务关联质量问题（DB CHECK `commissioning_failure_requires_issue`）；
- **已交付**：复测 = 新建任务行（原结论永不覆盖）；问题整改/复检仍走 `issues` 模块既有闭环；
- **已交付**：分项验收（`acceptances`：`draft→submitted→accepted/rejected`，恰好一个对象，
  前置条件 submit/decide 各校验一次，提交人不能自签）；
- **已交付**：履约汇总 `GET /projects/{id}/compliance`（五类指标独立输出、无总分）；
  迁移 `0014_v060_commissioning`、权限 59 → 64、后端 297 passed。
- **未交付（仍属本文档规划，不得写成已交付）**：调试计划 `CommissioningPlan`、测试方案 `TestScheme`/
  用例模板、调试报告 `CommissioningReport`、竣工检查/移交 `HandoverList`、保修 `Warranty`、
  workflow 服务端审批、Outbox + Celery 异步链路。
- **已知限制**：project-scope 内建角色权限不进入权限判定（GAP-060-001，本版受控绕过，
  使用 tenant-scope 自定义角色），目标 v0.7.0；设备型号主数据（GAP-060-002）、
  位置层级结构化（GAP-060-003）同步延后。

## 1. 文档目的与范围

本文档定义弱电/建筑智能化工程中调试与验收专业模块的能力对象、链路与状态机、竣工与联动验收、资料完整性、移交与保修，以及与质量整改、资料任务和筑序的关系，并给出测试用例模板与验收证据要求。

本文档是业务与数据语义基线，不描述物理实现，不承诺工期。调试对象（工程系统、设备实例、点位）的定义见[系统-设备-点位模型](SYSTEM_DEVICE_POINT_MODEL.md)；阶段语义见[弱电工程全生命周期](LOW_VOLTAGE_LIFECYCLE.md)。

> 假设：弱电项目调试以「单机→点位→系统功能→联动」递进测试为主。
> 待验证：试点客户调试表格与验收证据的实际格式要求。

## 2. 通用约定

- 模块化单体 21 模块；本模块主责 `commissioning`，协作 `engineering`/`equipment`/`quality`/`documents`/`construction`/`project`/`integration`。
- 多租户共享库 + 共享 schema + `tenant_id` + PostgreSQL RLS + `TenantContext` 双重防线；禁止前端隐藏充当权限控制。
- 主键 UUIDv4；业务编号租户内序列；软删除 `deleted_at`；审计 append-only；`version` 乐观锁；异步 Outbox + Celery；JSONB 仅扩展属性。
- 调试审批与验收由 `workflow` 服务端状态机完成；测试结果由调试工程师录入，不得由前端直接改状态。
- 所有测试执行支持附件、责任人、版本追溯；纠正以新增记录与补偿事件表达，不修改历史。

## 3. 能力对象总览

| 对象 | 说明 | 主责模块 |
| --- | --- | --- |
| `CommissioningPlan` | 调试计划，定义范围、批次、日历模板 | `commissioning` |
| `TestTask` | 调试任务，分派到执行人 | `commissioning` |
| `TestScheme` | 测试方案，定义测试类型与判定标准 | `commissioning` |
| `TestCase` | 测试用例，绑定工程系统/设备/点位 | `commissioning` |
| `TestExecution` | 测试执行记录，一次执行一条 | `commissioning` |
| `TestResult` | 测试结果，含判定与附件 | `commissioning` |
| `Rectification` | 问题整改（不合格项） | `commissioning` / `quality` |
| `Retest` | 复测记录 | `commissioning` |
| `CommissioningReport` | 调试报告 | `commissioning` |
| `CommissioningAcceptance` | 调试验收记录 | `commissioning` / `project` |
| `CompletionCheck` | 竣工检查 | `project` |
| `HandoverList` | 移交清单 | `project` |
| `Warranty` | 保修登记与保修问题 | `project` |

## 4. 测试类型定义

调试测试按递进层次分为四类，逐层缩小范围、逐层提高联动复杂度：

- **单机测试（STANDALONE）**：单台设备通电、自检、基本功能，执行对象为 `DeviceInstance`。
- **点位测试（POINT）**：单个点位的信号/回路/地址测试，执行对象为 `EngineeringPoint`，可关联设备。
- **系统功能测试（SYSTEM）**：单个工程系统的功能验证，执行对象为 `EngineeringSystem` 及其设备/点位集合。
- **联动测试（LINKAGE）**：跨系统联动逻辑验证（如门禁与视频、消防与广播、报警与照明），执行对象为多个 `EngineeringSystem`。

### 4.1 联动测试场景（来源引用）

依据公开行业事实（来源：Wikipedia, "Building automation", https://en.wikipedia.org/wiki/Building_automation ，信息日期 2026-12-12），BAS/BMS 可集中控制 HVAC、电气、照明、遮阳、门禁与安防，并可与火灾报警、电梯联动，例如烟雾报警时关闭风阀、启动排烟、电梯返回首层。此类跨系统联动作为 `LINKAGE` 测试用例的设计依据，用例需明确：

- 联动触发条件与触发源（如烟雾报警信号）。
- 被联动对象集合（如 HVAC 风阀、排烟风机、电梯）。
- 期望动作与判定标准（如风阀关闭、排烟启动、电梯归首）。
- 失败判定、回退与责任人（见第 9 节）。

> 说明：平台不声明任何具体厂商的设备支持情况；联动用例以客户实际系统配置为准。

> 待验证：客户现有调试表格是否包含本文未覆盖的测试类型（如性能测试、冗余切换测试）。

## 5. 调试链路

```mermaid
flowchart TD
    CP[CommissioningPlan 调试计划] --> TT[TestTask 调试任务]
    TS[TestScheme 测试方案] --> TC[TestCase 测试用例]
    TT --> TC
    ES[EngineeringSystem 工程系统] --> TC
    DI[DeviceInstance 设备实例] --> TC
    EP[EngineeringPoint 点位] --> TC
    TC --> TE[TestExecution 测试执行]
    TE --> TR[TestResult 测试结果]
    TR -->|通过| CR[CommissioningReport 调试报告]
    TR -->|不合格| RC[Rectification 问题整改]
    RC --> RT[Retest 复测]
    RT -->|通过| CR
    RT -->|仍不合格| RC
    CR --> CA[CommissioningAcceptance 调试验收]
    CA --> CC[CompletionCheck 竣工检查]
    CC --> HA[HandoverList 移交清单]
    HA --> WA[Warranty 保修]
```

链路语义：系统→设备→点位→测试用例→测试执行→结果→整改→复测→验收；调试报告汇总测试结果，调试验收驱动竣工检查与移交。

## 6. 状态机

### 6.1 调试任务与测试结果状态机

```mermaid
stateDiagram-v2
    [*] --> PLANNED: 计划生成
    PLANNED --> RUNNING: 开始执行
    RUNNING --> PASS: 结果通过
    RUNNING --> FAIL: 结果不合格
    FAIL --> RECTIFYING: 生成整改
    RECTIFYING --> RETESTING: 整改完成
    RETESTING --> PASS: 复测通过
    RETESTING --> FAIL: 复测未通过
    PASS --> ACCEPTED: 调试验收
    ACCEPTED --> [*]
```

任务状态枚举 `PLANNED/RUNNING/PASS/FAIL/BLOCKED`；结果判定 `PASS/FAIL/BLOCKED`；整改状态 `OPEN/ASSIGNED/RECTIFIED/RETESTED/CLOSED`。

### 6.2 调试验收状态机

`DRAFT/IN_PROGRESS/READY/ACCEPTED/REJECTED`；验收驳回（`REJECTED`）回退到整改复测，保留所有测试与整改记录。

## 7. 测试用例模板

每个 `TestCase` 至少包含以下字段（核心关系字段不用 JSONB，扩展项放 `metadata`）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | UUIDv4 | 主键 |
| `tenant_id` | UUIDv4 | 租户标识 |
| `scheme_id` | UUIDv4 | 所属测试方案 |
| `case_code` | 文本 | 租户内唯一用例编号 |
| `test_type` | 枚举 | `STANDALONE/POINT/SYSTEM/LINKAGE` |
| `target_type` | 枚举 | `SYSTEM/DEVICE/POINT/LINKAGE_SET` |
| `target_refs` | 关联 | 执行对象稳定标识集合 |
| `precondition` | 文本 | 前置条件 |
| `steps` | 文本 | 操作步骤 |
| `expected` | 文本 | 预期结果 |
| `criteria` | 文本 | 判定标准 |
| `owner_id` | UUIDv4 | 责任人 |
| `version` | 整数 | 乐观锁与版本追溯 |
| `metadata` | JSONB | 扩展属性 |

唯一约束：`(tenant_id, case_code)` 唯一；`(tenant_id, scheme_id, version)` 唯一（同方案同版本用例不重复编号）。

### 7.1 点位与联动用例设计依据（来源引用）

依据公开行业事实（来源见第 4.1 节），用例设计需区分点位信号类型与联动对象：

- **模拟量点位**（温度、湿度、压力，常见 4–20mA、0–10V）：用例记录量程、单位与判定阈值，执行时保留仪表读数。
- **数字量点位**（门磁、电流开关、干接点、脉冲）：用例记录通断状态或脉冲计数，关注动作正确性。
- **联动用例**：以多系统稳定标识为 `target_refs`，明确触发源、被联动对象与期望动作；跨系统联动（如火灾报警联动 HVAC/排烟/电梯归首）作为独立 `LINKAGE` 用例。
- 平台不声明具体厂商支持情况；协议与信号口径以客户系统配置为准。

## 8. 测试执行与结果追溯

- 一次 `TestExecution` 对应一个用例的一次执行，记录 `executor_id`、`executed_at`、`version_ref`（用例版本）、`attachments`（附件引用）、`result`。
- `TestResult` 记录判定、判定人、判定时间与附件；不合格结果自动生成 `Rectification` 问题（经 Outbox 异步，幂等）。
- 整改必须登记责任人、整改说明、附件与完成时间；复测引用原测试结果并生成新的 `TestExecution`。
- 执行/结果/整改/复测全链路 append-only 审计；纠正以新增记录表达，不修改历史。
- 附件存于对象存储，平台持业务对象与引用；调试报告引用测试结果版本，保证报告可追溯到具体执行。

### 8.1 报警日志与责任追溯（来源引用）

依据公开行业事实（来源见第 4.1 节），报警日志出于保险与责任认定需要记录「谁、何时、如何」处置。该要求作为调试与验收记录及追溯设计依据，映射为以下字段/机制：

- **谁（who）**：`executor_id`、判定人、整改责任人、验收人，均记录稳定用户标识。
- **何时（when）**：`executed_at`、判定时间、整改完成时间、验收时间，使用服务端时间。
- **如何（how）**：测试步骤、读数/状态、处置动作、附件证据、结论与判定标准。
- **不可篡改**：上述记录 append-only 审计，纠正以新增记录表达，满足保险与责任追溯对历史完整性的要求。
- **可检索**：调试报告与验收记录引用执行/结果版本，可按系统、设备、点位与报警事件回溯。

## 9. 问题整改与质量联动

- 调试不合格问题由 `commissioning` 生成 `Rectification`，可同步到 `quality` 形成质量问题（通过显式接口或领域事件，不跨模块直接改表）。
- 质量整改（`quality` 的 `QualityIssue`/`Rectification`）与调试整改保持独立标识但通过 `source_ref` 互相关联，避免双份主数据。
- 整改验收由责任人提交、调试工程师或质量员验证；服务端状态机控制关闭，逾期由 Outbox + Celery 提醒。
- 联动失败类问题可能回退施工安装或深化阶段（见[弱电工程全生命周期](LOW_VOLTAGE_LIFECYCLE.md)第 6 节）。

## 10. 竣工检查与联动验收

### 10.1 竣工检查（CompletionCheck）

- **输入**：调试报告、测试结果、整改闭环记录、设备/点位台账。
- **活动**：竣工条件逐项检查、缺陷清单、检查结论。
- **输出**：`CompletionCheck` 记录、缺陷清单。
- **状态**：`IN_PROGRESS/READY/ACCEPTED/REJECTED`。
- **准出**：全部必检项通过，进入系统设备点位联动验收。

### 10.2 系统设备点位联动验收

- 以工程系统为验收单元，核验其下设备实例、点位与联动逻辑的完整性。
- 验收项关联测试用例与测试结果，按 `SystemType` 配置的验收模板生成清单（目录可配置，不写死）。
- 验收记录 `AcceptanceRecord` 引用系统/设备/点位稳定标识，支持业主/监理外部确认（外部身份通过集成适配，平台不自建业主账号体系）。
- 验收不通过回退整改复测，保留验收历史。

### 10.3 资料完整性

- 调试验收触发 `documents` 资料任务生成（如调试报告、测试记录、验收单），任务与系统工程系统稳定标识关联。
- 平台持有资料任务与归档状态；筑序通过公开版本化 API 承担模板、专业表格编制、规则校验与文档生成。
- 资料完整性检查基于资料任务完成状态与归档状态；未齐套不得进入移交。
- 同步失败经 Outbox 异步重试，保留同步状态（`BuildOrderSyncStatus`）。

## 11. 移交清单与保修

- **移交清单（HandoverList）**：列明移交的工程系统、设备实例（含序列号与设备编码）、点位、调试与验收资料、备品备件；确认后锁定，变更须审批。
- **保修（Warranty）**：记录保修起止、范围、责任人与保修问题（`WarrantyIssue`）；保修问题复用整改链路但独立编号。
- 保修期满且无未结问题，进入保修关闭（见[弱电工程全生命周期](LOW_VOLTAGE_LIFECYCLE.md)第 5.13 节）。
- 移交与保修信息回写项目阶段 `ProjectLifecycleEvent`，驱动经营口径中的交付完成状态。

## 12. 验收证据要求

验收必须留存可追溯证据，最低要求如下：

| 证据类型 | 要求 |
| --- | --- |
| 测试执行记录 | 每个用例至少一条执行记录，含执行人、时间、用例版本 |
| 测试结果附件 | 通过/不合格均需附件（截图、仪表读数、签字单扫描件） |
| 整改证据 | 问题描述、责任人、整改说明、前后对比附件、复测结果 |
| 调试报告 | 汇总测试结果与整改闭环，引用版本，可追溯到执行 |
| 验收记录 | 系统设备点位联动核验清单、验收人（含外部确认）、结论 |
| 资料完整性 | 资料任务完成状态、归档状态、筑序同步状态（如启用） |
| 移交清单 | 系统/设备/点位清单、资料清单、双方确认 |
| 报警处置日志 | 记录 who（责任人）/when（时间）/how（处置动作），支持保险与责任追溯（见第 8.1 节） |
| 审计链 | 上述对象全部 append-only 审计，不可篡改 |

> 说明：具体表格格式与签章要求以客户合规与筑序模板为准，平台只保证业务对象与证据引用完整。报警处置日志的 who/when/how 要求依据公开行业事实，来源见第 4.1 节。

## 13. 权限与角色

- 调试工程师：创建执行、录入结果、上传附件、提交调试报告。
- 技术负责人：审批测试方案与调试报告、确认联动验收。
- 质量员：验证质量类整改关闭。
- 项目经理：确认竣工检查、移交清单、保修关闭；调试验收由 `workflow` 服务端审批。
- 业主/监理：通过集成适配提供外部确认，不直接持有平台账号（假设，见第 14 节）。
- 所有权限服务端授权，前端只做呈现。

## 14. 假设与待验证汇总

| 编号 | 类型 | 内容 | 验证路径 |
| --- | --- | --- | --- |
| A-1 | 假设 | 四类测试覆盖首期弱电调试场景 | 试点客户调试表格对照 |
| A-2 | 假设 | 业主/监理确认通过集成适配即可 | 客户外部协作访谈 |
| V-1 | 待验证 | 调试报告与验收单的合规格式 | 客户资料员访谈 |
| V-2 | 待验证 | 筑序 API 冻结时间与验收资料同步范围 | 与筑序团队对齐 |
| V-3 | 待验证 | 联动测试回退根因判定规则 | 调试工程师访谈 |
