# v0.11.0 基线审查（BASELINE_AUDIT）

> 任务：XIANGMU-V0110-STRATEGY-001
> 审查日期：2026-12-19
> 基线：`origin/main` = `189d190b3583ae708dc091421c6c4effc24076bb`（v0.10.0 发布合并提交）
> 审查分支：`feature/v0.11.0-business-intelligence-plan`（基于 `origin/main`）
> 范围：全量代码审查、发布基线核验、测试与 CI 证据核查；**不实施业务代码**

---

## 1. Git 与发布基线

| 项 | 值 |
|---|---|
| 当前分支（审查开始） | `feature/v0.10.0-enterprise-cost`（提交 `246b3b7`，为发布合并的父提交） |
| 本地 `main` | `b833dff2e2ece322b1c911f14d4f1c64899c09ad`（落后 origin/main 1 个合并提交） |
| `origin/main`（审查基线） | `189d190b3583ae708dc091421c6c4effc24076bb` |
| `origin/main` 提交信息 | `Merge pull request #37 from yaoyongli1974-dotcom/feature/v0.10.0-enterprise-cost` |
| `git describe --tags origin/main` | `v0.10.0` |
| `v0.10.0` Tag 指向 | `189d190b3583ae708dc091421c6c4effc24076bb`（同 origin/main） |
| `merge-base origin/main v0.10.0` | `189d190b3583ae708dc091421c6c4effc24076bb` |
| `git diff v0.10.0..origin/main` | 空（无后续提交） |
| 工作区 | 干净（`git status --short` 无输出） |
| PR #37 | MERGED，merge commit `189d190b…`，mergedAt `2026-12-18T06:08:27Z` |
| GitHub Release | `Xiangmu v0.10.0`，tag `v0.10.0`，非草稿/非预发布，publishedAt `2026-12-18T06:13:44Z` |
| 发布流水线 | release run `50237645902` success；CI main run `50237572954` success |
| 规划分支 | `feature/v0.11.0-business-intelligence-plan` 自 `origin/main` 创建 |

结论：**origin/main 仍为 v0.10.0 发布提交，无后续提交**。本轮以 `189d190b…` 为审查基线。

### 1.1 版本号一致性

`bash scripts/check_version_consistency.sh` 输出：`PASS (0.10.0)`。

| 文件 | 版本 |
|---|---|
| `VERSION` | 0.10.0 |
| `backend/pyproject.toml` | 0.10.0 |
| `frontend/package.json` | 0.10.0 |
| `docs/RELEASE_NOTES_v0.10.0.md` | v0.10.0 |
| Alembic HEAD | `0020_v010_business_tables`（`down_revision = 0019_v010_budget_partners`） |

### 1.2 文档一致性核验（本轮实测）

| 文档 | 声明的版本/数量 | 实际代码 | 状态 |
|---|---|---|---|
| `README.md` | 当前版本 **v0.9.1** | v0.10.0 | ❌ 过期（仍写 v0.9.1） |
| `docs/DATABASE_SCHEMA.md` | **v0.2.0**，迁移至 0008 | HEAD 0020，113 表 | ❌ 过期 |
| `docs/API_CONTRACTS.md` | **v0.2.0**，模块 source 不含 v0.10 | 530 条路由 | ❌ 过期 |
| `docs/RBAC_MATRIX.md` | **77** 项权限 | `tenancy/catalog.py` 去重 **111** 项 | ❌ 过期（应为 111） |
| `docs/architecture/MODULE_BOUNDARIES.md` | 状态：**草稿**（BCP-STRATEGY-001 基线） | — | ⚠️ 未定稿 |
| `docs/architecture/DOMAIN_MODEL.md` | 状态：**草稿**（BCP-STRATEGY-001 基线） | — | ⚠️ 未定稿 |
| `CHANGELOG.md` | 含 v0.10.0 条目（419 行） | — | ✅ 可用 |

> 以上均为文档一致性问题，本轮**仅记录与给出修正建议，不改动业务代码**；文档修订随 v0.11.0 规划文档一并治理（见 `REVIEW_REPORT.md` 与 §"文档治理建议"）。

---

## 2. 后端代码审查

### 2.1 规模与结构

