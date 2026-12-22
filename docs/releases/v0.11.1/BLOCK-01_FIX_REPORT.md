# BLOCK-01 前端锁文件版本一致性修复报告

- 日期：2026-12-22
- 修复分支：`fix/v0.11.1-block01-lockfile-version`
- 修复基线：`65d6812c17a9917ffb5c7770fa526aff40a3cd49`（origin/main，与预期一致）
- 最终判定：**FIXED_PENDING_MERGE**（PR 未合并；合并后须重新核验 main 才能关闭 BLOCK-01）

## 1. 问题描述（修复前证据）

发布准入审查 `docs/releases/v0.11.1/RELEASE_READINESS_REPORT.md` 标记 BLOCK-01：

| 字段 | 修复前 | 期望 |
|---|---|---|
| `frontend/package.json` `version` | `0.11.1` | `0.11.1` |
| `frontend/package-lock.json` 顶层 `version` | `0.10.0` | `0.11.1` |
| `frontend/package-lock.json` `packages[""].version` | `0.10.0` | `0.11.1` |

Node 取证输出：`{"packageJsonVersion":"0.11.1","lockfileVersion":"0.10.0","lockfileRootVersion":"0.10.0","lockfileFormat":3}`。原 `scripts/check_version_consistency.sh` 只检查 VERSION / pyproject / package.json / tag，未检查锁文件。

## 2. 修改文件

1. `frontend/package-lock.json`：仅两处版本字段（`$.version`、`$.packages[""].version`）由 `0.10.0` → `0.11.1`；未修改 `package.json`。
2. `scripts/check_version_consistency.sh`：保留原有 VERSION/pyproject/package.json/tag 校验，新增只读的 npm 前端版本三项一致性校验（package.json.version、lockfile 顶层 version、lockfile packages[""].version），JSON 无效/文件缺失/字段缺失/不一致均输出 FAIL 并返回非零；脚本从任意工作目录调用均可经自身路径定位仓库。
3. `backend/tests/unit/test_version_consistency_script.py`（新增，18 项）：在临时仓库运行真实 shell 脚本，覆盖正向、三类不一致、文件缺失、JSON 损坏、字段缺失、非根目录调用、其它合法版本（0.10.0/0.11.0/0.11.1）与真实项目文件只读性。
4. 本报告。

未修改：package.json、后端版本文件、业务代码、迁移、RLS、权限、Docker/Compose、GitHub Actions、Release Notes、v0.11.0 发布对象。

## 3. 锁文件保护证据

- 修复前后分别用 Node 序列化 lockfileVersion、全部 389 个 packages 的 version/resolved/integrity、dependencies、peerDependencies、optionalDependencies 到 `/tmp/opencode/block01/lock-before.json` / `lock-after.json`。
- 两份快照唯一差异：`packages[""].version` 由 `0.10.0` → `0.11.1`（顶层 version 的修复不在 packages 快照内）。
- `git diff -- frontend/package-lock.json`：仅两个版本行发生变化（+2/−2）；`lockfileVersion=3` 未变；所有依赖版本、resolved、integrity 未变；无依赖新增/删除。
- `npm ci` 后 `git diff --stat -- frontend/package.json frontend/package-lock.json` 仍为 `frontend/package-lock.json | 2 ++--`，证明安装过程未改变依赖树或配置文件。

## 4. 版本脚本增强

- 新增检查字段：`frontend/package.json.version`、`frontend/package-lock.json.version`、`frontend/package-lock.json.packages[""].version` 严格字符串比较；不一致时输出 `FAIL: frontend version consistency check failed`，最终 `version consistency: FAIL`，退出码 1。
- 文件缺失 / JSON 损坏 / 缺少 version 或 packages[""]：输出明确 FAIL 字段与路径，退出码 1。通过时输出 `PASS: frontend version consistency check`。
- 只读：不修改任何版本文件；`--allow-missing-frontend` 与 `--tag` 原行为保留；从根目录和 `frontend/` 子目录调用均 PASS。
- 18 项自动化测试全部通过；其中 11 项负向场景均返回预期非零退出码与 FAIL 输出。

## 5. 自动化测试

| 命令 | 结果 |
|---|---|
| `TEST_PG_PORT=55432 TEST_PG_ADMIN_PASSWORD=xmdevpw TEST_REDIS_URL=redis://localhost:56379/15 pytest -q tests/unit/test_version_consistency_script.py`（backend 目录） | **18 passed in 4.11s**（0 failed/skipped） |
| `ruff check app tests` | All checks passed |
| `mypy app` | Success: no issues found in 163 source files |

## 6. 前端验证

| 命令 | 结果 |
|---|---|
| `cd frontend && npm ci` | exit 0；added 337 packages，found 0 vulnerabilities；未修改 package.json，锁文件仅保留本次两个版本字段变更 |
| `npm ls --depth=0` | exit 0；顶层依赖完整，无 invalid/missing 依赖 |
| `npm test` | exit 0；24 files / 100 tests passed（78.37s） |
| `npm run typecheck` | exit 0（tsc app + node 配置） |
| `npm run build` | exit 0（vite build，仅既有 chunk >500kB 警告） |
| `bash scripts/check_version_consistency.sh`（根目录） | PASS (0.11.1)，含新增锁文件三项检查 |
| `bash ../scripts/check_version_consistency.sh`（frontend 目录） | PASS (0.11.1) |
| `bash scripts/check_version_consistency.sh --tag v0.11.1` | PASS (0.11.1) |
| `git diff --check` | 无错误 |

## 7. Git 和 PR 信息

- 修复前 main SHA：`65d6812c17a9917ffb5c7770fa526aff40a3cd49`
- 修复分支：`fix/v0.11.1-block01-lockfile-version`
- 修复提交 SHA / PR HEAD：`b72287f102e7723b54856ca28e03fb314768bb81`（本文件修订提交之后 HEAD 见 PR 页面）。
- PR：#43 — https://github.com/yaoyongli1974-dotcom/xiangmu/pull/43
- PR #43 合并前核验：OPEN / MERGEABLE / CLEAN；base `65d6812...`；18/18 check-run 全部 success。
- CI pull_request run `50916937706` success；Security pull_request run `50916937807` success；0 failure / 0 pending。

## 8. 遗留问题

- 本 PR 尚未合并；BLOCK-01 合并前状态为 `FIXED_PENDING_MERGE`，不得称为 CLOSED。
- 未执行正式发布或 Tag/Release 操作；v0.11.1 镜像/SBOM 仍属授权发布后的构建步骤。
- 工作区存在上一轮发布准入审查生成的未跟踪文件 `docs/releases/v0.11.1/RELEASE_READINESS_REPORT.md`；未清理、未纳入本修复 PR。

## 9. 最终判定

**FIXED_PENDING_MERGE**。本 PR 获得负责人明确授权并正常合并后，必须在最新 main 上重新执行版本一致性脚本和相关测试，才能将 BLOCK-01 标记为 CLOSED，并重新开展 v0.11.1 正式发布准入审查。
