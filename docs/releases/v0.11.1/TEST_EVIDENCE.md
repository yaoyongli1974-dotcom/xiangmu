# v0.11.1 测试证据 (TEST_EVIDENCE)

> 环境：Linux；后端 venv（`backend/.venv`，Python 3.13）；临时 PostgreSQL 17 容器 `xm-pg-v011`（`127.0.0.1:55432`，`xiangmu_test`，角色 `migration_owner` / `app_runtime` / `backup_operator` / `restore_operator` 按 CI 配置）；Redis `localhost:56379/15`；本机 Node + Vitest。
> 代码分支：`feature/v0.11.1-reliability`（基线 `main` = `0e5ec01fa1304506c530b17adac613d896bf7d6e`，PR #39 合并后）。
> 所有结果均为本轮实际重新执行；不将历史结果冒充本轮结果。GitHub Actions 结果单列，见 §7。

## 1. 后端静态检查

| 命令 | 结果 |
|------|------|
| `cd backend && ruff check app tests` | `All checks passed!` |
| `cd backend && mypy app` | `Success: no issues found in 163 source files` |

## 2. 后端全量测试（真实 PostgreSQL 17 + Redis）

命令：

```bash
cd backend && source .venv/bin/activate && \
TEST_PG_PORT=55432 TEST_PG_ADMIN_PASSWORD=xmdevpw TEST_REDIS_URL=redis://localhost:56379/15 pytest -q
```

结果：**465 passed in 195.41s**（0 failed / 0 skipped；v0.11.0 基线 426 项 + v0.11.1 新增 39 项，原 426 项无回归）。

**合并前独立安全复核追加提交 `360fe29` 后重新执行：466 passed in 163.25s**（新增 0024→0025 迁移演练与 SECURITY DEFINER 加固断言，详见 §9）。

新增/更新覆盖：

| 测试文件 | 覆盖 | 结果 |
|----------|------|------|
| `backend/tests/integration/test_v0111_alert_scheduler.py`（10 项） | CLI 全租户/单租户/dry-run/无租户/参数错误/退出码/模块子进程调用；多租户独立事务与 `bind_tenant_tx` GUC 校验；`app_list_active_tenants()` 仅返回活跃未删除租户、RLS 直接查询被隔离；失败租户隔离、失败后其他租户成功、租户上下文清理、失败租户单独重试；咨询锁冲突 `skipped_lock`、锁释放后可获取与正常运行；幂等重跑不新增实例、`trigger_count` 增加、事件不重复；SIGTERM 当前租户提交后停止（`interrupted`）；结构化 JSON 日志字段完整 | 10 passed |
| `backend/tests/integration/test_alert_scan_loop.py`（5 项） | 调度循环非重叠执行（重叠检测文件）、`ALERT_SCAN_ENABLED=false` 跳过执行、非法间隔（`abc` / `0`）退出 1、SIGTERM 转发子进程且循环退出 0、首轮失败后后续周期继续恢复 | 5 passed |
| `backend/tests/integration/test_release_tools.py`（24 项） | 版本目录优先、根目录兼容、双路径一致、双路径冲突失败、两路径缺失失败、空文件失败、非法版本/路径注入拒绝（8 组参数）、Tag 缺失/指向错误提交失败、正常创建 Release（notes + SBOM 资产）、已有 Release 幂等跳过、已存在草稿拒绝、创建失败报错、失败后重试安全、notes 缺失不调用 gh、CLI 子命令、工作流约束（使用 resolver 脚本、移除旧硬编码门禁、保留完整 needs 依赖） | 24 passed |
| `backend/tests/db/test_migration_fresh_install.py` | HEAD `0025_v0111_alert_sched_sec`；114 权限；告警三表与新函数/策略（全套检查） | passed |
| `backend/tests/db/test_v011_migration.py` | 0020 → 0025 升级演练：`effective_at` 回填、11 条全局规则、`app_list_active_tenants()` 存在且 owner=`migration_owner`、`search_path=pg_catalog`、`public.tenants`、PUBLIC 无 EXECUTE、`app_runtime` 有 EXECUTE、`p_tenants_scheduler_lookup` 策略存在；downgrade 到 0020 后函数/策略/列/表全部清除；重新升级成功；另含 0024→0025→0024→0025 加固往返演练 | passed |
| `backend/tests/db/test_rls_migrations.py` | 所有租户表 ENABLE+FORCE RLS 与租户隔离策略、租户不可变触发器计数、运行时授权与审计 append-only | passed |
| `backend/tests/security/test_v011_rls_runtime_evidence.py`（3 项） | `app_runtime` 预警表租户隔离、事件 append-only、全局规则不可写 | passed |
| `backend/tests/integration/test_tenant_switch.py` | `/health` `/version` 版本断言更新为 `0.11.1` | passed |