`backend/app/modules/` 共 27 个模块目录。核心 v0.10 成本域及关联模块（按 `*.py` 行数）：

| 模块 | 行数 | 文件 |
|---|---|---|
| workbench | 1423 | `service.py`（1423 行，含 `enterprise_workbench` / `project_business_summary`）、`router.py`、`cost_summary.py`、`cost_summary_router.py`、`schemas.py` |
| cost | 2396 | `models.py`、`ledger.py`、`quadrants.py`、`quadrants_router.py`、`router.py`、`service.py`、`schemas.py` |
| payables | 1245 | `models.py`、`service.py`、`router.py`、`schemas.py` |
| budget | 1231 | `models.py`、`service.py`、`router.py`、`schemas.py` |
| contracts | 2551 | `models.py`、`service.py`、`router.py`、`access.py`、`schemas.py` |
| procurement | 1467 | `models.py`、`service.py`、`router.py`、`schemas.py` |
| subcontract | 1310 | 同上 |
| materials | 1392 | 同上 |
| labor | 1562 | 同上 |
| project | 1592 | `models.py`、`repository.py`、`router.py`、`service.py`、`schemas.py` |
| wbs | 950 | `models.py`、`router.py`、`service.py`、`schemas.py` |
| tasks | 1703 | 同上 |
| engineering | 423 | `models.py`、`repository.py`、`router.py`、`service.py`、`schemas.py` |
| audit | 311 | `diff.py`、`models.py`、`repository.py`、`router.py`、`service.py` |
| tenancy | 1070 | `catalog.py`、`models.py`、`router.py`、`schemas.py`、`service.py` |
| organization | 936 | 同上 |
| partners | 227 | `models.py`、`router.py`、`schemas.py` |
| quantity | — | `models.py`（`QuantityItem`/`QuantityRevision`/`QuantityProgressEntry`/`QuantityProgressHistory`/`TaskQuantityLink`） |

全量手工扫描 `router.py` / `*router*.py`：**530 条 HTTP 路由**。

### 2.2 统一成本归集机制（`cost/ledger.py` + `cost/quadrants.py`）

- **写入统一**：`cost/ledger.py` 提供 `post_commitment` / `adjust_commitment` / `fulfil_commitment` / `close_commitment` / `post_actual` / `reverse_actual`，由各域 service 在**同一事务内**调用（不引入 Outbox/消息中间件）。
- **来源唯一键防重**：`cost_commitments` 唯一约束 `(tenant_id, source_domain, source_id, source_line_id)`；`post_commitment` 幂等（同金额同状态直接返回，否则 `commitment_conflict`）。
- **实际成本写入点（已定位）**：`materials/service.py:466`（领用）、`subcontract/service.py:639`（结算）、`labor/service.py:746`（结算）；冲销 `materials/service.py:537`。**采购入库不写实际成本**（符合“入库≠项目实际成本，领用才归集”原则）。
- **承诺调整写入点**：`procurement/service.py:341/369/500`（订单审批、取消、关闭、订单变更审批）、`subcontract/service.py:325`、`labor/service.py:354`（变更审批）。
- **四区汇总**：`cost/quadrants.py::four_quadrants` 读取 `budget.service.effective_budget_totals`（预算）+ `cost_entries` + `project_cost_records`（legacy 手工）+ `cost_commitments`（仅 `status='active'`）+ `payables`（`accounts_payable`/`supplier_payments`/`payment_reversals`/`payment_applications`）。返回 `budget_amount`、`commitment_amount`、`fulfilled_commitment_amount`、`open_commitment_amount`、`actual_amount`、`business_actual_amount`、`legacy_manual_actual_amount`、`paid_amount`、`budget_remaining`、`unpaid_amount`、`payable_total_amount`、`applied_payment_amount`、`approved_payment_amount`、`approved_unpaid_amount`、`reversal_amount` 等；支持 `group_by=category|wbs` 与 `date_from/date_to`。
- **对账（10 类检查）**：`PO_RECEIPT`、`RECEIPT_STOCK`、`STOCK_LEDGER`、`ISSUE_COST`、`SUBCONTRACT_SETTLE`、`LABOR_SETTLE`、`SETTLE_PAYABLE`、`PAYABLE_PAYMENT`、`QUADRANT_SOURCE`、`LEGACY_COST_OVERLAP`（`quadrants.py::_run_checks`）。差异持久化到 `cost_reconciliation_runs/issues`，不静默修正。

