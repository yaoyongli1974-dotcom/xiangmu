# 验证与最终结论报告（VALIDATION_REPORT）

- 任务编号：XIANGMU-V0.11.1-PR47-PROVENANCE-CORRECTION-01
- 执行分支：`fix/v0.11.1-pr47-provenance-correction`（基于 PR #47 HEAD `d7c7dff`；证据提交 `ca6dee0...`；最终 HEAD 见任务最终交付报告）
- 生成时间（UTC）：2026-12-27T01:45Z（证据与验证报告定稿流程）

## A. 最终结论

- **总体结论：CONDITIONAL_PASS**
- P0 数量：0
- P1 数量：2（PC01-R01 历史候选源码归因仅 PARTIAL；PC01-R02 BuildKit attestation 未签名，证明等级 PARTIALLY_VERIFIED）
- P2 数量：3（PC01-R03 浮动基础镜像标签；PC01-R04 候选镜像未推 registry；PC01-R05 历史 GHCR v0.11.1 仍指旧基线/无 Release）
- P3 数量：4（PC01-R06 历史 SBOM 仅外部绑定；PC01-R07 Web Trivy OS 标签现象；PC01-R08 临时工作树清理；PC01-R09 运行时验证范围）
- 是否重新构建：**是**（新候选 API/Web 已从干净 `d7c7dff` 重建并生成 provenance/SBOM attestation、Trivy 扫描与运行时验证）
- 历史候选镜像是否仍可使用：**否（仅作为历史证据保留；已标记 superseded，不作为 provenance 已验证发布候选）**
- 是否具备独立审查条件：**是**

结论理由：
1. 证据纠正已完成：历史 manifest 的错误来源归因、占位时间、checksums 引用、基础镜像 digest 缺失、SBOM 绑定弱等问题均已在纠正后的 manifest/证据链中处理，且历史原件未被覆盖。
2. 新候选镜像具备可验证供应链链：干净提交 `d7c7dff` 的 buildx 构建，`vcs:revision` 与构建上下文一致；基础镜像 index/platform digest 来自实际构建 provenance 材料；镜像内嵌 provenance + SBOM attestation 且 subject digest 与 platform manifest 哈希复算一致；Trivy 0.77.0 重扫 0 CRITICAL/HIGH/其他；运行时与健康检查通过。
3. 仍存在已明确记录且不应由执行方自行消除的限制：历史候选镜像实际源码 commit 不可验证（脏工作树构建，已重建替代）；BuildKit attestation 未签名（证明等级 PARTIALLY_VERIFIED）；历史 GHCR v0.11.1 旧标签/旧 Tag 隔离需负责人决策。故为 CONDITIONAL_PASS 而非 PASS。

## B. Git 与 PR

- 开始 main SHA：`73f0ace9d7097118e386edd25654f7b4b4dfa58e`
- 结束 main SHA：`73f0ace9d7097118e386edd25654f7b4b4dfa58e`（未变化）
- PR #47：`OPEN`，head `d7c7dff1183d140949062bf4e725b1bd31a2c1f2`，base `73f0ace...`，`mergeable=MERGEABLE`
- 执行分支：`fix/v0.11.1-pr47-provenance-correction`（本地提交，未推送）
- 最终 HEAD：本专项提交（`d7c7dff` 之上；证据提交 `ca6dee014aa8256f322ce9211d9b11cc9f148001` + 文档同步提交；最终 SHA 见最终交付报告）
- 新 PR 编号及状态：**PR #48**（`OPEN`，base `fix/v0.11.1-container-high-cve-remediation` @ `d7c7dff`，head `fix/v0.11.1-pr47-provenance-correction`，`MERGEABLE`，未合并）；URL https://github.com/yaoyongli1974-dotcom/xiangmu/pull/48
- 是否合并：**NO**（PR #47 未合并；PR #48 未合并）

## C. 镜像来源

