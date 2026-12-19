# 建筑项目管理平台 v0.11.0 发布说明

- 版本：v0.11.0
- 发布日期：2026-12-19
- 发布提交：`b0fe5d54cc571ff236da57f90f079d9adccdaab7`（PR #38 Squash Merge）
- 代码基线：`v0.10.0`（`189d190b3583ae708dc091421c6c4effc24076bb`）
- 数据库迁移 HEAD：`0023_v011_change_effective_at`
- 权限目录：111 → 114 项

> 本版本为「施工企业项目经营决策与成本风险控制版本」，在 v0.10.0 成本业务闭环之上增加经营分析、成本偏差、风险预警、资金计划、变更影响与 WBS 成本分析能力。经营预测指标为管理口径，不等同于法定财务报表或财务确认利润。

## 1. 版本概述

v0.11.0 将平台能力从「项目业务记录 → 成本核算」推进到「经营分析 → 风险预警 → 资金需求预测 → 管理决策」，核心业务链保持与 v0.10.0 成本四区（预算 / 承诺 / 实际 / 已支付）一致，不新建重复成本金额表，不替代财务总账或银行系统。

主要交付：

1. 修复 F-1：企业经营驾驶舱接入 v0.10 成本四区与有效预算，不再以 legacy `project_cost_records` 作为主数据源。
2. 修复 F-4：前端 `cost.read` 与 `business.read` 权限边界与后端一致，消除仅 `cost.read` 用户调用经营摘要的 403。
3. 新增统一经营指标服务（`backend/app/modules/workbench/metrics.py`），企业与项目共用同一计算口径与批量 SQL。
4. 新增企业 / 项目经营驾驶舱接口与页面扩展。
5. 新增成本偏差分析、成本趋势与持久化预警（规则、实例、事件、状态机、并发去重）。
6. 新增应付账龄增强与 30/60/90 天资金需求预测（不新增应付付款计划表，去重计算）。
7. 新增合同 / 采购 / 分包 / 劳务四域变更影响分析，新增 `effective_at` 字段并回填历史已批准变更。
8. 新增最小范围 WBS 成本汇总与明细（含未分配成本与历史手工成本）。
9. 新增 3 项权限并完成 RLS / 审计 / 文档治理与版本一致性更新。

## 2. 主要功能

### 2.1 统一经营指标服务

- 唯一计算入口：`workbench/metrics.py`。
  - 预算：复用 `budget.service.effective_budget_totals`（有效预算版本）。
  - 承诺 / 实际 / 支付：复用四区语义（`cost.quadrants`），企业级采用批量 SQL 聚合，避免逐项目调用形成 N+1。
  - 实际成本：`actual_amount = business_actual_amount + legacy_manual_actual_amount`；业务实际来自 `cost_entries`，历史手工实际来自已确认 `project_cost_records`，两者可区分且不重复计数。
  - 支付金额、采购入库金额、未履约承诺均不直接计为实际成本。
- 承诺口径调整：`cost_commitments` 统计包含 `active` 与 `closed`（已完全履约关闭）记录；「未履约承诺」仅取 `active` 且 `commitment_amount - fulfilled_amount > 0` 的部分。四区与经营指标口径保持一致。
- EAC（完工估算，管理口径，ADR-002）：
  - `EAC = max(actual_amount + open_commitment_amount, actual_amount)`
  - `forecast_gross_margin = current_contract_amount - EAC`
  - 返回 `basis = commitment`、`assumptions`、`data_completeness`。
  - `current_contract_amount` 为当前有效合同额，不是已确认收入；`forecast_gross_margin` 为管理预测口径，不等同于会计利润。保留的 `registered_gross_margin` 为登记口径。

### 2.2 企业经营驾驶舱

新增接口（权限 `business.read`）：

- `GET /api/v1/workbench/enterprise/overview`
- `GET /api/v1/workbench/enterprise/projects`
- `GET /api/v1/workbench/enterprise/cost-ranking`
- `GET /api/v1/workbench/enterprise/risk-ranking`（`dimension=risk|cash_pressure`）

