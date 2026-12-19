# 模块实现矩阵（MODULE_IMPLEMENTATION_MATRIX）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 状态图例：**完整**=后端全链路+前端页面+测试+权限/RLS；**基础**=后端主链路可用但有限制/缺前端；**部分**=仅有部分能力；**缺失**=本轮尚不存在。
> 说明：本表只描述**代码实际存在**的内容，不引用旧报告。

---

## 1. 总览

| 模块 | 目录/关键文件 | Router（路由数） | Service 核心函数 | Model / 表 | 迁移 | 权限码 | 事务 | 审计 | 测试 | 前端页面 | 完整度 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| project | `modules/project/{models,service,router,repository}.py` | project CRUD、成员、生命周期（/projects…） | 创建/更新/归档/成员/生命周期 | `projects`、`project_memberships`、`project_status_history`、`project_participants` | 0002/0008 | project.* / project.member.* / project.lifecycle.* | service commit | audit_events | project_flow/v020_project_collab | `ProjectsPage`、`ProjectDetailPage` | 完整 |
| workbench | `modules/workbench/{service,router,cost_summary,cost_summary_router}.py` | `/workbench/enterprise`、`/workbench/projects/{id}`、`/…/execution`、`/…/business`、`/workbench/summary`、`/projects/{id}/business-summary` | `workbench_summary`、`project_summary`、`execution_summary`、`enterprise_workbench`、`project_business_summary`（2 处） | 读 `contracts`/`payment_plan`/`payment_receipts`/`project_cost_records`/`contract_changes`（**未读 v0.10 四区表**） | 无（读侧） | `workbench.read`、`business.read`（finance_access） | 只读 | 无 | v040_project_summary/v090_business | `EnterpriseWorkbenchPage`、`ProjectBusinessTab`、`ProjectBusinessWorkspace` | 部分（口径缺口 F-1） |
| cost | `modules/cost/{models,ledger,service,router,quadrants,quadrants_router}.py` | `/cost-categories`、`/projects/{id}/cost-records…`、`/projects/{id}/cost-summary`、`/projects/{id}/cost/four-quadrants`、`/…/quadrants/detail`、`/…/cost/reconciliations…` | `ledger.{post/adjust/fulfil/close_commitment,post/reverse_actual}`、`quadrants.four_quadrants`、`ledger_detail`、`run_reconciliation`、`_run_checks`（10 类） | `cost_categories`、`project_cost_records`、`cost_record_history`、`cost_commitments`、`cost_commitment_history`、`cost_entries`、`cost_reconciliation_runs/issues` | 0008/0017/0020 | cost.read/manage/confirm、cost.reconcile | service commit | audit | v090/test_v010_flows | `CostsPage`、`ProjectBusinessWorkspace`、`CostReconciliationPage` | 完整（v0.10） |
| budget | `modules/budget/{models,service,router,schemas}.py` | `/projects/{id}/budgets`、`/versions…`、`/versions/compare`、`/versions/{id}/{submit,review,cancel}`、`/adjustments…` | `effective_budget_totals`、版本创建/提交/审批/取消、调整创建/提交/审批、对比 | `project_budgets`、`project_budget_versions`、`project_budget_items`、`project_budget_adjustments`、`project_budget_adjustment_items`、`project_budget_approvals` | 0019 | budget.read/manage/submit/review | service commit | audit | test_v010_flows（预算生命周期） | `BudgetPage`（ProjectEnterprisePages） | 完整 |
| partners | `modules/partners/{models,router,schemas}.py` | `/business-partners` GET/POST/GET{id}/PATCH{id} | （经 router 调 repository/service） | `business_partners` | 0019 | partners.read/manage | — | audit | v010 | 主数据引用（采购/分包等页内引用） | 基础（CRUD，无独立页面） |
| procurement | `modules/procurement/{models,service,router,schemas}.py` | 需求/订单/订单变更/验收/退货（`/projects/{id}/procurement/...`） | 需求/订单审批（写承诺）、取消/关闭（调承诺）、变更审批（`adjust_commitment`）、收货（+入库）、退货 | `purchase_requests(_items)`、`purchase_orders(_items)`、`purchase_order_changes`、`purchase_receipts(_items)`、`purchase_returns` | 0020 | procurement.read/manage/submit/review/receive | 验收+入库同事务；锁顺序 | audit | test_v010_flows/并发/幂等 | `ProcurementRequestsPage`/`OrdersPage`/`ReceiptsPage` | 完整（**变更无前端**，P2） |
| subcontract | `modules/subcontract/{models,service,router,schemas}.py` | 分包合同/变更/计量/结算（`/projects/{id}/subcontracts...`） | 合同审批（写承诺）、变更审批（`adjust_commitment`）、计量申报/确认、结算确认（`post_actual`+应付） | `subcontracts(_items)`、`subcontract_changes`、`subcontract_measurements(_items)`、`subcontract_settlements(_items)` | 0020 | subcontract.read/manage/submit/review/measure/settle | 结算同事务 | audit | test_v010_flows | `SubcontractsPage`/`MeasurementsPage`/`SettlementsPage` | 完整（**变更无前端**，P2） |
| labor | `modules/labor/{models,service,router,schemas}.py` | 班组/劳务合同/变更/工作量/计量/结算（`/projects/{id}/labor...`） | 合同审批（写承诺）、变更审批（`adjust_commitment`）、工作量记录/审核、劳务结算确认（`post_actual`+应付） | `labor_teams`、`labor_contracts(_items)`、`labor_contract_changes`、`labor_work_records`、`labor_measurements(_items)`、`labor_settlements(_items)` | 0020 | labor.read/manage/submit/review/settle | 结算同事务 | audit | test_v010_flows | `LaborPage`/`LaborWorkRecordsPage`/`LaborSettlementsPage` | 完整（**变更/计量单无独立前端**，P2） |
| materials | `modules/materials/{models,service,router,schemas}.py` | 主数据/仓库/库存流水/入库/领用/退库/调整（`/projects/{id}/materials...`） | 入库（+stock txn）、领用（`post_actual`）、退库（`reverse_actual`）、调整、移动加权平均余额 | `material_categories/units/materials`、`warehouses`、`material_stock_balances/transactions`、`material_receipts`、`material_issues(_items)`、`material_returns(_items)`、`material_adjustments` | 0020 | materials.read/manage/stock_in/stock_out/adjust | 事务内、防负库存、行锁 | audit | test_v010_flows/并发领用 | `MaterialsPage`/`MaterialStockPage`/`MaterialReturnsPage` | 完整（**调整无独立前端**，P2） |
| payables | `modules/payables/{models,service,router,schemas}.py` | `/projects/{id}/payables...`、`/payment-applications...`、`/supplier-payments...`、`/payment-reversals...` | `create_payable`、`create_application`/`submit_application`/`review_application`（禁自审）、`register_payment`（幂等）、`create_reversal`、`summary`、`aging` | `accounts_payable`、`payable_items`、`payment_applications(_items)`、`supplier_payments(_items)`、`payment_reversals(_items)` | 0020 | payables.read/manage/submit/review/pay/reverse | 同事务 | audit | test_v010_flows/并发支付/幂等 | `PayablesPage`/`PaymentApplicationsPage`/`SupplierPaymentsPage` | 完整（applied_amount 命名 P2；aging 基础） |
| contracts | `modules/contracts/{models,service,router,access}.py` | 合同 CRUD/版本/变更/付款计划/收款/冲销（`/contracts...`、`/projects/{id}/contracts`） | 合同审批、变更审批（改 current_amount + 新增 version）、付款计划、收款登记、冲销、`payment_summary` | `contracts`、`contract_versions`、`contract_changes`、`payment_plans`、`payment_receipts` | 0013/0017 | contract.read/manage/review、payment.read/manage | 同事务、锁顺序 | audit | v090/v010_rbac/lock_order | `ContractsPage`/`ContractDetailPage`/`ReceivablesPage` | 完整（**无独立“变更分析”页**） |
| wbs | `modules/wbs/{models,router,service,schemas}.py` | WBS 树 CRUD | 树节点创建/更新/归档 | `wbs_nodes`、`wbs_node_history` | 0013 | wbs.read/manage | — | audit | v050_project_execution | `ProjectWbsQuantityTab` | 完整（基础） |
| quantity | `modules/quantity/{models,router,service,schemas}.py` | 工程量/修订/进度申报/确认（`/projects/{id}/quantity...`） | 工程量创建/批准确认、进度申报/确认/拒绝/取消 | `quantity_items`、`quantity_revisions`、`quantity_progress_entries`、`quantity_progress_history`、`task_quantity_links` | 0013 | quantity.read/manage/approve | — | audit | v050_project_execution | `ProjectWbsQuantityTab` | 完整（**与成本未联动** F-3） |
| tasks | `modules/tasks/{models,service,router,schemas}.py` | 任务 CRUD/进度/状态/依赖 | 任务进度更新、状态流转 | `project_tasks`、`task_assignments`、`task_dependencies`、`task_status_history` | 0008/0013 | project.task.read/manage | — | audit | test_task_flow | `ProjectExecutionTab` | 完整 |
| engineering | `modules/engineering/{models,repository,router,service}.py` | 工程系统/导入 | | `engineering_systems` | 0009 | engineering.system.read/manage | — | audit | v030 | `ProjectEngineeringTab` | 完整 |
| audit | `modules/audit/{models,repository,router,service,diff}.py` | `/audit` 查询 | `record_audit`、查询 | `audit_events`（append-only） | 0004 | audit.read | 同 session | — | audit 测试 | `AuditPage` | 完整 |
| tenancy | `modules/tenancy/{catalog,models,router,service}.py` | 租户/角色/权限目录 | 目录 111 项、角色模板 6 个 | `tenants`、`roles`、`permissions`、`role_permissions`、`membership_roles` | 0006 | tenant.*/role.*/permission.read | — | audit | v091_rbac_matrix | `TenantsPage`/`RolesPage` | 完整 |
| organization | `modules/organization/{models,repository,router,service}.py` | 组织树/成员 | | `organizations`、`organization_members` | 0008 | org.*/organization.member.* | — | audit | v020 | `OrganizationsPage`/`OrganizationMembersPage` | 完整 |

