# v0.11.1 PR #40 主分支集成与合并后验证报告 (INTEGRATION_REPORT)

- 报告日期：2026-12-21
- 任务：PR #40 负责人统一准入、受保护主分支合并与合并后验证（非正式发布任务）
- PR：https://github.com/yaoyongli1974-dotcom/xiangmu/pull/40
- 最终结论：**CONDITIONAL PASS**（合并成功；合并后 main CI 12/13 Required Checks 成功，1 个既有日期依赖测试失败，详见 §7/§8）

## 1. 任务授权与准入依据

- 项目唯一负责人明确授权：将 PR #40 合并到 main；授权仅覆盖本任务的合并、验证与证据归档，不代表其他 PR、其他分支或正式发布授权。
- 负责人统一准入结论：**`OWNER_ACCEPTED_FOR_MERGE`**。
- 准入依据：
  1. PR #40 完成 v0.11.1 可靠性专项（R-01 / R-02 / R-10 + 0024/0025 SECURITY DEFINER 加固）。
  2. 后端 PostgreSQL 17 全量测试历史结果：466 passed（0 failed / 0 skipped，提交 `360fe29`）。
  3. 后端 ruff / mypy 通过（mypy 163 source files）。
  4. 前端全量测试连续 5 次通过，每次 24 files / 100 tests；目标文件连续 20 次通过。
  5. Alembic 单一 head：`0025_v0111_alert_sched_sec`。
  6. fresh install、0020→0025、0024→0025→0024→0025 往返迁移测试通过。
  7. 真实 PostgreSQL 权限、RLS 与 SECURITY DEFINER 安全验证通过（`SECURITY_REVIEW.md`）。
  8. GitHub 历史核验：31 个 Check Runs 全部 success。
  9. 13 项 Required Checks 全部匹配成功（历史提交）。
  10. 未发现未处理 P0/P1。
- 说明：负责人统一准入不代表所有 P2/P3 风险已消除；R-06 等仍按风险登记跟踪。

## 2. 合并前 PR 状态（实时核验）

| 项 | 核验值 |
|----|--------|
| PR 状态 | OPEN → 合并后 MERGED |
| base | `main`（合并前 `0e5ec01fa1304506c530b17adac613d896bf7d6e`） |
| head | `feature/v0.11.1-reliability` |
| 批准 HEAD | `a424e0be6efd95aaa5c452cb6adbfeb7be9955d7`（合并前实际 HEAD 一致，无新提交） |
| mergeable / mergeStateStatus | `MERGEABLE` / `CLEAN` |
| reviewDecision / reviews / comments | 无 / 0 / 0；Review Threads 0，无变更请求或阻断评论 |
| 文件变更 | 31 files，+2900 / −27 |
| 范围复核 | 符合 R-01/R-02/R-10、0024/0025 迁移与 SECURITY DEFINER 加固、测试/文档；未修改历史迁移 0001–0023（仅新增 0024/0025）；未放宽业务表 RLS；未引入 BYPASSRLS 连接；未扩大 app_runtime 权限；无无关功能或大范围重构 |

## 3. 合并执行与对象

| 项 | 实际值 |
|----|--------|
| 合并方式 | GitHub 正常 Squash Merge（遵守 main 分支保护，未绕过、未 force push） |
| merged_at | `2026-12-21T14:02:34Z` |
| PR 原始 HEAD | `a424e0be6efd95aaa5c452cb6adbfeb7be9955d7` |
| 合并前 main | `0e5ec01fa1304506c530b17adac613d896bf7d6e` |
| Merge Commit / 合并后 main | `7dabce3e11e865e4f3b7dd61202ae3688bf6a7d1` |
| 合并结果 | 成功；main 包含 PR #40 全部变更；特性分支未被强制改写；本地 main 与 origin/main 一致，工作区 CLEAN |

## 4. 文件变更范围（main 合并结果）

- 版本/配置：`VERSION`、`backend/pyproject.toml`、`frontend/package.json`（0.11.1）、`backend/app/main.py`（API version 0.11.1）、`.env.example`、`compose.yaml`。
- R-01：`backend/app/cli/__init__.py`、`backend/app/cli/business_alerts.py`、`scripts/alert_scan/loop.sh`、`docs/operations/BUSINESS_ALERT_SCAN.md`、迁移 0024/0025。
- R-02：`frontend/src/test/project-quality-tab.test.tsx`（文件级 `asyncUtilTimeout` + 明确异步等待）。
- R-10：`scripts/release_tools.py`、`.github/workflows/release.yml`。
- 测试：`test_v0111_alert_scheduler.py`、`test_alert_scan_loop.py`、`test_release_tools.py`、迁移/版本断言更新。
- 文档：README、CHANGELOG、DATABASE_SCHEMA、PRIVATE_DEPLOYMENT、v0.11.1 交付文档。

## 5. 合并前 Required Checks（13 项）

批准 HEAD `a424e0b` 的 31 条 check-run 全部 success（含 13 项 Required Checks 全部匹配）：

| Required Check | 结果 |
|----------------|------|
| lint-backend (ruff) | pass |
| typecheck-backend (mypy) | pass |
| test-unit (no external services) | pass |
| test-integration (postgres:17) | pass |
| test-security-rls (postgres:17) | pass |
| test-migrations (fresh + upgrade) | pass |
| test-multiworker-rate-limit (2 workers, shared redis) | pass |
| build-frontend | pass |
| build-docker (api + web) | pass |
| secret-scan (gitleaks) | pass |
| dependency-scan (pip-audit + npm audit) | pass |
| sbom (syft) | pass |
| e2e-playwright (nginx + FastAPI + postgres:17 + redis) | pass |