| 项目 | API（新候选） | Web（新候选） | 历史 API | 历史 Web |
|---|---|---|---|---|
| 镜像 Digest | `sha256:54d26bacbbe075be42923f68f6a1c404f45459f6efb4f0c0fa108822c9cffd97` | `sha256:e31e677bd1fd07159c01c1074ebc95d90778964c97d26d0aafcdbc5ae61987ff` | `sha256:3b1578230f81288e4d5a7b3a5a6fd702bf5215e682965622b45b7a26298d7fbc` | `sha256:0ab19219d71c5caf958206eca99c51b265080abea9a1cbbce034eac50d6ca027` |
| platform manifest digest | `sha256:5f0cb510...14d78b` | `sha256:c7544769...873b6d` | `sha256:f12c22c6...2e88287e` | `sha256:808af4c2...264d86` |
| source_commit | `d7c7dff...`（VERIFIED） | `d7c7dff...`（VERIFIED） | `null`（unverifiable；provenance 记录 73f0ace 但为脏工作树） | `null`（同左） |
| Dockerfile blob SHA | `902fb86df8717a3db322d80aa412a72b17a72a38` | `5312a02d7e8fba9d47f2333ea1e0d2f77ffc45d1` | 不可验证 | 不可验证 |
| build context | 干净 worktree `d7c7dff`，tree `185b9cde...` | 同左 | 脏工作树（推断/证据矛盾） | 脏工作树 |
| build provenance | BuildKit SLSA v1（未签名），`vcs:revision=d7c7dff` | 同左 | BuildKit SLSA v1（未签名），`vcs:revision=73f0ace` | 同左 |
| 基础镜像 | `python:3.13-alpine` | `nginx:1.29-alpine`、`node:24-alpine` | `python:3.13-alpine` | `nginx:1.29-alpine`、`node:24-alpine` |
| 基础镜像 index digest | `sha256:2dafa4c9...ca06e` | nginx `sha256:56168782...30de`；node `sha256:deb5d667...ba6f` | `sha256:2dafa4c9...ca06e` | nginx `sha256:56168782...30de`；node `sha256:deb5d667...ba6f` |
| 基础镜像 platform manifest digest | `sha256:8f4d8ec8...e8391` | nginx `sha256:3bcf852a...def4c`；node `sha256:315dfd26...fb70` | `sha256:8f4d8ec8...e8391` | nginx `sha256:3bcf852a...def4c`；node `sha256:315dfd26...fb70` |
| 来源验证结论 | `SOURCE_ATTRIBUTION_VERIFIED` | `SOURCE_ATTRIBUTION_VERIFIED` | `SOURCE_ATTRIBUTION_PARTIAL` | `SOURCE_ATTRIBUTION_PARTIAL` |

## D. SBOM

| 项目 | 新 API | 新 Web | 历史 API | 历史 Web |
|---|---|---|---|---|
| SBOM 文件 | `evidence/sbom/api-image.spdx.json` | `evidence/sbom/web-image.spdx.json` | `evidence/original/api-original-image.spdx.json` | `evidence/original/web-original-image.spdx.json` |
| SPDX 版本 | SPDX-2.3 | SPDX-2.3 | SPDX-2.3 | SPDX-2.3 |
| Syft 版本 | 1.57.2（buildkit-syft-scanner） | 1.57.2 | 1.31.0 | 1.31.0 |
| SBOM SHA256 | `c6241100f69e9fccfc217b624fff3c5f53889aa34c8f7b65d02e6bc8e1e50a74` | `993b8dc66bb1f53d89de1d10e1b2530bf4d8f50158acb482877e269cdfd735ef` | `53e015bd...c8dbb` | `2d76d012...5d5a` |
| 包数量 | 85 | 72 | 70 | 72 |
| 镜像 Digest 绑定 | `buildkit-sbom-attestation+external-digest-and-file-hash-reference`；attestation subject = platform manifest digest | 同左 | `external-digest-and-file-hash-reference` | 同左 |
| Attestation | `evidence/sbom/api-sbom-attestation.json`（未签名） | `evidence/sbom/web-sbom-attestation.json`（未签名） | 无 | 无 |
| 验证结论 | PARTIALLY_VERIFIED | PARTIALLY_VERIFIED | PARTIALLY_VERIFIED | PARTIALLY_VERIFIED |

## E. 自动化验证

- 新增测试数量：35（`backend/tests/security/test_v0111_provenance_verification.py`）
- 通过数量：35；失败：0；跳过：0
- 命令：`backend/.venv/bin/pytest -q backend/tests/security/test_v0111_provenance_verification.py` → `35 passed`
- 代码质量：
  - `backend/.venv/bin/python -m compileall -q scripts/security/...` → exit 0
  - `backend/.venv/bin/ruff check --config backend/pyproject.toml scripts/security/verify_v0111_provenance.py backend/tests/security/test_v0111_provenance_verification.py` → All checks passed
  - `mypy --config-file backend/pyproject.toml ../scripts/security/verify_v0111_provenance.py` → Success: no issues found
