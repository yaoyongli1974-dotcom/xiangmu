# v0.6.0 基线核实报告（BASELINE_REPORT）

> 生成时间：2026-12-15 | 执行工具：OpenCode
> 本报告只记录**真实执行的命令与真实输出**，不引用任务书假设。

## 1. 远程与分支状态

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 远程 main 实际 SHA | `4933ad99a9c987fa9adb9aa55b1a1b6cb7eb2cfa` | `git fetch` 后 `git rev-parse origin/main`，与任务书已知基线**一致**（无新增提交） |
| 工作分支 | `feature/v0.6.0-professional-workflow` | 从 main 创建，起点 clean |
| 已有 v0.6.0 分支/提交 | 无 | `git branch -a` / `git log --all --grep=v0.6.0` 为空 |
| 最近合并 PR | #18 `docs/v050-release-evidence`（merge `4933ad9`）、#17 `feature/v0.5.0-project-execution`（merge `4d7f4a5`） | `git log --oneline -3` |
| 工作树 | 起始 clean；本版本改动按提交分批落盘 | `git status --short` |

**未执行任何破坏性操作**：没有 force push、没有 `git reset --hard`、没有删除分支或覆盖未提交修改。

## 2. Tag 与 Release

已存在 tag（按时间倒序）：`v0.5.0`、`v0.4.1`、`v0.4.0`、`v0.3.1`、`v0.3.0`、`v0.2.0`、`v0.1.0`。
**不存在任何 v0.6.0 tag、分支或提交。**

v0.5.0 发布证据（`docs/releases/v0.5.0/RELEASE_REPORT.md`）：

- PR #17 合并 commit `4d7f4a5`
- Release: <https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.5.0>
- PR CI run `49512748962`（18/18 jobs）、main CI `49513366497`、release workflow `49513462932`
- 测试：后端 259 / 前端 38 / e2e 15

## 3. 版本来源核实（改造前 = 0.5.0）

| 版本源 | 改造前 | 现状 |
| --- | --- | --- |
| `VERSION` | `0.5.0` | `0.6.0` |
| `backend/pyproject.toml` `project.version` | `0.5.0` | `0.6.0` |
| `frontend/package.json` `version` | `0.5.0` | `0.6.0` |
| `backend/app/main.py` FastAPI `version=` | `0.5.0` | `0.6.0` |
| `frontend/package-lock.json` root | `0.5.0` | `0.6.0` |

一致性校验（真实执行）：

```
$ bash scripts/check_version_consistency.sh
VERSION                      0.6.0
backend/pyproject.toml       0.6.0
frontend/package.json        0.6.0
git tag                      SKIP (HEAD is not tagged)
version consistency: PASS (0.6.0)
```

未新增任何任务书未要求的版本文件。

## 4. 基线测试（v0.5.0 代码、改造前）

```
$ cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 \
    .venv/bin/python -m pytest -q tests
259 passed in 50.27s
```

该 259 个测试即 v0.6.0 的**回归基线**，本版本不得减少其通过数。

## 5. 测试与运行环境（实查）

| 组件 | 版本/标识 | 用途 |
| --- | --- | --- |
| PostgreSQL | 17.12，容器 `xm-pg`，host port 55432，`postgres/xmdevpw` | 后端集成/DB/安全测试（**真实 PG，非 SQLite**） |
| Redis | 容器 `xm-redis-test`，port 56379 | 会话/限流测试 |
| compose 栈 | `xiangmu-*`（web:8080、api、postgres:5432、redis） | 开发与 e2e |
| e2e | `bash scripts/e2e/run.sh`（compose 项目 `xme2e2e`，nginx + FastAPI + PG17 + Redis） | Playwright E2E |
| Python | 3.13（`backend/.venv`） | 后端 |
| ruff / mypy | 0.17.7 / 1.15. `--strict` | lint 与类型检查（CI 只检查 `backend/app` 与 `backend/tests`） |

## 6. CI 与发布流程（实查 `.github/workflows/`）

- `ci.yml`：lint-backend、typecheck-backend、test-unit、test-integration、test-security-rls、test-migrations、test-multiworker-rate-limit、e2e-playwright、build-frontend、build-docker、secret-scan、semgrep、dependency-scan、filesystem-scan、sbom
- `release.yml`：version-gate（`scripts/check_version_consistency.sh --tag vX.Y.Z`）、images、publish
- `security.yml`：安全扫描

## 7. v0.6.0 改造前后的模块增量（概览）

新增（本版本）：`backend/app/modules/commissioning/`（models/schemas/service/router）、迁移 `0014_v060_commissioning.py`、4 张新表、5 个新权限码（目录 59 → 64）、`project_issues` 新增 `system_id/point_id/equipment_id` 三列。

详细差距与状态见 `DOMAIN_GAP_ANALYSIS.md`，最终模型见 `DOMAIN_DESIGN.md`。