历史成功记录：安全修复提交 `360fe29` CI push `50509427840`、CI PR `50509432229`、Security PR `50509432236`；文档提交 `a424e0b` CI push `50510901114`、CI PR `50510906269`、Security PR `50510906271` 全部 success。

## 6. Review / Review Thread 状态

- reviews：0；comments：0；review comments：0；未解决 Review Threads：0；reviewDecision 无阻断。

## 7. 合并后 main CI（实际结果）

- Workflow：`CI`（main push）
- Run ID：`50817379683`
- 执行 SHA：`7dabce3e11e865e4f3b7dd61202ae3688bf6a7d1`
- 事件：`push`（main）
- 结论：**failure**（13 项 check-run 中 12 success / 1 failure / 0 pending）
- 链接：https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/50817379683

| Job | 结论 |
|-----|------|
| lint-backend (ruff) | success |
| typecheck-backend (mypy) | success |
| test-unit (no external services) | success |
| test-integration (postgres:17) | **failure** |
| test-security-rls (postgres:17) | success |
| test-migrations (fresh + upgrade) | success |
| test-multiworker-rate-limit (2 workers, shared redis) | success |
| build-frontend | success |
| build-docker (api + web) | success |
| secret-scan (gitleaks) | success |
| dependency-scan (pip-audit + npm audit) | success |
| sbom (syft) | success |
| e2e-playwright (nginx + FastAPI + postgres:17 + redis) | success |

## 8. 合并后 CI 失败分析（非合并引入）

- 失败项：`tests/integration/test_v081_gates.py::test_workbench_scope_for_admins_members_and_unrelated_members`。
- 断言：`assert data["upcoming_milestones"] == 2`，实际 `0 == 2`。
- 根因：该既有测试为两个项目创建里程碑时硬编码 `"target_date": "2026-12-20"`；`workbench/service.py::workbench_summary` 的 `upcoming_milestones` 统计窗口为 `target_date >= today` 且 `<= today + 30 天`。执行日（2026-12-21）已超过硬编码日期，导致两条里程碑均不在窗口内。
- 与合并的关系：PR #40 未修改 `workbench/service.py`、`test_v081_gates.py` 或该窗口逻辑（main.py 仅 API version 0.11.0 → 0.11.1）；该失败为既有日期依赖测试在跨日后必然失败，非本次合并引入。
- 最小修复建议（后续单独任务，未在本任务实施）：将 `test_v081_gates.py` 中硬编码 `target_date` 改为相对当前日期生成（例如 `date.today() + timedelta(days=15)` 的 ISO 日期），保持断言 `== 2` 不变；不修改业务代码、不降低断言、不跳过测试。

## 9. 数据库迁移验证

- 迁移链：`... 0023_v011_change_effective_at → 0024_v0111_alert_scheduler → 0025_v0111_alert_sched_sec`（单一 head）。
- 历史迁移 0001–0023 未修改；PR 仅新增 0024/0025。
- 0025：`app_list_active_tenants()` SECURITY DEFINER，`search_path=pg_catalog`、`FROM public.tenants t`、owner `migration_owner`、PUBLIC 无 EXECUTE、仅 `app_runtime` EXECUTE、`GRANT SELECT ON public.tenants TO migration_owner`。
- 测试证据：fresh install、0020→0025、0024→0025→0024→0025 往返、RLS 与角色 ACL 断言（`SECURITY_REVIEW.md`、`TEST_EVIDENCE.md` §9）；合并后 main CI `test-migrations` 与 `test-security-rls` success。
- 未在生产数据库执行未授权迁移/删除/清理/数据修复。

## 10. RLS 与 SECURITY DEFINER 安全边界核验

- 合并后 `test-security-rls (postgres:17)` success；`test_v011_rls_runtime_evidence.py`、`test_rls_migrations.py` 随全量通过。
- 无 BYPASSRLS 连接；`app_runtime` 权限未扩大；业务表 RLS 未放宽。
- 函数 owner/search_path/schema 限定/ACL 与 `SECURITY_REVIEW.md` 记录一致，未回退。

## 11. v0.11.0 历史发布对象保护

- v0.11.0 Tag 对象：`904e52604210102169ba29ba61a3210af99d44f2`，指向 `b0fe5d54cc571ff236da57f90f079d9adccdaab7`（未变化）。
- v0.11.0 GitHub Release：仍 Published（`isDraft=false`、`isPrerelease=false`，`Latest`），URL https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.11.0（未修改）。
- 未创建 v0.11.1 Tag；未创建 v0.11.1 GitHub Release；未将 v0.11.1 标记为 Published。

## 12. 风险登记（合并后仍保留）

| 编号 | 级别 | 状态 | 说明 |
|------|------|------|------|
| R-06 | P2 | 跟踪，未修复 | 预警活跃实例 `trigger_count += 1` 并发读改写可能少计；不影响唯一性约束与幂等；建议后续数据库原子递增 |
| 新 R-11（本报告 §8） | P2 | 待修复 | `test_v081_gates.py` 里程碑 `target_date` 硬编码导致跨日失败；建议改为相对日期 |
| R-03 | P2 | 跟踪 | 架构草案文档未重写 |
| R-04/R-05/R-07/R-08 | P2/P3 | 跟踪 | 既有登记项延续，无依据关闭 |
| R-09 | 记录 | 不处理 | 规划文档尾随空格 |
| P0/P1 | 0 | — | 无未处理 P0/P1 |

## 13. 正式发布状态

- **NOT RELEASED**：本任务仅完成 PR #40 主分支集成与合并后验证，未创建 v0.11.1 Tag / GitHub Release，未宣告 v0.11.1 正式发布。
- 后续建议：先以最小修复任务处理 §8 日期依赖测试（恢复 main CI 全绿），再另行授权 v0.11.1 正式发布流程。
