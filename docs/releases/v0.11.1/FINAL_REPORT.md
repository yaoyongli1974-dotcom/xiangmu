# v0.11.1 最终交付报告 (FINAL_REPORT)

- 报告日期：2026-12-19
- 实现分支：`feature/v0.11.1-reliability`
- PR：#40（保持 OPEN，等待项目负责人审查与合并授权）
- 本地验证提交：见 §1 与文末最终提交 SHA（CI 结果回填后更新）
- 本轮未合并 main、未创建 v0.11.1 Tag、未创建 v0.11.1 GitHub Release、未修改 v0.11.0 Tag/Release、未 force push、未绕过分支保护。

## 1. PR #39 审查与合并、v0.11.1 基线

### 1.1 PR #39 审查与合并

- 审查时状态：OPEN、base `main`、head 分支 `docs/v0.11.0-release-notes`、head SHA `27ee5fb08de245ca312a1d0cc7d624acbb0e0fc7`、MERGEABLE、无冲突、无 review/评论阻断。
- 修改文件仅 2 个（无业务代码/迁移）：
  - `docs/releases/v0.11.0/RELEASE_NOTES.md`（212 行）
  - `docs/releases/v0.11.0/FINAL_RELEASE_REPORT.md`（164 行）
- 内容审查：版本/Tag/Commit SHA 与 v0.11.0 发布一致（`b0fe5d54...`）；R-01/R-02/R-10 已披露；Release 工作流失败事实如实记录（未描述为全部成功）；无删除/覆盖历史发布记录。
- 缺失说明：`docs/RELEASE_NOTES_v0.11.0.md` 根目录兼容文件未包含在 PR #39（该缺失即 R-10 记录的根因；PR #39 仅补充版本目录发布说明与报告，符合“两份发布文档”目的）。
- Required Checks：全部通过（PR #39 checks 18 项全部 pass，包括 build-frontend、e2e-playwright、security、migration、RLS 等）。
- 合并：`gh pr merge 39 --squash --delete-branch=false` → MERGED，合并提交 `0e5ec01fa1304506c530b17adac613d896bf7d6e`。
- 合并后核验：`v0.11.0^{commit}` 仍为 `b0fe5d54cc571ff236da57f90f079d9adccdaab7`；GitHub Release v0.11.0 仍 Published（`isDraft=false`、`isPrerelease=false`）。

### 1.2 v0.11.1 基线

- `origin/main` = `0e5ec01fa1304506c530b17adac613d896bf7d6e`（包含 PR #39 文档补充）。
- 实施分支：`feature/v0.11.1-reliability`，从该 `origin/main` 创建；工作区干净，无未申报修改。
- 提交划分：
  - `f418116` — R-01 预警自动调度（CLI + 迁移 0024 + Compose loop + 运维手册 + 测试）
  - `dab2948` — R-02 前端测试稳定性修复
  - `5c44d34` — R-10 发布工作流修复（release_tools + release.yml + 测试）
  - `819c507` — 版本 0.11.1 + 文档/发布说明/测试证据
  - 后续提交：发布就绪/最终报告与 CI 证据回填（见文末最终提交 SHA）

## 2. R-01：修改文件、函数、模型、配置