旧接口 `GET /api/v1/workbench/enterprise` 保留兼容，内部切换为统一指标服务，返回项目总数 / 在建 / 完工 / 暂停、合同额、预算额、承诺、实际成本、已支付、应付未付、EAC、预计毛利、成本风险项目数、高风险项目数、成本偏差排行与资金压力排行等。

- 企业级项目范围通过 `accessible_project_ids(principal, "business.read")` 约束（租户管理员全租户，其他用户仅授权项目，`scope = tenant | projects`）。
- 合同额不被称作确认收入；已支付金额不被称作实际成本；应付未付与未履约承诺不相加。
- 前端扩展 `/enterprise-workbench` 页面：新增指标卡、成本偏差排行与资金压力排行。

### 2.3 项目经营分析

新增接口（权限 `business.read`，项目范围校验）：

- `GET /api/v1/projects/{project_id}/business/overview`
- `GET /api/v1/projects/{project_id}/business/profit-forecast`
- `GET /api/v1/projects/{project_id}/business/cost-trend`
- `GET /api/v1/projects/{project_id}/business/cost-variance`

旧接口 `GET /api/v1/workbench/projects/{project_id}/business` 与 `GET /api/v1/projects/{project_id}/business-summary` 保留兼容并标记 deprecated（未删除）。

项目经营总览包含：当前有效合同额、有效预算、承诺成本、实际成本、已支付、应付未付、未履约承诺、预算剩余、EAC、预计毛利 / 毛利率、成本风险、资金需求与数据完整度。

前端 `/projects/:id/business` 扩展为多 Tab 项目经营工作区（经营总览 / 成本偏差 / 成本预警 / 资金计划 / WBS 成本 / 变更影响 / 经营预测），支持 `?tab=` 深链；原有四区卡片、明细、应付 / 付款展示与成本对账页面保留。

### 2.4 成本偏差与成本风险预警

成本偏差分析（复用四区，不新增金额表）：

- 维度：`project | category | wbs | source`。
- 指标：`budget - commitment`、`budget - actual`、`commitment - actual`、`actual / budget`、`commitment / budget`；分母为 0 时比例返回 `null`。
- 成本趋势按 `cost_entries.occurred_at` 聚合（月 / 周），legacy 手工成本单独列示并标注时间限制。

持久化预警（迁移 `0021_v011_alert_tables`，新增 3 张表）：

- `business_alert_rules`（含租户覆盖规则与 `tenant_id IS NULL` 的全局默认规则，租户规则优先）。
- `business_alert_instances`（指纹 `sha256(rule_code + tenant_id + project_id + scope_type + scope_id)`，活跃状态部分唯一索引防重复）。
- `business_alert_events`（append-only，运行账号仅 SELECT/INSERT，无 UPDATE/DELETE）。
- 三张表均 ENABLE + FORCE RLS、租户不可变触发器与最小权限；全局规则通过单独只读策略允许各租户读取，且租户不可写全局规则。

内置 11 条规则：`COMMITMENT_OVER_BUDGET`、`ACTUAL_OVER_BUDGET`、`COST_BURN_EXCEEDS_PROGRESS`（禁用）、`CATEGORY_PERSISTENT_OVERSPEND`、`OPEN_COMMITMENT_GROWTH`（禁用）、`MATERIAL_ISSUE_GROWTH`、`SUBCONTRACT_LABOR_OVER_BUDGET`、`BUDGET_ADJUST_FREQUENCY`、`EAC_OVER_BUDGET`、`OVERDUE_PAYABLE`、`PAYMENT_APPLICATION_STALE`。

接口：

- `GET /api/v1/projects/{project_id}/business/alerts`
- `GET /api/v1/projects/{project_id}/business/alerts/{alert_id}`
- `POST /api/v1/projects/{project_id}/business/alerts/{alert_id}/assign`
- `POST /api/v1/projects/{project_id}/business/alerts/{alert_id}/resolve`
- `POST /api/v1/projects/{project_id}/business/alerts/evaluate`（`business.alert.manage`）

状态机：`OPEN / ASSIGNED / ESCALATED / RESOLVED / RECOVERED / CLOSED`，非法转换返回 `409 invalid_state`；状态变化写入事件与审计记录；重复评估通过唯一索引 `ON CONFLICT DO NOTHING` 刷新既有活跃实例（`trigger_count` / `last_evaluated_at` / `last_value`），不产生重复实例；条件消失时自动恢复为 `RECOVERED`。

