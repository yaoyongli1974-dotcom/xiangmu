# v0.11.0 发布就绪评估 (RELEASE_READINESS)

> 本报告基于本地实际执行证据 + GitHub Actions（PR #38）实际结果。
> 基线 `189d190b3583ae708dc091421c6c4effc24076bb`；实施分支 `feature/v0.11.0-business-intelligence`。
> **合并前独立验证更新（2026-12-19）**：已核验 PR #38 当前 HEAD `09cfbeb95464b1448b26acfe3d962a955231a209` 的 GitHub Actions：CI（push `50445283717`、pull_request `50445288254`）与 Security（pull_request `50445288278`）均为 `success`，13 项 Required Checks 全部通过；详见 `合并前独立验证报告.md` 与 `TEST_EVIDENCE.md` §7。

## 1. 验收清单对照（任务书 §16）

| 项 | 状态 | 证据 |
|----|------|------|
| F-1 修复 | ✅ | `fd3f53e`；`test_enterprise_workbench_uses_v010_quadrants`；企业/项目指标一致 |
| F-4 修复 | ✅ | `fd3f53e`/`ec83bae`；`test_f4_cost_read_cannot_call_business_endpoints`；`v011-business.test.tsx` |
| 统一指标服务 | ✅ | `workbench/metrics.py`；批量 SQL；EAC 承诺法 |
| 企业经营驾驶舱 | ✅ | `/workbench/enterprise/{overview,projects,cost-ranking,risk-ranking}`；前端卡片/排行 |
| 项目经营驾驶舱 | ✅ | `/projects/{id}/business/{overview,profit-forecast,...}`；前端 7 Tabs |
| EAC 承诺法 | ✅ | `compute_eac`；`basis=commitment`；`assumptions`/`data_completeness` |
| 成本偏差分析 | ✅ | `cost-variance` 四维度；`cost-trend` |
| 持久化预警 | ✅ | 3 表 + 11 规则；`alerts.py` |
| 预警状态机 | ✅ | `ALLOWED_TRANSITIONS`；409 `invalid_state` |
| 预警并发去重 | ✅ | 部分唯一索引 + `ON CONFLICT DO NOTHING`；性能测试二次评估 0 重复 |
| 预警审计 | ✅ | events append-only + `/audit` 断言 |
| 应付账龄增强 | ✅ | 五档 + 分组 + 追溯 |
| 30/60/90 天资金预测 | ✅ | `cash-planning/forecast`；假设/完整度 |
| 资金预测去重 | ✅ | 同一应付一次；已批准仅加速；测试断言总额不变 |
| 四域变更影响分析 | ✅ | `change-impacts` + 详情；只读预算影响 |
| effective_at 迁移 | ✅ | `0023` + 回填 + 审批写入；迁移演练 |
| 采购变更前端 | ✅ | `ProjectEnterprisePages.tsx::ChangePanel`（列表/新建/提交/审批/驳回/快照/生效时间） |
| 分包变更前端 | ✅ | 同上（subcontract） |
| 劳务变更前端 | ✅ | 同上（labor_contract） |
| 最小 WBS 成本汇总 | ✅ | `wbs-costs` + 明细 + 未分配/历史手工 |
| 新增三项权限 | ✅ | `0022`；catalog 114；角色映射 |
| RLS 和跨租户测试 | ✅ | `test_v011_rls_runtime_evidence.py` 3 项；`test_rls_migrations`；跨租户集成 |
| 前后端测试 | ✅ 本地 | 后端 426 passed；前端 100 passed；构建通过 |
| 数据库迁移测试 | ✅ | fresh install / upgrade / downgrade / 回填 / RLS / 幂等 |
| 性能测试 | ✅ 本地 | `tests/perf/test_v011_performance.py` 6 passed；均达标 |
| 文档治理 | ✅（部分） | README/RBAC(114)/DATABASE(0023)/API(v0.11)；架构草案两份未改（遗留） |
| 版本一致性 | ✅ | `check_version_consistency.sh` PASS (0.11.0) |
| CI 通过 | ✅ GitHub Actions（PR #38，`09cfbeb`） | HEAD `09cfbeb`：CI run `50445283717`（push）/ `50445288254`（PR）与 Security run `50445288278` 全部 `success`；13 项 Required Checks 全 pass；早期 `5a3f11f` 的 run `50444843690`/`50444889601`/`50444889544` 亦为历史成功记录 |
| E2E 通过或记录阻断 | ✅ 本地 | `scripts/e2e/run.sh`（`E2E_SKIP_INSTALL=1 E2E_RELAX_CAPS=1`）24 passed；本机已有 Chromium，未重复下载；未新增 v0.11 Playwright 用例 |

## 2. 本地实际执行汇总

