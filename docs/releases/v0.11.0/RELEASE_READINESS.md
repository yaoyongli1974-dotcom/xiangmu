# v0.11.0 发布就绪评估 (RELEASE_READINESS)

> 本报告基于**本轮本地实际执行**证据；GitHub Actions 尚未执行（未推送/未创建 PR）。
> 基线 `189d190b3583ae708dc091421c6c4effc24076bb`；实施分支 `feature/v0.11.0-business-intelligence`。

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
| CI 通过 | ⏳ 未执行 | 分支未推送前本地无法触发；推送后需确认 Actions |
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

## 3. 发布判定

**CONDITIONAL PASS（本地证据）** — 代码、迁移、权限、测试、性能与本地 E2E 均达到门禁；但以下条件满足前**不应合并/发布**：

1. **GitHub Actions 未运行**：需 push 分支并创建 PR，等待全部 CI 工作流（lint、mypy、unit、integration、security、db 迁移、多 worker 限流、前端测试/构建、镜像构建、SBOM、Secret Scan、版本一致性）通过。本地结果不能替代。
2. **PR 审查与分支保护**：需按仓库规则审批合并（本轮未合并 main、未创建 Tag/Release）。
3. **遗留项确认**（不阻断合并但需在发布说明中明确）：
   - 预警评估独立 cron/CLI 入口脚本未落盘（仅 HTTP evaluate 端点 + `evaluate_tenant_projects` 服务函数）；部署环境需调度。
   - `docs/architecture/MODULE_BOUNDARIES.md` / `DOMAIN_MODEL.md` 仍为历史草案未更新。
   - 前端变更面板仅支持单行变更条目；无编写/编辑既有草稿变更 UI。
   - `payables.summary.applied_amount` 命名兼容（P2#6）未修改（保留旧字段，未新增新语义字段）；部分批准付款申请（P2#7）未实施；采购/分包/劳务变更/材料退库等独立前端页面仅以变更面板/既有页面形式补齐。
   - `COST_BURN_EXCEEDS_PROGRESS`（ADR-004 进度来源）与 `OPEN_COMMITMENT_GROWTH`（无历史快照）按设计禁用。
4. **未新增 v0.11 专属 Playwright E2E**（Vitest 覆盖新界面；真实栈回归 24 passed）。

若上述 1–2 未完成即对外发布，判定应为 **FAIL**（CI 未通过/未执行不得标记 PASS）。

## 4. 未授权事项确认

- 未合并 `main`；未 force push；未修改分支保护；未创建 Tag/Release；未修改迁移 `0001–0020`；未引入 P3 功能；未合并 BuildOrder 代码。
- 规划分支 `feature/v0.11.0-business-intelligence-plan`（`c71c6b5`）保持不动。

## 5. 交付物清单

- 代码提交：`de33a62`（规划文档）、`fd3f53e`（后端）、`ec83bae`（前端）、`9283e66`（版本/文档/迁移演练/性能）、`fa6c9ee`（运行时 RLS 证据）、本报告提交（7 篇实施交付报告）。
- 迁移：`0021_v011_alert_tables`、`0022_v011_permissions`、`0023_v011_change_effective_at`（head）。
- 文档：`docs/releases/v0.11.0/{IMPLEMENTATION_REPORT,TEST_EVIDENCE,DATABASE_MIGRATION_REPORT,SECURITY_REVIEW,PERFORMANCE_REPORT,API_COMPATIBILITY_REPORT,RELEASE_READINESS}.md` + 既有 18 篇规划文档。