查看权限 `business.alert.read` 与处理权限 `business.alert.manage` 分离；`GET` 无写操作。

### 2.5 资金计划与现金流预测

依据 ADR-003，v0.11.0 **不新增应付侧付款计划表**，复用 `accounts_payable` / `payable_items` / `payment_applications` / `supplier_payments` / `payment_reversals` / `cost_commitments`：

- `GET /api/v1/projects/{project_id}/cash-planning/overview`
- `GET /api/v1/projects/{project_id}/cash-planning/aging`（`as_of`、`bucket_scheme`、`group_by=none|partner|cost_type|source_domain`、分页）
- `GET /api/v1/projects/{project_id}/cash-planning/forecast`（30 / 60 / 90 天，`as_of`）

账龄五桶：未到期、逾期 1–30 天、逾期 31–60 天、逾期 61–90 天、逾期 90 天以上；仅统计未付余额（`amount - paid_amount`，已扣除有效支付冲销），明细可追溯至 `payable_item` 与来源单据。

预测区分：实际应付款、已批准未支付、未批准付款申请（仅展示风险，不计入负债）、未履约承诺预计付款（仅针对尚未形成应付记录的部分，`basis = forecast_payment`，按 90 天均摊）。

去重原则：同一笔应付款只计入一次；已批准未付部分仅将付款时间提前至第 0 天（`basis = approved_payment`），不增加预测总额；返回 `basis`、`assumption`、`as_of`、`data_completeness`。平台无银行余额数据，不计算可用现金余额、资金覆盖率或对外宣称资金缺口。

权限 `business.cashflow.read` 与 `payables.pay` / `payables.manage` / `payables.reverse` 严格分离。

### 2.6 合同、采购、分包、劳务变更影响

- 迁移 `0023_v011_change_effective_at`：`purchase_order_changes`、`subcontract_changes`、`labor_contract_changes` 新增 `effective_at TIMESTAMPTZ NULL`；已批准历史记录回填 `effective_at = reviewed_at`；审批通过时写入 `effective_at = reviewed_at`。
- 四域查询时聚合（不新建统一变更金额表）：`contract`、`purchase_order`、`subcontract`、`labor_contract`。
- 接口：
  - `GET /api/v1/projects/{project_id}/business/change-impacts`
  - `GET /api/v1/projects/{project_id}/business/change-impacts/{domain}/{change_id}`
- 仅 `status = approved` 的变更影响有效金额与成本承诺；未审批变更不生效。
- 预算影响为只读比较（`budget_amount` / `commitment_after` / `variance`），不自动修改项目预算。
- 采购 / 分包 / 劳务变更追溯至成本承诺历史；合同变更属于收入侧，不计入采购 / 分包 / 劳务承诺成本。
- 付款计划影响：合同域比较现有收款计划与有效合同额；采购 / 分包 / 劳务域无可靠付款计划来源时返回 `applicable = false`。
- 前端在既有采购订单、分包合同、劳务合同页面补齐变更面板（列表、新建草稿、提交、审批 / 驳回、变更前后快照、生效时间），复用后端既有接口与自审禁止规则。

### 2.7 最小 WBS 成本分析

- 接口：
  - `GET /api/v1/projects/{project_id}/business/wbs-costs`（分页，支持归档 WBS）
  - `GET /api/v1/projects/{project_id}/business/wbs-costs/{wbs_id}`（节点明细）
- 复用 `four_quadrants(group_by='wbs')` 一次查询后内存树形汇总，无逐 WBS N+1 查询。
- 展示 WBS 预算、承诺、实际、偏差、成本消耗率；单列「未分配」与「历史手工成本」；保留归档 WBS 及其历史成本，不自动重映射。
- 不实施完整 EVM、SPI/CPI、进度推算收入、工程量自动换算或自动重映射；无可靠进度数据时 `planned_progress` / `progress_variance` 返回 `null`，不以成本消耗率代替工程进度。ADR-004 仍为待裁定事项。

### 2.8 权限与数据隔离改进