原 426 项（含 v0.11.0 经营指标、F-1/F-4、资金计划、变更影响、WBS 成本、预警状态机、迁移/RLS 等）全部通过；原 404 项 v0.10.0 后端测试无回归。

## 3. 数据库迁移与版本一致性

| 项 | 结果 |
|----|------|
| `cd backend && source .venv/bin/activate && alembic heads` | `0025_v0111_alert_sched_sec (head)`（单一 head，线性链 `0023 → 0024 → 0025`） |
| 历史迁移 `0001–0024` | `git diff --name-status` 无修改/删除；新增 `0024_v0111_alert_scheduler.py` 与 `0025_v0111_alert_sched_sec.py` |
| 全新安装 / 0020→0025 升级 / downgrade / 回填 / 0024→0025→0024→0025 | 见 §2 `test_migration_fresh_install.py`、`test_v011_migration.py` 通过 |
| `bash scripts/check_version_consistency.sh` | `VERSION / backend/pyproject.toml / frontend/package.json = 0.11.1`，`version consistency: PASS (0.11.1)`（分支未打 Tag，`git tag` 项 SKIP） |

## 4. 前端静态检查与构建

| 命令 | 结果 |
|------|------|
| `cd frontend && npx tsc --noEmit` | exit 0 |
| `cd frontend && npm run build` | 成功（仅既有 chunk >500kB 警告） |

## 5. R-02 前端稳定性验证

### 5.1 目标测试文件连续 20 次

命令：

```bash
cd frontend
for i in $(seq 1 20); do npx vitest run src/test/project-quality-tab.test.tsx || exit 1; done
```

结果：**20/20 次通过，每次 `1 passed (1) / 4 passed (4)`**，0 失败；日志 `/tmp/opencode/r02-target-20.log`（每次记录 exit code 与 vitest 摘要）。

### 5.2 前端全量测试连续 5 次

命令：

```bash
cd frontend
for i in 1 2 3 4 5; do npm test || exit 1; done
```

结果：**5/5 次全部通过（每次 24 files / 100 tests passed，0 failed）**：

| 运行 | 结果 | 用时 |
|------|------|------|
| 1 | 24 files / 100 tests passed | 83.64s |
| 2 | 24 files / 100 tests passed | 88.40s |
| 3 | 24 files / 100 tests passed | 89.03s |
| 4 | 24 files / 100 tests passed | 86.25s |
| 5 | 24 files / 100 tests passed | 82.48s |

`npx tsc --noEmit` exit 0；`npm run build` exit 0（4.27s，仅既有 chunk >500kB 警告）。日志 `/tmp/opencode/r02-full-5.log`、`/tmp/opencode/r02-build.log`。

### 5.3 修复说明

- 目标：`frontend/src/test/project-quality-tab.test.tsx`。
- 根因：`ProjectQualityTab` 使用 antd Table + Form + Modal，首次渲染在 Vitest 并行负载下可能超过 Testing Library 默认 `asyncUtilTimeout=1000ms`；用例配置的 `30000ms` 是整条测试超时，不覆盖 `findByRole` 的内部 1s 等待。Mock 恒为立即 resolve，无真实 409 业务竞态、无未清理 Promise/定时器、无跨用例共享状态。
- 修复：仅该文件 `configure({ asyncUtilTimeout: 10000 })`；409 用例先 `waitFor` 断言 `listIssuesPage` 已调用并等待问题行文本渲染，再查找“复检”按钮、打开弹窗提交；断言冲突错误提示展示并断言 `submitReinspection` 被调用（payload 含 `result: 'passed'`）。未修改全局 `testTimeout`（保持 40000），未删除断言、未跳过测试、未使用 sleep、未改变 409 业务处理。

## 6. R-10 发布工作流测试

