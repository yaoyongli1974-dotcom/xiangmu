# v0.10.0 成本四区与对账报告

## 1. 四区汇总实现
- 位置：`backend/app/modules/cost/quadrants.py::four_quadrants`，路由 `GET /api/v1/projects/{project_id}/cost/four-quadrants`（`cost.read` + 项目授权），支持 `cost_category_id`、`wbs_node_id`、`date_from/date_to`、`group_by=category|wbs`。
- 业务摘要：`GET /api/v1/projects/{project_id}/business-summary`（`business.read` + 项目授权），返回四区 + `risks`（承诺超预算、实际超预算、存在未支付应付）。
- 明细分页：`GET /api/v1/projects/{project_id}/cost/quadrants/detail?quadrant=budget|commitment|actual|paid|legacy_manual`。

字段与口径（与 `COST_FOUR_QUADRANTS_DESIGN.md` 一致）：
- `budget_amount`：生效预算版本明细合计；
- `pending_commitment_amount`：submitted 状态采购订单/分包/劳务合同金额（单独展示，不计有效承诺）；
- `commitment_amount` / `fulfilled_commitment_amount` / `open_commitment_amount`：active `cost_commitments` 及其履约消耗；
- `actual_amount` = 业务驱动实际（`cost_entries` 正向 − 反向）+ 旧手工 `project_cost_records` confirmed；`business_actual_amount` / `legacy_manual_actual_amount` 分列；
- `paid_amount` = `supplier_payments.amount − reversed_amount`（净支付，扣除冲销）；
- `unpaid_amount` = 有效应付明细未付合计；`payable_total_amount`、`applied_payment_amount`（有效申请累计）、`approved_payment_amount`、`approved_unpaid_amount`、`reversal_amount`；
- `budget_remaining` = 预算 − 实际；`commitment_over_budget`/`actual_over_budget`。

## 2. 场景验证（真实 PG 测试）
### 2.1 场景 A：采购材料成本闭环（`tests/integration/test_v010_flows.py::test_purchase_material_cost_closed_loop`）
预算 120,000；订单 100,000 批准后承诺 100,000；验收 600 入库 60,000（不进入实际成本）；第二次幂等验收 100（10,000）；库存 700 / 价值 70,000；领用 300 → 实际成本 30,000；退库 50 → 冲减 5,000，实际成本 25,000；应付 60,000 与 10,000 两笔（合计 70,000）；付款申请 40,000（竞争申请被 409 拒绝）；审批通过（自审 409）；支付 30,000（超额支付 409）；四区断言：
```
budget=120000.00 commitment=100000.00 fulfilled=70000.00 open=30000.00
actual=25000.00 paid=30000.00 unpaid=40000.00 approved_unpaid=10000.00
```
冲销 10,000 后：`paid=20000.00`、`unpaid=50000.00`，原支付记录金额仍为 30,000（保留）。两次对账运行 `issue_count=0`。

### 2.2 场景 B/C：分包与劳务闭环（`test_subcontract_and_labor_closed_loop`）
分包合同 50,000（承诺 50,000）；计量 60 确认（超额计量审核被拒 409）；结算 60 确认 → 实际成本 30,000 + 应付 30,000；重复结算被拒 409。
劳务合同 20,000（承诺合计 70,000）；工作量 40 确认；劳务结算确认 → 实际成本 8,000 + 应付 8,000；重复结算 409。
四区：`actual=38000.00`、`fulfilled_commitment=38000.00`、`payable_total=38000.00`、对账 `issue_count=0`。

### 2.3 场景 D：异常、并发与隔离
- 并发领用 5×30（库存 100）：3 成功、2 `ConflictError`，余额 10 / 价值 100，实际成本 900（`test_v010_concurrency.py::test_concurrent_stock_issue_cannot_overdraw`）；
- 并发验收 3×60（订单 100）：1 成功，`received_quantity=60`，验收单 1 条（`test_concurrent_receipts_cannot_over_receive`）；
- 并发支付 4×2000（批准 5000）：2 成功，支付合计 4000，汇总 `paid_amount=4000`；同幂等键重复支付返回同一支付单，总数仅 1 笔（`test_concurrent_payment_and_duplicate_idempotency`）；
- 跨租户读取项目预算 404、往来方互不可见；项目级财务角色跨项目 403/404；自审 409；viewer/项目经理付款端点 403（`test_v010_rbac.py`、`test_v010_flows.py`）。

## 3. 对账检查项（`cost/quadrants.py::_run_checks`）
实现 10 类：`PO_RECEIPT`、`RECEIPT_STOCK`、`STOCK_LEDGER`（含负库存 error）、`ISSUE_COST`、`SUBCONTRACT_SETTLE`（含量与重复结算）、`LABOR_SETTLE`（含量与重复结算）、`SETTLE_PAYABLE`、`PAYABLE_PAYMENT`（明细/头/支付/冲销）、`QUADRANT_SOURCE`、`LEGACY_COST_OVERLAP`。
结果持久化 `cost_reconciliation_runs` / `cost_reconciliation_issues`；差异定位到 `source_domain/source_id`、期望/实际/差额；不自动修正；处理接口 `POST .../reconciliation/issues/{id}/resolve`（`resolve|ignore` + 备注 + 审计 `cost.reconciled`）。
测试验证：场景 A（支付前与冲销后）、分包/劳务场景均为 `issue_count=0`。

## 4. 已知口径/命名说明
- `GET /payables/summary` 中 `applied_amount` 当前实现为未付占用余额（应付明细金额 − 已付）；四区字段 `applied_payment_amount` 为有效申请累计。两者在对账与测试中口径一致；后续版本将统一 `payables.summary.applied_amount` 命名为申请累计（记录为 P2）。
- 分包/劳务实际成本确认节点为“结算确认”；不重复在计量确认时计入。