- 新增权限（迁移 `0022_v011_permissions`，权限总数 111 → 114）：
  - `business.alert.read`
  - `business.alert.manage`
  - `business.cashflow.read`
- 角色映射：`tenant_owner` / `tenant_admin` 全部权限；`project_manager` 获得三项；`viewer` / `member` / `quality_inspector` 不自动增加。
- `cost.read`（四区 / 明细）与 `business.read`（经营驾驶舱 / 预测）保持独立；前端 `ProjectBusinessWorkspace` 已修正为仅 `business.read` 控制经营接口。
- 企业汇总仅统计用户有权访问的项目；跨项目 / 跨租户的预警读取与处理被拒绝；聚合结果的明细追溯仍需来源域权限。
- 新增三张预警表全部启用 RLS ENABLE + FORCE、租户隔离策略与租户不可变触发器；运行时 RLS 证据测试覆盖 `app_runtime`、全局规则只读、事件 append-only。

## 3. 测试与性能验证证据

以下为本地在实施分支与合并前验证阶段实际执行的结果（真实 PostgreSQL 17 + Redis）：

- 后端：`ruff check app tests` 通过；`mypy app` 通过（161 files）；`pytest -q` **426 passed**。
- 前端：`npx tsc --noEmit` 通过；`npm test` **24 files / 100 tests passed**；`npm run build` 通过。
- 数据库迁移：`alembic heads` = `0023_v011_change_effective_at`；全新安装、v0.10.0（0020）升级到 0023、回填校验、downgrade 演练、RLS 策略与租户不可变触发器测试均通过。
- 性能（历史执行，本轮发布未重跑）：`tests/perf/test_v011_performance.py` 6 passed —— 项目经营查询 P95 ≈255ms（目标 ≤500ms）、企业汇总 500 项目 P95 ≈176ms（目标 ≤1000ms）、成本偏差 P95 ≈254ms、90 天资金预测 P95 ≈15ms（目标 ≤1000ms）、WBS 成本 P95 ≈255ms（无 N+1）、预警二次评估 0 重复实例。
- Compose E2E：`scripts/e2e/run.sh` **24 passed**（与 v0.10.0 历史 24 passed 一致，未新增 v0.11 专属 Playwright 用例）。
- 版本一致性：`scripts/check_version_consistency.sh` PASS（0.11.0）。
- GitHub Actions：
  - PR #38 合并前：最终 PR HEAD `8ca566b3224229f4367733f2c926a8df94756922`，CI pull_request run `50465543586` success、CI push run `50465538487` success、Security pull_request run `50465543602` success，31 条 check-run 全部 success，13 项 Required Checks 全部通过（PR OPEN / MERGEABLE）。
  - main 合并后：push run `50467813616`（提交 `b0fe5d54...`）首次 `build-frontend` 因 `project-quality-tab.test.tsx` 异步断言超时失败；通过 GitHub「重新运行失败任务」（attempt 2）后所有 Job 成功，整条 run 最终 `success`。首次失败记录保留于 GitHub 历史，未被删除或改写。

## 4. 已知限制与风险披露

### R-01（P1，已知生产启用限制，计划 v0.11.1 关闭）

**预警自动周期运行尚未交付。**

v0.11.0 已具备：预警规则（11 条内置）、预警实例与事件持久化、`alerts.evaluate_tenant_projects` 服务函数、项目级 HTTP 主动评估端点 `POST /api/v1/projects/{project_id}/business/alerts/evaluate`（需 `business.alert.manage`）、预警查看与处理权限分离。

尚缺：独立 CLI 自动运行入口、周期调度、完整多租户周期评估机制、任务级并发互斥、单租户失败隔离与执行日志。

部署影响：预警不会自动周期生成或自动恢复，需由人工或外部定时任务调用项目级评估端点；在 v0.11.1 专项关闭前，不得将「自动周期预警」作为已交付能力对外承诺。该风险已由项目负责人接受为 P1 已知风险，不阻断 v0.11.0 代码合并与发布，但阻断「开箱即用自动预警」的生产启用。

计划补齐（v0.11.1）：独立 CLI、可配置周期、租户安全遍历、单租户失败隔离、任务级互斥（PostgreSQL advisory lock）、结构化执行日志、原子 `trigger_count` 递增、运维手册与真实 PG 验收测试；不引入 Celery / MQ / 独立微服务。

