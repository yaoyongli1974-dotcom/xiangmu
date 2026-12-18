# v0.10.0 RBAC 验证报告

## 1. 权限目录
- 自 v0.9.1 的 77 项新增 34 项至 **111 项**（迁移 0019 种子 + `tenancy/catalog.py`；新租户注册时 `ensure_permissions`/`create_builtin_roles` 自动包含）。
- 新增权限：`partners.read/manage`、`budget.read/manage/submit/review`、`procurement.read/manage/submit/review/receive`、`subcontract.read/manage/submit/review/measure/settle`、`materials.read/manage/stock_in/stock_out/adjust`、`labor.read/manage/submit/review/settle`、`payables.read/manage/submit/review/pay/reverse`、`cost.reconcile`（共 34 项，含既有 `cost.read/manage/confirm`、`business.read`）。
- 内置角色：
  - `tenant_owner`/`tenant_admin`：全部 111 项；
  - `project_manager`：新增业务读写/审批/成本对账权限，**不含** `partners.manage`、`payables.pay`、`payables.reverse`；
  - `quality_inspector`、`member`、`viewer`：未扩权（保留）v0.9.x 既有只读财务权限）。
- 模块边界：`v010_scope.py` 的 `operation_access`（租户级主数据 CRUD）、`project_data_access`（项目路径 + 项目角色授权，跨项目不再借权）、`row_project_access` 复用 `contracts/access.py` 的 `accessible_project_ids`/`is_tenant_admin`/`project_roles_permissions`，无第二套权限框架。

## 2. 正向/反向验证（真实 PG）
### 2.1 `tests/integration/test_v010_rbac.py`（2 通过）
- 自定义项目角色（`project.read, budget.read, payables.read, payables.pay`）仅项目 1 有效：项目 1 `payables` 200、项目 2 `payables`/`budgets` 403/404（不泄露）；
- 仅有 `payables.pay` 无 `payables.manage`：创建付款申请 403；无 `budget.manage`：创建预算 403；
- 内置 viewer：无法访问采购订单、应付账龄（403/404）；
- project_manager：采购订单 200，登记支付 403（无 `payables.pay`）；
- 自审禁止：预算提交后提交人审批 409 `self_approval_forbidden`；流程测试中采购需求/订单、分包合同/计量/结算、劳务合同/工作量/结算、付款申请均以第二审批人通过，提交人自身审批均被拒绝；
- 无权限项目成员看不到新域数据（`test_v010_flows.py::test_cross_tenant_and_permission_isolation`）。

### 2.2 既有 RBAC 矩阵回归
- `tests/integration/test_v091_rbac_matrix.py` 全通过；权限目录数量测试更新至 111（`test_project_flow.py` 等）；`tests/db/test_rls_migrations.py` 全表策略/触发器计数通过。

## 3. 权限与资源映射（摘要）
| 操作 | 权限 |
| --- | --- |
| 预算查询/创建/提交/审批 | `budget.read` / `budget.manage` / `budget.submit` / `budget.review` |
| 采购需求/订单/验收 | `procurement.read/manage/submit/review/receive` |
| 分包合同/计量/结算 | `subcontract.read/manage/submit/review/measure/settle` |
| 材料目录/仓库/领用/退库/调整 | `materials.read/manage/stock_out/adjust`（库存入库随 `procurement.receive`） |
| 劳务合同/工作量/结算 | `labor.read/manage/submit/review/settle` |
| 应付/申请/审批/支付/冲销 | `payables.read/manage/submit/review/pay/reverse`（`pay`、`reverse` 独立，不含 `manage`） |
| 四区/对账 | `cost.read` / `cost.reconcile` |
| 经营摘要 | `business.read`（明细下钻需对应模块 read） |

## 4. 审计
- 所有新域写操作在同一事务调用 `record_audit`（`v010_common.audit`）；事件覆盖 `budget.created/submitted/approved/rejected/adjusted`、`procurement.requested/ordered/approved/received/reversed`、`subcontract.created/submitted/approved/measured/settled/rejected/terminated`、`material.received/issued/returned/adjusted`、`labor.created/recorded/confirmed/settled`、`payable.created/updated/submitted/approved/rejected/cancelled`、`payment.paid/reversed`、`cost.reconciled`；金额/数量/审批意见/原因记录于 metadata 或域历史快照（`cost_commitment_history`、采购变更前后快照、预算版本、对账 run summary）。
- 拒绝访问由既有 `_audit_denial` 记录 `security.denied`。
