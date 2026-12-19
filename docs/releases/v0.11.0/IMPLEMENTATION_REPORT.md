# v0.11.0 实施报告 (IMPLEMENTATION_REPORT)

> 基线：`origin/main` = `189d190b3583ae708dc091421c6c4effc24076bb`（`v0.10.0` Tag 指向同提交）。
> 实施分支：`feature/v0.11.0-business-intelligence`（自 `origin/main` 创建，cherry-pick 规划提交 `c71c6b5` → 本分支 `de33a62`）。
> 规划分支 `feature/v0.11.0-business-intelligence-plan` 保留未改动。
> 本文区分：**规划阶段结论** / **本轮实际实施结果** / **本轮本地测试结果** / **历史测试结果** / **GitHub Actions 结果** / **未解决问题**。
> 本轮未合并 `main`、未创建 Tag/Release、未修改历史迁移 `0001–0020`、未引入 BuildOrder 代码。

## 1. 提交列表（本分支，自基线起）

| 提交 | 说明 |
|------|------|
| `de33a62` | 规划文档（18 篇，来自规划提交 `c71c6b5`，未改动内容） |
| `fd3f53e` | 后端：统一指标、预警、资金计划、变更影响、WBS 成本、迁移 0021–0023、P0 F-1/F-4 修复、集成测试 |
| `ec83bae` | 前端：项目经营工作区 Tabs、企业排行、预警/资金/WBS/变更界面、变更前端面板、API 模块、Vitest |
| `9283e66` | 版本 0.11.0 + 文档治理（README/RBAC/DATABASE/API）+ 迁移演练测试 + 性能验收套件 |
| `fa6c9ee` | 安全测试：business alert 三表运行时 RLS 证据 |

> 注：任务书建议按 Phase 0–8 分别提交；由于后端各 Phase 共用 `metrics.py` 与同一组迁移/测试文件，实际合并为后端/前端/文档/验证四组提交（提交信息内逐项列出 Phase 范围）。全部提交均在实施分支，未推送 `main`。

## 2. Phase 0 — 基线复核与 P0 修复

### 2.1 基线复核
- 核实 `origin/main` = `189d190b3583ae708dc091421c6c4effc24076bb`，`v0.10.0` 附注 Tag 解引用同 SHA。
- 实际文件与规划一致：`workbench/service.py`、`workbench/router.py`、`workbench/cost_summary_router.py`、`cost/quadrants.py`、`budget/service.py`、`tenancy/catalog.py`、`frontend/src/pages/ProjectBusinessWorkspace.tsx`、`EnterpriseWorkbenchPage.tsx`。
- 差异记录：规划文档 `DATABASE_CHANGE_PLAN.md` 迁移顺序为 0021 alert → 0022 change_effective_at → 0023 permissions，任务书 §12.1 要求 0021 alert → 0022 permissions → 0023 change_effective_at；**按任务书采用** `0021_v011_alert_tables` → `0022_v011_permissions` → `0023_v011_change_effective_at`（线性单一 head）。

### 2.2 F-1 修复（企业经营指标口径）
- 修改文件：`backend/app/modules/workbench/service.py`、`schemas.py`、新增 `metrics.py`；`backend/app/modules/cost/quadrants.py`。
- 关键函数：`metrics.get_enterprise_business_metrics`（批量 SQL 聚合：预算/承诺/实际/应付/合同，无逐项目 N+1）、`workbench/service.py::enterprise_workbench`（保留旧响应结构与风险列表，内部改用统一指标）。
- 口径：`actual_amount = business_actual_amount(cost_entries) + legacy_manual_actual_amount(已确认 project_cost_records)`；未履约承诺不计入实际成本；已支付不计入实际成本；`confirmed_cost_amount = actual_amount`；`registered_gross_margin = current_contract_amount - actual_amount`（登记口径，保留 `metric_note`）。
- 发现并修正：v0.10 `quadrants._commitment_totals` 仅统计 `status='active'` 承诺，PO 完全入库后承诺变为 `closed` 导致承诺总额丢失；现改为 `status IN ('active','closed')`（`open` 仅取 active 的未履约额），v0.10 既有断言全部仍通过。`metrics.py` 批量承诺与资金预测 open commitment 同步此语义。
- 遗留兼容：`date_from/date_to` 对合同（`Contract.created_at`）、收款（`PaymentReceipt.received_at`）、计划（`PaymentPlan.planned_date`）与成本（`occurred_at`）过滤与原 v0.9.0 测试一致。