### R-02（P2，测试稳定性，计划 v0.11.1 处理）

**前端测试偶发异步断言超时。**

`frontend/src/test/project-quality-tab.test.tsx`（`reports 409 conflicts from reinspection to the user`，显式 20s 超时）与 `organization-members.test.tsx` 在负载下偶发超时。PR 合并前本地全量运行与 main 合并后首次 CI（run 50467813616 attempt 1）均出现过该现象，GitHub 重新运行失败任务后通过（attempt 2 success）。该问题为既有测试稳定性风险，不影响运行时功能；未在本轮修复。注意：合并后 CI 的最终成功是重跑结果，首次运行曾失败。

### 其他已知限制（P2 / P3，详见合并前独立验证报告与 RISK_REGISTER）

- 规则 `COST_BURN_EXCEEDS_PROGRESS` 与 `OPEN_COMMITMENT_GROWTH` 按 ADR-004 保持禁用（无可靠进度数据源 / 无可信历史快照），不会触发。
- `CATEGORY_PERSISTENT_OVERSPEND` 当前首次检测即生成预警并以 `trigger_count` 累积，未实现「连续 N 次」持久化判定。
- 预警并发评估中 `trigger_count` 采用读改写，同实例并发刷新可能少计（不产生重复实例）；计划 v0.11.1 改为原子递增。
- `docs/architecture/MODULE_BOUNDARIES.md` 与 `DOMAIN_MODEL.md` 仍为历史草案，未在本版本重写；README、RBAC_MATRIX（114）、DATABASE_SCHEMA（0023）、API_CONTRACTS 已更新。
- 前端变更面板支持单行条目创建与审批闭环，多行变更需多次操作，暂无既有草稿编辑 UI。
- `payables.summary.applied_amount`（P2#6）语义命名保持兼容未改；部分批准付款申请行级审批（P2#7）未实施。
- 未实施：完整 EVM / SPI / CPI、以进度推算收入、工程量自动换算、WBS 自动重映射、银行直连、总账 / 会计凭证、工资 / 个税 / 社保、跨项目资金池、供应商评分 / 招投标等 P3 事项。
- 未新增 v0.11.0 专属 Playwright E2E 用例；真实栈回归为既有 24 项。

## 5. 升级与兼容说明

- 升级路径：v0.10.0（迁移 HEAD `0020_v010_business_tables`）→ `alembic upgrade head`（`0021 → 0022 → 0023`），线性链路，未修改历史迁移 `0001–0020`。
- 新增权限需在已存在租户的内置角色上由迁移 `0022` 授权给 `tenant_owner` / `tenant_admin` / `project_manager`；其他角色按需在租户内单独授权。
- 兼容性：v0.10.0 既有 API 路径、成本四区、成本对账、付款流程、审批流程与 RLS 策略保持兼容；旧经营摘要接口保留并标记 deprecated；`EnterpriseOverviewOut` / `ProjectOperatingOut` 新增字段均为可选默认值，旧响应结构仍可解析。
- 实际成本口径：`actual_amount = business_actual + legacy_manual`；承诺统计包含 `active` 与 `closed`（已完全履约关闭）记录，未履约承诺仅取 `active` 未履约部分。

## 6. 后续版本规划（v0.11.1 专项）

- **R-01 关闭专项**：预警自动周期评估 CLI、周期调度、多租户安全遍历、并发互斥、失败隔离、执行日志、幂等保护、生产运行验证与运维手册；通过专项验收前不将预警自动周期能力纳入正式生产交付承诺。
- **R-02**：前端测试稳定性治理（对齐 vitest `testTimeout`、消除显式过短硬超时）。
- 其他 P2 / P3 项按风险清单继续跟踪处理：架构文档草案更新、`applied_amount` 语义兼容字段、原子 `trigger_count`、规则阈值可配置化、变更草稿编辑与多行界面等。

---

详细证据见 `docs/releases/v0.11.0/` 下的规划文档、实施交付报告、`合并前独立验证报告.md` 与 `FINAL_RELEASE_REPORT.md`。
