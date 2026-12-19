# v0.11.0 正式发布报告 (FINAL_RELEASE_REPORT)

- 报告日期：2026-12-19
- 执行范围：v0.11.0 正式发布前最终门禁、Git Tag 与 GitHub Release 交付
- 本轮未修改任何业务代码、数据库结构、迁移、权限或依赖；未提前实施 v0.11.1。

## 1. 发布对象

| 项 | 值 |
|----|----|
| 仓库 | https://github.com/yaoyongli1974-dotcom/xiangmu |
| 版本 | v0.11.0 |
| 分支 | `main` |
| main SHA（发布提交） | `b0fe5d54cc571ff236da57f90f079d9adccdaab7` |
| PR | #38（MERGED，Squash Merge，mergedAt `2026-12-19T08:55:41Z`，mergeCommit `b0fe5d54cc571ff236da57f90f079d9adccdaab7`） |
| PR head（合并前最终提交） | `8ca566b3224229f4367733f2c926a8df94756922` |
| 合并提交 | `b0fe5d54cc571ff236da57f90f079d9adccdaab7` |
| Tag 名称 | `v0.11.0`（Annotated Tag） |
| Tag 对象 SHA | `904e52604210102169ba29ba61a3210af99d44f2` |
| Tag 指向 commit SHA | `b0fe5d54cc571ff236da57f90f079d9adccdaab7`（`git rev-parse v0.11.0^{commit}`；远端 `refs/tags/v0.11.0^{}` 一致） |
| GitHub Release URL | https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.11.0 |
| Release 状态 | Published（`isDraft=false`，`isPrerelease=false`，publishedAt `2026-12-19T12:50:51Z`，Title「建筑项目管理平台 v0.11.0」） |
| Release Notes | `docs/releases/v0.11.0/RELEASE_NOTES.md`（本轮新增，Release 正文使用该文件） |
| 合并后 main CI | run `50467813616`，`CI` push，headSha `b0fe5d5...`，最终结论 `success`（run_attempt=2） |
| Tag Release 工作流 | run `50489463666`（`Release`，event push，`v0.11.0`，headSha `b0fe5d5...`）最终结论 `failure`（仅 publish/GitHub Release job，详见 §5.3） |

## 2. 发布前核验

### 2.1 基线核验（专项任务 A）

- `git fetch origin --tags --prune` 后本地 `main` 快进至 `origin/main`。
- 当前分支：`main`；本地 HEAD = `b0fe5d54cc571ff236da57f90f079d9adccdaab7` = `origin/main`；无后续提交。
- 发布提交 `b0fe5d54cc571ff236da57f90f079d9adccdaab7` 的父提交为 `189d190b3583ae708dc091421c6c4effc24076bb`（`v0.10.0`），基线与任务书一致。
- 工作区：`git status --short` / `git status --porcelain=v1` 为空（核验时干净）。
- PR #38：`MERGED`，base=`main`，headRefOid=`8ca566b3224229f4367733f2c926a8df94756922`，Squash Merge。
- 实施分支 `feature/v0.11.0-business-intelligence` 保持 `8ca566b...` 原状；规划分支 `feature/v0.11.0-business-intelligence-plan` 保持 `c71c6b5d28e9f633ab4662d60ec0b206a1944c8c` 原状，未修改、未删除。
- 创建 Tag 前 `git tag -l v0.11.0` 与 `git ls-remote --tags origin v0.11.0` 均为空；GitHub Release `v0.11.0` 不存在，无覆盖 / 重复创建。

### 2.2 版本一致性（专项任务 B）

| 文件 | 版本 |
|------|------|
| `VERSION` | `0.11.0` |
| `backend/pyproject.toml` | `0.11.0`（且 `backend/app/main.py` FastAPI version = `0.11.0`，见实施报告） |
| `frontend/package.json` | `0.11.0` |

`bash scripts/check_version_consistency.sh` 输出 `version consistency: PASS (0.11.0)`（打 Tag 前 `git tag` 项为 `SKIP (HEAD is not tagged)`）。未修改任何版本文件。

### 2.3 数据库迁移核验（专项任务 C）