### 2.3 F-4 修复（前后端权限边界）
- 后端：`cost.read` 与 `business.read` 权限保持独立；`/projects/{id}/business/overview` 等新接口使用 `project_data_access("business.read")`，四区继续使用 `cost.read`；未降低后端权限。
- 前端：`frontend/src/pages/ProjectBusinessWorkspace.tsx` 移除 `canBusiness = hasPermission('business.read') || canCost`，改为 `canBusiness = hasPermission('business.read')`；四区卡片仅 `cost.read`，经营 Tabs 仅 `business.read`。
- 测试：`backend/tests/integration/test_v011_business.py::test_f4_cost_read_cannot_call_business_endpoints`（cost-only / business-only / both / none / 跨项目）；`frontend/src/test/v011-business.test.tsx`（cost-only 不调用业务接口、business-only 不调用四区）。

## 3. Phase 1 — 统一指标服务（ADR-001/002）

- 新增 `backend/app/modules/workbench/metrics.py`（约 2600 行）：唯一经营指标计算入口；全部金额 `Decimal` + `q2/q4/q6`，API 以字符串返回。
- 关键函数：`get_project_business_metrics`、`get_enterprise_business_metrics`、`get_project_profit_forecast`、`get_project_cost_variance`、`get_project_cost_trend`、`get_project_cash_overview/aging/forecast`、`get_project_change_impacts/detail`、`get_project_wbs_costs/detail`、`get_enterprise_overview/projects/cost_ranking/risk_ranking`、`get_enterprise_cash_pressure_ranking`、`compute_eac`。
- EAC：`EAC = max(actual_amount + open_commitment_amount, actual_amount)`；`forecast_gross_margin = current_contract_amount - EAC`；`basis='commitment'`；返回 `assumptions` 与 `data_completeness`；`forecast_metric_note` 明确“经营预测口径，不是法定会计利润”。
- 数据缺失：未以 0 假冒（`has_budget`/`has_contract`/`has_commitment` 等完整度标志；比率为 null 当分母为 0）。
- 验证：`test_project_business_metrics_and_profit_forecast` 等（见 TEST_EVIDENCE）。

## 4. Phase 2 — 经营驾驶舱（P1-A）

- 新增路由文件 `backend/app/modules/workbench/business_router.py`，在 `app/main.py` 注册（版本 0.11.0）：
  - 企业：`GET /workbench/enterprise/{overview,projects,cost-ranking,risk-ranking}`（`finance_access("business.read")`；`risk-ranking?dimension=cash_pressure` 额外要求 `business.cashflow.read`；项目范围经 `accessible_project_ids(session, principal, "business.read")`，scope 区分 `tenant`/`projects`）。
  - 项目：`GET /projects/{id}/business/{overview,profit-forecast,cost-trend,cost-variance,wbs-costs,wbs-costs/{wbs_id},change-impacts,change-impacts/{domain}/{change_id}}`（`project_data_access("business.read")`）。
- 旧接口 `/workbench/enterprise`、`/workbench/projects/{id}/business`、`/projects/{id}/business-summary` 保留兼容。
- 前端：`EnterpriseWorkbenchPage.tsx` 增加预算/承诺/实际/已支付/应付未付/未履约承诺/成本风险项目/高风险项目指标卡、成本偏差排行、资金压力排行（来自 `src/api/business.ts`）；`ProjectBusinessWorkspace.tsx` 增加 7 个 Tabs 与 `?tab=` 深链。

