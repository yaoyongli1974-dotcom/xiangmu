# v0.10.0 实施报告

- 基线：`main @ b833dff`
- 实施分支：`feature/v0.10.0-enterprise-cost`（阶段 0/1 提交 `2388b77` 之后为实施提交）
- 版本：所有版本文件已统一为 `0.10.0`（`VERSION`、`backend/pyproject.toml`、`frontend/package.json`、前端锁文件、`backend/app/main.py`）；`scripts/check_version_consistency.sh` → PASS（未打 Tag）。

## 1. 新增/修改文件总览

### 后端（`backend/app/modules/` 新增模块）
- `v010_common.py`：Decimal 量化、业务编号、幂等指纹/检查、审计、自审禁止、锁顺序辅助（`q2/q4/q6`、`audit`、`forbid_self_review`、`fingerprint`、`check_idempotency`）。
- `v010_scope.py`：新域路由使用的 `operation_access`、`project_data_access`、`row_project_access`，复用既有 `contracts/access.py` 的 `accessible_project_ids`/项目角色授权模型。
- `partners/`：`models.py`、`schemas.py`、`service.py`、`router.py` —— 统一往来方 `business_partners`（供应商/分包商/劳务方）。
- `budget/`：`models.py`、`schemas.py`、`service.py`、`router.py` —— 预算头/版本/明细/调整/审批，初始预算仅一次、调整生成新版本并 supersede 旧版、版本对比、审批历史。
- `procurement/`：`models.py`、`schemas.py`、`service.py`、`router.py` —— 采购需求、订单（草稿/提交/审批/取消/关闭）、订单变更（快照+差额）、采购验收（同事务库存入库+承诺履约+应付生成）、采购退货/验收撤销、幂等键。
- `subcontract/`：`models.py`、`schemas.py`、`service.py`、`router.py` —— 分包合同/变更/工程量申报确认/结算（结算确认同事务：合同已结算量、承诺履约、`cost.post_actual`、应付款生成），唯一约束防重复结算。
- `materials/`：`models.py`、`schemas.py`、`service.py`、`router.py` —— 材料分类/单位/材料主数据、仓库、库存余额与流水（移动加权平均、行锁并发防超发、CHECK 负库存禁止）、采购入库（被采购验收同事务调用）、领用（同事务实际成本）、退库（反向成本）、库存调整、幂等键。
- `labor/`：`models.py`、`schemas.py`、`service.py`、`router.py` —— 班组、劳务合同/变更、工作量记录、计量、结算（结算确认写实际成本与应付款，防重复结算）。
- `payables/`：`models.py`、`schemas.py`、`service.py`、`router.py` —— 应付款/明细、付款申请（同项目/往来方/币种、申请占用校验、审批自审禁止、幂等键）、支付登记（状态/批准/未付校验、行锁、幂等键、凭证文档 ID）、支付冲销（保留原支付、反向记录、部分冲销）、应付账龄与汇总。

### 后端（既有模块扩展）
- `cost/models.py`：新增 `CostCommitment`、`CostCommitmentHistory`、`CostEntry`、`CostReconciliationRun`、`CostReconciliationIssue`。
- `cost/ledger.py`：统一归集服务（`post_commitment`/`adjust_commitment`/`fulfil_commitment`/`close_commitment`/`post_actual`/`reverse_actual`），来源唯一键幂等。
- `cost/quadrants.py`：四区汇总（项目/科目/WBS/日期/分组）、四区明细分页、对账 10 类检查（PO_RECEIPT、RECEIPT_STOCK、STOCK_LEDGER、ISSUE_COST、SUBCONTRACT_SETTLE、LABOR_SETTLE、SETTLE_PAYABLE、PAYABLE_PAYMENT、QUADRANT_SOURCE、LEGACY_COST_OVERLAP）、对账运行持久化与差异处理。
- `cost/quadrants_router.py`：四区/明细/对账 API。
- `workbench/cost_summary.py` + `cost_summary_router.py`：`GET /projects/{id}/business-summary`（四区 + 风险提示）。
- `tenancy/catalog.py`：新增 34 项 v0.10.0 权限（`partners.*`、`budget.*`、`procurement.*`、`subcontract.*`、`materials.*`、`labor.*`、`payables.*`、`cost.reconcile`），`project_manager` 增量授权（不含 `partners.manage`、`payables.pay`、`payables.reverse`）；`ensure_permissions/create_builtin_roles` 自动为新租户授予（权限总数 111）。
- `main.py`：注册全部新 router；版本 `0.10.0`。
- `contracts/service.py`（阶段 0 已改）：统一锁顺序 + 自审禁止（既有）。