- `alembic heads`（backend venv）：单一 head `0023_v011_change_effective_at (head)`。
- `git diff --name-status v0.10.0..HEAD -- backend/alembic/versions/`：仅 3 个新增文件：
  - `A backend/alembic/versions/0021_v011_alert_tables.py`
  - `A backend/alembic/versions/0022_v011_permissions.py`
  - `A backend/alembic/versions/0023_v011_change_effective_at.py`
  - 历史迁移 `0001–0020` 无任何修改 / 删除。
- 迁移链线性：`0020_v010_business_tables → 0021_v011_alert_tables → 0022_v011_permissions → 0023_v011_change_effective_at`。
- `docs/DATABASE_SCHEMA.md` 已标明当前 HEAD `0023_v011_change_effective_at` 与 0021–0023 增补，文档与实际迁移一致。
- 发布阶段未修改数据库结构、未执行任何针对生产数据库的操作、未执行破坏性数据库操作。

### 2.4 GitHub CI 与安全门禁（专项任务 D）

**D-1 main CI（run 50467813616）**

- 工作流：`CI`；事件：`push`；分支：`main`；headSha：`b0fe5d54cc571ff236da57f90f079d9adccdaab7`；最终结论：`success`（run_attempt = 2）。
- Jobs（全部 success）：`lint-backend (ruff)`、`typecheck-backend (mypy)`、`test-unit (no external services)`、`test-integration (postgres:17)`、`test-security-rls (postgres:17)`、`test-migrations (fresh + upgrade)`、`test-multiworker-rate-limit (2 workers, shared redis)`、`build-frontend`、`build-docker (api + web)`、`secret-scan (gitleaks)`、`dependency-scan (pip-audit + npm audit)`、`sbom (syft)`、`e2e-playwright (nginx + FastAPI + postgres:17 + redis)`。
- 13 项分支保护 Required Checks 在 main SHA 上全部通过；无 pending / failure / cancelled / skipped。

**D-2 首次失败与重跑记录（保留，不删除、不改写）**

- 首次运行（run 50467813616 attempt 1）：仅 `build-frontend` job 失败，失败用例 `frontend/src/test/project-quality-tab.test.tsx > ProjectQualityTab > reports 409 conflicts from reinspection to the user`（`TestingLibraryElementError: Unable to find role="button" and name /^复检$/`，异步断言默认超时，属于既有负载偶发超时 flake R-02；该文件历史至今未在 v0.11.0 改动）。
- 处理：使用 GitHub 官方机制 `gh run rerun 50467813616 --failed` 重新运行失败任务（attempt 2）。
- 结果：`build-frontend` 在 attempt 2 通过；整条 CI 最终结论 `success`。**首次失败记录保留在 GitHub 运行历史中，本轮未删除或改写。重跑成功不描述为首次成功。**

**D-3 PR #38 合并前检查（与 main 合并后检查区分记录）**

- PR #38 合并前最终 HEAD `8ca566b3224229f4367733f2c926a8df94756922`：
  - CI pull_request run `50465543586`：success
  - CI push run `50465538487`：success
  - Security pull_request run `50465543602`：success
  - `gh api repos/.../commits/8ca566b.../check-runs`：31 条 check-run 全部 `completed/success`，0 条非 success。
- 历史提交 `09cfbeb95464b1448b26acfe3d962a955231a209`（合并前验证阶段）：CI push `50445283717`、CI PR `50445288254`、Security PR `50445288278` 均 success；早期提交 `5a3f11fef3d0871b35d14c31d5a89ad117156045`：CI push `50444843690`、CI PR `50444889601`、Security PR `50444889544` 均 success。上述为 PR 历史证据，与 main 合并后 run `50467813616` 为不同证据。

**D-4 安全检查**

- run 50467813616 中安全相关 Job `test-security-rls (postgres:17)`、`secret-scan (gitleaks)`、`dependency-scan (pip-audit + npm audit)`、`sbom (syft)` 均 success。
- PR 合并前 Security 工作流 run `50465543602` success；`docs/releases/v0.11.0/SECURITY_REVIEW.md` 与 `合并前独立验证报告.md` 记录：RLS ENABLE + FORCE 与租户隔离策略（含预警三表运行时 RLS 证据 3 项通过）、事件 append-only 权限收缩、全局规则只读、依赖漏洞扫描、Secret 扫描、SBOM、迁移安全均通过；无已知未处理 P0 安全问题。
- 同样本报告不将历史成功描述为本轮重新执行：本轮仅执行 GitHub API/CLI 只读核验与发布操作，未重新运行安全测试套件（引用的运行均为 GitHub Actions 实际 run 结果）。