**已识别之口径/实现细节（需在 v0.11.0 文档化或复核）**：
- `four_quadrants` 中 `budget_remaining = budget_amount - actual_amount`（不含承诺）；`commitment_over_budget = commitment_total > budget_amount`、`actual_over_budget = actual_total > budget_amount`。
- 仅 `status='active'` 的承诺计入；取消/关闭承诺被排除（其历史通过 `cost_commitment_history` 保留）。
- `pending_commitment_amount` 取 `submitted` 状态的采购订单/分包/劳务合同合计（**不创建 CostCommitment**，仅用于展示“待审批承诺”）。
- 实际成本允许 legacy 手工 `ProjectCostRecord(status='confirmed')` 与业务 `cost_entries` 并存，并通过对账 `LEGACY_COST_OVERLAP` 检查重叠。
- `date_from/date_to` 对预算/承诺/应付**不生效**（仅作用于 actual 的 `occurred_at`），四区不是同一时间口径——需在 `METRIC_DICTIONARY.md` 明确。

### 2.3 企业经营与企业工作台（`workbench/service.py`）

- `enterprise_workbench`（`/workbench/enterprise`）：**仅聚合 `Contract`（status=active）+ `PaymentPlan` + `PaymentReceipt` + `ProjectCostRecord`（status confirmed/unconfirmed）+ `ContractChange`（submitted 计数）**。
  - **关键发现 F-1**：`/workbench/enterprise` 与 `/workbench/projects/{id}/business` **完全不读取 v0.10 的 `cost_commitments`/`cost_entries`/`account_payables`/`project_budgets`**。因此企业驾驶舱未覆盖“预算/承诺/实际/已支付/应付未付”四区，`registered_gross_margin = current_contract_amount - confirmed_cost` 使用的是 legacy 手工成本 `ProjectCostRecord`。→ **v0.11.0 企业经营驾驶舱的核心缺口**。
  - 权限：`finance_access("business.read")` 门禁；`_project_scope` 用 `contracts.access.accessible_project_ids(..., "business.read")` 收敛可见项目集合（租户管理员 = 全量）。
  - 查询方式：多张源表按 `project_ids` 一次 `IN` 查询后 Python 侧分组，无逐项目 N+1 循环（结构性良好），但**逐 `project` 循环做字段计算/组装**（`for project in projects`），项目数大时内存与循环为线性，可接受但需压测。
  - 风险规则为**即时计算**（contract_missing / contract_incomplete / overdue_payment_plan / overdue_receivable / pending_contract_change / cost_over_contract / abnormal_project_status），**不持久化**、无状态机、无处理记录。
- `project_business_summary`（`/workbench/projects/{id}/business`）：直接调用 `enterprise_workbench(project_id=...)` 取首行。**不含预算、承诺、实际四区、应付未付**。
- `project_business_summary`（`workbench/cost_summary.py`，`/projects/{project_id}/business-summary`）：复用 `cost.quadrants.four_quadrants(group_by="category")` 并附加 3 条即时风险（`commitment_over_budget` / `actual_over_budget` / `unpaid_payables`）。**存在两套“项目经营摘要”接口**（`/workbench/projects/{id}/business` 与 `/projects/{id}/business-summary`），口径不同，需在 v0.11.0 统一/收敛。
- `workbench_summary`（`/workbench/summary`）、`project_summary`（`/workbench/projects/{id}`）、`execution_summary`（`/workbench/projects/{id}/execution`）为早期版本能力，使用 `workbench.read`。

### 2.4 应付款与账龄（`payables`）