### 数据库迁移（新，未修改 0001–0018）
- `0019_v010_budget_partners.py`：`business_partners`、预算 6 表、`cost_commitments`、`cost_commitment_history`、`cost_entries`、`cost_reconciliation_runs`、`cost_reconciliation_issues`；全部 RLS+FORCE+策略+租户不可变触发器；追加表仅 SELECT/INSERT；部分唯一索引（预算单一生效版、成本冲销唯一）；权限种子。
- `0020_v010_business_tables.py`：采购（10 表）、分包（8 表）、材料（13 表）、劳务（10 表）、应付（8 表）；全部 RLS/FORCE/策略/触发器/最小授权（可变表 SELECT/INSERT/UPDATE，无 DELETE/TRUNCATE；流水/追加表只读追加）。
- 迁移 head：`0020_v010_business_tables`；v0.10.0 共 55 张新表。

### 前端（`frontend/src/`）
- `api/v010.ts`：新域全部 API 客户端（列表/创建/提交/审批/四区/对账/应付/付款/冲销等）。
- `pages/ProjectBusinessWorkspace.tsx`：项目经营四区总览（指标卡、风险、按象限明细分页、应付款/申请/支付摘要）。
- `pages/ProjectEnterprisePages.tsx`：预算、采购需求/订单/验收、分包合同/计量/结算、材料目录/库存/领用/退库、劳务合同/工作量/结算、应付款/付款申请/支付登记与冲销、成本对账页面（真实 API、权限条件按钮、空/加载/错误/无权限状态）。
- `pages/ProjectBusinessTab.tsx`：项目经营入口链接组。
- `router.tsx`：18 个新路由，全部 React.lazy + Suspense 路由级代码分割。
- `test/v010-flows.test.tsx`：新增 3 项前端测试（四区字符串金额渲染、预算页、应付款/支付页）。

## 2. 新增 API 边界（注册于 `/api/v1`）
- 往来方：`/business-partners`（GET/POST/GET{id}/PATCH）
- 预算：`/projects/{pid}/budgets`、`.../budgets/versions`（列表/创建/详情/修改/提交/审批/取消/compare/approvals）、`.../budgets/adjustments`（列表/创建/提交/审批）
- 采购：`.../procurement/requests`（+submit/review/cancel）、`.../orders`（+submit/review/cancel/close/changes）、`.../receipts`（+reverse，支持 Idempotency-Key）、`.../returns`
- 分包：`.../subcontracts`（+submit/review/terminate/changes）、`.../measurements`（+submit/review/cancel）、`.../settlements`（+submit/review）
- 材料：`/material-categories`、`/material-units`、`/materials`、`.../materials/warehouses`、`.../materials/stock`、`.../materials/stock/transactions`、`.../materials/issues`（Idempotency-Key）、`.../materials/returns`、`.../materials/adjustments`
- 劳务：`/labor-teams`、`.../labor/contracts`（+changes）、`.../labor/work-records`、`.../labor/measurements`、`.../labor/settlements`
- 应付/支付：`.../payables`（列表/详情/summary/aging/cancel）、`.../payment-applications`（+submit/review/cancel，Idempotency-Key）、`.../supplier-payments`（Idempotency-Key）、`.../payment-reversals`（Idempotency-Key）
- 成本：`.../cost/four-quadrants`、`.../cost/quadrants/detail`、`.../cost/reconciliations`（GET/POST）、`.../cost/reconciliations/{run_id}`、`.../cost/reconciliation/issues`、`.../cost/reconciliation/issues/{id}/resolve`
- 经营：`/projects/{pid}/business-summary`

