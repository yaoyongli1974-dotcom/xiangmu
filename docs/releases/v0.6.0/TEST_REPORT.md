# v0.6.0 测试与验证报告（TEST_REPORT）

生成时间：2026-12-16　|　执行者：OpenCode　|　全部结果为**真实执行**输出

## 1. 后端单元/集成/数据库/安全测试

命令：

```bash
cd backend
TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 \
  .venv/bin/python -m pytest -q tests
```

结果：**297 passed in 64.52s**（v0.5.0 基线 259 + v0.6.0 新增 38，0 failed / 0 skipped）。

新增测试分布：

| 文件 | 数量 | 覆盖 |
| --- | --- | --- |
| `tests/integration/test_v060_commissioning_loop.py` | 2 | 正向全链路闭环（含历史、审计、独立指标）；验收前置条件未满足被拒 |
| `tests/integration/test_v060_integrity.py` | 12 | 跨项目/跨租户/无权限/非法状态/重复执行/重复签署/乐观锁/事务回滚/并发单一赢家 |
| `tests/db/test_v060_constraints.py` | 10 | status/result 一致性、FAIL 必须关联 issue、验收恰好一个对象、append-only、FORCE RLS、复合外键拒绝 |
| `tests/db/test_v060_upgrade_drill.py` | 3 | v0.5.0(0013)→0014 升级、升级后跨项目拒绝、downgrade 回 0013 |
| `tests/unit/test_v060_state_machines.py` | 11 | schema 校验、结果推导优先级、幂等与必填规则 |

单独执行验证（同一 PG 环境）：

- `pytest -q tests/integration/test_v060_commissioning_loop.py tests/integration/test_v060_integrity.py tests/db/test_v060_constraints.py` → **24 passed in 7.11s**
- `pytest -q tests/security/` → **57 passed in 10.13s**（RLS、跨租户、authz/IDOR、会话撤销、限流）

## 2. 静态检查与类型检查

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| Ruff（CI lint 范围 app + tests） | `.venv/bin/python -m ruff check app tests` | **All checks passed!** |
| mypy strict | `.venv/bin/python -m mypy app` | **Success: no issues found in 106 source files** |
| 前端 ESLint | `cd frontend && npm run lint` | **exit 0**（0 errors / 0 warnings） |
| 前端类型检查 | `cd frontend && npm run typecheck` | **exit 0**（两遍 tsc 均无输出） |

## 3. 前端测试与构建

```bash
cd frontend
npm run test     # vitest run
npm run build
```

- 测试：**Test Files 14 passed (14) / Tests 44 passed (44)**（基线 13 文件 38 测试，新增 `commissioning.test.tsx` 6 项；既有测试无一被修改或删除）
- 构建：**✓ built in 3.52s**（仅既有 chunk>500kB 提示，非错误）

## 4. 端到端测试（真实栈）

命令：`WEB_PORT=18080 E2E_SKIP_INSTALL=1 bash scripts/e2e/run.sh`

栈：compose `nginx(:18080) → FastAPI → PostgreSQL 17 + Redis`，临时 `.env` 生成、同源 SPA overlay、`global-setup` 校验。

结果：**16 passed (50.5s)**，exit 0，含：

- 既有 15 项（v0.5.0 全部 E2E：执行工作台、工程、租户隔离、会话安全、审计等）**全部保持通过**；
- 新增 `v060-commissioning.spec.ts`（1 项，3.7s）：正向闭环 专业系统→设备/点位/绑定→WBS/施工任务/施工记录/工程量→调试执行 FAIL（同事务登记问题）→重复执行 409→历史 [planned, failed]→整改/复测→复测通过（原任务保持 failed/fail）→点位 tested→验收提交→自审 422→独立签署人签署→重复签署 409→履约汇总独立指标→按点位追溯 2 条任务；负向 跨项目 422 `commissioning_object_mismatch`、member 无权限 403、验收前置未满足 422、匿名 401、UI 冒烟（登录→项目→调试验收标签页→断言任务/验收编码可见）。