## 5. Phase 3 — 成本偏差与持久化预警（P1-B）

- 偏差/趋势：`cost-variance`（project/category/wbs/source；`budget - commitment`、`budget - actual`、`commitment - actual`、`actual/budget`、`commitment/budget`，分母 0 → null）；`cost-trend`（按 `cost_entries.occurred_at`，legacy 按 `project_cost_records.occurred_at`，并在 `date_scope`/响应中标注）。
- 数据库（`0021_v011_alert_tables`）：仅 3 张表 `business_alert_rules` / `business_alert_instances` / `business_alert_events`（ADR-007），未新增 assignments/actions 表；RLS ENABLE+FORCE、租户不可变触发器、events append-only、活跃预警部分唯一索引（fingerprint WHERE status IN OPEN/ASSIGNED/ESCALATED）、全局规则 `tenant_id IS NULL` 只读策略 `p_business_alert_rules_global_read`。全局规则 `tenant_id` 不设 FK，避免 `TRUNCATE tenants CASCADE` 删除系统默认规则（测试隔离与运维一致）。
- 服务 `backend/app/modules/workbench/alerts.py`：`resolve_rules`（租户覆盖优先于全局）、`fingerprint`（sha256 of rule_code+tenant_id+project_id+scope_type+scope_id）、状态机 `ALLOWED_TRANSITIONS` 非法返回 409 `invalid_state`、`evaluate_project`（PostgreSQL `INSERT ... ON CONFLICT (fingerprint) WHERE status IN (...) DO NOTHING`，并发安全；重复评估仅更新 `last_evaluated_at/last_value/trigger_count`；条件消失 → `RECOVERED`）、`assign_alert`、`resolve_alert`（resolve/close/escalate/reopen；写事件 + `audit()`）、`list_alerts`、`get_alert_detail`。
- 规则：11 条种子；`COST_BURN_EXCEEDS_PROGRESS` 与 `OPEN_COMMITMENT_GROWTH` 默认 `enabled=false` 且评估器硬跳过（ADR-004）；依赖缺失数据/分母为 0 不触发。
- 接口：`GET /projects/{id}/business/alerts`、`GET .../alerts/{alert_id}`（`business.alert.read`）；`POST .../{alert_id}/assign`、`POST .../{alert_id}/resolve`、`POST .../alerts/evaluate`（`business.alert.manage`）。GET 无写操作（除评估接口外）。
- 评估入口：`POST /projects/{id}/business/alerts/evaluate`（业务触发）+ 服务函数 `alerts.evaluate_tenant_projects(session, tenant_id)` 可供后台/CLI 调度；未引入消息中间件；**待补**：独立 cron/CLI 脚本（列入遗留项）。
- 前端：`ProjectBusinessWorkspace`「成本预警」Tab：列表、严重度、状态、触发次数、当前值/阈值、处理人、指派、处理/升级/重开/关闭、事件时间线；无 `business.alert.manage` 隐藏所有处理操作（仅前端隐藏，后端强制）。

## 6. Phase 4 — 资金计划与应付账龄（P1-C, ADR-003）

- 不新增应付付款计划表；复用 `accounts_payable`/`payable_items`/`payment_applications`/`payment_application_items`/`supplier_payments`/`payment_reversals`/`cost_commitments`/`cost_commitment_history`。
- 接口 `backend/app/modules/workbench/business_router.py::cash_router`：
  - `GET /projects/{id}/cash-planning/overview`
  - `GET /projects/{id}/cash-planning/aging?as_of&group_by=none|partner|cost_type|source_domain&page&page_size`（五档：未到期/逾期1-30天/逾期31-60天/逾期61-90天/逾期90天以上，仅未付余额，可追溯 `payable_item_id`/来源单据）
  - `GET /projects/{id}/cash-planning/forecast?as_of`（30/60/90 天 horizons：`due_now`、`approved_unpaid`、`forecast`、`total`、`segment_forecast_amount`、`basis`、`assumption`、`data_completeness`）