- 位置：`backend/tests/integration/test_release_tools.py`（24 项，见 §2）；
- 覆盖：双路径优先级/兼容、内容冲突失败、双路径缺失与空文件失败、非法版本/路径注入、Tag 不存在、Tag 指向错误提交、已有 GitHub Release 不重复创建、已存在草稿拒绝、创建失败返回失败且可重试、重试成功后第三次幂等、Release Notes 缺失不调用 gh、CLI 退出码、工作流使用 `scripts/release_tools.py` 且保留 `needs: [version-gate, images, sbom]`。
- 未在单元测试中创建真实 GitHub Release 或 Tag；未对 v0.11.0 Tag/Release 做任何修改。
- `.github/workflows/release.yml` 语法与步骤：见该文件 publish job；`docker compose --env-file .env.example --profile ops config -q` 通过（`alert-scan` 配置解析成功）。

## 7. Compose 自动调度验证（真实 PostgreSQL 17 容器 + API 镜像）

环境：隔离 compose project `xmv0111test`，使用现有 `.env`（未修改仓库 `.env`），`docker compose -p xmv0111test --profile ops`。

| 步骤 | 命令 | 结果 |
|------|------|------|
| 镜像构建 | `docker compose -p xmv0111test --profile ops build api` | 成功（image `xiangmu-api:local` 含 v0.11.1 代码） |
| 迁移 | `... up -d postgres migrate` | migrate 退出码 0：`0020 → 0021 → 0022 → 0023 → 0024_v0111_alert_scheduler` 全部执行成功 |
| 定时容器启动 | `... up -d alert-scan` | 容器 Up，立即执行首轮评估，日志输出结构化 JSON `business_alert_scan_summary`：`trigger_type=scheduled`、`dry_run=false`、`status=success`、`scanned_projects=0`、`failed_tenants=0`（空库场景） |
| 手动 dry-run | `... exec -T alert-scan python -m app.cli.business_alerts evaluate --dry-run` | 退出码 0，日志 `status=dry_run`、`dry_run=true` |
| 关闭自动调度 | `... run --rm --no-deps -e ALERT_SCAN_ENABLED=false -e ALERT_SCAN_INTERVAL_SECONDS=1 alert-scan`（timeout 6s） | 仅输出 `{"message":"business_alert_scan_disabled"}`，未执行评估；timeout 退出 0 |
| SIGTERM 优雅停止 | `docker compose -p xmv0111test --profile ops stop alert-scan` | 容器退出码 `0`（stopped），日志输出 `{"message":"business_alert_scan_loop_stopping"}` |
| 配置检查 | `docker compose --env-file .env.example --profile ops config -q` | 通过；`alert-scan` 仅注入 `app_runtime` 连接（admin/migration/backup/restore 密码与 JWT/Redis 为空），`cap_drop: ALL`、`no-new-privileges`、`read_only` |
| 清理 | `docker compose -p xmv0111test --profile ops down -v` + 删除测试容器/临时 PG | 已清理；未触碰其他 stack |

> 说明：Compose 集成测试在真实空库上验证了时间表容器、迁移、结构化日志、dry-run、禁用开关与 SIGTERM 优雅退出；含真实租户/项目触发预警的逻辑由 §2 的真实 PostgreSQL 集成测试（10 项）覆盖。

## 8. GitHub Actions（本轮 CI，非本地）

PR #40：https://github.com/yaoyongli1974-dotcom/xiangmu/pull/40（状态 OPEN / MERGEABLE）。

- 提交 `819c507d74f62761baf5caba989c3765e36f02d9`：CI push run `50497468551` success；CI pull_request run `50497474099` success；Security pull_request run `50497474060` success；31 条 check-run 全部 success。
- 提交 `7f850f41cdb1dc1df7437350ae510913e3001549`（将 release/loop 测试移入 `tests/integration` 以便 CI test-integration 实际执行）：CI push run `50498217260` success；CI pull_request run `50498222062` success；Security pull_request run `50498222129` success；`gh api .../commits/7f850f4.../check-runs` 共 31 条全部 `completed/success`；13 项 Required Checks 全部通过。
- 以上为 GitHub Actions 实际运行结果；本地结果见 §1–§7，二者不混淆。未绕过分支保护，未 force push。
- 后续仅文档回填提交（`docs/releases/v0.11.1/RELEASE_READINESS.md`、`FINAL_REPORT.md` 与本节），其 PR Required Checks 由最终 PR 状态确认。

