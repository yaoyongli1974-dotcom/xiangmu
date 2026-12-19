# v0.11.1 发布就绪评估 (RELEASE_READINESS)

> 基线：PR #39 合并后的 `main` = `0e5ec01fa1304506c530b17adac613d896bf7d6e`（`v0.11.0` 正式提交 `b0fe5d54cc571ff236da57f90f079d9adccdaab7` + 发布文档补充）。
> 实施分支：`feature/v0.11.1-reliability`；PR #40（保持 OPEN，等待负责人审查与合并授权）。
> 本轮未创建 v0.11.1 Tag/Release，未修改 v0.11.0 Tag/Release，未合并 main。

## 1. 验收清单

### R-01 预警自动周期评估

| 验收项 | 状态 | 证据 |
|--------|------|------|
| 独立 CLI 可用 | ✅ | `backend/app/cli/business_alerts.py`；`python -m app.cli.business_alerts evaluate` 子进程测试通过 |
| 全租户评估可用 | ✅ | CLI 全租户集成测试；`app_list_active_tenants()` 活跃未删除租户遍历；日志 `scanned_projects=2/evaluated_projects=2` |
| 单租户评估可用 | ✅ | `--tenant-id` 测试：仅目标租户产生预警，其他租户不受影响；`ALERT_SCAN_TENANT_ID` 支持 |
| dry-run 可用 | ✅ | `--dry-run` / `ALERT_SCAN_DRY_RUN`：生成预警计数但实例数为 0；事务回滚 |
| RLS 隔离有效 | ✅ | 迁移 `0024` + `0025` 安全加固：窄函数（`search_path=pg_catalog`、`public.tenants`、owner=`migration_owner`、仅 `app_runtime` EXECUTE）+ `tenants` 仅迁移角色只读策略；运行时测试无租户上下文直接查 tenants=0、函数仅返回活跃未删除租户、不能改其他租户；既有 `test_rls_migrations` / `test_v011_rls_runtime_evidence` 通过 |
| 多租户失败隔离有效 | ✅ | 注入单租户异常：失败租户回滚（0 实例）、其他租户提交成功、退出码 1、`tenant_context` 清理、失败租户单独重试成功 |
| PostgreSQL Advisory Lock 有效 | ✅ | 持有锁时 CLI 返回 `skipped_lock`/`lock_busy` 退出码 0 且不写库；释放后正常运行；正常运行后锁已释放；连接关闭释放（锁生命周期） |
| 幂等性测试通过 | ✅ | 重复评估不新增实例，`trigger_count` 递增，triggered 事件不重复写；复用既有部分唯一索引 + ON CONFLICT DO NOTHING |
| 结构化日志完整 | ✅ | JSON 日志每租户 + 汇总，含 run_id/started_at/finished_at/duration_ms/trigger_type/tenant_id/scanned_projects/evaluated_projects/generated_alerts/updated_alerts/skipped_alerts/failed_projects/error_code/status 等；不输出敏感数据 |
| Compose 定时运行可用 | ✅ | `compose.yaml` `alert-scan`（ops profile）；真实容器验证迁移 0024、scheduled summary 日志、dry-run、禁用开关、SIGTERM 退出码 0；`loop.sh` 5 项测试 |
| 容器重启恢复 / 首轮失败后继续 | ✅ | loop 测试首轮退出 1 后下一轮继续成功；compose `restart: unless-stopped`；`ALERT_SCAN_ENABLED=false` 跳过执行 |
| SIGTERM 处理正常 | ✅ | CLI 完成当前租户事务后停止，`status=interrupted`/`error_code=signal` 退出 0，未开始租户 0 实例；loop 转发 SIGTERM 子进程退出，容器 stop 退出码 0 |
| 不影响现有 HTTP 主动评估 API | ✅ | `POST /projects/{id}/business/alerts/evaluate` 未修改；v0.11.0 预警/权限测试全部通过（465/466 passed） |

### R-02 前端测试稳定性

| 验收项 | 状态 | 证据 |
|--------|------|------|
| 根因查明 | ✅ | Testing Library 默认 1s `asyncUtilTimeout` 与 antd 重渲染在并行负载下超时；非 409 业务/UI 逻辑竞态；mock 立即 resolve |
| 目标文件连续 20 次通过 | ✅ | 20/20 次 `1 file / 4 tests passed`（`/tmp/opencode/r02-target-20.log`） |
| 前端全量连续 5 次通过 | ✅ | 5/5 次 `24 files / 100 tests passed`（`/tmp/opencode/r02-full-5.log`） |
| `npm run build` 通过 | ✅ | exit 0（4.27s，仅既有 chunk warning） |
| TypeScript 检查通过 | ✅ | `npx tsc --noEmit` exit 0 |
| 409 业务行为正确 | ✅ | 断言错误提示“质量问题状态已变更”展示，且断言 `submitReinspection` 被调用（`result: 'passed'`）；组件业务代码未改 |
| 无跳过测试/虚假重试 | ✅ | 未 skip、未使用 sleep、未改全局 `testTimeout`、保留全部既有断言 |