## 3. 状态变化
所有状态迁移仅经动作端点并在服务层校验（无状态 PATCH 绕过）；详见 `WORKFLOW_STATE_MACHINE.md` 与实际实现一致：预算版本 draft/submitted/approved/rejected/superseded/cancelled；调整/采购/分包/劳务/应付/付款申请同构；库存与成本以过账/反向记录；支付登记不可修改仅冲销。自审在预算、采购需求/订单/变更、分包合同/计量/结算、劳务合同/工作量/结算、付款申请审批中强制拒绝（`409 self_approval_forbidden`）。

## 4. 与阶段 1 设计的差异（如实记录）
1. 材料退货入口 `POST .../procurement/returns` 已实现（service `create_return`），前端独立退库页面仅覆盖材料退库；采购退货页面未单独交付（后端 + 测试覆盖）。
2. 分包/劳务变更接口已实现（`.../changes` + submit/review），前端页面未单独提供变更弹窗（API + 后端测试覆盖）。
3. 材料库存调整接口已实现（`materials.adjust`），前端页面未提供；劳务计量单接口已实现，前端未单独提供计量单页面（以工作量确认直接结算路径交付）。
4. 四区汇总在项目维度实时聚合（无缓存投影表）；性能基准 P50 58.4ms / P95 117.4ms（10 万条成本流水）。
5. `payables.summary` 的 `applied_amount` 字段语义为“应付未付占用余额”（应付行金额 − 已付），而非历史累计申请额；四区中的 `applied_payment_amount` 为有效申请累计。二者口径在代码与对账中一致，但字段命名需在后续版本统一（记录为 P2 文档/命名项）。
6. 权限目录中 `partners.read/manage` 为新增；`project_manager` 默认无 `partners.manage` 与 `payables.pay/reverse`（租户管理员或自定义角色按需授予）。
7. 前端页面采用单文件多页面组件（`ProjectEnterprisePages.tsx`）并经 `router.tsx` lazy 拆包；未引入额外组件库。

## 5. 测试与验证摘要（真实输出）
- 后端全量：`TEST_PG_PORT=55440 .venv/bin/python -m pytest -q tests/unit tests/integration tests/security tests/db tests/acceptance` → **404 passed in 143.60s**（含既有全部 v0.9.x 测试 + 新增 v0.10 测试 20 项）。
- 新增后端测试：
  - `tests/integration/test_v010_lock_order.py`（2）：锁顺序代理记录 + 三线程并发生成付款计划修改/收款登记/冲销无死锁。
  - `tests/unit/test_db_retry.py`（5）：40P01/40001 新事务有界重试，其他错误不重试。
  - `tests/integration/test_v010_flows.py`（4）：预算生命周期/单一有效版本/调整版本对比；采购→入库→领用→退库→应付→申请→支付→四区→对账→冲销；分包/劳务结算闭环与重复结算拒绝；跨租户/权限隔离。
  - `tests/integration/test_v010_concurrency.py`（3）：并发领用不超发（5 并发 3 成功，余额 10，实际成本 900）、并发验收仅 1 次成功、并发支付不超批准（4 并发 2 成功）+ 幂等重复支付返回同一单。
  - `tests/integration/test_v010_rbac.py`（2）：项目级财务授权不跨项目、`payables.pay` 不含 `manage`、viewer/项目经理权限边界、自审拒绝。
  - `tests/security/test_v010_rls_runtime_evidence.py`（4）：`app_runtime`（非超级、非 owner、无 BYPASSRLS）55 张新表无上下文零行、跨租户写拒绝、tenant_id 不可改、追加表/业务表 DELETE 拒绝、TRUNCATE 拒绝、连接池复用重置。
- 前端：`npx tsc --noEmit` 通过；`npx eslint` 新文件通过；`npx vitest run` → 23 个测试文件 / 93 项通过（原 90 + 新增 3）；`npm run build` 成功（路由级懒加载分块）。
- Ruff / mypy：`ruff check app tests` → All checks passed；`mypy app` → Success (157 files)。
- 版本：`scripts/check_version_consistency.sh` → PASS (0.10.0)。