| 类别 | 内容 |
|------|------|
| 新增迁移 | `backend/alembic/versions/0024_v0111_alert_scheduler.py`（down_revision `0023_v011_change_effective_at`）：`app_list_active_tenants()`（SECURITY DEFINER，仅返回 active+未删除租户 id/code，仅 `app_runtime` EXECUTE）、`tenants` 表 `p_tenants_scheduler_lookup` SELECT 策略（`current_user='migration_owner'`）；downgrade 反向移除。未修改 0001–0023，无新表/列。 |
| CLI | `backend/app/cli/__init__.py`、`backend/app/cli/business_alerts.py`：`main(argv)`、`scan_business_alerts(tenant_id, dry_run, trigger_type)`、`list_active_tenants()`、`_evaluate_one_tenant()`、`_tenant_log_fields()`、`_summary_log_fields()`、`_interrupt_flag()`、`_parse_uuid()`、`ALERT_SCAN_LOCK_KEY=7311246901337001`。 |
| 复用/未改模型 | 预警模型（`alert_models.py`：BusinessAlertRule/Instance/Event）、`alerts.evaluate_tenant_projects/evaluate_project`、指纹去重与状态机未改；未新增业务表/字段。数据所有权：租户列表函数归属 tenancy/数据库元数据，评估归属 workbench/alerts。 |
| 调度脚本 | `scripts/alert_scan/loop.sh`：`ALERT_SCAN_ENABLED`、`ALERT_SCAN_INTERVAL_SECONDS`（默认 3600，整数 >=1 校验）、`ALERT_SCAN_TRIGGER_TYPE=scheduled`；顺序等待 CLI 结束才 sleep（不重叠）；TERM/INT trap 转发子进程并优雅退出；首轮失败不影响后续周期。 |
| Compose/配置 | `compose.yaml` 新增 `alert-scan` 服务（`profiles: ["ops"]`、`restart: unless-stopped`、`read_only`、`cap_drop: ALL`、`no-new-privileges`、`stop_grace_period: 60s`、无对外端口、仅 `app_runtime` DSN 并清空 admin/migration/backup/restore/JWT/Redis）；`.env.example` 新增 `ALERT_SCAN_ENABLED`、`ALERT_SCAN_INTERVAL_SECONDS`。 |
| 文档 | `docs/operations/BUSINESS_ALERT_SCAN.md`（运行手册）；`docs/DATABASE_SCHEMA.md` 第 13 节（HEAD 0024）；`docs/deployment/PRIVATE_DEPLOYMENT.md` §16。 |
| 测试 | `backend/tests/integration/test_v0111_alert_scheduler.py`（10 项）、`backend/tests/integration/test_alert_scan_loop.py`（5 项）；更新 `tests/db/test_migration_fresh_install.py`、`tests/db/test_v011_migration.py`。 |

### 2.1 CLI 实际运行命令与输出

```bash
# 单元/集成执行（pytest 中实际调用）
python -m app.cli.business_alerts evaluate                 # -> exit 0, status=success
python -m app.cli.business_alerts evaluate --tenant-id <uuid> # -> 仅目标租户；未知/非法 -> exit 2
python -m app.cli.business_alerts evaluate --dry-run       # -> status=dry_run, 无持久化
python -m app.cli.business_alerts evaluate --unknown       # -> exit 2
```

Compose 容器内实际输出（空库）示例：

```json
{"level":"INFO","logger":"app.cli.business_alerts","message":"business_alert_scan_summary","run_id":"2cbcc53a...","trigger_type":"scheduled","tenant_id":null,"dry_run":false,"scanned_projects":0,"evaluated_projects":0,"generated_alerts":0,"updated_alerts":0,"recovered_alerts":0,"skipped_alerts":0,"failed_projects":0,"failed_tenants":0,"error_code":null,"status":"success"}
```

退出码：`0` 成功/dry_run/skipped_lock/interrupted/无租户；`1` partial_success 或 failed；`2` 参数/配置错误（非法 UUID、未知租户、用法错误）。

### 2.2 多租户 RLS 验证结果

- `tests/integration/test_v0111_alert_scheduler.py::test_cli_runtime_tenant_list_function_and_rls` 通过：
  - `app_runtime` 无租户上下文 `SELECT count(*) FROM tenants` = 0；
  - `app_list_active_tenants()` 仅返回 active 且未删除租户，排除 deleted 与 disabled 租户；
  - 函数 `prosecdef=true`、仅 `tenant_id,tenant_code` 两列；
  - 无上下文 UPDATE tenants 影响 0 行；绑定租户 A 后 UPDATE 租户 B 影响 0 行；
  - 既有 `test_v011_rls_runtime_evidence.py`（3 项）与 `test_rls_migrations.py` 全部通过。
- 每租户评估前校验 `current_setting('app.tenant_id') == tenant_id`（失败隔离测试内断言）；结束后 `tenant_context.current()` 为 None；连接池 checkin 保留既有 rollback+RESET ALL。
- 不新增 BYPASSRLS 连接；既有角色权限未变（仍 114 权限）。

### 2.3 PostgreSQL 锁验证结果

- 外部连接持有 `pg_try_advisory_lock(ALERT_SCAN_LOCK_KEY)` 时运行 CLI：exit 0、`status=skipped_lock`、`error_code=lock_busy`、目标租户 0 实例；
- `pg_advisory_unlock` 后再次运行成功生成实例；正常运行后新连接可立即获取同一锁（确认 finally 解锁生效）；
- 锁在独立连接上以会话级持有，连接关闭/进程崩溃自动释放（测试通过释放后重新获取验证）。

### 2.4 幂等性与失败隔离结果

