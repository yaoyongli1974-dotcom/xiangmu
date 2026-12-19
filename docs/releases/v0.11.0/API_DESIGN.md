# API 设计（API_DESIGN）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 统一前缀 `/api/v1`；沿用现有约定：`/workbench/...`、`/projects/{project_id}/...`、分页 `{items, page, page_size, total}`、错误体 `{code, message, details, trace_id}`、snake_case 查询参数。
> **避免重复路由**：先列现有，再列新增；所有新增路由的路径与现有不冲突。

---

## 1. 现有相关路由（不可重名/复用评估）

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/workbench/enterprise` | `business.read`（finance_access） | 企业经营（现状口径旧，F-1）；保留兼容 |
| GET | `/workbench/projects/{project_id}/business` | `workbench.read` | 项目经营摘要（现状） |
| GET | `/projects/{project_id}/business-summary` | `business.read` | 四区经营摘要（现状） |
| GET | `/projects/{project_id}/cost/four-quadrants` | `cost.read` | 四区总览 |
| GET | `/projects/{project_id}/cost/quadrants/detail` | `cost.read` | 四区明细（分页） |
| GET/POST | `/projects/{project_id}/cost/reconciliations`、`/…/reconciliation/issues…` | `cost.read`/`cost.reconcile` | 对账 |
| GET | `/projects/{project_id}/payables`、`/payables/summary`、`/payables/aging`、`/payables/{id}` | `payables.read` | 应付/账龄 |
| GET/POST | `/projects/{project_id}/payment-applications…`、`/supplier-payments…`、`/payment-reversals…` | `payables.*` | 申请/支付/冲销 |
| GET | `/workbench/summary`、`/workbench/projects/{id}`、`/…/execution` | `workbench.read` | 既有工作台 |
| GET | `/projects/{project_id}/quantity…` | `quantity.read` | 工程量 |
| GET | `/projects/{project_id}/budgets…` | `budget.read` | 预算 |

---

## 2. 新增 API（v0.11.0 规划，分层归属模块）

### 2.1 企业经营驾驶舱（`workbench` 模块，`business.read` + `accessible_project_ids` 收敛）

| 方法 | 路径 | 参数 | 返回要点 | 权限 |
|---|---|---|---|---|
| GET | `/workbench/enterprise/overview` | `date_from?`, `date_to?`（仅作用于 actual，返回中标注） | 项目数/在建/完工/暂停、合同额、预算总额、承诺总额、实际总额、已付、应付未付、风险分布、`scope`、`as_of` | `business.read` |
| GET | `/workbench/enterprise/projects` | `page`, `page_size`, `status?`, `sort?` | 项目列表（每项目指标摘要：合同额、预算、承诺、实际、已付、应付未付、偏差、风险数） | `business.read` |
| GET | `/workbench/enterprise/cost-ranking` | `metric=variance\|actual_over_budget\|commitment_over_budget`, `limit`, `period?` | 项目成本偏差排行 | `business.read` |
| GET | `/workbench/enterprise/risk-ranking` | `dimension=risk\|cash_pressure`, `limit` | 风险/资金压力排行 | `business.read`（资金维度可选 `business.cashflow.read`） |

- 现有 `/workbench/enterprise` **保留兼容**，但其内部实现应迁移到统一指标服务（接入 v0.10 四区）——即修 F-1 后同时让旧接口正确。详见 `README/REVIEW_REPORT` 关于兼容策略（旧接口 `overview` 字段可扩展，`projects[].*` 字段名保持；新增字段不破坏旧契约）。

### 2.2 项目经营（`workbench`/`cost` 只读聚合）

| 方法 | 路径 | 参数 | 返回要点 | 权限 |
|---|---|---|---|---|
| GET | `/projects/{project_id}/business/overview` | `date_from?`, `date_to?` | 合同收入、当前有效合同额、预算、承诺、实际、已付、应付未付、预算剩余、EAC、预计毛利/率、风险、资金计划摘要（标注口径） | `business.read` |
| GET | `/projects/{project_id}/business/profit-forecast` | — | `current_contract_amount`, `budget_amount`, `commitment_amount`, `actual_amount`, `open_commitment_amount`, `eac`, `forecast_gross_margin`, `forecast_gross_margin_rate`, `basis`, `assumptions`, `data_completeness`（缺预算/进度时标注缺失） | `business.read` |
| GET | `/projects/{project_id}/business/cost-trend` | `granularity=month\|week`, `date_from?`, `date_to?` | 实际成本序列（`period, actual_amount`），可选 `commitment` 增量 | `business.read` |
| GET | `/projects/{project_id}/business/cost-variance` | `dimension=project\|category\|wbs\|source`, `date_from?`, `date_to?` | 偏差总览 + 行（`code, name, budget_amount, commitment_amount, actual_amount, variance, variance_rate, over_budget`） | `business.read`（或 `cost.read`？见 RBAC：经营分析返回聚合，需 `business.read`；如只读四区级明细可走 `cost.read`） |

**收敛**：`/projects/{project_id}/business-summary`（现状 `business.read`）与 `/workbench/projects/{id}/business`（现状 `workbench.read`）→ v0.11.0 以 `/projects/{project_id}/business/overview` 为新主接口；旧接口保留兼容（文档标注 deprecated），统一权限为 `business.read`。

### 2.3 成本预警（`workbench` 或新 `alerts` 服务 + 路由）

| 方法 | 路径 | 请求 | 返回 | 权限 |
|---|---|---|---|---|
| GET | `/projects/{project_id}/business/alerts` | `status?`, `severity?`, `rule_code?`, `page` | 预警实例列表（分页）+ 计数 | `business.alert.read` |
| GET | `/projects/{project_id}/business/alerts/{alert_id}` | — | 实例详情 + events 时间线 + 来源追溯 | `business.alert.read` |
| POST | `/projects/{project_id}/business/alerts/{alert_id}/assign` | `{assignee_user_id, note?}` | 更新实例（ASSIGNED）+ event | `business.alert.manage` |
| POST | `/projects/{project_id}/business/alerts/{alert_id}/resolve` | `{action: resolve\|close, note}` | 更新实例（RESOLVED/CLOSED）+ event + audit | `business.alert.manage` |

- 仅允许状态机合法流转（非法 409 `invalid_state`）。
- 路由用 `project_data_access(permission)`；详情用 `row_project_access`（实例归属项目）。
- 可选：`POST /projects/{project_id}/business/alerts/evaluate`（显式触发评估，`business.alert.manage`）——若提供后台任务则不必须。

### 2.4 资金计划（`payables`/`workbench` 只读聚合）

| 方法 | 路径 | 参数 | 返回 | 权限 |
|---|---|---|---|---|
| GET | `/projects/{project_id}/cash-planning/overview` | `as_of?` | 实际应付、已批准未付、申请中、到期/逾期、30/60/90 合计（带 basis 标签） | `business.cashflow.read` |
| GET | `/projects/{project_id}/cash-planning/aging` | `as_of?`, `group_by=none\|partner\|cost_type\|source_domain`, `page` | 账龄桶 + 分维度 + 明细（追溯 payable_item） | `business.cashflow.read` |
| GET | `/projects/{project_id}/cash-planning/forecast` | `horizon=30\|60\|90` 或返回全部, `as_of?` | 分段预测（`due_now/approved_unpaid/planned/forecast/total` + `basis/assumption`），可按项目/往来方/成本类型 | `business.cashflow.read` |

- 复用现有 `payables/aging`（保留兼容）与 `payables/summary`；新接口增加维度与预测。
- 不新增“银行/资金余额”类接口（明确不做）。

### 2.5 变更影响（`workbench` 只读聚合）

| 方法 | 路径 | 参数 | 返回 | 权限 |
|---|---|---|---|---|
| GET | `/projects/{project_id}/business/change-impacts` | `domain?`, `status?`, `date_from?`, `date_to?`, `page` | 统一变更列表（见 `CONTRACT_CHANGE_IMPACT_DESIGN` ChangeImpactItem）+ 汇总 | `business.read`（明细追溯按各域权限） |
| GET | `/projects/{project_id}/business/change-impacts/{domain}/{change_id}` | — | 单条详情（快照、承诺历史、预算对比、付款计划对比） | `business.read` + 明细域权限校验（追溯） |

### 2.6 WBS 成本进度（`workbench`/`cost` 只读聚合）

| 方法 | 路径 | 参数 | 返回 | 权限 |
|---|---|---|---|---|
| GET | `/projects/{project_id}/business/wbs-costs` | `date_from?`, `date_to?`, `include_archived?`, `page`, `page_size` | WBS 节点成本-进度行（含未分配）+ 元数据 | `business.read` |
| GET | `/projects/{project_id}/business/wbs-costs/{wbs_id}` | `date_from?`, `date_to?` | 该 WBS 明细（工程量项、成本分录来源、预算项、承诺项、子节点汇总） | `business.read` |

---

## 3. 通用约定

- **分页**：列表接口（projects/cost-variance/wbs-costs/alerts/aging/change-impacts）使用统一 `page/page_size`；超大数据可后续 cursor（现有 `next_cursor` 字段惯例）。服务端分页，禁止前端全量拉取。
- **筛选**：查询参数 snake_case；筛选必须传后端；日期 `date_from/date_to` 统一 `YYYY-MM-DD`，**明确仅对 actual（`occurred_at`）生效**（返回 `meta.date_scope`）。
- **错误码**：沿用 `app/core/errors`（`ValidationError` 422、`NotFoundError` 404、`ForbiddenError` 403、`ConflictError` 409）；预警非法流转 `409 invalid_state`；数据缺失返回 `null` + `data_completeness`，不伪造 0。
- **幂等**：写操作（预警 assign/resolve）天然幂等（重复返回当前态）；如需扩展评估触发则用幂等键。
- **Decimal**：所有金额响应为字符串（Pydantic `Decimal` 序列化为 str）或经前端 `String(v)`；**不得用 float 计算/展示**。
- **权限**：每个路由声明依赖（`project_data_access`/`row_project_access`/`finance_access`）；企业级服务必须再现 `accessible_project_ids` 过滤。
- **追溯**：聚合指标响应携带 `sources`/`basis`（来源域/单据 id/跳转路径），明细接口校验各自权限。

---

## 4. 旧接口兼容策略（F-1/F-5 收敛）

- `/workbench/enterprise`：保留路径与顶层结构；内部改用统一指标服务（接入四区）。新增字段只加不删；旧 `confirmed_cost`/`registered_gross_margin` 语义在文档标注为“登记口径”，并在 v0.11.0 以 `actual_cost`/`forecast_gross_margin` 等新增字段并存（页面切换）。
- `/workbench/projects/{id}/business` 与 `/projects/{id}/business-summary`：保留；新增 `/business/overview` 为主；文档标注 deprecated 计划（v0.12+ 移除）。
- `/payables/aging`：保留；新增 `/cash-planning/aging`（不带冲突字段）。
- 现有测试（`v040_project_summary`、`v090_business`、`v010_flows`）不得破坏。
