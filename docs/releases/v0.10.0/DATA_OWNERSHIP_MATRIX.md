# v0.10.0 数据所有权矩阵

本矩阵定义每个领域对数据表的独占写入权、允许读取/同事务调用边界，以及禁止直接修改的对象。未列出的表沿用既有所有权。任何领域不得绕过服务接口直接写其他领域表。

---

## 1. 领域与表所有权

| 领域模块 | 独占写入的表 | 只读引用的表 | 通过服务接口同事务写入（不直接写表） | 禁止修改 |
| --- | --- | --- | --- | --- |
| `tenancy` / `identity` / `organization`（既有） | `tenants`, `users`, `tenant_memberships`, `roles`, `permissions`, `role_permissions`, `membership_roles`, `sessions` | 全部（仅鉴权/上下文） | — | 业务领域不得写 |
| `project`（既有） | `projects`, `project_memberships`, `project_status_history`, `project_milestones`, `project_participants` 等 | — | — | 其他领域不得修改项目状态/成员 |
| `wbs`（既有） | `wbs_nodes`, `wbs_node_history` | — | — | 其他领域不得修改 WBS |
| `quantity`（既有） | `quantity_items`, `quantity_revisions`, `quantity_progress_entries`, `quantity_progress_history`, `task_quantity_links` | — | — | 其他领域不得修改工程量确认状态/数量 |
| `tasks`（既有） | `project_tasks`, `task_assignments`, `task_dependencies`, `task_status_history` | — | — | 其他领域不得修改任务 |
| `commissioning` / `acceptance` / `issues`（既有） | 各自既有表 | — | — | 其他领域不得修改 |
| `documents` / `attachments`（既有） | 文档/附件/存储元数据 | — | 通过文档服务上传/关联/读取 | 其他领域不得写文档表 |
| `audit`（既有） | `audit_events` | — | 调用 `record_audit`（唯一写入入口） | 其他领域不得自行写 audit 表 |
| `contracts`（既有，收入侧） | `contracts`, `contract_versions`, `contract_changes`, `payment_plans`, `payment_receipts` | `projects` 等 | — | 成本/采购/分包/劳务/应付模块**禁止**写这些表；不得把收款当付款 |
| `partners`（新增） | `business_partners` | `tenants` | — | 其他领域只读引用 `partner_id`（外键），不得修改名称/状态等 |
| `budget`（新增） | `project_budgets`, `project_budget_versions`, `project_budget_items`, `project_budget_adjustments`, `project_budget_adjustment_items`, `project_budget_approvals` | `cost_categories`, `wbs_nodes`, `projects` | — | 其他领域不得写预算表 |
| `procurement`（新增） | `purchase_requests`, `purchase_request_items`, `purchase_orders`, `purchase_order_items`, `purchase_order_changes`, `purchase_order_change_items`, `purchase_receipts`, `purchase_receipt_items`, `purchase_returns`, `purchase_return_items` | `business_partners`, `wbs_nodes`, `quantity_items`, `project_tasks`, `materials` | 同事务调用 `materials.receive_from_purchase`、`cost.post_commitment/adjust/fulfil`、`payables.create_payable_from_purchase_receipt` | 不得直接写物料/库存/成本/应付/支付表 |
| `subcontract`（新增） | `subcontracts`, `subcontract_items`, `subcontract_changes`, `subcontract_change_items`, `subcontract_measurements`, `subcontract_measurement_items`, `subcontract_settlements`, `subcontract_settlement_items` | `business_partners`, `wbs_nodes`, `quantity_items`, `quantity_progress_entries`, `project_tasks`, `documents` | 同事务调用 `cost.post_commitment/adjust/fulfil/post_actual`、`payables.create_payable_from_subcontract_settlement` | 不得直接写成本/应付/支付/合同收款表；不得修改施工任务/工程量 |
| `materials`（新增） | `material_categories`, `material_units`, `materials`, `warehouses`, `material_stock_balances`, `material_stock_transactions`, `material_receipts`, `material_receipt_items`, `material_issues`, `material_issue_items`, `material_returns`, `material_return_items`, `material_adjustments`, `material_adjustment_items` | `purchase_receipts`/items（校验来源）、`business_partners`（退货供应商信息可选）、`wbs_nodes`/`project_tasks`/`quantity_items` | 领用/退库时调用 `cost.post_actual/reverse_actual`；采购入库被 procurement 调用（写入 materials 表的是 materials 服务本身） | 不得直接写 `project_cost_records` / `cost_entries`（必须经 cost 服务）；不得修改采购验收/订单；不得写 `equipment` |
| `labor`（新增） | `labor_teams`, `labor_contracts`, `labor_contract_items`, `labor_contract_changes`, `labor_contract_change_items`, `labor_work_records`, `labor_measurements`, `labor_measurement_items`, `labor_settlements`, `labor_settlement_items` | `business_partners`, `wbs_nodes`, `quantity_items`, `project_tasks`, `documents` | 同事务调用 `cost.post_commitment/adjust/fulfil/post_actual`、`payables.create_payable_from_labor_settlement` | 不得直接写成本/应付/支付表；不得修改任务/工程量；不采集工资/银行卡/身份证 |
| `payables`（新增） | `accounts_payable`, `payable_items`, `payment_applications`, `payment_application_items`, `supplier_payments`, `supplier_payment_items`, `payment_reversals`, `payment_reversal_items` | `business_partners`, 各来源单据（校验/映射维度）、`documents`、`projects` | 读取 `cost` 仅用于校验/维度映射；通过 `record_audit` 写审计 | 不得写成本归集表、来源业务表、`contracts.payment_receipts`；不得直接改 `project_cost_records` |
| `cost`（既有 + 扩展） | `cost_categories`, `project_cost_records`, `cost_record_history`, `cost_commitments`, `cost_commitment_history`, `cost_entries`, `cost_reconciliation_runs`, `cost_reconciliation_issues`（及可选可重建汇总投影） | 所有业务来源表（只读对账/追溯）、`payables` 已支付汇总（只读） | — | 不得反向修改业务来源表（不得改订单/验收/计量/结算/应付/支付金额）；不得删除历史流水；不将被下游修改 |
| `workbench`（既有 + 扩展） | 无（只读，可写缓存/投影如未来引入须重建） | 项目、合同、收款、成本、预算、采购、分包、材料、劳务、应付支付汇总 | — | 不得写任何业务数据表 |