### R-10 Release 工作流

| 验收项 | 状态 | 证据 |
|--------|------|------|
| Release Notes 路径兼容 | ✅ | `scripts/release_tools.py::resolve_release_notes`：`docs/releases/<tag>/RELEASE_NOTES.md` 优先，兼容 `docs/RELEASE_NOTES_<tag>.md` |
| 版本号安全校验 | ✅ | `TAG_PATTERN` + 拒绝 `..`/`/`/`\`；8 组非法版本参数测试 |
| 双路径冲突明确失败 | ✅ | 两份内容不一致抛出 ReleaseToolError（非零退出） |
| 文件缺失/空文件明确失败 | ✅ | 输出期望路径；空文件失败；不创建空 Release |
| 发布幂等保护 | ✅ | 已存在非草稿 Release 时返回 `already_exists`，不调用 create；草稿拒绝；`gh release create` 失败报错可安全重试 |
| 已有 Tag 错误保护 | ✅ | `verify_tag`：Tag 不存在或指向非期望 SHA 时停止（`verify-tag` 步骤 + publish 内部再次校验） |
| publish job 状态准确 | ✅ | 工作流仍保留 `needs: [version-gate, images, sbom]`；notes 解析失败/publish 失败 exit 1，不被标为成功；工作流约束测试通过 |
| 自动化测试通过 | ✅ | `backend/tests/integration/test_release_tools.py` 24 passed |
| v0.11.0 Tag 和 Release 未改变 | ✅ | 未触碰历史对象；`v0.11.0^{commit}` 仍为 `b0fe5d54cc571ff236da57f90f079d9adccdaab7`，Release 仍 Published |

## 2. 本地实际执行汇总

| 命令 | 结果 |
|------|------|
| `cd backend && ruff check app tests` | All checks passed |
| `cd backend && mypy app` | Success: no issues found in 163 source files |
| `cd backend && TEST_PG_PORT=55432 ... pytest -q` | **465 passed in 195.41s**（安全修复 `360fe29` 后 466 passed in 163.25s） |
| `cd backend && alembic heads` | `0025_v0111_alert_sched_sec (head)` |
| `bash scripts/check_version_consistency.sh` | PASS (0.11.1) |
| `cd frontend && npx tsc --noEmit` | exit 0 |
| 目标文件 vitest ×20 | 20/20 passed（安全修复后复核日志 `/tmp/opencode/r02-target-20-reverify.log`） |
| `cd frontend && npm test` ×5 | 5/5 passed（24 files / 100 tests each；复核日志 `/tmp/opencode/r02-full-5-reverify.log`） |
| `cd frontend && npm run build` | 成功（4.27s） |
| Compose 集成（隔离 project） | 构建/迁移/容器启动/日志/dry-run/禁用/SIGTERM 均通过，已清理 |
| `backend/tests/unit`（CI 无 DB 模式） | 既有项目机制下 DB 依赖 autouse fixture 会 skip；新增单元测试在完整 pytest 与 PR CI `test-integration` 上下文中验证 |

## 3. 风险与遗留

| 编号 | 级别 | 说明 | 处置 |
|------|------|------|------|
| R-06 | P2 | `alerts.py` 并发刷新同一活跃实例 `trigger_count += 1` 读改写（唯一索引保证不重复实例/事件） | 本版不重写预警核心，保留既有风险登记；建议后续原子递增 |
| R-03 | P2 | `MODULE_BOUNDARIES.md` / `DOMAIN_MODEL.md` 历史草案未重写 | 后续版本 |
| R-08 | P3 | `CATEGORY_PERSISTENT_OVERSPEND` 首次即触发（既有行为） | 后续 ADR 裁定 |
| R-07 | P2 | 规则内置阈值固定（既有行为） | 后续可配置化 |
| R-04/R-05 | P2 | 变更面板单行/草稿编辑、`applied_amount` 命名兼容（既有 v0.11.0 遗留） | 后续版本 |
| — | — | v0.11.0 历史 release 工作流 run `50489463666` publish job 失败（R-10 根因） | 本版已修复未来发布工作流；不重建/不修改 v0.11.0 Tag（按禁止事项） |

无未解决 P0/P1 问题。

## 4. 发布判定

**PASS（待 CI 最终确认后保持）** — R-01 / R-02 / R-10 全部完成，本地后端 465、前端 20×目标 + 5×全量、Compose 集成、迁移/RLS/锁/幂等/失败隔离均通过；v0.11.0 历史发布对象未改变。PR #40 保持 OPEN，等待负责人审查与合并授权；未创建 v0.11.1 Tag/Release。

GitHub Actions 结果见 `TEST_EVIDENCE.md` §8 与 `FINAL_REPORT.md`。