- 首次评估为每个项目生成 3 条活跃实例；重复评估实例数不变，`trigger_count` 全部从 1 → 2，`business_alert_events` 数量不变（不重复 triggered 事件）；条件消失自动恢复机制由既有测试覆盖通过。
- 注入租户 A 评估异常：租户 A 0 实例（事务整体回滚）、租户 B 正常生成实例、exit 1；失败租户单独 `--tenant-id` 重试成功。
- SIGTERM 测试：第一个租户完成并提交后停止（第二租户 0 实例），summary `status=interrupted`、`error_code=signal`、exit 0。

### 2.5 Compose 自动调度验证结果

- 隔离项目 `xmv0111test`：`docker compose --profile ops build api` 成功；`up -d postgres migrate` 迁移 0021→0024 成功（exit 0）。
- `up -d alert-scan`：容器启动即评估，输出结构化 `business_alert_scan_summary`（`trigger_type=scheduled`、`status=success`、`dry_run=false`）。
- `exec alert-scan python -m app.cli.business_alerts evaluate --dry-run`：exit 0，`status=dry_run`。
- `ALERT_SCAN_ENABLED=false` run：只输出 `business_alert_scan_disabled`，不执行评估。
- `docker compose stop alert-scan`：容器退出码 0，输出 `business_alert_scan_loop_stopping`（SIGTERM 优雅退出）。
- `docker compose --profile ops config -q` 通过；compose test 后已 `down -v` 清理测试容器/卷与临时 PG 容器。

## 3. R-02：根因、修复与连续测试

- 文件：`frontend/src/test/project-quality-tab.test.tsx`（仅测试改动，业务组件/API 未改）。
- 根因：`ProjectQualityTab` antd Table/Form/Modal 首渲染在并行 Vitest 负载下偶发超过 Testing Library 默认 1s `asyncUtilTimeout`；用例 30s 总超时未到但 `findByRole` 1s 先失败。Mock 全部立即 resolve，无 409 业务/UI 逻辑错误，无未清理定时器/Promise，无跨用例共享状态。
- 修复：该文件 `configure({ asyncUtilTimeout: 10000 })`；409 用例新增 `await waitFor(() => expect(listIssuesPage).toHaveBeenCalled())` 与等待问题行文本渲染后再查复检按钮/打开弹窗，并新增断言 `submitReinspection` 被调用（payload 含 `result: 'passed'`）。不改全局 `testTimeout: 40000`，不删除断言、不 skip、不用 sleep。
- 连续测试结果：
  - 目标文件连续 20 次：**20/20 passed**（每次 1 file / 4 tests；日志 `/tmp/opencode/r02-target-20.log`）。
  - 前端全量连续 5 次：**5/5 passed**（每次 24 files / 100 tests，83–89s；日志 `/tmp/opencode/r02-full-5.log`）。
  - `npx tsc --noEmit` exit 0；`npm run build` exit 0（4.27s）。

## 4. R-10：发布工作流

| 修改 | 说明 |
|------|------|
| `scripts/release_tools.py`（新增） | `validate_version`、`notes_candidates`、`resolve_release_notes`、`verify_tag`、`publish_release`、`_cli`；仅标准库，git/gh 可注入。 |
| `.github/workflows/release.yml` | publish job：`Verify tag points to release commit` → `Resolve release notes`（`require-notes`）→ `Create GitHub Release`（`publish` 幂等）；保留 `needs: [version-gate, images, sbom]` 与版本门禁/全量 CI/镜像/SBOM 步骤。 |
| `backend/tests/integration/test_release_tools.py`（新增 24 项） | 见 TEST_EVIDENCE §6。 |

- 路径兼容测试结果：版本目录优先、根目录兼容、双路径一致优先版本目录、双路径冲突失败、双缺失/空文件失败、8 组非法版本拒绝、Tag 缺失/错指失败、已有 Release 幂等、草稿拒绝、创建失败报错且重试安全、CLI 退出码与工作流约束全部通过。
- 未修改/删除/重建 v0.11.0 Tag 与 Release，未触发历史 v0.11.0 重跑；本轮不创建 v0.11.1 Tag/Release。

## 5. 验证汇总

| 项 | 结果 |
|----|------|
| 版本一致性 `bash scripts/check_version_consistency.sh` | PASS (0.11.1)：VERSION / backend/pyproject.toml / frontend/package.json |
| Alembic head | `0024_v0111_alert_scheduler`（单一 head；0001–0023 未改） |
| 后端 ruff / mypy | All checks passed / Success 163 files |
| 后端 pytest（真实 PG17 + Redis） | **465 passed in 195.41s**（原 426 无回归 + 新增 39） |
| 前端 | 目标 20/20；全量 5/5（100 tests each）；tsc 0；build 0 |
| Compose 调度集成 | 通过（见 §2.5） |
| 历史性能测试 | 未重跑（本轮无性能路径改动）；引用 v0.11.0 `PERFORMANCE_REPORT.md` 历史证据 |
| 历史 E2E | 本轮未新增/未重跑（环境按任务不要求）；v0.11.0 本地 24 passed 为历史证据 |

