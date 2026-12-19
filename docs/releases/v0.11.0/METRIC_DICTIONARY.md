# 经营指标字典（METRIC_DICTIONARY）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 约定：
> - 所有金额为 **CNY、不含税**（当前数据模型无税率字段，采购/合同金额为登记含税与否由业务录入决定，平台不做税拆分）；金额保留 2 位小数（`q2`），数量 4 位（`q4`）。
> - 本文**区分「登记/经营口径」与「法定财务口径」**：平台不产生会计凭证/总账，所有“利润/毛利”均为**管理预测口径**，不等同财务会计利润。
> - 所有指标必须可追溯至来源单据（见每项“来源追溯”）。
> - 时间口径：除注明外为“截至统计时点的累计值”；带 `date_from/date_to` 的接口仅对 `ActualCost`（`cost_entries.occurred_at`）按 `occurred_at ∈ [date_from, date_to]` 过滤，**预算/承诺/已支付/应付为全量累计**（当前实现，v0.11.0 设计需明确并保持或统一）。
> - 权限：企业级指标按 `accessible_project_ids(principal, "business.read")` 收敛（租户管理员 = 全部）；项目级按项目授权。

---

## 0. 四区基础量（Single Source of Truth）

实施时**唯一计算入口**建议为统一服务（复用 `cost/quadrants.py` + `budget/service.effective_budget_totals`；企业级做批量聚合，见 ADR-001），不得在各 Router 重写公式。

| 指标 | 代码/公式 | 数据来源 | 口径/边界 |
|---|---|---|---|
| 预算成本 `budget_amount` | Σ 有效预算版本明细 `amount` | `project_budgets.effective_version_id → project_budget_items`（`budget.service.effective_budget_totals`） | 取**当前唯一生效版本**；无生效版本记 0；按 `cost_category`/`wbs_node` 维度可选过滤 |
| 承诺成本 `commitment_amount` | Σ `commitment_amount` WHERE `status='active'` | `cost_commitments` | 仅 active；取消/关闭不计（历史在 `cost_commitment_history`） |
| 已履约承诺 `fulfilled_commitment_amount` | Σ `fulfilled_amount` WHERE `status='active'` | `cost_commitments` | — |
| 未履约承诺 `open_commitment_amount` | `commitment_amount - fulfilled_commitment_amount` | 同上 | 不等于应付款；不等于实际成本 |
| 待审批承诺 `pending_commitment_amount` | Σ 提交待审的采购订单 `order_amount` + 分包 `contract_amount` + 劳务 `contract_amount`（`status='submitted'`） | `purchase_orders`/`subcontracts`/`labor_contracts` | **不创建 CostCommitment**，仅展示“尚未生效的拟承诺” |
| 实际成本（业务）`business_actual_amount` | Σ(`entry_type='actual'` 记正，冲销记负) `cost_entries.amount` | `cost_entries`（来源：材料领用、分包结算、劳务结算） | `occurred_at` 过滤生效；冲销为负向分录（`reverses_entry_id`） |
| 历史手工实际成本 `legacy_manual_actual_amount` | Σ `project_cost_records.amount` WHERE `status='confirmed'` | `project_cost_records`（v0.9 手工成本） | 仅 confirmed；与业务实际并存，对账 `LEGACY_COST_OVERLAP` 检查重叠 |
| 实际成本（合计）`actual_amount` | `business_actual_amount + legacy_manual_actual_amount` | 同上 | **项目实际成本 = 业务实际 + 历史手工**；采购入库/库存余额**不计**入实际成本 |
| 已支付（净）`paid_amount` | Σ `supplier_payments.(amount - reversed_amount)` | `supplier_payments` | 净支付（扣除有效冲销）；**不等于实际成本** |
| 冲销金额 `reversal_amount` | Σ 有效 `payment_reversals` | `payment_reversals` | — |
| 应付总额 `payable_total_amount` | Σ `payable_items.amount` WHERE 父应付/明细未取消 | `accounts_payable` + `payable_items` | — |
| 应付未付 `unpaid_amount`（= `payable_unpaid_amount`） | `payable_total_amount - paid_amount` | 同上 + `supplier_payments` | 应付≠实际成本；未履约承诺≠应付 |
| 待申请占用 `applied_payment_amount` | Σ(`payable_items.amount - payable_items.paid_amount`) 未取消 | `payable_items` | ⚠️ 当前 `summary.applied_amount` 语义即“未付应付余额”，命名待统一（P2） |
| 已批准付款额 `approved_payment_amount` | Σ `payment_application_items.approved_amount` WHERE `payment_applications.status='approved'` | `payment_applications(_items)` | — |
| 已批准未支付 `approved_unpaid_amount` | `max(approved_payment_amount - paid_amount, 0)` | 同上 | 申请/审批≠已支付 |
| 预算剩余 `budget_remaining` | `budget_amount - actual_amount` | 预算 + 实际 | ⚠️ **不含承诺**；需在页面口径注明；v0.11.0 可另行提供 `budget_remaining_vs_commitment = budget - commitment` |
| 预算偏差 | `budget_amount - commitment_amount`（承诺偏差）；`budget_amount - actual_amount`（实际偏差） | 预算 + 承诺/实际 | 正值=节余，负值=超支 |
| 预算消耗比例 | `actual_amount / budget_amount`（预算>0） | 预算 + 实际 | 分母为 0 时不计算 |
| 承诺消耗比例 | `commitment_amount / budget_amount` | 预算 + 承诺 | 同上 |
| 超预算标志 | `commitment_over_budget = commitment_amount > budget_amount`；`actual_over_budget = actual_amount > budget_amount` | 同上 | 现有布尔字段 |