> **未在本矩阵展开的既有模块**（不在 v0.11.0 变更范围）：`engineering`、`equipment`、`issues`、`commissioning`、`documents`、`attachments`、`identity`、`gc`、`tasks` 等，均为 v0.3–v0.8 已发布能力。

---

## 2. v0.11.0 目标能力在现有代码中的落点（差距）

| 目标能力 | 现有可复用 | 缺口 | 归属 P |
|---|---|---|---|
| 企业经营驾驶舱 | `workbench.enterprise_workbench`（但只读 contract/plan/receipt/legacy cost） | 未接 `cost_commitments`/`cost_entries`/`accounts_payable`/`project_budgets`；无“成本偏差排行/资金压力排行”；未提供 `overview/projects/cost-ranking/risk-ranking` 拆分接口 | P1-A |
| 项目经营驾驶舱 | `cost.four_quadrants`、`workbench.cost_summary`（business-summary） | 无 `business/overview`、`profit-forecast`、`cost-trend`、`cost-variance` 接口；`/workbench/projects/{id}/business` 与 `/projects/{id}/business-summary` 口径重复/不一致（F-1/F-5） | P1-A |
| 成本偏差分析 | `four_quadrants`（含 `by_category`/`by_wbs` 行） | 无偏差专用接口/模型；无趋势时间序列；无“WBS/科目偏差排行” | P1-B |
| 经营预警 | 即时风险（`enterprise_workbench` 7 类、`cost_summary` 3 类） | 无 `business_alert_rules/instances` 持久化、无状态机/去重/升级/恢复/处理记录；无预警 API | P1-B |
| 资金计划与账龄 | `payables.aging`、`payables.summary`、`payment_applications`、`payment_plans`、`payment_reversals` | 无 30/60/90 天预测接口；无“已批准未支付”独立接口（仅有 `approved_unpaid_amount` 字段）；账龄无往来方/成本类型维度；无按项目汇总的资金压力 | P1-C |
| 合同/采购/分包/劳务变更影响 | 四类 `*_changes` 表 + 审批逻辑（采购/分包/劳务已联动承诺；合同联动版本） | 采购/分包/劳务变更缺 `effective_at`（F-2）；无统一变更影响分析模型/接口；前端缺变更页面（P2 #8） | P1-D |
| WBS 进度成本联动 | `wbs_nodes`、`quantity_items`（含 `wbs_node_id`）、`quantity_progress_entries`（含时间戳）、`cost_entries.wbs_node_id`、`cost_commitments.wbs_node_id`、`four_quadrants(group_by='wbs')` | 无联合接口（计划/完成工程量 vs 预算/承诺/实际成本）；进度与成本统计期间未对齐；无“无 WBS 历史成本”专门口径 | P1-E |
| 经营预测（完工成本/毛利） | `current_contract_amount`（contracts）、预算（budgets）、承诺/实际（cost） | 无完成工程量进度→完工成本预测（EAC）模型；收入侧无“已确认收入”结构，仅合同额；需明确管理口径 | P1-A |