---

## 2. 关键共享规则

1. **source_type/source_id 自由文本禁止用于新归集**：新表使用强类型 `source_domain`（CHECK 枚举）+ UUID `source_id`/`source_line_id` + `source_version`，并尽量使用真实外键或来源唯一约束。旧 `project_cost_records` 的文本字段仅保留历史。
2. **成本归集唯一入口**：所有实际成本写入必须调用 `cost.post_actual` / `cost.reverse_actual`；所有承诺写入/调整/履约必须调用 `cost.post_commitment` / `adjust_commitment` / `fulfil_commitment`。领域服务不得直接 INSERT/UPDATE `cost_entries`/`cost_commitments`。
3. **应付/支付唯一入口**：采购/分包/劳务/其他费用只能调用 `payables.create_payable_from_*`；支付登记/冲销只在 `payables` 服务；任何其他领域不得新增支付表或直接改应付已付金额。
4. **库存唯一入口**：余额只能由 `materials` 库存服务在写流水同一事务更新；其他领域不得改余额或流水。
5. **预算唯一入口**：预算版本/明细/调整/审批只由 `budget` 写入；其他领域只读生效版本用于偏差/校验（不直接改预算）。
6. **审计唯一入口**：`record_audit`；业务表各自写自身历史快照表。
7. **跨域写入以服务函数同事务完成**：使用同一 SQLAlchemy Session 在同一事务内调用，失败整体回滚；禁止跨模块直接 SQL 写对方表。
8. **事务内锁顺序**严格遵守 `PRODUCT_ARCHITECTURE_REVIEW.md` §2.6 全局锁顺序。
9. **金额重算**：所有领域服务重新计算本领域金额，不信任前端传入的合计/来源金额；调用下游服务时传入已由服务端核算的金额与来源键。

---

## 3. 禁止依赖/循环依赖检查

- `partners` 不依赖任何业务域（除 audit/tenant）；
- `budget` 依赖 `cost_categories`（读）与项目/WBS（读），不依赖采购/分包/劳务/应付；
- `procurement` 依赖 `partners`、`materials`（入库服务）、`cost`、`payables`；
- `subcontract` / `labor` 依赖 `partners`、`cost`、`payables`，只读施工执行表；
- `materials` 不依赖 `procurement` 服务（仅接收采购调用参数/只读来源表校验；实现上 `materials.receive_from_purchase` 接口由采购调用，避免双向模块导入：将公共接口置于 materials，采购只导入 materials 公开服务函数；materials 不导入 procurement 服务，仅查询共享模型或接收已验证来源参数）；
- `payables` 不依赖采购/分包/劳务服务，接收调用参数与来源表只读查询做校验（可用共享只读校验函数避免循环导入）；
- `cost` 不导入业务域服务，仅依赖自身表与只读查询/接收参数；
- `workbench` 只读依赖所有域；
- **结论：无循环依赖**。实现时如发现需要反向调用，应通过共享只读查询或由上层编排服务协调，不得互相导入写服务。

---

## 4. 权限归属

- 数据行权限统一由各领域服务调用现有 `project_access_by_row` / `ensure_project_visible` / `accessible_project_ids` 与 `finance_access` 完成；
- 数据所有权与权限所有权分离：权限目录集中在 `tenancy/catalog.py`（种子）+ 迁移增量；不在新领域自建权限表或权限判断框架。