## 3. 测试证据

| 类别 | 时间 / 提交 | 结果 | 说明 |
|------|-------------|------|------|
| **本轮重新执行** | 本轮（2026-12-19，main `b0fe5d5`） | 只读核验类：版本一致性脚本 `PASS (0.11.0)`（tag 项 SKIP 于打 Tag 前）、`alembic heads` = `0023_v011_change_effective_at`、`git diff` 核验版本/迁移/基线、`gh pr view`/`gh run view`/`gh api check-runs` 核验 CI 与 PR。未重新运行 pytest / npm test / E2E / 性能测试（本轮无代码变更，任务书不要求重复运行安全/性能测试） | 本轮未改代码，不引用旧结果冒充本轮测试 |
| **PR 合并前（本地重新执行）** | 分支 `feature/v0.11.0-business-intelligence`，`09cfbeb`（合并前独立验证轮） | 后端 pytest **426 passed**（246.43s）；ruff / mypy 通过；前端 `tsc --noEmit` 通过、`npm test` 最终 **24 files / 100 tests passed**（两次负载超时抖动记录在 `合并前独立验证报告.md` 与 `TEST_EVIDENCE.md` §7，属 R-02）、`npm run build` 通过；Compose E2E **24 passed**（1.3m）；迁移演练与 RLS 证据测试通过 | 详见 `TEST_EVIDENCE.md` §7 与 `合并前独立验证报告.md` |
| **PR 合并前（GitHub Actions）** | `09cfbeb`、`8ca566b` | 各 run 见 §2.4 D-3，全部 success | GitHub Actions 实跑结果 |
| **main 合并后 CI** | `b0fe5d5`，run `50467813616` | 首次 `build-frontend` 失败（R-02 flake），重跑失败任务后全部 13 job success，整条 run success（attempt 2） | 与 PR 合并前证据分开记录 |
| **Tag Release 工作流** | `v0.11.0` / `b0fe5d5`，run `50489463666` | 结论 `failure`：`version consistency gate`、全量 CI gate、`images`（构建推送 GHCR api/web）与 `sbom` 均成功；仅 `GitHub Release` publish job 失败（`docs/RELEASE_NOTES_v0.11.0.md is missing or empty; release notes are a required gate`） | 详见 §5.3；非业务/测试失败 |
| **历史性能测试** | 实施分支 `fd3f53e` 阶段（`PERFORMANCE_REPORT.md`） | `tests/perf/test_v011_performance.py` 6 passed：项目经营 P95≈255ms、企业 500 项目 P95≈176ms、成本偏差 P95≈254ms、90 天预测 P95≈15ms、WBS P95≈255ms、预警二次评估 0 重复 | **历史证据**，本轮未重跑（无性能代码修改） |
| **历史 v0.10.0 证据** | `v0.10.0` 发布时 | 404 后端 / 93 前端 / 24 Playwright 等 | 仅历史记录，本轮未重新执行 |

## 4. 已知风险