---

## 1. 企业经营驾驶舱指标

| 指标 | 定义 / 公式 | 来源 | 权限 | 已知限制 |
|---|---|---|---|---|
| 项目总数 | count(项目 WHERE 可见范围 AND `deleted_at IS NULL`) | `projects` | `business.read` 范围 | — |
| 在建/完工/暂停项目 | 按 `projects.status` ∈ active/completed/suspended 计数 | `projects` | 同上 | `projects.status` 无 DB 枚举约束；需统一状态字典（draft/active/suspended/completed/cancelled/archived 等以实际服务为准） |
| 项目合同额 | Σ `contracts.current_amount` WHERE `status='active'` | `contracts` | 同上 | 仅 active；`original_amount` 与 `current_amount` 均可得 |
| 项目预算总额 | Σ `budget_amount`（按项目） | `project_budgets`+`items` | 同上 | — |
| 承诺成本总额 | Σ `commitment_amount`（按项目） | `cost_commitments` | 同上 | — |
| 实际成本总额 | Σ `actual_amount`（按项目） | `cost_entries` + `project_cost_records` | 同上 | **修正 F-1：当前 `/workbench/enterprise` 仅用 legacy `project_cost_records`** |
| 已支付金额 | Σ `paid_amount` | `supplier_payments` | 同上 | — |
| 应付未付金额 | Σ `unpaid_amount` | `accounts_payable` + `supplier_payments` | 同上 | — |
| 项目经营风险分布 | 按风险等级/类型计数（即时型或持久化预警实例） | `business_alert_instances`（P1-B）或即时规则 | 同上 | 需在 P1-B 定义规则编码与等级 |
| 项目成本偏差排行 | 按 `(actual_amount - budget_amount)` 或 `(commitment_amount - budget_amount)` 降序 | 四区 | 同上 | 需明确排行口径（偏差额/偏差率）与 top-N |
| 项目资金压力排行 | 未来 30/60/90 天资金需求或逾期应付降序 | 资金计划 | 同上 | 依赖 P1-C |

---

## 2. 项目经营驾驶舱指标