## 9. 历史证据（非本轮结果）

- v0.11.0 性能测试（`docs/releases/v0.11.0/PERFORMANCE_REPORT.md`）：6 passed；本轮未修改性能路径，未重跑，作为历史证据引用。
- v0.11.0 本地 E2E：24 passed；v0.11.0 发布 CI：main run `50467813616`（首次 build-frontend 因 R-02 flake 失败，重跑失败任务后 success）。本轮不重写这些历史记录。

## 9. 合并前独立安全复核追加验证（2026-12-20，安全修复提交 `360fe29`）

环境：Linux；真实 PostgreSQL 17 容器 `xm-pg-v011`（`127.0.0.1:55432`）；`xiangmu_test`（角色按 CI 配置）+ 以 `migration_owner` 为 owner 的 `xiangmu_sec`（用于真实迁移角色 owner/RLS/ACL 验证）；Redis `localhost:56379/15`；backend venv。

| 项 | 命令 / 方法 | 结果 |
|----|-------------|------|
| 后端静态检查 | `cd backend && source .venv/bin/activate && ruff check app tests` | All checks passed |
| 后端类型检查 | `mypy app` | Success: no issues found in 163 source files |
| 后端全量测试（最新代码） | `TEST_PG_PORT=55432 TEST_PG_ADMIN_PASSWORD=xmdevpw TEST_REDIS_URL=redis://localhost:56379/15 pytest -q` | **466 passed in 163.25s**（0 failed / 0 skipped） |
| 迁移/RLS/调度聚焦复跑 | `pytest -q tests/db/test_v011_migration.py tests/db/test_migration_fresh_install.py tests/integration/test_v0111_alert_scheduler.py tests/db/test_rls_migrations.py` | 18 passed |
| 真实迁移角色升级 | 以 `migration_owner` 连接对 `xiangmu_sec` 执行 `alembic upgrade head` | 0024 → 0025 成功；`version_num=0025_v0111_alert_sched_sec` |
| 函数元数据 | `SELECT pg_get_userbyid(proowner), prosecdef, proconfig, prosrc ...` | owner=`migration_owner`；`prosecdef=true`；`proconfig={search_path=pg_catalog}`；`prosrc` 含 `FROM public.tenants t` |
| 函数 ACL | `proacl` / `has_function_privilege` | `proacl={migration_owner=X/migration_owner,app_runtime=X/migration_owner}`；PUBLIC EXECUTE=false；`app_runtime` EXECUTE=true |
| 角色属性 / schema 权限 | `pg_roles` / `has_schema_privilege` / `pg_has_role` | `app_runtime` 与 `migration_owner` 均 super=false、bypassrls=false、createrole=false、createdb=false；`app_runtime` 无 public CREATE；`app_runtime` 非 `migration_owner` 成员 |
| 运行时行为 | 以 `app_runtime` 连接 `xiangmu_sec` 查询 | `app_list_active_tenants()` 仅返回 active 且未删除租户（排除 disabled/deleted）；无租户上下文直接 `SELECT count(*) FROM tenants` = 0；`CREATE OR REPLACE FUNCTION` 与 `CREATE TABLE public...` 均 permission denied |
| 迁移往返 | `test_v0111_scheduler_security_migration_0024_to_0025_drill` | 0024 旧定义（`search_path=public, pg_temp`）→ 0025 加固定义 → downgrade 回 0024（owner 仍 `migration_owner`、PUBLIC 无 EXECUTE、`app_runtime` 有 EXECUTE、策略仍在）→ 再升级 0025 通过 |
| 前端目标文件连续 20 次 | `for i in $(seq 1 20); do npx vitest run src/test/project-quality-tab.test.tsx; done` | **20/20 passed**（每次 1 file / 4 tests；日志 `/tmp/opencode/r02-target-20-reverify.log`） |
| 前端全量连续 5 次 | `for i in 1..5; do npm test; done` | **5/5 passed**（每次 24 files / 100 tests，84–91s；日志 `/tmp/opencode/r02-full-5-reverify.log`） |
| 前端类型检查 / 构建 | `npx tsc --noEmit`；`npm run build` | tsc exit 0；build exit 0 |
| 版本一致性 | `bash scripts/check_version_consistency.sh` | PASS (0.11.1) |