| 编号 | 级别 | 内容 | 处置 / 计划 |
|------|------|------|-------------|
| R-01 | **P1**（已接受，生产启用限制） | 预警自动周期评估入口尚未实现：仅有预警规则/实例/事件、`alerts.evaluate_tenant_projects` 服务函数与项目级 HTTP `POST /api/v1/projects/{id}/business/alerts/evaluate`；缺少独立 CLI、周期调度、完整多租户遍历执行、任务级并发互斥、单租户失败隔离与执行日志。 | 项目负责人已明确接受为已知 P1 风险并允许合并/发布；**不阻断代码合并与发布，但阻断预警自动周期能力作为生产功能对外承诺**。须纳入 v0.11.1 专项：独立 CLI、周期调度、多租户安全遍历、并发互斥、失败隔离、执行日志、幂等保护及生产运行验证，专项验收通过前不将预警自动周期运行纳入正式生产交付承诺。Release Notes 已明确披露（未描述为已修复）。 |
| R-02 | P2 | 前端测试偶发异步断言超时：`project-quality-tab.test.tsx > reports 409 conflicts...`（显式 20s 超时）及 `organization-members.test.tsx` 在负载下偶发超时；PR 合并前本地、main 合并后 CI 首次运行（run 50467813616 attempt 1）均出现，重跑通过。 | 不阻断发布；保留首次失败与重跑成功证据；纳入 v0.11.1 测试稳定性治理（对齐 vitest `testTimeout: 40000`）。Release Notes 已披露。 |
| R-03 | P2 | `docs/architecture/MODULE_BOUNDARIES.md`、`DOMAIN_MODEL.md` 仍为历史草案，与 114 权限及新模块不完全一致（README / RBAC_MATRIX / DATABASE_SCHEMA / API_CONTRACTS 已更新）。 | 后续版本更新（本轮禁止重写）。 |
| R-04 | P2 | 前端 `ProjectEnterprisePages.tsx::ChangePanel` 变更面板仅支持单行条目创建与审批闭环，多行需多次操作，无既有草稿编辑 UI。 | 后续版本完善。 |
| R-05 | P2 | `payables.summary.applied_amount` 语义命名（P2#6）保持兼容未改，实际为应付未付余额；未新增新语义字段。 | 后续版本兼容方案（新增新字段 + 旧字段 deprecated）。 |
| R-06 | P2 | `alerts.py::evaluate_project` 活跃实例 `trigger_count += 1` 为读改写，同实例并发刷新可能少计（不产生重复实例/事件，唯一索引保证）。 | v0.11.1 改原子 `trigger_count = trigger_count + 1`（随 R-01 专项）。 |
| R-07 | P2 | 规则 `MATERIAL_ISSUE_GROWTH`（30 天环比 1.5×）、`BUDGET_ADJUST_FREQUENCY`（90 天 ≥3 次）为内置固定阈值。 | 后续版本可配置化 / 租户规则覆盖。 |
| R-08 | P3 | `CATEGORY_PERSISTENT_OVERSPEND` 当前首次检测即触发并以 `trigger_count` 累积，未实现「连续 N 次」持久化判定。 | 后续 ADR 裁定。 |
| R-09 | 记录 | `docs/releases/v0.11.0/RISK_REGISTER.md` 两行尾随空格（`git diff --check`）。 | 无功能影响，不处理。 |
| R-10 | 记录（本轮流程发现） | Release 工作流 `publish` job 依赖 `docs/RELEASE_NOTES_<tag>.md`（历史约定路径）。v0.10.0 及之前版本该文件已随版本提交；v0.11.0 按本轮任务书仅新增 `docs/releases/v0.11.0/RELEASE_NOTES.md`，tag 指向的提交 `b0fe5d5` 中不存在 `docs/RELEASE_NOTES_v0.11.0.md`，导致 run `50489463666` 的 `GitHub Release` job 在「Require release notes」步骤失败（详见 §5.3）。 | 不影响已创建的 Tag 对象与已 Published 的 GitHub Release 内容；本轮禁止删除/重建 Tag，未处理。后续版本应在打 Tag 前同时提交 `docs/RELEASE_NOTES_<tag>.md`（或在正式修改发布流程前保持该约定）。 |

## 5. 正式发布结果

### 5.1 Git Tag

- 创建命令：`git tag -a v0.11.0 b0fe5d54cc571ff236da57f90f079d9adccdaab7 -m "Release v0.11.0"`，仅推送 `git push origin v0.11.0`（无 force push）。
- Tag 存在性前置检查：本地与远端均不存在旧 `v0.11.0`，无覆盖 / 删除 / 强制更新。
- 核验：`git rev-parse v0.11.0^{commit}` = `b0fe5d54cc571ff236da57f90f079d9adccdaab7`；Tag 对象 SHA `904e52604210102169ba29ba61a3210af99d44f2`；远端 `refs/tags/v0.11.0^{}` 指向 `b0fe5d54cc571ff236da57f90f079d9adccdaab7`。
- **Tag 创建成功且指向正确的合并提交 `b0fe5d54`。**

### 5.2 GitHub Release

- 创建方式：`gh release create v0.11.0 --verify-tag --title "建筑项目管理平台 v0.11.0" --notes-file docs/releases/v0.11.0/RELEASE_NOTES.md`（Tag 已正确推送并核验后执行）。
- 核验：Release 存在且 Published（`isDraft=false`、`isPrerelease=false`、`publishedAt=2026-12-19T12:50:51Z`、`tagName=v0.11.0`、title 正确）。
- URL：https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.11.0
- Release Notes 正文包含 R-01、R-02 完整披露及禁用规则、口径说明、兼容与升级说明。
- 无重复 Release。