| 指标 | 定义 / 公式 | 来源 | 是否含税 | 含变更 | 含未履约 | 含已冲销 | 是否含未确认 | 期间 | 可信度 |
|---|---|---|---|---|---|---|---|---|---|
| 合同收入（登记）`current_contract_amount` | 当前有效 `contracts.current_amount`（审批变更后更新） | `contracts` | 录入口径 | ✅（已批准变更） | — | — | 否 | 累计 | 高（源单据） |
| 原始合同额 `contract_original_amount` | `contracts.original_amount` | 同上 | — | 否 | — | — | 否 | 累计 | 高 |
| 合同变更额 `contract_change_amount` | `current - original` | 同上 | — | ✅ | — | — | 否 | 累计 | 高 |
| 预算成本 | 见 §0 | `budget` | — | ✅（有效版本） | — | — | 否 | 累计 | 高 |
| 承诺成本 | 见 §0 | `cost_commitments` | — | ✅ | — | — | 否 | 累计 | 高 |
| 实际成本 | 见 §0 | `cost_entries`+`project_cost_records` | — | — | — | ✅（冲销负向） | 否（业务实际=确认后） | 可日期过滤 | 高 |
| 已支付成本 | 见 §0 | `supplier_payments` | — | — | — | ✅（净额） | 否 | 累计 | 高 |
| 应付未付 | 见 §0 | `accounts_payable` | — | — | — | ✅ | 否 | 累计 | 高 |
| 未履约承诺 | `open_commitment_amount` | `cost_commitments` | — | ✅ | ✅ | — | 否 | 累计 | 高 |
| 预算剩余 | `budget - actual` | 预算+实际 | — | — | ❌（不含承诺） | — | — | 累计 | 中（口径需注明） |
| **预计完工成本（EAC）** | 候选：`max(实际成本 + 未履约承诺, 实际成本)` 或 `actual + open_commitment`（承诺法）；可选进度加权法（见 WBS 文档）：`EAC = actual / 完成率` | 四区 + 工程量进度 | — | ✅ | ✅ | — | — | 截至时点 | **中（预测）** |
| **预计项目毛利（管理口径）** | `预计毛利 = current_contract_amount - EAC`；`预计毛利率 = 预计毛利 / current_contract_amount` | 合同额 + EAC | — | ✅ | ✅ | — | — | 截至时点 | **中（预测，非会计利润）** |
| **登记口径毛利** `registered_gross_margin` | `current_contract_amount - confirmed_cost`（当前实现用的是 legacy confirmed cost） | `contracts` + `project_cost_records` | — | ✅ | — | — | 否 | 累计 | 中（**需修正为四区实际成本**，F-1） |
| 成本风险金额 | 超预算额 `max(actual-budget, 0)` + 超承诺额 `max(commitment-budget, 0)`（阈值化） | 四区 | — | — | — | — | — | 截至时点 | 中 |
| 预计资金需求 | 见 `CASH_PLANNING_DESIGN` 30/60/90 天合计 | 应付+申请+计划 | — | — | — | — | — | 区间 | 中（预测） |
| 经营风险 | 预警实例（活跃）数量/等级 | `business_alert_instances` | — | — | — | — | — | 当前 | 中 |
| 成本趋势 | 按期间（月）聚合 `actual_amount`（`occurred_at`） | `cost_entries` | — | — | — | ✅ | — | 序列 | 高 |
| 资金计划 | 见 `CASH_PLANNING_DESIGN` | — | — | — | — | — | — | 区间 | 中 |

**强制声明**：
- 「预计项目毛利/预计毛利率」属于**经营预测口径**，不得称为“利润”/法定会计利润；页面需与 `ProjectBusinessTab.METRIC_NOTE` 一致的提示。
- 「合同收入」在当前平台是**合同额**，不是会计确认收入；无完工百分比法收入确认引擎。
- 「已支付」≠「实际成本」；「未履约承诺」≠「实际成本」；「应付未付」≠「实际成本」。

---

## 3. 成本偏差（详见 COST_VARIANCE_AND_ALERT_DESIGN）

