# v0.11.0 安全审查报告 (SECURITY_REVIEW)

> 本轮本地实际执行的安全相关验证；GitHub Actions 未执行。

## 1. 租户隔离与 RLS（app_runtime 非 owner、NOBYPASSRLS）

- 迁移 `0021` 三张新表全部 `ENABLE + FORCE ROW LEVEL SECURITY`、策略 `p_<table>_tenant_isolation USING/WITH CHECK (tenant_id = app_current_tenant())`、触发器 `trg_<table>_tenant_immutable`。
- `business_alert_events` append-only：`app_runtime` 仅 SELECT/INSERT，`REVOKE UPDATE, DELETE, TRUNCATE`（并对 `restore_operator` 同样回收）；运行时测试验证 UPDATE/DELETE 抛 `ProgrammingError`（`tests/security/test_v011_rls_runtime_evidence.py`）。
- 全局规则 `business_alert_rules.tenant_id IS NULL`：只读策略 `p_business_alert_rules_global_read FOR SELECT USING (tenant_id IS NULL)`；运行时验证：无租户上下文仍可读 11 条全局规则；带租户上下文 UPDATE 全局规则影响 0 行；INSERT 全局规则被 WITH CHECK 拒绝；租户覆盖行仅本租户可见可写。
- 跨租户：`business_alert_instances` 跨租户读取为 0 行；跨租户写入被 WITH CHECK 拒绝（`DBAPIError`）。
- `tenant_id` 不可变：对 instances 修改 `tenant_id` 被触发器拒绝（`DBAPIError`）。
- `tests/db/test_rls_migrations.py` 自动断言新表在租户表集合中具备强制 RLS + 标准策略 + 不可变触发器计数一致；`tests/security/` 全量通过（含 v0.10 运行时证据、连接池重置、缺上下文、写策略等）。
- 全量 `pytest -q`：426 passed（含 3 项新增 RLS 运行时证据、`test_rls_isolation`、`test_rls_missing_context`、`test_rls_write_policy`、`test_rls_connection_pool`、`test_rls_runtime_role`、`test_v020/030/v091/v010` 跨租户与运行时证据）。

## 2. 权限与项目范围

- 新权限 3 项（111→114）：`business.alert.read`、`business.alert.manage`、`business.cashflow.read`。`tenant_owner/tenant_admin` 全量；`project_manager` 新增三项；`viewer/member/quality_inspector` 不授予。
- 企业与项目边界（`tests/integration/test_v011_business.py`）：
  - 企业驾驶舱与排行：`finance_access("business.read")`；项目可见集合 `accessible_project_ids(session, principal, "business.read")`（租户管理员=全租户 scope=tenant；项目角色=仅授权项目 scope=projects；跨项目汇总不含未授权项目）。`risk-ranking?dimension=cash_pressure` 需 `business.cashflow.read`（tenant 或项目授权）。
  - 项目接口：`project_data_access("business.read")`；跨项目 403/404；未知项目 404。
  - `cost.read` 与 `business.read` 严格分离：仅 `business.read` 不能读 `/cost/four-quadrants`；仅 `cost.read` 不能读 `/business/overview`、`/business-summary`（F-4 测试）。
  - 预警：查看 `business.alert.read`，处理/评估 `business.alert.manage`；仅 read 角色调用 assign/resolve → 403；仅 `business.read` 不能列预警（403/404）；跨租户 403/404；非法状态过滤 422；非法状态流转 409 `invalid_state`。
  - 资金计划：`business.cashflow.read` 与 `payables.*` 分离 —— cashflow 用户可以读预测但不能列应付（403/404）、不能登记支付（403）；payables.read 用户不能读资金预测；跨租户 403/404。
  - 企业级 scope=projects 的 PM 调用其他项目 business overview → 403/404。
- 服务层二次权限：`metrics.visible_project_ids` / 各 router 依赖；`get_enterprise_business_metrics` 重新计算 `accessible_project_ids` 决定 scope。
- 前端：按钮隐藏仅为体验，后端仍强制校验（README/测试）；`v011-business.test.tsx` 验证 cost-only 不发起业务请求、business-only 不发起四区请求、alert read-only 不显示“立即评估”、无 cashflow.read 不显示资金计划 Tab。

## 3. 数据一致性与审计

- 预警状态变化写 `business_alert_events`（append-only）并写 `audit_events`（action `business_alert.assign` / `business_alert.resolve` 等），集成测试通过 `/audit` 验证。
- 预警去重：数据库部分唯一索引 + `ON CONFLICT (fingerprint) WHERE status IN ('OPEN','ASSIGNED','ESCALATED') DO NOTHING`；并发评估第二路刷新已有实例 `trigger_count` 不重复创建；性能测试二次评估 `triggered=0`，活跃指纹无重复。
- 幂等/并发：未新增幂等表；只读 dashboard；评估写入以唯一索引保证幂等；资金预测只读、不写业务表；变更影响查询只读、不修改预算。
- 自审禁止与既有审批规则未削弱：未改 `forbid_self_review` 路径；变更审批仍使用原有 `review_order_change`/`review_change`/`review_contract_change` 自审校验（既有测试通过）。
- 金额精度：全部 `Decimal`/`NUMERIC(18,2)`，未使用 float；比率使用 Decimal 量化 2 位。

## 4. 已知边界与未执行项

- 预警评估调度：本轮提供 `POST /projects/{id}/business/alerts/evaluate` 与 `alerts.evaluate_tenant_projects`；尚无独立 cron/CLI 脚本（列入 RELEASE_READINESS 遗留项）。
- 全局规则只读策略意味着租户不能经运行时角色写入/修改全局规则（租户覆盖需通过具备数据库写权限的迁移/管理流程创建，或后续提供管理接口；当前 API 未开放规则管理）。
- GitHub Actions（security 工作流、Secret Scan、依赖扫描、Docker 镜像安全）**未执行**；需 CI 确认。
- `scripts/e2e/run.sh` 本地以 `E2E_SKIP_INSTALL=1 E2E_RELAX_CAPS=1` 运行通过（24 passed）；该脚本沙箱适配参数不影响产品 compose。
