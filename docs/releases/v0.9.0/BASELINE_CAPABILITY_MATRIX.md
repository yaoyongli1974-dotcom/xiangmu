# v0.9.0 产品能力现状矩阵（基线：v0.8.1）

- 核查基线：`edd4610b4a6cf4a971c88b827a87fb2ac10bb6ca`（v0.8.0）+ v0.8.1 前置门禁提交 `bda5158`
- 核查方法：逐一检查后端路由、ORM 模型、Alembic 迁移、前端页面/API 调用、测试；不以规划文档作为已实现证据。
- 状态定义：**已实现**＝后端持久化+API+前端真实调用+测试；**部分实现**＝有后端与页面但范围有限/缺少关键闭环；**未实现**＝无真实代码；**仅有设计**＝仅文档规划；**已废弃**＝不再规划。

| # | 能力 | 状态 | 真实代码证据 | 缺口说明 |
| --- | --- | --- | --- | --- |
| 1 | 企业与组织 | 已实现 | `modules/organization`、`tenancy`、`roles`、`TenantsPage/OrganizationsPage`、RLS + 权限目录 | 组织层级/成员/角色完整；无多公司集团合并报表 |
| 2 | 项目 | 已实现 | `modules/project`、`ProjectsPage`、状态流转/归档/历史 | 合同等经营信息在 v0.9 关联 |
| 3 | 项目成员 | 已实现 | `projects/{id}/members`、项目角色授权、`project_access`/`project_access_by_row` | — |
| 4 | 项目任务 | 已实现 | `modules/tasks`、任务状态机、提交/审核/退回、任务历史、`ProjectExecutionTab` | 无通用 BPM 引擎 |
| 5 | 进度与里程碑 | 已实现 | `modules/project` milestones、WBS/工程量进度 `wbs`、`quantity`、里程碑 API | 无自动关键路径/挣值分析 |
| 6 | 质量问题 | 已实现 | `modules/issues`、问题状态机/指派/整改/复验/验收/重开、`ProjectQualityTab` | — |
| 7 | 整改 | 已实现 | 问题整改流程（ rectify/start、rectification 提交/审核、accept/reopen） | — |
| 8 | 调试与验收 | 已实现 | `modules/commissioning`、调试任务/执行/取消、验收记录提交与决定、`ProjectCommissioningTab` | 无电子签章 |
| 9 | 工程文档 | 已实现 | `modules/documents`、`attachments`、`gc`、对象存储/本地存储、对账、v0.8.1 服务端搜索+游标分页、`DocumentCenterPage` | 无全文内容检索/OCR |
| 10 | 工作台 | 部分实现→v0.9 增强 | 原 `workbench` 仅项目执行汇总与个人工作台；v0.8.1 修复权限范围；v0.9 新增企业经营工作台 `/workbench/enterprise`、项目经营接口 | v0.9 提供合同/收款/成本真实数据汇总与风险 |
| 11 | 合同 | 未实现→v0.9 实现 | 原有 `projects.contract_amount` 仅项目字段；v0.9 新增 `modules/contracts`、`contracts` 表与迁移 0017 | 本轮仅施工企业项目合同及变更/付款计划/收款；不含招投标/结算 |
| 12 | 合同变更 | 未实现→v0.9 实现 | v0.9 `contract_changes`、提交/审核状态机、金额生效、版本快照 | 审核为基础串行状态机，不含可配置审批流 |
| 13 | 付款计划 | 未实现→v0.9 实现 | v0.9 `payment_plans`、计划总额约束、逾期按日期+未收金额派生 | 不含发票/税务 |
| 14 | 成本 | 未实现→v0.9 基础实现 | v0.9 `modules/cost`、成本分类、成本记录、确认/冲销与历史 | 仅手工登记与确认成本；无采购/库存/财务总账/工资 |
| 15 | 经营分析 | 未实现→v0.9 基础实现 | v0.9 企业经营工作台汇总与风险计算、`/workbench/projects/{id}/business` | 无自助 BI、无财务利润口径 |
| 16 | 业务审批 | 部分实现 | 各领域状态机内审核（任务/问题/调试验收/合同/变更/成本确认），记录提交人/审核人/时间/意见 | 无通用可配置 BPM 引擎（明确不在本轮范围） |
| 17 | 消息通知 | 未实现 | 无通知模块/API | 不在 v0.9 强制范围 |
| 18 | 数据导出 | 未实现 | 无导出 API/页面 | 不在 v0.9 强制范围 |
| 19 | 工程系统/设备/点位/施工记录 | 已实现 | `modules/engineering`、`equipment`、`quantity` | — |
| 20 | 文件/附件/GC/存储恢复 | 已实现 | `documents`、`attachments`、`gc`、存储对账；v0.8.1 临时文件租户隔离 + 租约 | 已验收，v0.9 复用不重建 |
| 21 | 审计 | 已实现 | `modules/audit` append-only 事件；v0.9 合同/收款/成本写审计 | — |
| 22 | 筑序 BuildOrder 集成 | 仅有设计（延后） | 无代码；仅架构文档 | 不在 v0.9 实施，不复制代码/合并库 |

## 说明

- 规划文档中的 commercial、safety、procurement、inventory、workflow、reporting、integration、settlement、发票、税务、劳务、银行流水自动对账等仍是规划，未列入 v0.9 交付。
- v0.9 新增能力以迁移 `0017_v090_business` 与本轮测试为准。
- 记账口径声明：`登记口径毛利 = 当前合同金额 - 累计确认成本`，不等于财务会计利润。
