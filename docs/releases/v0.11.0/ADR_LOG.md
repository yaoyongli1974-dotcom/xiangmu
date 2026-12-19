# 架构决策记录（ADR_LOG — v0.11.0）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 每条：编号 / 状态 / 上下文 / 决策 / 备选与否决理由 / 影响。
> 历史决策见 `docs/adr/ADR_LOG.md`（战略基线）；本文件仅记录 v0.11.0 相关决策。

---

## ADR-001 经营指标统一服务（单一计算来源）

- **状态**：接受（方案）
- **上下文**：现有 `workbench.enterprise_workbench` 用旧数据（F-1）、`cost.quadrants.four_quadrants` 已算四区、`workbench.cost_summary` 复用四区；存在多口径/双接口（F-5）。
- **决策**：复用 `cost.quadrants` + `budget.service.effective_budget_totals` 为**唯一基础计算**；新增只读聚合层（`workbench/metrics.py` 或等价）做企业级批量聚合（amounts via SQL GROUP BY），项目级直接复用 `four_quadrants`。所有新 API（overview/ranking/trend/variance/forecast/wbs/change-impacts/cash-planning）都调用该层，**禁止在 Router 重写公式**。
- **备选与否决**：新建独立“指标数据仓库/预聚合表”——过早，数据量未达需求；在 Router 分别计算——口径漂移。
- **影响**：workbench/cost 模块；一次批量聚合改造 `/workbench/enterprise`（F-1）；指标字典成为口径契约。

## ADR-002 预计完工成本（EAC）默认采用“承诺法”

- **状态**：接受（默认），进度法列为可选
- **上下文**：数据有 `actual`、`open_commitment`、工程量进度（弱电项目进度录入不一定完整）。任务书要求不虚构数据。
- **决策**：默认 `EAC = actual_amount + open_commitment_amount`（并取 `max(EAC, actual_amount)`）；若项目有可信进度且数据完整，可另给 `eac_progress = actual / progress_rate`（仅当 `progress_rate>0` 且 `data_completeness` 足够），在响应中 `basis` 标注采用的方法并返回 `assumptions`。
- **预计毛利** = `current_contract_amount - EAC`（管理预测口径），标注**非会计利润**。
- **备选与否决**：仅用 `actual / 完成率`——进度数据缺失时不可用/失真；直接用 `current_contract_amount - actual`（登记口径）作为“毛利”——会高估（忽略未履约承诺），故保留为 `registered_gross_margin` 单独字段，不作为预计毛利。
- **影响**：`METRIC_DICTIONARY`、`API_DESIGN` profit-forecast；前端口径提示。

## ADR-003 资金预测不新建“应付付款计划表”

- **状态**：接受
- **上下文**：F-6 平台无应付侧付款计划（`payment_plans` 是收入侧收款计划）；时间/人力有限；任务书要求先复用、禁止合并口径表。
- **决策**：v0.11.0 **不新建** `payable_payment_plans`；资金预测以“实际应付（`payable_items` `due_date`）+ 已批准未付（决定落桶加速）+ 未履约承诺（`open_commitment_amount` 按参数化节奏分摊，`basis=forecast_payment`）”构建；输出 `basis`/`assumption`。**同一笔应付款只计一次**（已批准仅提前落桶，不重复加金额）。
- **备选与否决**：新建应付付款计划表——需要新业务录入与迁移，超出 v0.11.0 规模；把计划付款/实际应付/审批/支付合并一张表——任务书明令禁止。
- **影响**：`CASH_PLANNING_DESIGN`、`METRIC_DICTIONARY`、`API_DESIGN`；后续如需要精确付款计划再做（P2/后续）。

## ADR-004 计划进度数据来源待定（建议工程量计划为主）

- **状态**：待裁定（默认建议：以工程量计划/批准量为主；任务计划日期为备选）
- **上下文**：`quantity_items` 有 planned/approved/completed；`project_tasks` 有 progress 与计划/实际日期；`quantity_progress_entries` 有确认时间戳。无统一“计划进度”字段。
- **决策建议**：默认 `计划进度 = planned_quantity / total_planned_quantity`（或按期计划）；实际进度 = `completed_quantity / approved_quantity`；缺失即返回 null。若业务坚持任务计划日期法，则取 `project_tasks.planned_start_at/planned_end_at` 与今天比较。**需负责人确认**后固化。
- **影响**：`WBS_PROGRESS_COST_LINKAGE`、预警 `COST_BURN_EXCEEDS_PROGRESS` 的启用；未确认前该规则默认**不启用**（或仅在进度可信时启用）。

## ADR-005 新增权限最小集（3 项）