- 去重：每笔应付仅按未付余额计一次；已批准未付仅把对应部分加速至 day 0（`basis=approved_payment`），不增加总额；未批准申请仅展示不参与合计；未履约承诺（active 且未履约部分）按 90 天均匀分摊计入 `forecast`（`basis=forecast_payment`，`FORECAST_OPEN_COMMITMENT_WINDOW_DAYS=90`，按 `[0, N]` 共 N+1 天分摊，90 天累计恰好等于全额）。
- 权限：`business.cashflow.read`；与 `payables.*` 分离（测试覆盖）。
- 不计算银行余额/资金覆盖率/现金缺口（无银行数据）。

## 7. Phase 5 — 合同及业务变更影响（P1-D, ADR-008）

- 迁移 `0023_v011_change_effective_at`：新增 `purchase_order_changes.effective_at`、`subcontract_changes.effective_at`、`labor_contract_changes.effective_at`（TIMESTAMPTZ NULL）；回填 approved 记录 `effective_at = reviewed_at`。
- 服务层：`procurement/service.py::review_order_change`、`subcontract/service.py::review_change`、`labor/service.py::review_contract_change` 审批通过时写 `effective_at = reviewed_at`；响应 schema 增加可选 `submitted_at/reviewed_at/review_comment/effective_at`。
- 统一视图：`GET /projects/{id}/business/change-impacts` 与 `.../{domain}/{change_id}`（contract/purchase_order/subcontract/labor_contract）；查询时聚合现有记录与快照，不新建统一变更表；只有 `approved` 才影响有效金额与承诺成本；预算影响只读（`budget_amount`/`commitment_after`/`variance`/`read_only=true`）；合同域为收入侧 `cost_impact=null`，`payment_plan_impact` 对比收款计划与有效金额；采购/分包/劳务 `payment_plan_impact.applicable=false`；历史无 `effective_at` 时回退 `reviewed_at` 并标 `effective_at_source`。
- 前端：`ProjectEnterprisePages.tsx` 新增 `ChangePanel` 复用采购订单/分包/劳务现有变更接口（列表/新建草稿/提交/审批/驳回/前后快照/生效时间）；`src/api/business.ts` 增加对应函数；`ChangeImpactsTab` 展示四域变更与详情。

## 8. Phase 6 — 最小 WBS 成本分析（P1-E, ADR-009）

- `GET /projects/{id}/business/wbs-costs`（分页、`include_archived`、`date_from/date_to`）：复用 `four_quadrants(group_by='wbs')` + 内存树汇总（单次查询，无 N+1）；`unallocated`（无 WBS 的业务成本/预算/承诺）与 `legacy_manual`（历史手工成本）单列；节点 `level` 从 1 起。
- `GET /projects/{id}/business/wbs-costs/{wbs_id}`：节点汇总、工程量、预算明细、承诺、成本明细（限 500）、子节点。
- 进度字段 `planned_progress` / `progress_variance` 固定 null，`progress_note` 说明（ADR-004 保留）；`quantity_completion_rate` 仅基于工程量数据，无数据时 null。
- 前端「WBS 成本」Tab：树（缩进）、预算/承诺/实际/偏差/消耗率、未分配/历史手工卡片、节点明细；进度列显示“暂无可靠进度数据”。

## 9. Phase 7 — 前端整合与权限（ADR-005/006）

- 迁移 `0022_v011_permissions`：新增 3 项权限（111 → 114）；`tenancy/catalog.py` 同步；`tenant_owner`/`tenant_admin` 全量；`project_manager` 新增三项；`viewer`/`member`/`quality_inspector` 不加。
- 页面仅扩展 `/enterprise-workbench`、`/projects/:id/business`；无新增顶级路由。
- 前端测试：`frontend/src/test/v011-business.test.tsx`（7 项）；原有测试 93 项未修改且通过（共 100 项）。

