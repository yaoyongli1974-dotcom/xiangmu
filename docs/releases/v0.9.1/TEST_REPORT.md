# v0.9.1 测试报告（TEST REPORT）

- 基线：v0.9.0（`02ae532`）
- 分支：`feature/v0.9.1-integrity-hardening`
- 环境：PostgreSQL 17.12（容器 `xm-pg-v091`，`TEST_PG_PORT=55440`，角色 `migration_owner` / `app_runtime` / `backup_operator` / `restore_operator`）+ Redis（`xm-redis-test:56379`）
- 说明：所有后端测试使用真实 PostgreSQL（非 SQLite），并发测试使用独立连接与真实行锁/唯一约束。

## 1. 统计口径

| 口径 | 数值 | 说明 |
| --- | --- | --- |
| 后端测试函数 | 384 | `pytest -q tests` 收集并执行的测试函数；含参数化用例实例 |
| 后端结果 | 384 passed | 0 failed / 0 skipped |
| 前端测试文件 / 用例 | 22 / 90 | `vitest run --maxWorkers=1` |
| E2E 用例 | 21 passed | 全部 spec（v0.2–v0.9.1），真实 compose 栈 |
| 迁移演练 | upgrade/downgrade 双通过 | 含 0017→0018 回填与降级 |

历史对照：v0.9.0 为后端 346 / 前端 89。本版 +38 后端（15 幂等 + 4 一致性 + 7 RBAC + 11 RLS 证据 + 1 迁移），前端 +1（409 冲突提示）。

## 2. 执行命令与结果

```bash
# 后端（ruff + mypy strict + 全量测试）
cd backend
TEST_PG_PORT=55440 .venv/bin/python -m ruff check app tests     # All checks passed!
TEST_PG_PORT=55440 .venv/bin/python -m mypy app                 # Success: no issues found in 121 source files
TEST_PG_PORT=55440 .venv/bin/python -m pytest -q tests          # 384 passed

# 定向
TEST_PG_PORT=55440 .venv/bin/python -m pytest -q tests/integration/test_v091_idempotency.py    # 15 passed
TEST_PG_PORT=55440 .venv/bin/python -m pytest -q tests/integration/test_v091_consistency.py    # 4 passed
TEST_PG_PORT=55440 .venv/bin/python -m pytest -q tests/integration/test_v091_rbac_matrix.py     # 7 passed
TEST_PG_PORT=55440 .venv/bin/python -m pytest -q tests/security/test_v091_rls_runtime_evidence.py # 11 passed
TEST_PG_PORT=55440 .venv/bin/python -m pytest -q tests/db/test_v091_migration.py               # passed

# 前端
cd frontend
npm run typecheck && npm run lint
npx vitest run --maxWorkers=1        # 22 files / 90 tests passed
npm run build                        # built in ~4s（仅既有 >500KB chunk 提示）

# E2E（真实栈）
E2E_RELAX_CAPS=1 E2E_SKIP_INSTALL=1 bash scripts/e2e/run.sh v091-idempotency.spec.ts  # 1 passed
E2E_RELAX_CAPS=1 E2E_SKIP_INSTALL=1 bash scripts/e2e/run.sh                           # 21 passed
```

## 3. 新增测试覆盖（对照任务书 §3.6 / §4.6 / §5.5 / §6.3）

### 3.1 收款幂等（`tests/integration/test_v091_idempotency.py`，15）

同 Key 同请求重放、合同/计划/金额/日期/单号/方式/参考号/备注逐字段冲突 409、跨租户同 Key 独立、
不同 Key 同单号 409、并发同 Key 相同请求（3 个并发仅 1 行）、并发不同请求（201+409）、
冲销后原 Key 重试返回原记录、事务失败无残留、计划剩余上限。

### 3.2 合同/成本一致性（`tests/integration/test_v091_consistency.py`，4）

提交阶段重算与负向拒绝、审批低于有效收款拒绝、审批低于计划合计拒绝、冲销恢复待收/计划剩余（断言数据库最终状态）。

### 3.3 权限矩阵（`tests/integration/test_v091_rbac_matrix.py`，7）

见 `RBAC_VERIFICATION_REPORT.md` 第 4 节（13 个场景，7 组测试）。

### 3.4 RLS 运行时（`tests/security/test_v091_rls_runtime_evidence.py`，11 + `test_rls_runtime_role.py` 扩展）

真实 `app_runtime`：角色/`row_security`、8 表 RLS/FORCE/策略/触发器、逐表跨租户读改删插、
无上下文零行、租户不可变、append-only UPDATE/DELETE/TRUNCATE 拒绝、连接池归还重置（98 条证据）。

### 3.5 迁移（`tests/db/test_v091_migration.py`）

0017→0018 指纹回填（含空字段行精确值）、降级保留行与幂等键、再升级重复回填幂等。

### 3.6 前端（`frontend/src/test/contracts.test.tsx` 等）

409 专用提示、字段中文标签、表单值保留、重试使用新幂等键；既有页面/API/权限用例全部通过。

### 3.7 E2E（`e2e/v091-idempotency.spec.ts`）

项目→合同→审核→计划→收款→重复提交同 Key→仅一笔→不同内容 409→冲销→金额恢复→原 Key 重试不新增→浏览器查看收款记录。

## 4. 回归范围

- 既有 v0.8.1 门禁测试（文档搜索/游标、工作台范围、暂存清理）全部通过；
- v0.9.0 合同/收款/成本/工作台全流程与并发/RLS 测试全部通过；
- 迁移链 `0001`→`0018` 空库升级、各版本升级演练、降级测试全部通过；
- 版本一致性 `scripts/check_version_consistency.sh` → PASS (0.9.1)。

## 5. CI / 安全 / SBOM

| 项 | 状态 |
| --- | --- |
| GitHub Actions CI | run `49992866801`（head `e0e131f`） | **success**（13/13）；https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49992866801 |
| Security workflow | run `49992866788`（head `e0e131f`） | **success**；https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49992866788 |
| SBOM | CI `sbom (syft)` 生成 `sbom-source.spdx.json`，随 Release v0.9.1 发布 |
| 本地依赖扫描 | 运行时依赖 0 漏洞；开发/工具链 semgrep 传递依赖风险接受见 `SECURITY_REPORT.md` |

## 6. 未执行/限制

- 未使用 SQLite 替代 PostgreSQL，未 mock RLS；
- 未删除或弱化任何既有测试断言；
- 前端 bundle 体积警告为既有项，记录为 P3，不在本版重构。
