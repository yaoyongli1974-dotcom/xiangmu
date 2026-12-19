# 业务能力矩阵（BUSINESS_CAPABILITY_MATRIX）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 表格逐项给出：**现状（代码真实）** / **差距** / **v0.11.0 目标归属**。
> 现状标记：✅ 完整｜⚠️ 部分（有限制）｜🟡 仅后端（无前端闭环）｜🧱 仅数据结构｜❌ 缺失

---

## 1. 企业经营

| 能力 | 现状 | 证据 | 差距 | 归属 |
|---|---|---|---|---|
| 项目总数/在建/完工/暂停 | ✅ | `workbench.enterprise_workbench` 统计 `project.status`（active/completed/suspended） | 缺“草稿/归档”口径说明；项目管理 `status` 枚举无 DB CHECK（模型 server_default=draft） | P1-A |
| 合同额合计 | ✅ | `enterprise_workbench` 聚合 `Contract(status=active)` | 只统计 active 合同；未区分“有效合同金额”与“已签原始”；变更通过 `current_amount` 已含 | P1-A |
| 预算总额 | ❌（企业层） | `enterprise_workbench` 未读 `project_budgets` | 需接入 `effective_budget_totals` 批量汇总 | P1-A |
| 承诺成本总额 | ❌（企业层） | 未读 `cost_commitments` | 同上，按项目聚合 `status='active'` | P1-A |
| 实际成本总额 | ⚠️ | `enterprise_workbench` 读 **legacy `project_cost_records`**，非 `cost_entries` | 需改为 v0.10 四区口径（`cost_entries`+legacy 区分） | P1-A（**P0 口径修正**） |
| 已支付金额 | ❌（企业层） | 未读 `supplier_payments`/`payment_reversals` | 需聚合净支付 | P1-A |
| 应付未付金额 | ❌（企业层） | 未读 `accounts_payable` | 需聚合 | P1-A |
| 经营风险分布 | ⚠️ | 7 类即时风险（不持久化） | 需规则化/可持久化/可处理（P1-B）；可先保留即时型轻量风险用于总览 | P1-A/B |
| 成本偏差排行 | ❌ | — | 新接口 `cost-ranking` | P1-A |
| 资金压力排行 | ❌ | — | 新接口 `risk-ranking` / 资金预测汇总 | P1-C |
| 权限范围（只统计有权项目） | ✅（部分） | `accessible_project_ids(..., "business.read")` | 仅持有 `cost.read` 的角色看不到（F-4） | P1-A/RBAC |

## 2. 项目经营

| 能力 | 现状 | 证据 | 差距 | 归属 |
|---|---|---|---|---|
| 合同收入（合同额） | ✅ | `contracts.current_amount`（`/workbench/projects/{id}/business` 返回 `current_contract_amount`） | 平台无“已确认收入”，只有合同额；需明确“登记口径毛利” | P1-A |
| 当前有效合同金额 | ✅ | `contracts.current_amount`（审批变更后更新并写 version） | — | 已有 |
| 预算成本 | ✅ | `four_quadrants.budget_amount`（`effective_budget_totals`） | — | 已有 |
| 承诺成本 | ✅ | `four_quadrants.commitment_amount`/`open_commitment_amount`/`fulfilled_commitment_amount` | — | 已有 |
| 实际成本 | ✅ | `four_quadrants.actual_amount`（`business_actual_amount`+`legacy_manual_actual_amount`） | — | 已有 |
| 已支付成本 | ✅ | `four_quadrants.paid_amount`（净支付） | — | 已有 |
| 应付未付 | ✅ | `four_quadrants.unpaid_amount`、`payable_unpaid_amount` | — | 已有 |
| 预算剩余 | ✅ | `budget_remaining = budget - actual` | 口径需在字典注明（不含承诺） | P1-A/dict |
| 预计完工成本（EAC） | ❌ | — | 需建模型（见 METRIC_DICTIONARY / WBS 文档） | P1-A（或延后） |
| 预计项目毛利/毛利率 | ⚠️ | `registered_gross_margin = current_contract_amount - confirmed_cost`（legacy 成本） | 需改为管理口径“预计毛利 = 合同额 - 预计完工成本”，并区分登记口径 | P1-A（口径修正） |
| 经营风险 | ⚠️ | 即时风险 + 3 条四区风险 | 需预警持久化 | P1-B |
| 成本趋势 | ❌ | — | 新接口 `cost-trend`（按期间聚合 actual） | P1-B |
| 资金计划 | ❌ | — | P1-C | P1-C |