- 证据验证命令：
  `python3 scripts/security/verify_v0111_provenance.py --evidence-dir docs/releases/v0.11.1/security/provenance-correction-01 --strict --json-report docs/releases/v0.11.1/security/provenance-correction-01/evidence/archive/verification-report.json`
  - 结果：VERIFICATION PASSED（exit 0）；逐项明细见 `evidence/archive/verification-report.json`
- manifest 验证结果：通过（四 manifest 交叉 digest 一致、来源/上下文/Dockerfile blob/基础 digest/SBOM/attestation/release 状态检查全部通过）
- checksums 验证结果：`checksums/SHA256SUMS` 全部条目匹配（校验脚本与 `sha256sum -c` 均通过）
- 归档解包验证结果：归档可读、成员路径安全、包含 `checksums/SHA256SUMS` 与 `manifests/provenance-manifest.json`，归档内 checksums 与磁盘一致；解包逐文件比对一致（见 `evidence/archive/archive-verification.txt`）
- CI Run ID（PR #48）：`52042023777`（workflow CI，head `ca6dee0`，success，13 jobs）/ Security Run `52042023775`（success，5 jobs）；PR #48 18/18 checks 全部 pass
- PR #47 既有 CI Run `51754776362` / Security `51754776342` 仍为 success（未受本专项影响）

## F. 安全扫描（新候选镜像重新扫描）

- 扫描工具：Trivy 0.77.0；漏洞数据库 `UpdatedAt=2026-12-26T01:21:17Z`（`DownloadedAt=2026-12-26T07:30:56Z`）
- 扫描时间（UTC）：2026-12-26T08:25Z；严格按镜像 digest 引用；未使用 `--ignore-unfixed`
- API：digest `sha256:54d26bac...ffd97`，CRITICAL 0 / HIGH 0 / MEDIUM 0 / LOW 0 / UNKNOWN 0
- Web：digest `sha256:e31e677b...987ff`，CRITICAL 0 / HIGH 0 / MEDIUM 0 / LOW 0 / UNKNOWN 0
- 原始证据：`evidence/scans/api-trivy.json|txt`、`evidence/scans/web-trivy.json|txt`
- 历史失败基线（未修改）：API `272488...` HIGH 53 / 16 unique；Web `469b09c...` HIGH 6 / 2 unique（`evidence/original/baseline-*.json` 与原 `baseline/`）

## G. 证据归档

- 归档路径：`evidence/archive/xiangmu-v0.11.1-provenance-correction-01-evidence.tar.gz`
- 归档 SHA256 侧车：`evidence/archive/xiangmu-v0.11.1-provenance-correction-01-evidence.tar.gz.sha256`（归档哈希位于归档外部，避免循环引用；具体 SHA256 与文件数量见 `evidence/archive/archive-verification.txt` 与最终交付报告）
- 解包验证结果：通过（逐文件与归档前证据一致，内部 checksums 校验通过）
- checksums 验证结果：通过

## H. 风险与限制

见 `RISK_REGISTER.md`。要点：
- P1：历史候选镜像源码归因 PARTIAL（脏工作树，已重建替代）；attestation 未签名（PARTIALLY_VERIFIED）。
- P2：基础镜像浮动标签；新候选未推 registry；历史 GHCR `v0.11.1` 仍指旧漏洞镜像且无 Release。
- P3：历史 SBOM 外部绑定；Web Trivy OS 标签 3.23.4 vs 3.23.8；临时工作树清理；运行时短时验证范围。
- 需负责人决策：是否接受历史镜像仅作历史留存；是否需要签名基础设施；后续正式发布/Tag/镜像/Release 授权。

## I. 授权状态

```text
PR47_MERGE_AUTHORIZATION = NOT_GRANTED
PR47_MERGE = NOT_MERGED

NEW_PR_MERGE_AUTHORIZATION = NOT_GRANTED
NEW_PR_MERGE = NOT_MERGED

TAG_MUTATION_AUTHORIZATION = NOT_GRANTED
TAG_MUTATION = NOT_EXECUTED

RELEASE_AUTHORIZATION = NOT_GRANTED
RELEASE_CREATION = NOT_EXECUTED

PRODUCTION_IMAGE_PUSH_AUTHORIZATION = NOT_GRANTED
PRODUCTION_IMAGE_PUSH = NOT_EXECUTED

PROJECT_V0_11_1_RELEASE = NOT_READY
```
