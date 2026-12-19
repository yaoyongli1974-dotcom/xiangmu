# v0.11.0 测试证据 (TEST_EVIDENCE)

> 所有结果均为**本轮本地实际执行**（PostgreSQL 17 容器 `xm-pg-v011` 127.0.0.1:55432，Redis `xm-redis-test` 56379/15，`app_runtime` 运行角色）。
> **GitHub Actions 尚未执行**（分支尚未 push/PR），不得将本地结果表述为 Actions 通过。历史 v0.10.0 结果（404/93/24）仅作历史参考。

## 1. 后端测试

命令：

```bash
cd backend && source .venv/bin/activate
ruff check app tests          # All checks passed!
mypy app                      # Success: no issues found in 161 source files
TEST_PG_PORT=55432 TEST_PG_ADMIN_PASSWORD=xmdevpw \
TEST_REDIS_URL=redis://localhost:56379/15 pytest -q
```

结果：**426 passed in 191.09s**（退出码 0）。

构成：
- 原有 404 项：未修改既有断言（仅更新权限总数 111→114、迁移 head、版本号断言、`test_rls_migrations` 表清单），全部通过 —— **无回归**。
- 新增 12 项：`tests/integration/test_v011_business.py`
  1. `test_enterprise_workbench_uses_v010_quadrants`（F-1：企业汇总=四区；多租户隔离；与项目级一致）
  2. `test_f4_cost_read_cannot_call_business_endpoints`（F-4：cost.read/business.read/both/none/跨项目）
  3. `test_enterprise_endpoints_and_project_scope`（overview/projects/成本排行/风险排行/资金压力排行；PM scope=projects；非法参数 422；member 403）
  4. `test_project_business_metrics_and_profit_forecast`（EAC 承诺法、legacy+业务实际合并、无预算项目完整度、比率 null）
  5. `test_cost_variance_and_trend`（四维度、差值/比率、非法参数 422、月度/周度汇总=200）
  6. `test_alert_evaluation_state_machine_and_dedupe`（触发、重复评估刷新不重复、禁用规则不触发、指派/处理/关闭、非法流转 409 invalid_state、事件时间线、审计、关闭后再触发）
  7. `test_alert_auto_recover_and_alert_permissions`（alert.read vs manage、business.read 不可看预警、跨租户、状态/规则过滤、非法 status 422）
  8. `test_cash_planning_aging_forecast_and_permissions`（五档账龄、四种分组、30/60/90、已批准加速不重复计、cashflow.read 与付款权限分离、payables.read 不可看预测、跨租户）
  9. `test_cash_aging_buckets_with_dates`（未到期/逾期31-60/逾期90天以上边界）
  10. `test_change_impacts_four_domains_and_effective_at`（采购变更审批 `effective_at`、承诺调整 150、合同变更、四域聚合、只读预算影响、详情/404/422）
  11. `test_wbs_costs_summary_detail_and_unallocated`（子树汇总、level 1/2、进度 null、未分配历史手工单列、分页、明细、404）
  12. `test_new_permissions_present_in_catalog`（114 项含 3 新权限）
- 新增 1 项：`tests/db/test_v011_migration.py::test_v011_upgrade_backfills_effective_at_and_downgrade_is_reversible`（0020→0023：approved 回填 effective_at=reviewed_at、draft 为 NULL、3 权限、11 全局规则；downgrade 0020 删除列/表；re-upgrade 成功）
- 新增 3 项：`tests/security/test_v011_rls_runtime_evidence.py`（app_runtime：无租户上下文=0 行；全局规则 11 条可读；跨租户写入拒绝；events UPDATE/DELETE 拒绝；tenant_id 不可变；全局规则 UPDATE 影响 0 行且运行角色不能插入全局规则）
- 新增 6 项：`tests/perf/test_v011_performance.py`（见 PERFORMANCE_REPORT；因位于 `tests/` 下且未排除，已随全量 pytest 一起运行）

专项命令结果：
- `pytest -q tests/db tests/security`（新增测试前）：128 passed in 53.21s；新增后全量 426 passed 覆盖。
- `pytest -q tests/perf/test_v011_performance.py -s`：6 passed in 15.82s（单独运行）。
- `pytest -q tests/db/test_migration_fresh_install.py tests/db/test_rls_migrations.py`：head=`0023_v011_change_effective_at`、权限 114、3 张预警表在 RLS/租户不可变断言集合内，通过。

## 2. 前端测试

```bash
cd frontend && npm test      # Test Files 24 passed (24); Tests 100 passed (100); 72.78s
npm run build                # ✓ built in 3.68s（>500kB chunk 警告为既有）
npx tsc --noEmit             # exit 0
```

- 原有 93 项（23 文件）全部通过，**无回归**；`enterprise-workbench.test.tsx`、`v010-flows.test.tsx`、`project-business.test.tsx` 未修改。
- 新增 7 项（`src/test/v011-business.test.tsx`）：cost.read-only 不调用业务接口、business.read-only 不调用四区、alert read vs manage、资金计划权限与数据、WBS 无进度显示“暂无可靠进度数据”、采购订单变更面板创建变更、企业排行可渲染；合计 93 + 7 = 100。