## 3. 成本分析

| 能力 | 现状 | 证据 | 差距 | 归属 |
|---|---|---|---|---|
| 四区总览 | ✅ | `four_quadrants` + `ProjectBusinessWorkspace` | — | 已有 |
| 四区明细（可追溯） | ✅ | `quadrants.detail`（budget/commitment/actual/paid/legacy_manual） | — | 已有 |
| 预算 vs 承诺偏差 | ✅（数据） | `commitment_over_budget`、`by_category`/`by_wbs` 行 | 无专用偏差接口（排行/阈值） | P1-B |
| 预算 vs 实际偏差 | ✅（数据） | `actual_over_budget` | 同上 | P1-B |
| 承诺 vs 实际偏差 | ⚠️ | 可计算（`open_commitment_amount`） | 无接口/无“未履约承诺异常增长”规则 | P1-B |
| 预算消耗比例 / 承诺消耗比例 | ⚠️ | 可计算 | 无接口 | P1-B |
| 实际成本增长趋势 | ❌ | — | 无接口 | P1-B |
| WBS 分项成本偏差 | ⚠️ | `four_quadrants(group_by='wbs')` | 无 `wbs-costs` 专用接口与前端 | P1-E |
| 成本科目偏差 | ⚠️ | `four_quadrants(group_by='category')` | 无接口/前端排行 | P1-B |
| 材料/分包/劳务成本偏差 | 🟡 | 可通过 `cost_entries.source_domain` 追溯；`_run_checks` 有 10 类对账 | 无按来源域的偏差标识/趋势 | P1-B |
| 成本对账 | ✅ | 10 类检查持久化 + `CostReconciliationPage` | — | 已有 |

## 4. 资金计划

| 能力 | 现状 | 证据 | 差距 | 归属 |
|---|---|---|---|---|
| 应付账龄 | ⚠️ | `payables.aging`（5 桶：未到期/1-30/31-60/61-90/90+） | 只按项目；无往来方/成本类型维度；无“已批准未支付/未批准申请”分解 | P1-C |
| 已批准未支付 | ⚠️ | `summary.approved_unpaid_amount`（`approved - paid`） | 无独立接口/明细来源 | P1-C |
| 未批准付款申请 | ⚠️ | `payment_applications(status=submitted/draft)` 可查 | 无聚合接口 | P1-C |
| 到期应付金额 | ⚠️ | `payable_items.due_date` | 无聚合 | P1-C |
| 未来 30/60/90 天资金需求 | ❌ | — | 需预测接口（来源：到期应付 + 已批准未付 + 合同/订单/分包/劳务付款计划 + 预计） | P1-C |
| 按项目/往来方/成本类型统计 | ❌ | — | 需维度聚合 | P1-C |
| 付款计划 vs 实际支付偏差 | ⚠️ | 合同 `payment_plans` 为**应收**（收入侧收款计划，非应付）；应付侧无“付款计划”表 | 需明确“应付侧付款计划”来源（合同/订单/分包/劳务的付款条件未建模为独立计划表）——重大设计决策（见 CASH_PLANNING_DESIGN / ADR） | P1-C |
| 逾期应付预警 | ❌ | — | 预警规则 | P1-B/C |

> **重要区分**：`PaymentPlan`（`contracts` 模块）= 业主/收入侧的**收款计划**（`planned_amount`/`planned_date`）；**应付侧无等价“付款计划”表**——需在 v0.11.0 明确“计划付款”来源与是否新建模型。

## 5. 合同/采购/分包/劳务变更

