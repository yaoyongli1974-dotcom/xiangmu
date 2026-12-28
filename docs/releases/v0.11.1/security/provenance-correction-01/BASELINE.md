# Stage 0 基线记录（BASELINE）

- 记录时间（UTC）：2026-12-26T08:07:02Z（Stage 0 开始）；2026-12-26T08:27Z 完成候选构建；2026-12-27T01:39Z 补录重启后验证
- 仓库：https://github.com/yaoyongli1974-dotcom/xiangmu
- 本地工作目录：`/home/yao/project/xiangmu`（`/mnt/data/project/xiangmu` 同一工作区）
- 执行分支：`fix/v0.11.1-pr47-provenance-correction`
- 分支起点 HEAD：`f2ac993af2067753e2c7cd3d683d17e6d2b041b9`（历史独立审查提交，未被修改）

## Git 与 GitHub 实时核验（Stage 0）

| 项目 | 实际值 | 命令/证据 |
|---|---|---|
| 当前分支 | `review/v0.11.1-pr47-final-review`（Stage 0 时）；随后新建 `fix/v0.11.1-pr47-provenance-correction` | `git branch --show-current` |
| origin/main | `73f0ace9d7097118e386edd25654f7b4b4dfa58e` | `git fetch origin --prune && git rev-parse origin/main` |
| PR #47 状态 | `OPEN`，`mergeable=MERGEABLE`，`isDraft=false` | `gh pr view 47 --json ...` |
| PR #47 head | `d7c7dff1183d140949062bf4e725b1bd31a2c1f2` | 同上 |
| PR #47 base | `73f0ace9d7097118e386edd25654f7b4b4dfa58e` | 同上 |
| PR #47 checks | 18 项 status checks 全部 `pass`（含 13 Required Checks） | `gh pr checks 47` |
| v0.11.1 Tag 对象 | `a18bd03eb873c0d106c5c4b9bc241b1e80f6e4c9`（type=`tag`） | `git cat-file -t v0.11.1` |
| v0.11.1 peel commit | `73f0ace9d7097118e386edd25654f7b4b4dfa58e` | `git rev-parse 'v0.11.1^{}'` |
| v0.11.0 Tag | `904e52604210102169ba29ba61a3210af99d44f2` → `b0fe5d54...`（未改动） | `git show-ref --tags` |
| v0.11.1 GitHub Release | 不存在（`release not found`） | `gh release view v0.11.1` |
| v0.11.0 Release | 存在（Latest，2026-12-19） | `gh release list --limit 3` |

## GHCR 实时状态（只读）

| 镜像 | `v0.11.1` tag digest | 说明 |
|---|---|---|
| `ghcr.io/yaoyongli1974-dotcom/xiangmu/api:v0.11.1` | `sha256:272488e12b57566e04345f62ab50a3e3b055e654efde52bb46415274194f98cd` | 历史失败基线镜像（HIGH 53 / 16 unique） |
| `ghcr.io/yaoyongli1974-dotcom/xiangmu/web:v0.11.1` | `sha256:469b09cb926d0b1171f7f55192375f7a3c23fb3c4548ec609523186878b0fffa` | 历史失败基线镜像（HIGH 6 / 2 unique） |

- GHCR 同时存在 `sha-73f0ace...` tag，对应上述旧基线镜像。
- 候选镜像（历史 `sec` 与新 `pr47-d7c7dff-provenance`）均未推送到 GHCR。
- 本任务未执行任何 registry push / tag 修改 / Release 操作。

## 历史证据完整性快照

Stage 0 时对 `docs/releases/v0.11.1/security/` 下 30 个跟踪文件计算 SHA256 并存档到 `/tmp/opencode/security_evidence_before.sha256`；执行 `sha256sum -c` 结果为通过：

- `candidate/checksums.sha256`：14 个文件全部校验通过（exit 0）。
- `xiangmu-v0.11.1-security-remediation-evidence.tar.gz.sha256`：校验通过（exit 0）。
- 历史独立审查目录 `docs/releases/v0.11.1/reviews/` 在分支上存在且未修改（`git status --short docs/releases/v0.11.1/reviews` 为空）。
- 未跟踪旧文件 `docs/releases/v0.11.1/RELEASE_READINESS_REPORT.md`（2026-12-21）为历史遗留材料，未纳入、未修改、未删除。

历史原件副本与哈希见 `evidence/original/` 及 `manifests/release-manifest.json` 的 `historical_original_evidence` 列表；校验脚本会同时核对副本与 `docs/releases/v0.11.1/security/{candidate,baseline}/` 原始位置。

## 本地镜像基线

| 镜像 | Id / Digest | 状态 |
|---|---|---|
| `xiangmu-api:sec` | `sha256:3b1578230f81288e4d5a7b3a5a6fd702bf5215e682965622b45b7a26298d7fbc` | 历史候选，保留未改 |
| `xiangmu-web:sec` | `sha256:0ab19219d71c5caf958206eca99c51b265080abea9a1cbbce034eac50d6ca027` | 历史候选，保留未改 |
| `ghcr.io/.../api@sha256:272488...` | `sha256:272488e12b57566e04345f62ab50a3e3b055e654efde52bb46415274194f98cd` | 历史失败基线，保留 |
| `ghcr.io/.../web@sha256:469b09cb...` | `sha256:469b09cb926d0b1171f7f55192375f7a3c23fb3c4548ec609523186878b0fffa` | 历史失败基线，保留 |

## 工具版本

- Docker 29.10.1；buildx v0.39.1；BuildKit v0.35.1
- Trivy 0.77.0（`aquasec/trivy:latest` 本地镜像）
- gh 2.101.0
- 宿主机 Python 3.13.5；后端 venv 提供 pytest/ruff/mypy（`backend/.venv/bin/`）

## 访问限制

- GitHub Packages API（`/users/.../packages`）返回 403（token 缺少 `read:packages`）；GHCR 标签与 manifest digest 通过公开 anonymous pull token 只读查询成功。
- 无其他阻塞。