- 模型：`accounts_payable`/`payable_items`/`payment_applications`/`payment_application_items`/`supplier_payments`/`supplier_payment_items`/`payment_reversals`/`payment_reversal_items`。
- 流程：`create_application` → `submit_application` → `review_application`（禁止自审 `forbid_self_review`）→ `register_payment`（幂等）→ `create_reversal`（保留原记录）。
- `summary`（`/payables/summary`）：`total_payable`、`paid_amount`（净支付额）、`unpaid_amount = total_payable - paid_amount`、`applied_amount`（= Σ(item.amount - item.paid_amount)，即“未支付应付款余额”，**命名与实际语义不一致，为 P2**）、`approved_unpaid_amount = max(approved - paid, 0)`。
- `aging`（`/payables/aging`）：按 `PayableItem.due_date` 与 `as_of`（默认今日）分桶：`未到期/逾期1-30天/逾期31-60天/逾期61-90天/逾期90天以上`，仅统计 `unpaid = amount - paid_amount > 0`；**暂未按往来方/成本类型拆分，未包含付款申请维度与未来 30/60/90 天预测**。
- 未付款申请维度：`payment_applications.status`（draft/submitted/approved/cancelled）可支持“未批准/已批准未支付”，但尚无专门聚合接口。

### 2.5 变更能力（合同/采购/分包/劳务）

| 域 | 变更模型 | 审批后对成本/承诺影响 | 快照 | 生效时间 |
|---|---|---|---|---|
| 合同（收入侧）`contract_changes` | `amount_delta`/`proposed_amount`/`status`/`effective_at` | ❌ 不影响成本承诺（收入侧合同） | 无（有 `contract_versions`） | 有 `effective_at`（审批时写入） |
| 采购订单 `purchase_order_changes` | `amount_delta`/`before_snapshot`/`after_snapshot`/`status` | ✅ 审批时 `ledger.adjust_commitment`（`procurement/service.py:500`），`change_version+1` | 有 JSONB 前后快照 | ❌ 无 `effective_at` |
| 分包 `subcontract_changes` | 同上 | ✅ `ledger.adjust_commitment`（`subcontract/service.py:325`） | 有 | ❌ 无 |
| 劳务 `labor_contract_changes` | 同上 | ✅ `ledger.adjust_commitment`（`labor/service.py:354`） | 有 | ❌ 无 |
| 预算调整 `project_budget_adjustments` | 版本化（新版本，保留历史） | ✅ 通过 `effective_budget_totals` 生效 | 版本 | 版本生效 |

- 变更状态机一致：`draft → submitted → approved/rejected/cancelled`（CHECK 约束）。
- 审批后**不回写原合同金额为覆盖式**：采购/分包/劳务通过 `adjust_commitment` 调整承诺；合同通过 `contract.current_amount` 更新并新增 `contract_versions` 记录（保留版本历史）。
- **关键缺口 F-2**：采购/分包/劳务变更**无 `effective_at` 字段**，影响“变更生效时间口径”的追溯；现有快照为 JSONB，缺少统一的“变更影响成本/预算/资金计划”汇总视图。

### 2.6 预算（`budget`）

- 模型：`project_budgets`（含 `effective_version_id`）/`project_budget_versions`/`project_budget_items`/`project_budget_adjustments`/`project_budget_adjustment_items`/`project_budget_approvals`。
- `effective_budget_totals` 被 `cost/quadrants.py` 复用为四区预算来源（单一有效版本）。
- 预算调整生成新版本并保留历史；审批记录在 `project_budget_approvals`。

### 2.7 WBS / 工程量 / 进度

- `wbs_nodes`（树形 `parent_id`，`UniqueConstraint(tenant_id, project_id, code)`、复合自引用 FK）。
- `quantity_items`（`wbs_node_id` 可空，`planned_quantity`/`approved_quantity`/`completed_quantity`，CHECK `completed <= approved`）；`quantity_progress_entries`（declared/confirmed/rejected/cancelled，`confirmed` 计入 `completed_quantity`，有 `submitted_at`/`reviewed_at` 时间戳）；`quantity_progress_history`（append-only）。
- `project_tasks` 有 `progress`（0-100）、`planned_start_at/planned_end_at/actual_start_at/actual_end_at`、`status`；`task_quantity_links` 关联任务与工程量。
- **关键发现 F-3**：`cost_entries`/`cost_commitments` 有 `wbs_node_id` 可空；`budget_items` 有 `wbs_node_id` 可空；`four_quadrants(group_by='wbs')` 已能按 WBS 汇总预算/承诺/实际。但**尚未把工程量/进度与成本按 WBS 联动**（无联合接口）；`quantity_progress_entries` 有 `submitted_at/reviewed_at` 可用于时间切片，但进度记录无专门“期间”字段；无 WBS 的历史成本以 `wbs_node_id=NULL` 归入“未分配”。