> 端口说明：本地 compose 默认 `WEB_PORT=8080` 被既有 `xiangmu-web-1` 容器占用，改用 `WEB_PORT=18080`；脚本行为与 CI 的 8080 一致。

## 5. 迁移与数据库验证

| 项 | 命令/证据 | 结果 |
| --- | --- | --- |
| 新库完整迁移 | `tests/db/test_migration_fresh_install.py`（全量套件内） | **通过**（head = `0014_v060_commissioning`，权限 64，新表 4 张） |
| v0.5.0 → v0.6.0 升级 | `tests/db/test_v060_upgrade_drill.py`（3 项） | **通过**（权限 59→64、既有 issue 行保留且新三列为 NULL、新表存在且 FORCE RLS、history grants=[INSERT,SELECT]） |
| downgrade 可执行且不丢历史 | 同上（downgrade 回 0013） | **通过**（新表删除、既有 issue 数据保留、CHECK 恢复、权限回 59） |
| RLS 真实隔离 | `tests/security/test_rls_*.py` + `tests/db/test_v060_constraints.py` | **通过**（FORCE RLS、跨租户不可见、跨租户 FK 拒绝） |
| 迁移 lint | `ruff check app tests`（CI 范围） | **通过**（`alembic/versions/` 不在 CI lint 范围，为既有约定） |

## 6. 安全扫描

| 扫描 | 结果 | 说明 |
| --- | --- | --- |
| `pip-audit --local --skip-editable` | 6 漏洞 / 2 包（`mcp 1.29.0`、`wcmatch 8.5.2`） | **均为 semgrep 1.189.0 的本地 dev 传递依赖**（`importlib.metadata.requires('xiangmu-backend')` 不含 mcp），不进入生产镜像；CI dependency-scan 在干净环境审计 pyproject 依赖 |
| `npm audit --omit=dev`（frontend） | **found 0 vulnerabilities** | — |
| semgrep 1.189.0（`--config p/python --severity ERROR backend/app`） | **Ran 55 rules on 106 files: 0 findings** | CI 官方 job 用 `--config auto`（informational）；本地 `--config auto` 引擎崩溃，需 CI 取证 |
| gitleaks / filesystem-scan / sbom | **未本地执行** | 本地无对应工具；由 CI `secret-scan` / `filesystem-scan` / `sbom` job 执行，**以 PR CI 结果为准** |
| 新增代码敏感信息 | `grep -rn "password\|token\|secret\|api_key" backend/app/modules/commissioning/` | **0 命中**；审计 metadata 仅含 task_code/version/code/status/project_id |

## 7. 版本一致性

`bash scripts/check_version_consistency.sh` → **PASS (0.6.0)**（`VERSION`、`backend/pyproject.toml`、`frontend/package.json`、`frontend/package-lock.json` root、`FastAPI(version="0.6.0")` 一致；CI 另带 `--tag vX.Y.Z` 校验在发布时执行）。

## 8. 性能

见 `PERFORMANCE_REPORT.md`：9 个读端点 × 30 次采样，**0 错误**；修复 1 处真实 N+1（履约汇总 158→32 查询、p50 174.91ms→34.94ms）。

## 9. 未执行项（如实标注）

1. gitleaks / filesystem-scan / sbom / semgrep `--config auto`：本地环境限制，**以 PR CI 为准**。
2. 并发压测、写路径延迟基准、生产规模数据：见 `PERFORMANCE_REPORT.md` §7。
3. CI 全 Job（lint-backend、typecheck-backend、test-*、e2e-playwright、build-frontend、build-docker、secret-scan、semgrep、dependency-scan、filesystem-scan、sbom）：**需 PR CI 执行后回填**。

## 10. 结论

- 后端 297、前端 44、E2E 16、安全 57（含于 297）全部真实通过；lint / typecheck / 版本一致性全绿。
- 既有 v0.5.0 能力（工作台、GC、WBS、工程量、租户隔离、会话安全）回归**无一失败**。
- 扫描类与 CI Job 中未在本地执行的项已明确标注，未宣称"全部通过"。