| 指标 | 公式 | 说明 |
|---|---|---|
| 预算-承诺偏差 | `budget_amount - commitment_amount` | 负=承诺超预算 |
| 预算-实际偏差 | `budget_amount - actual_amount` | 负=实际超预算 |
| 承诺-实际偏差 | `commitment_amount - actual_amount` | 反映已承诺未发生/已发生未承诺差 |
| 预算消耗率 | `actual / budget` | — |
| 承诺消耗率 | `commitment / budget` | — |
| 科目偏差 | 按 `cost_category` 的 `(budget, commitment, actual)` 差值 | `four_quadrants(group_by='category')` 已具备行数据 |
| WBS 偏差 | 按 `wbs_node` 的 `(budget, commitment, actual)` 差值 | `four_quadrants(group_by='wbs')` 已具备 |
| 来源域偏差 | 按 `cost_entries.source_domain ∈ {material_issue, subcontract_settlement, labor_settlement}` 汇总 | 需聚合接口 |
| 实际成本增长趋势 | 各期间实际成本环比/同比（环比增长率） | 需序列接口 |
| 未履约承诺增长 | `open_commitment_amount` 期间变化 | 需 snapshot 或按 `created_at` 推断（需设计） |

---

## 4. 资金/应付款指标（详见 CASH_PLANNING_DESIGN）

| 指标 | 定义 | 来源 `payables`/`contracts` |
|---|---|---|
| 应付账龄分桶 | `as_of - due_date` 分：未到期(≤0) / 1-30 / 31-60 / 61-90 / 90+ 的未付额 | `payable_items.due_date`, `amount - paid_amount` |
| 到期应付 | `due_date ≤ as_of` 且未付 | 同上 |
| 已批准未支付 | `approved_unpaid_amount` | `payment_applications(approved)` vs `supplier_payments` |
| 未批准付款申请 | 申请 `status ∈ {draft, submitted}` 的 `total_applied_amount` | `payment_applications` |
| 未来 30/60/90 天资金需求 | 见设计文档（分段口径，**不可简单相加不同口径**） | 多源 |
| 计划付款（应收侧） | `payment_plans.planned_amount`（**收款计划**） | `contracts.payment_plans` |
| 付款计划 vs 实际支付偏差 | 应付侧无“计划付款表”，需先裁定（见 ADR-003） | — |

---

## 5. WBS 进度成本指标（详见 WBS_PROGRESS_COST_LINKAGE）

| 指标 | 公式 | 来源 |
|---|---|---|
| 计划工程量 | Σ `quantity_items.planned_quantity`（按 WBS） | `quantity_items.wbs_node_id` |
| 批准工程量 | Σ `approved_quantity` | 同上 |
| 已完成工程量 | Σ `completed_quantity` | 同上（= 已确认进度累计） |
| 工程量完成率 | `completed_quantity / approved_quantity`（approval>0） | 同上 |
| 进度偏差 | `实际进度率 - 计划进度率`（计划进度需来源：任务计划日期或工程量计划，需裁定） | 任务/工程量 |
| 成本消耗率 | `actual_amount / budget_amount`（WBS 维度） | 四区 |
| 成本偏差（WBS） | `budget_amount - actual_amount`（可加承诺） | 四区 |
| 无 WBS 部分 | `wbs_node_id IS NULL` 汇总为“未分配” | `four_quadrants(group_by='wbs')` 已含 `None` 键 |

---

## 6. 指标可信度分级

| 级别 | 含义 | 示例 |
|---|---|---|
| 高 | 直接来自已确认业务单据汇总 | 预算、承诺、实际、已付、应付、合同额 |
| 中 | 依赖口径选择和聚合，但数据源可靠 | 偏差、消耗率、账龄、EAC（承诺法） |
| 低/预测 | 依赖假设/历史外推 | 未来资金需求、进度加权 EAC、预计毛利 |

**缺失条件声明**：若某项目无有效预算版本、无工程量进度或收入侧无已确认收入，相关指标必须显示“数据不足/不计算”，不得填 0 并当作有效值展示（需前端区分“0”与“无数据”）。