| 能力 | 现状 | 证据 | 差距 | 归属 |
|---|---|---|---|---|
| 合同变更 | ✅ 后端（版本化） | `contracts.changes` + `review_contract_change`（改 `current_amount`、写 `contract_versions`） | 无独立变更分析页/接口 | P1-D |
| 采购订单变更 | ✅ 后端 + 🟡 无前端 | `purchase_order_changes` + `review` 调 `adjust_commitment` | 缺前端变更页；缺 `effective_at` | P1-D / P2#8 |
| 分包合同变更 | ✅ 后端 + 🟡 无前端 | `subcontract_changes` + `adjust_commitment` | 同上 | P1-D / P2#8 |
| 劳务合同变更 | ✅ 后端 + 🟡 无前端 | `labor_contract_changes` + `adjust_commitment` | 同上 | P1-D / P2#8 |
| 材料调整 | ✅ 后端 + 🟡 无前端 | `material_adjustments`（库存调整） | 无独立页（`MaterialsPage` 未含） | P2#8 |
| 预算调整 | ✅ 版本化 | `project_budget_adjustments` | — | 已有 |
| 变更对承诺成本影响 | ✅（采购/分包/劳务） | `adjust_commitment` | 无统一“变更影响”视图 | P1-D |
| 变更对实际成本影响 | ⚠️ | 变更只调承诺；实际由结算产生 | 需说明：变更→承诺→实际（结算）链路 | P1-D |
| 变更对付款计划影响 | ❌ | 合同变更只校验 `planned <= new_amount`；采购/分包/劳务无付款计划模型 | 需设计 | P1-D/C |
| 统一变更分析模型 | ❌ | — | 新模型/接口 | P1-D |

## 6. WBS 进度成本

| 能力 | 现状 | 证据 | 差距 | 归属 |
|---|---|---|---|---|
| WBS 树 | ✅ | `wbs_nodes` + 服务 | — | 已有 |
| 工程量（计划/批准/完成） | ✅ | `quantity_items`（`planned/approved/completed_quantity`）+ 进度申报确认 | 与成本未联动 | P1-E |
| 施工任务/进度 | ✅ | `project_tasks.progress`（0-100）、计划/实际起止 | 与 WBS/工程量仅有 `task_quantity_links` | P1-E |
| 预算按 WBS | ✅（数据） | `project_budget_items.wbs_node_id` + `four_quadrants(group_by='wbs')` | 无专用接口 | P1-E |
| 承诺按 WBS | ✅（数据） | `cost_commitments.wbs_node_id` | 同上 | P1-E |
| 实际成本按 WBS | ✅（数据） | `cost_entries.wbs_node_id` | 同上 | P1-E |
| 工程量完成率 | ⚠️ | `completed/approved` 可算 | 无接口 | P1-E |
| 成本消耗率 | ⚠️ | `actual/budget` 可算 | 无接口 | P1-E |
| 进度偏差/成本偏差 | ❌ | — | 需模型（见 WBS 文档） | P1-E |
| 无 WBS 历史成本口径 | ⚠️ | `wbs_node_id IS NULL` 归“未分配” | 需明确展示与归类 | P1-E/dict |

---

## 7. 已实现能力清单（v0.10.0 真实可用，v0.11.0 不重复建设）

- 项目/成员/权限与 RLS；审计；幂等；并发锁顺序。
- WBS + 工程量 + 进度确认；施工任务；工程系统；调试验收；质量整改。
- 合同（收入侧）+ 版本 + 变更 + 收款计划 + 收款 + 冲销。
- 概算预算（版本/调整/审批/生效版本）+ 往来方主数据。
- 采购需求/订单/变更/验收/退货；分包合同/变更/计量/结算；材料主数据/仓库/流水/入库/领用/退库/调整；劳务班组/合同/变更/工作量/计量/结算。
- 统一应付款、付款申请、审批（禁自审）、支付登记（幂等）、冲销、账龄、往来汇总。
- **成本四区**（预算/承诺/实际/已支付）+ 成本对账（10 类）+ 来源追溯。
- 项目经营分析（四区）页面 + 企业经营工作台（**但指标口径基于旧数据，见 F-1**）。

## 8. 部分实现能力清单

- 企业经营工作台（未接 v0.10 四区，F-1）。
- 项目经营摘要两套并存（`/workbench/projects/{id}/business` 与 `/projects/{id}/business-summary`）口径不一。
- 应付账龄（仅项目维度 5 桶）。
- 变更后端完整但缺前端（采购/分包/劳务变更、材料调整、劳务计量单）。
- WBS 成本汇总有数据但缺联合接口/进度联动。
- 权限码前后端不一致（F-4）。

## 9. 缺失能力清单

- 企业经营驾驶舱（预算/承诺/实际/已付/应付未付 接入 + 排行）。
- 项目经营驾驶舱专用接口（overview/profit-forecast/cost-trend/cost-variance）。
- 成本偏差分析与预警（持久化规则/实例/状态机/处理）。
- 资金计划（30/60/90 天预测、维度聚合、资金压力）。
- 统一变更影响分析模型与接口。
- WBS 进度成本联动接口。
- 经营预测（预计完工成本/预计毛利 管理口径）。