| 命令 | 结果 |
|------|------|
| `cd backend && ruff check app tests` | All checks passed |
| `cd backend && mypy app` | Success: no issues found in 161 source files |
| `pytest -q`（TEST_PG_PORT=55432 等，真实 PG17 + Redis） | **426 passed in 191.09s** |
| `pytest -q -s tests/perf/test_v011_performance.py` | **6 passed in 15.82s**（P95 均低于目标） |
| `cd frontend && npx tsc --noEmit` | exit 0 |
| `cd frontend && npm test` | **24 files / 100 tests passed**（72.78s） |
| `cd frontend && npm run build` | 成功（3.68s） |
| `bash scripts/check_version_consistency.sh` | PASS (0.11.0) |
| `E2E_SKIP_INSTALL=1 E2E_RELAX_CAPS=1 bash scripts/e2e/run.sh` | **24 passed (1.3m), exit 0** |

历史 v0.10.0 证据（404/93/24、13 项 CI success、发布流水线 #50237645902）为历史记录，非本轮结果。

GitHub Actions 实际结果（PR #38）：
- 历史提交 `5a3f11fef3d0871b35d14c31d5a89ad117156045`：CI push run `50444843690` success；CI pull_request run `50444889601` success；Security pull_request run `50444889544` success。
- 当前 HEAD `09cfbeb95464b1448b26acfe3d962a955231a209`：CI push run `50445283717` success；CI pull_request run `50445288254` success；Security pull_request run `50445288278` success。`gh api .../commits/09cfbeb.../check-runs` 共 31 条检查全部 `completed/success`；分支保护要求的 13 项 Required Checks 全部存在且通过（`enforce_admins=true`，无绕过）。

## 3. 发布判定

**CONDITIONAL PASS** — 本地验收与 GitHub Actions（PR #38，当前 HEAD `09cfbeb`）均通过；当前等待项目负责人 PR 审查与合并授权（本轮未合并 main、未创建 Tag/Release）。

- 本地：426 后端测试（191s）、100 前端测试（72.78s）、构建、版本一致性、迁移演练、性能（P95 全部达标）、compose E2E 24 passed。
- GitHub Actions（当前 HEAD `09cfbeb`）：CI push/PR + Security PR 全部 success；13 项 Required Checks 全部通过；PR 状态 OPEN、MERGEABLE/CLEAN、无 review/comment 阻断、无合并冲突。
- 合并前置条件：项目负责人完成 PR 审查并授权；并明确接受下方 P1 生产启用限制（预警仅支持手动/HTTP 触发，生产需自行接入周期调度，未随本版本提供 cron/CLI；不阻断合并，但阻断“开箱即用自动预警”的生产启用，除非负责人明确接受人工/外部触发方式）。

遗留项（不阻断合并，已在发布说明记录）：

1. **P1（生产启用限制）** 无自动周期调度入口：预警评估仅可通过 HTTP `POST /api/v1/projects/{project_id}/business/alerts/evaluate`（需 `business.alert.manage`）触发；服务函数 `alerts.evaluate_tenant_projects(session, tenant_id)` 无 CLI/cron/容器入口，且无租户遍历、单租户失败隔离、任务级互斥与执行日志。部署环境如启用预警，需外部定时调用该端点或按最小补齐方案另立任务实施；详见 `合并前独立验证报告.md` §4。
2. `docs/architecture/MODULE_BOUNDARIES.md` / `DOMAIN_MODEL.md` 仍为历史草案未更新。
3. 前端变更面板仅支持单行变更条目；无编辑既有草稿变更 UI。
4. `payables.summary.applied_amount` 命名兼容（P2#6）未修改（保留旧字段，未新增新语义字段）；部分批准付款申请（P2#7）未实施；采购/分包/劳务变更/材料退库等独立前端页面仅以变更面板/既有页面形式补齐。
5. `COST_BURN_EXCEEDS_PROGRESS`（ADR-004 进度来源）与 `OPEN_COMMITMENT_GROWTH`（无历史快照）按设计禁用。
6. 未新增 v0.11 专属 Playwright E2E（Vitest 覆盖新界面；真实栈回归 24 passed）。

## 4. 未授权事项确认

- 未合并 `main`；未 force push；未修改分支保护；未创建 Tag/Release；未修改迁移 `0001–0020`；未引入 P3 功能；未合并 BuildOrder 代码。
- 规划分支 `feature/v0.11.0-business-intelligence-plan`（`c71c6b5`）保持不动。

## 5. 交付物清单

- 代码提交：`de33a62`（规划文档）、`fd3f53e`（后端）、`ec83bae`（前端）、`9283e66`（版本/文档/迁移演练/性能）、`fa6c9ee`（运行时 RLS 证据）、本报告提交（7 篇实施交付报告）。
- 迁移：`0021_v011_alert_tables`、`0022_v011_permissions`、`0023_v011_change_effective_at`（head）。
- 文档：`docs/releases/v0.11.0/{IMPLEMENTATION_REPORT,TEST_EVIDENCE,DATABASE_MIGRATION_REPORT,SECURITY_REVIEW,PERFORMANCE_REPORT,API_COMPATIBILITY_REPORT,RELEASE_READINESS}.md` + 既有 18 篇规划文档。