### 5.3 Tag Release 工作流失败说明（run 50489463666）

- 推送 Tag 触发 `.github/workflows/release.yml`（run `50489463666`，event `push`，ref `v0.11.0`，headSha `b0fe5d5...`）。
- 结果：`version consistency gate` success；`CI (full gate)` 全部 job success；`build and push images`（api / web 推送 GHCR `:v0.11.0` 与 `:sha-b0fe5d5...`）success；`release SBOM` success。
- 唯一失败 job：`GitHub Release`（publish），`Require release notes` 步骤报错：`docs/RELEASE_NOTES_v0.11.0.md is missing or empty; release notes are a required gate`。原因：仓库既有发布工作流约定读取 `docs/RELEASE_NOTES_<tag>.md` 作为发布门禁与 Release 正文，本轮任务书要求新增的是 `docs/releases/v0.11.0/RELEASE_NOTES.md`，而 tag 指向的提交 `b0fe5d5` 中不存在前者。
- 该失败**不是业务、测试或安全失败**，也不影响已创建的 Tag 对象及已手动按任务书 G 发布的 GitHub Release；但它是 Tag 触发的 release 流水线未全绿的事实，必须如实记录。
- 依据任务书「如果创建 Release 失败：保留已经正确创建的 Tag，不得擅自删除或重新创建 Tag」，本轮未删除/重建 Tag，未修改已合并的 main 提交，未修改工作流。后续建议：下一次发布前（或 v0.11.1）在打 Tag 时将 `docs/RELEASE_NOTES_<tag>.md` 随版本提交，或在授权下统一发布工作流与任务书路径约定后重新执行发布流程。

### 5.4 未关闭的发布阻断问题

- 无未关闭的发布阻断问题（P0）。
- 已接受 P1 限制 R-01（经项目负责人明确授权接受，仅限代码合并与本次发布，不代表预警自动化能力完整交付或可作为自动周期监控生产能力对外承诺）；计划 v0.11.1 专项关闭。
- 非阻断流程问题 R-10（Release 工作流 publish job 因历史路径 `docs/RELEASE_NOTES_v0.11.0.md` 缺失而失败）已披露，见 §5.3。

## 6. 本轮操作与交付物

- 新增文档：`docs/releases/v0.11.0/RELEASE_NOTES.md`、`docs/releases/v0.11.0/FINAL_RELEASE_REPORT.md`。
- 文档提交方式：为保持发布提交 `b0fe5d5` 与 main 基线一致（不打乱 Tag 指向与固定发布基线），上述两份文档提交于分支 `docs/v0.11.0-release-notes` 并创建 Pull Request 待负责人合并；释放对象已基于 `b0fe5d5` 发布完成。
- 未执行：合并 main（本轮无代码变更，文档 PR 未合并以保持 main SHA = 发布提交）、force push、删除/重建 Tag、修改分支保护、新建数据库迁移、修改历史迁移、新增依赖/基础设施、实施 v0.11.1 功能。

## 7. 最终判定

**PASS**

- main SHA 与固定发布基线一致（`b0fe5d54cc571ff236da57f90f079d9adccdaab7`），工作区核验时干净。
- 版本声明统一 `0.11.0`（`check_version_consistency.sh` PASS）；Alembic 单一 head `0023_v011_change_effective_at`；历史迁移 `0001–0020` 未修改。
- main CI run `50467813616` 最终 `success`（首次 `build-frontend` 因已知 R-02 flake 失败，重跑失败任务后通过，首次失败记录保留并如实披露）。
- 安全检查无已知未处理 P0。
- R-01、R-02 已在 Release Notes 与本报告准确披露，且未将已接受风险描述为已修复。
- Tag `v0.11.0` 已创建、已推送并准确指向 `b0fe5d54cc571ff236da57f90f079d9adccdaab7`；GitHub Release 已成功 Published（URL 见 §1）。
- 本报告完整记录全部门禁证据、已知风险及 Tag 触发的 Release 工作流 publish job 失败原因与后续建议（R-10，非发布对象阻断）。