## 3. 版本一致性

```bash
bash scripts/check_version_consistency.sh
# VERSION 0.11.0 / backend/pyproject.toml 0.11.0 / frontend/package.json 0.11.0
# git tag SKIP (HEAD is not tagged)
# version consistency: PASS (0.11.0)
```

## 4. Compose E2E（本轮本地实际执行）

```bash
E2E_SKIP_INSTALL=1 E2E_RELAX_CAPS=1 bash scripts/e2e/run.sh
# exit=0
# 24 passed (1.3m)   [Playwright chromium，compose stack: nginx + FastAPI + PG17(0023) + Redis]
# 覆盖：auth、core-workflow、engineering、project-workflow、session-security、tenant-isolation、
#       v010-cost-loops A/B/C/D、v010-pages、v050-execution、v060-commissioning、v070-masterdata、
#       v080-document-lifecycle、v090-business、v091-idempotency
```

- `E2E_SKIP_INSTALL=1`：复用本机已有 Playwright Chromium（未重新下载）；`E2E_RELAX_CAPS=1`：沙箱内 Redis 能力集适配（脚本自带说明，不改产品 compose）。
- 脚本使用临时 `.env` 与独立 compose project `xme2e2e`，结束后已 `down -v` 清理，未触碰本地 `xm-pg-*`/`xm-redis-test`。
- 本轮未新增 v0.11 专属 Playwright 用例（新页面逻辑由 Vitest 覆盖；E2E 用于验证真实栈不回归）。

## 5. GitHub Actions（PR #38，commit `5a3f11f`）

分支推送并创建 PR #38 后，GitHub Actions 实际执行结果（`gh pr checks 38` 均为 pass；run `50444889601` CI + `50444889544` Security，推送 run `50444843690` CI 亦 success）：

- CI：lint-backend (ruff)、typecheck-backend (mypy)、test-unit、test-integration (postgres:17)、test-security-rls (postgres:17)、test-migrations (fresh + upgrade)、test-multiworker-rate-limit、build-frontend、build-docker (api + web)、sbom (syft)、dependency-scan (pip-audit + npm audit)、e2e-playwright (nginx + FastAPI + postgres:17 + redis) —— **全部 pass**。
- Security：secret-scan (gitleaks)、dependency-scan、filesystem-scan (trivy HIGH/CRITICAL)、sbom (syft)、semgrep (informational) —— **全部 pass**。

## 6. 未执行项

- Docker 镜像构建与 SBOM/依赖漏洞扫描：本地未单独运行，由 GitHub Actions 执行并通过（见 §5）。
- `scripts/e2e/run.sh` 完整模式（不带 `E2E_SKIP_INSTALL`）：本地未运行（避免网络下载 Chromium）；CI 的 e2e-playwright job 已真实执行并 pass。

## 7. 合并前独立验证复核（2026-12-19，HEAD `09cfbeb`）

> 本轮为 PR #38 合并前独立验证（仅文档修正，无业务代码变更）；以下为本轮**重新执行**的结果，历史 §1–§6 保留不改。

| 命令 | 结果 |
|------|------|
| `cd backend && ruff check app tests` | All checks passed! |
| `cd backend && mypy app` | Success: no issues found in 161 source files |
| `cd backend && pytest -q`（TEST_PG_PORT=55432，真实 PG17 + Redis） | **426 passed in 246.43s** |
| `cd frontend && npx tsc --noEmit` | exit 0 |
| `cd frontend && npm test` | 第 1 次 99/100（既有 `project-quality-tab.test.tsx` 20s 硬超时）；第 2 次 99/100（既有 `organization-members.test.tsx` 20s 硬超时）；第 3 次 **24 files / 100 tests passed**；两文件单跑 7 passed |
| `cd frontend && npm run build` | 成功（3.74s） |
| `bash scripts/check_version_consistency.sh` | PASS (0.11.0) |
| `alembic heads` / `alembic current` | `0023_v011_change_effective_at (head)` |
| `E2E_SKIP_INSTALL=1 E2E_RELAX_CAPS=1 bash scripts/e2e/run.sh` | 本轮因环境磁盘空间耗尽（No space left on device）未完成；以 CI `e2e-playwright` job 在 HEAD `09cfbeb` 通过为证（历史本地 24 passed） |
| 性能测试 | 本轮未重跑（无性能代码修改），引用 `PERFORMANCE_REPORT.md` 历史证据 |

GitHub Actions（本轮实际查询，非本地结果）：
- HEAD `09cfbeb95464b1448b26acfe3d962a955231a209`：CI push run `50445283717` success；CI pull_request run `50445288254` success；Security pull_request run `50445288278` success；`check-runs` 31 条全部 completed/success；13 项 Required Checks 全通过。
- 历史提交 `5a3f11fef3d0871b35d14c31d5a89ad117156045`：CI push `50444843690`、CI PR `50444889601`、Security PR `50444889544` 均 success（§5 记录，保持不变）。

预警调度评估与最终判定见 `合并前独立验证报告.md`。