### 2.8 事务、审计、幂等、并发

- 事务：service 内 `session.commit()`，多域联动在同一 session 事务（如验收+入库、结算+成本+应付）。
- 审计：`v010_common.audit` 封装 `record_audit`，各域写 `audit_events`。
- 幂等：`v010_common.check_idempotency` + `request_fingerprint`（SHA256）。
- 锁顺序：`contracts/service.py::_lock_change_in_contract_order`、`contracts/service.py::_get_contract_locked`；测试 `test_v010_lock_order.py` 验证无死锁。
- 自审禁止：`v010_common.forbid_self_review`。
- 金额精度：统一 `v010_common.q2/q4/q6` + `Numeric(18,2)/(18,4)`，无 float（`cost_summary.py` 存在一处 `float(data["unpaid_amount"]) > 0` 仅作布尔判定，不影响金额）。

### 2.9 权限与租户隔离

- 权限目录 `tenancy/catalog.py`：**111** 项（本轮脚本去重实测）。内置角色：`tenant_owner`、`tenant_admin`（全量 111）、`project_manager`、`quality_inspector`、`member`（tenant 作用域）、`viewer`。
- 项目级数据访问：`v010_scope.project_data_access(permission)`、`v010_scope.row_project_access`、`contracts.access.accessible_project_ids`（租户管理员 None=全量；否则按 tenant-scope 授权或项目角色授权收敛）。
- **关键发现 F-4（权限不一致）**：
  - 后端 `/workbench/projects/{id}/business` 用 `project_access("workbench.read")`；`/projects/{id}/business-summary` 用 `project_data_access("business.read")`；`/workbench/enterprise` 用 `finance_access("business.read")`；`/projects/{id}/cost/four-quadrants` 用 `project_data_access("cost.read")`。
  - 前端 `ProjectBusinessTab.tsx`（`hasPermission('workbench.read')` 调 `getProjectBusiness`）、`ProjectDetailPage.tsx` 对 business tab 判定用 `workbench.read`/`contract.read`；`EnterpriseWorkbenchPage.tsx` 用 `business.read`；`ProjectBusinessWorkspace.tsx` 用 `business.read || cost.read` 调 `getBusinessSummary`/`getFourQuadrants`。
  - `viewer`/`member`/`quality_inspector` 角色**不含 `business.read`**（但含 `cost.read`/`contract.read`）：`/workbench/enterprise` 与 `/projects/{id}/business-summary` 对其 403，而 UI 可能仍显示入口或反之。需在 `RBAC_IMPACT_ANALYSIS.md` 统一口径。
- RLS：v0.10 新表在迁移 `0019`/`0020` 中 `ENABLE + FORCE ROW LEVEL SECURITY`（`p_{table}_tenant_isolation` 策略 `tenant_id = app_current_tenant()`），`forbid_tenant_id_change()` BEFORE UPDATE 触发器，`app_runtime` 最小授权（append-only 表仅 SELECT/INSERT）。本轮确认 `0020` 通过 `_rls()` 循环覆盖 44 张新表 + `0019` 12 张（合计 56）。

---

## 3. 前端审查

### 3.1 路由与页面（`frontend/src/router.tsx`）

已存在（v0.10.0）：`/dashboard`、`/enterprise-workbench`、`/projects/:id`（含 tabs：business/wbs-quantity/engineering/quality/execution/commissioning/workbench）、`/projects/:id/budget`、`/projects/:id/procurement/{requests,orders,receipts}`、`/projects/:id/subcontracts[/measurements|/settlements]`、`/projects/:id/materials[/stock|/returns]`、`/projects/:id/labor[/work-records|/settlements]`、`/projects/:id/payables`、`/projects/:id/payment-applications`、`/projects/:id/payments`、`/projects/:id/cost/reconciliation`、`/projects/:id/business`、`/costs`、`/contracts`、`/contracts/:id`、`/receivables`、`/documents`、`/settings/roles`、`/settings/audit`。