- **状态**：接受（建议）
- **上下文**：任务书候选 6 项权限；需满足“查看/处理分离、资金预测/付款分离、企业经营仅统计有权项目、不因 business.read 获得明细权限”。
- **决策**：新增 `business.alert.read`、`business.alert.manage`、`business.cashflow.read`（111→114）。`business.dashboard.read` 用现有 `business.read`；`business.forecast.read`/`business.analysis.export` 暂不新增（预测并入 `business.read`；导出若做再加 `business.analysis.export`）。角色：`tenant_owner`/`tenant_admin` 自动全量（`_all()`），`project_manager` 增补三项；`viewer/member/quality_inspector` 不自动加。
- **备选与否决**：一次性新增 6 项——权限碎片化、角色配置复杂；不加 alert/cashflow 分离——违反任务书分离要求。
- **影响**：`tenancy/catalog.py`、迁移 0022、`RBAC_MATRIX.md`（更新为 114）、前端 `hasPermission`。

## ADR-006 前端以现有页面扩展 + tab，不新增多个顶级路由

- **状态**：接受（建议）
- **上下文**：任务书列出候选页面（`/enterprise-dashboard`、`/projects/:id/business-dashboard`、`cost-variance`、`cost-alerts`、`cash-planning`、`wbs-cost-analysis`、`business-forecast`）；但要求“优先扩展现有页面，不重复建设四区/对账，不为页面数量增加路由”。
- **决策**：扩展 `/enterprise-workbench`（企业经营驾驶舱）与 `/projects/:id/business`（项目经营工作区 + tabs：总览/成本偏差/成本预警/资金计划/WBS 成本/变更影响/预测）；旧 `/projects/:id/cost/reconciliation` 保留。深链采用 query `?tab=`。
- **备选与否决**：每个候选各建顶级路由——重复入口与导航膨胀，与原则冲突。
- **影响**：`FRONTEND_PAGE_PLAN`、路由、权限门禁。

## ADR-007 预警表最小集（3 张）与状态机

- **状态**：接受
- **上下文**：任务书候选 5 张表（rules/instances/events/assignments/actions）；要求禁止为形式完整一次建全。
- **决策**：仅建 `business_alert_rules`、`business_alert_instances`、`business_alert_events`；`assignments`/`actions` 合并进实例字段与 events。状态机：`OPEN→ASSIGNED→ESCALATED→RESOLVED→RECOVERED→CLOSED`（合法流转校验）；去重指纹 + 活跃部分唯一索引；规则可配置但无 UI 编辑器。
- **备选与否决**：建 5 张——过度设计；只做即时计算不持久化——无法满足处理/审计/去重。
- **影响**：迁移 0021、`COST_VARIANCE_AND_ALERT_DESIGN`、`DATABASE_CHANGE_PLAN`。

## ADR-008 变更影响查询时聚合，不建统一变更表；补 `effective_at`

- **状态**：接受（建议）
- **决策**：统一变更影响通过查询时聚合四域变更 + 快照 + 承诺历史；不新建统一表（除非性能证明必要）。为采购/分包/劳务变更补 `effective_at`（迁移 0023）+ 回填 `reviewed_at`，对齐合同域；预算影响只读对比，不写预算。
- **备选与否决**：新建 `change_impact` 冗余表——数据同步成本高、易漂移；不补 `effective_at`——统一生效时间口径缺失（用 `reviewed_at` 近似并在响应标注）。
- **影响**：迁移 0023、`CONTRACT_CHANGE_IMPACT_DESIGN`、变更审批函数。

## ADR-009 WBS 成本进度：复用四区 + 递归聚合，标识未分配

- **状态**：接受（可裁剪）
- **决策**：WBS 成本汇总复用 `four_quadrants(group_by='wbs')` 的维度能力 + 工程量/任务；递归 CTE 或内存树聚合；`wbs_node_id IS NULL` 显式“未分配”；归档 WBS 保留历史成本可追溯（不重映射）。不做进度→收入、不做工程量↔材料换算。
- **影响**：`WBS_PROGRESS_COST_LINKAGE`、API `wbs-costs`、前端 WBS tab。

## ADR-010 P2 历史处置：不做扩展类，优先补已存在后端的变更前端；字段命名兼容处理

- **状态**：接受
- **决策**：工资/银行/总账/资金池/招投标/多仓等 P3 不做；P2#8 变更前端（已存在后端）纳入 v0.11.0；P2#6 `applied_amount` 以“新增语义明确字段 + 旧字段 deprecated”兼容（不破坏契约），时间不足则文档注明；P2#7 部分批准先业务评审，本版不做。
- **影响**：`P2_DISPOSITION_MATRIX`、`VERSION_SCOPE`。