## 10. Phase 8 — 数据库迁移与文档治理

- 迁移：`0021_v011_alert_tables` → `0022_v011_permissions` → `0023_v011_change_effective_at`（head 0023；0001–0020 未修改；线性单一 head）。
- 文档：`README.md`（v0.11.0 业务主线）、`docs/RBAC_MATRIX.md`（114 项 + 第 8 节授权边界）、`docs/DATABASE_SCHEMA.md`（第 12 节增补，标注历史章节）、`docs/API_CONTRACTS.md`（第 14 节增补）；`VERSION`、`backend/pyproject.toml`、`frontend/package.json`、`CHANGELOG.md` 统一为 0.11.0；`scripts/check_version_consistency.sh` PASS。
- **未更新**（遗留）：`docs/architecture/MODULE_BOUNDARIES.md`、`docs/architecture/DOMAIN_MODEL.md`（仍为草案历史状态，规划文档已记录；本轮以 README/RBAC/SCHEMA/API 为主，未改动架构草案）。

## 11. 本轮实际测试结果（本地执行，非 GitHub Actions）

| 项 | 命令 | 结果 |
|----|------|------|
| 后端 lint | `ruff check app tests`（backend/.venv） | 通过 |
| 后端类型 | `mypy app` | 通过（161 files） |
| 后端全量 | `TEST_PG_PORT=55432 ... pytest -q` | **426 passed**（191.09s；原 404 项 + 12 集成 + 1 迁移演练 + 3 运行时 RLS + 6 性能） |
| 迁移/安全子集 | `pytest -q tests/db tests/security` | 128 passed（新增前）；新增迁移演练 1 项与运行时 RLS 3 项后包含在 426 全量中 |
| 性能 | `pytest -q -s tests/perf/test_v011_performance.py` | 6 passed（见 PERFORMANCE_REPORT） |
| 前端测试 | `cd frontend && npm test` | **100 passed / 24 files**（原 93 + 7 新增） |
| 前端构建 | `npm run build` | 通过（3.68s，chunk >500kB 警告为既有） |
| 版本一致性 | `bash scripts/check_version_consistency.sh` | PASS (0.11.0) |
| Compose E2E | `E2E_SKIP_INSTALL=1 E2E_RELAX_CAPS=1 bash scripts/e2e/run.sh` | **24 passed**（1.3m，exit 0；真实 compose 栈） |
| GitHub Actions | — | **未执行**（尚未 push/创建 PR；不得将本地结果表述为 Actions 通过） |

历史证据（v0.10.0 Release）：404 后端 / 93 前端 / 24 Playwright 为历史结果，不作为本轮结果。

## 12. 遗留问题（P0/P1/P2）

- **P0**：无未关闭项（F-1、F-4 已修复并有测试）。
- **P1（待办/有限）**：
  1. 预警评估独立 CLI/cron 入口脚本未落盘（仅有 `evaluate_tenant_projects` 服务函数 + HTTP evaluate 端点）；需在部署环境配置调度。
  2. `COST_BURN_EXCEEDS_PROGRESS`、`OPEN_COMMITMENT_GROWTH` 按 ADR-004 禁用/无历史快照，属设计内待裁定，不计缺陷。
  3. `docs/architecture/MODULE_BOUNDARIES.md` / `DOMAIN_MODEL.md` 仍为历史草案（见 §10）。
  4. 前端 `ChangePanel` 仅提供单行变更条目（支持现有后端 `items` 单条场景；多行变更需逐条创建）。
- **P2**：`payables.summary.applied_amount` 语义兼容处理未改动（保留旧返回字段；未新增新字段），按规划仅在后续版本统一；部分批准付款申请未实施；采购/分包/劳务变更仅补齐前端基础面板（无编辑已存在草稿 UI）。
- **P3**：未引入（银行/总账/工资/资金池/招投标/多仓等）。