- 所有 v0.10 页面对应模块经懒加载（`wrapLazy(<Lazy...>)`）。
- **未见独立页面的能力**：材料退货（`MaterialReturnsPage` 已有路由 `/materials/returns`）、分包/劳务变更（**无独立变更页面路由**）、材料调整（无独立页面）、劳务计量单（无独立页面）——对应 P2 项 #8，需在 `P2_DISPOSITION_MATRIX.md` 评估。需核对：`/subcontracts`、`/labor` 页面是否内含变更/计量入口。
- **无 v0.11.0 规划的新页面**（cost-variance、cost-alerts、cash-planning、wbs-cost-analysis、business-forecast 等尚未存在）。

### 3.2 真实 API 调用与 Mock 检查

- `EnterpriseWorkbenchPage.tsx`：`useQuery(getEnterpriseWorkbench({project_id,date_from,date_to}))`，筛选条件传后端；渲染 `overview` 指标卡 + `projects` 表 + `risks` 表；日期范围展示 `overview.date_from/date_to`。✅ 真实 API。
- `ProjectBusinessWorkspace.tsx`：调用 `getFourQuadrants`、`getQuadrantDetail`、`getBusinessSummary`、`listPayables`、`listPaymentApplications`、`listSupplierPayments`；四区指标卡（目标成本/有效承诺/实际成本/已支付/预算余额/未履约承诺/未支付应付/待审批承诺）。金额以字符串 `String(v)` 渲染（Decimal 安全）。✅ 真实 API。
- `ProjectBusinessTab.tsx`：调用 `getProjectBusiness`（`/workbench/projects/{id}/business`）与 `listProjectContracts`。含 `METRIC_NOTE = '登记口径毛利=当前合同金额-累计确认成本，不等同于财务会计利润'`——已正确声明管理口径。✅
- 生产代码未发现 Mock/硬编码统计（`mock` 仅出现在 `frontend/src/test/`）。

### 3.3 前端问题记录

- **F-4 延伸**：入口权限判定与后端权限码不完全一致（见 §2.9）。`ProjectBusinessWorkspace` 同时 gate `cost.read`/`business.read`/`payables.read`，但 `getBusinessSummary` 后端要求 `business.read`，仅持 `cost.read` 的用户进入页面后 `summary` 会 403（`enabled: canBusiness`，`canBusiness = business.read || cost.read` 会把 `cost.read` 用户纳入，但调用 403 → 错误态）。需修正。
- `ProjectBusinessWorkspace` 中已支付 tab 明细来自 `getQuadrantDetail('paid')`（`cost.read`），经营摘要来自 `business-summary`（`business.read`）——权限边界交叉。
- 前端测试：`23 文件 / 93 用例`（本轮实跑通过），含 `v010-flows.test.tsx`、`project-business.test.tsx`。

---

## 4. 数据库审查摘要（以迁移与模型为准）

- 迁移链 `0001` → `0020`，HEAD `0020_v010_business_tables`（`down_revision=0019_v010_budget_partners`）。**历史 0001–0020 不可修改**。
- v0.10 新增表：`0019` 12 张（budget + partners）+ `0020` 44 张（cost/采购/分包/材料/劳务/应付）= 56 张；数据库总表 113（Release Notes 记载）。
- 约束：新表带复合外键 `(project_id, tenant_id) → (projects.id, projects.tenant_id)`、`UniqueConstraint` 防重、`CheckConstraint` 状态/金额/非负、`Index`。金额列 `Numeric(18,2)`（数量 `Numeric(18,4)`）。
- RLS：`0019`/`0020` 均 `_rls()` 全表 `ENABLE + FORCE ROW LEVEL SECURITY` + 租户策略 + `trg_{table}_tenant_immutable` 触发器 + `app_runtime` 最小授权（append-only 仅 SELECT/INSERT）。
- 幂等键：`idempotency_key`/`request_fingerprint` 见 v0.9.0/v0.10 表（如 `purchase_receipts`、`supplier_payments`）；v0.10 明确重复防重唯一约束。
- 与 `docs/DATABASE_SCHEMA.md`（声称 v0.2.0）严重不同步——需治理。

---

## 5. 测试与 CI 证据

### 5.1 本轮本地实际执行（2026-12-19，本轮新证据）