---

## 3. 关键代码定位索引（供实施阶段引用）

- 成本汇总：`backend/app/modules/cost/quadrants.py::four_quadrants`（L166-282）、`ledger_detail`（L285）、`_run_checks`（L343）。
- 承诺/实际写入：`backend/app/modules/cost/ledger.py`（`post_commitment` L65、`adjust_commitment` L110、`fulfil_commitment` L148、`close_commitment` L173、`post_actual` L218、`reverse_actual` L266）。
- 项目经营摘要：`backend/app/modules/workbench/cost_summary.py::project_business_summary`（L14）；路由 `cost_summary_router.py`（`/projects/{project_id}/business-summary`）。
- 企业工作台：`backend/app/modules/workbench/service.py::enterprise_workbench`（L753）、`project_business_summary`（L1149）、`_project_scope`（L735）。
- 应付汇总/账龄：`backend/app/modules/payables/service.py::summary`（L676）、`aging`（L709）。
- 权限收敛：`backend/app/modules/contracts/access.py::accessible_project_ids`（L81）、`finance_access`（L129）。
- 项目数据访问：`backend/app/modules/v010_scope.py::project_data_access`（L83）、`row_project_access`（L135）。
- 权限目录：`backend/app/modules/tenancy/catalog.py`（`PERMISSIONS`、`BUILTIN_ROLES`）。
- 变更联动承诺：`procurement/service.py`（L341/369/500）、`subcontract/service.py`（L325）、`labor/service.py`（L354）。
- 预算生效：`budget/service.py::effective_budget_totals`（由 `quadrants.py` 导入）。
- 前端四区经营：`frontend/src/pages/ProjectBusinessWorkspace.tsx`；企业工作台：`frontend/src/pages/EnterpriseWorkbenchPage.tsx`；项目经营摘要：`frontend/src/pages/ProjectBusinessTab.tsx`。
- 前端 API：`frontend/src/api/v010.ts`（85 个导出）、`frontend/src/api/workbench.ts`。