### GitHub Actions（本轮 CI，实际执行结果，非本地）

- PR #40 当前状态：OPEN / MERGEABLE / CLEAN。
- 提交 `819c507d74f62761baf5caba989c3765e36f02d9`：CI push run `50497468551` success、CI pull_request run `50497474099` success、Security pull_request run `50497474060` success；31 条 check-run 全部 success。
- 提交 `7f850f41cdb1dc1df7437350ae510913e3001549`（测试移入 tests/integration 后 CI 实际执行 release_tools/loop 测试）：CI push run `50498217260` success、CI pull_request run `50498222062` success、Security pull_request run `50498222129` success；`gh api` 31 条 check-run 全部 `completed/success`；13 项 Required Checks 全部通过。
- 未绕过分支保护；未将本地测试结果描述为 GitHub Actions 结果。

## 6. 剩余风险

- R-06（P2）：预警活跃实例并发刷新 `trigger_count += 1` 读改写可能少计（不产生重复实例/事件，唯一索引保证）；本版未改核心计算逻辑，后续原子递增。
- R-03（P2）：`docs/architecture/MODULE_BOUNDARIES.md`、`DOMAIN_MODEL.md` 历史草案未重写。
- R-04/R-05/R-07/R-08（P2/P3）：v0.11.0 既有记录项（变更面板单行、`applied_amount` 命名兼容、规则固定阈值、`CATEGORY_PERSISTENT_OVERSPEND` 首次触发）延续跟踪，未扩大本轮范围。
- R-09（记录）：v0.11.0 规划文档两行尾随空格，不处理。
- 无未处理 P0/P1 问题。

## 7. 交付结论

**PASS**（本地验证与 Compose 集成全部通过；GitHub Actions 结果见 §5，回填后最终确认）

- PR 链接：https://github.com/yaoyongli1974-dotcom/xiangmu/pull/40
- PR 状态：**OPEN**（等待项目负责人审查与合并授权）
- 最终实施提交 SHA（代码/测试，CI 已通过）：`7f850f41cdb1dc1df7437350ae510913e3001549`（其后仅文档证据回填提交；PR HEAD 以 PR 页面为准）
- 未创建 v0.11.1 Tag、未创建 v0.11.1 GitHub Release；v0.11.0 Tag/Release 未改变。

---

## 8. 合并前独立安全复核追加（2026-12-20）

> 本节为对 PR #40 合并前独立安全复核的最小修复与证据补充；上方 §1–§7 的原始交付事实保留不改（其“465 passed / HEAD 0024 / 最终提交 7f850f4”为复核前历史事实）。

### 8.1 发现与最小修复

- 复核对象：`backend/alembic/versions/0024_v0111_alert_scheduler.py` 的 `app_list_active_tenants()`（SECURITY DEFINER）及 `p_tenants_scheduler_lookup`、EXECUTE ACL、函数 owner、角色属性。
- 发现：0024 使用 `SET search_path = public, pg_temp` 与非限定 `FROM tenants`，且函数 owner 依赖执行迁移的连接角色（恢复/测试由其它 bootstrap 角色建表时可能与策略 `current_user='migration_owner'` 失配）。虽在现有运行时授权下未构成可利用越权（`app_runtime` 无 `public` CREATE），但按安全复核要求做最小加固。
- 修复：新增迁移 `backend/alembic/versions/0025_v0111_alert_sched_sec.py`（down_revision `0024_v0111_alert_scheduler`，未修改 0001–0024）：
  - 函数改为 `SET search_path = pg_catalog` + `FROM public.tenants t` 全限定；
  - `ALTER FUNCTION public.app_list_active_tenants() OWNER TO migration_owner`；
  - `GRANT SELECT ON public.tenants TO migration_owner`（保持定义者权限契约；生产该角色本为表 owner）；
  - 重述 `REVOKE ALL ... FROM PUBLIC` 与仅 `GRANT EXECUTE ... TO app_runtime`；
  - 不改函数签名/返回列/过滤条件，不新增表/列/策略，不改业务表 RLS，不授予 BYPASSRLS。
  - downgrade 恢复 0024 函数定义，同时保持 owner=`migration_owner`、PUBLIC 无 EXECUTE、仅 `app_runtime` EXECUTE（无权限残留）。