| 检查 | 命令 | 结果 |
|---|---|---|
| 版本一致性 | `bash scripts/check_version_consistency.sh` | **PASS (0.10.0)**，exit 0 |
| 后端全量（真实 PG17） | `pytest -q`（专用测试库 `xiangmu_test`，临时容器 `xm-pg-v011-review` + 现有 redis `:56379`） | **404 passed in 164.90s**，exit 0 |
| 前端单测 | `cd frontend && npm test` | **23 files / 93 tests passed**，exit 0 |
| 前端构建 | `cd frontend && npm run build` | **✓ built**（有 chunk >500kB 警告），exit 0 |
| 单元测试（无 DB） | `pytest -q tests/unit`（未配 DB 时） | 46 skipped（依赖 PG，未在无 DB 环境执行；已由全量 404 覆盖） |
| Compose E2E | `bash scripts/e2e/run.sh` | **未执行**（本轮未启动 Compose 全栈；为历史证据，见下） |

> 说明：本轮未复跑 Compose Playwright E2E；引用 v0.10.0 发布时 24 passed 为**历史证据**。

### 5.2 GitHub Actions 历史证据（本轮经 `gh` 核实）

| Run | Workflow | 结果 | 说明 |
|---|---|---|---|
| `50237645902` | Release (`v0.10.0`) | success | 发布流水线（4m45s） |
| `50237572954` | CI (`main` push) | success | v0.10.0 合并后 CI（3m45s） |
| `50236891482` | CI (PR #37) | success | PR CI |
| `50236891469` | Security (PR #37) | success | Secret/依赖安全扫描 |

- Release Notes 记载发布基线 CI 13/13 success、Playwright 24 passed、专项 2 passed——**带时间的历史结论，非本轮重跑**。
- `gh release view v0.10.0`：存在，tag 与 main 一致。

### 5.3 测试覆盖要点（按领域）

- `tests/integration/test_v010_flows.py`（4）：预算生命周期与单一生效版本、采购-材料-成本闭环、分包与劳务闭环、跨租户与权限隔离。
- `test_v010_rbac.py`（2）：项目级财务授权不越界 + 付款权限分离、自审禁止 + 审计拒绝记录。
- `test_v010_concurrency.py`（3）：并发领用不超发、并发验收不超收、并发支付与重复幂等。
- `test_v010_lock_order.py`（2）：锁顺序（合同先于子表）、并发计划/收款/冲销无死锁。
- `tests/security/test_v010_rls_runtime_evidence.py`（4）：RLS 运行时（非超级/非 owner/无 BYPASSRLS）。
- `tests/db/`：迁移 fresh install / upgrade / RLS migrations / 各版本 constraint 与 upgrade drill。
- 前端：`v010-flows.test.tsx`（四区 Decimal 渲染、预算调整、应付与付款页）、`project-business.test.tsx`。

---

## 6. 基线审查结论

1. **基线锁定**：`origin/main` = `189d190b3583ae708dc091421c6c4effc24076bb`（= `v0.10.0` Tag，无后续提交）。工作区干净。
2. **版本一致性**：VERSION / pyproject / package.json 均 `0.10.0`，脚本 PASS。
3. **文档一致性**：README（v0.9.1）、DATABASE_SCHEMA（v0.2.0）、API_CONTRACTS（v0.2.0）、RBAC_MATRIX（77 项）均**落后于代码**；MODULE_BOUNDARIES / DOMAIN_MODEL 仍为战略基线**草稿**。建议随 v0.11.0 治理（见 `REVIEW_REPORT.md`）。
4. **v0.10.0 能力真实状态**：成本四区（预算来源/承诺/实际/已支付）、预算版本、采购/分包/材料/劳务、统一应付-申请-支付-冲销、10 类成本对账、RLS/权限/幂等/并发均有真实实现与测试覆盖；**存在 v0.10 数据未接入企业/项目经营驾驶舱（F-1）、项目经营摘要双接口口径不一、前端与后端权限码不一致（F-4）、采购/分包/劳务变更缺 `effective_at`（F-2）、WBS 进度与成本未联动（F-3）** 等缺口。
5. **本轮验证**：后端 404 passed、前端 93 passed、前端构建通过、版本脚本通过（均为本轮 2026-12-19 实测）；Compose E2E 本轮未执行。