- 提交：`360fe29ed5fdcc9ff91d87aa62fa9ed7db69f458` — `fix(v0.11.1): harden alert scheduler SECURITY DEFINER helper (0025)`（4 files：迁移 0025、`test_migration_fresh_install.py`、`test_v011_migration.py`、`test_v0111_alert_scheduler.py`；+295/−36）。

### 8.2 真实 PostgreSQL 安全验证

- 以 `migration_owner` 建库 `xiangmu_sec` 并执行 `alembic upgrade head`（0024→0025 成功）。
- 目录核验：owner=`migration_owner`（super/bypassrls/createrole/createdb 均为 false）；`prosecdef=true`；`proconfig={search_path=pg_catalog}`；`prosrc` 含 `FROM public.tenants t`；`proacl={migration_owner=X/migration_owner,app_runtime=X/migration_owner}`；PUBLIC EXECUTE=false；`app_runtime` EXECUTE=true；`app_runtime` 无 public CREATE、非 `migration_owner` 成员。
- 运行时：`app_runtime` 调用函数仅返回 active 且未删除租户 id/code（disabled/deleted 被排除）；无租户上下文直接查 `tenants`=0；`CREATE OR REPLACE FUNCTION` 与 `CREATE TABLE public...` 均 `permission denied for schema public`。
- 自动化测试新增/加固：`test_v0111_scheduler_security_migration_0024_to_0025_drill`（0024→0025→0024→0025 往返与 ACL 校验）；`test_cli_runtime_tenant_list_function_and_rls` 增加 owner/search_path/prosrc/PUBLIC/EXECUTE/schema CREATE/角色属性/篡改函数与建表拒绝断言；`test_migration_fresh_install.py` HEAD 更新为 `0025_v0111_alert_sched_sec`。

### 8.3 本轮重新执行测试（最新代码，提交 `360fe29`）

| 命令 | 结果 |
|------|------|
| `cd backend && source .venv/bin/activate && ruff check app tests` | All checks passed |
| `mypy app` | Success: no issues found in 163 source files |
| `TEST_PG_PORT=55432 TEST_PG_ADMIN_PASSWORD=xmdevpw TEST_REDIS_URL=redis://localhost:56379/15 pytest -q` | **466 passed in 163.25s**（0 failed / 0 skipped） |
| `pytest -q tests/db/test_v011_migration.py tests/db/test_migration_fresh_install.py tests/integration/test_v0111_alert_scheduler.py tests/db/test_rls_migrations.py` | 18 passed |
| `alembic heads` | `0025_v0111_alert_sched_sec (head)`（单一 head；0001–0024 未改） |
| 前端目标文件连续 20 次 | 20/20 passed（1 file / 4 tests each；`/tmp/opencode/r02-target-20-reverify.log`） |
| 前端全量连续 5 次 | 5/5 passed（24 files / 100 tests each，84–91s；`/tmp/opencode/r02-full-5-reverify.log`） |
| `npx tsc --noEmit` / `npm run build` | exit 0 / exit 0 |
| `bash scripts/check_version_consistency.sh` | PASS (0.11.1) |

### 8.4 GitHub Actions（安全修复提交 `360fe29`）

- 提交 `360fe29ed5fdcc9ff91d87aa62fa9ed7db69f458`：CI push run `50509427840` success；CI pull_request run `50509432229`、Security pull_request run `50509432236`（审查时 Security 已 success，PR CI 随后完成，最终状态以 PR checks 为准；文档提交后最终 HEAD 的 Required Checks 由负责人合并前复核，见 `MERGE_READINESS.md` 与最终答复）。
- 未修改 v0.11.0 Tag/Release；未创建 v0.11.1 Tag/Release；未合并 main；未 force push。

### 8.5 剩余风险

- R-06（P2）：预警活跃实例并发刷新 `trigger_count` 读改写可能少计（不产生重复实例/事件，唯一索引保证）；本版未改核心计算逻辑。
- 其他 R-03/R-04/R-05/R-07/R-08（P2/P3）与 R-09（记录）延续原登记，无新增 P0/P1。
- 结论：SECURITY DEFINER 安全边界通过独立复核并已完成最小加固；R-01/R-02/R-10 回归通过；最终判定见 `MERGE_READINESS.md`。PR 保持 **OPEN**，授权状态 **NOT AUTHORIZED TO MERGE**，等待负责人独立审查与合并授权。

