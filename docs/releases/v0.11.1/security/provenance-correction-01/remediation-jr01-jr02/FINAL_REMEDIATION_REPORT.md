# FINAL_REMEDIATION_REPORT — PR #48 JR-01 / JR-02

Task: `XIANGMU-V0.11.1-PR48-JR01-JR02-EVIDENCE-GIT-OBJECT-INTEGRITY-AND-SOURCE-VERIFICATION-REMEDIATION-01`

## A. 最终结论

- JR-01：**CLOSED**
- JR-02：**CLOSED**
- 最终结论：**PASS**（Stage 8/9/10 全部通过；Stage 11 在最终 PR HEAD `6979dd90e1f4011b3d5269db06e5ac184b007b6a` CI 19/19 通过）
- P0 数量：0
- P1 数量：0（本任务范围内；保留的非阻断风险见 H）
- P2 数量：5（保留/流程风险，见 `RISK_REGISTER.md`）
- P3 数量：4（保留，见 `RISK_REGISTER.md`）
- PR #48 是否可进入第二轮独立审查：**是**（等待最终 PR HEAD CI 通过后）

## B. Git 基线

| 项目 | 值 |
|---|---|
| 起始 PR #48 HEAD | `1cf665d0f15423b2e6c34d9d3f66a05c3b0653f8` |
| main baseline | `73f0ace9d7097118e386edd25654f7b4b4dfa58e` |
| PR #47 HEAD / build source commit | `d7c7dff1183d140949062bf4e725b1bd31a2c1f2` |
| PR #48 base | `fix/v0.11.1-container-high-cve-remediation@d7c7dff1183d140949062bf4e725b1bd31a2c1f2` |
| 最终证据候选提交 (FINAL_SHA) | `5304730174a266907bb8acfd92cf4d72911d7f2d` |
| 证据候选 Git tree | `8799922093667148ba41f25766d616607c7977bd` |
| 源构建提交 Git tree | `185b9cde8e9eefa527923f205c0881b392c0a6c6` |
| 当前本地整改分支 | `fix/v0.11.1-pr48-jr01-jr02-remediation` |
| 工作区状态 | clean（文档提交前仅新增 remediation 文档） |

报告文档提交为最终 PR #48 HEAD 的 docs-only commit；证据候选仍为
`5304730...`，两者关系由 Git 历史证明，未将 merge/docs commit 追溯写成原始镜像构建 SHA。

## C. JR-01 证据

- 原忽略规则：`.gitignore:28 build/`（并受 `*.log` 影响两个 build log）。
- 修复规则（仅精确例外，保留其他 build/ 规则）：
  - `!docs/releases/v0.11.1/security/provenance-correction-01/evidence/build/`
  - `!docs/releases/v0.11.1/security/provenance-correction-01/evidence/build/**`
- 10 个文件列表/SHA256：见 `JR01_GIT_OBJECT_INTEGRITY.md`；全部与原始
  `checksums/SHA256SUMS` 哈希一致，真实内容来自原工作区/历史归档，未伪造/置空。
- Git tree 路径：`5304730174a266907bb8acfd92cf4d72911d7f2d` 中
  `docs/releases/v0.11.1/security/provenance-correction-01/evidence/build/*`
  全部 10 个存在。
- Git archive 路径：`/tmp/opencode/xiangmu-pr48-final-a.tar`，解压到
  `/tmp/opencode/xiangmu-pr48-final-a-clean`；Git tree 与 archive 文件列表均为 58，`diff` exit 0。
- checksums 结果：`sha256sum -c checksums/SHA256SUMS` exit 0，53 项全部成功。
- 集合一致性：required rows = 56；worktree required = 56；Git tree required = 56；
  archive required rows = 54，archive observed required members = 54；无差异。
- required inventory：`evidence/REQUIRED_EVIDENCE_FILES.md`（56 行，包含
  path/purpose/source/in-git/in-checksums/in-archive/manifest-reference）。
- 验证器对“磁盘有但 Git tree 无”、清单缺失、checksums 缺失/错误、manifest 未引用、
  archive 缺失/内容不一致、`../`、绝对路径、符号链接逃逸均 fail-closed；见 `TEST_COVERAGE.md`。

## D. JR-02 证明等级

- 状态模型：`UNVERIFIABLE` (0) < `FIELD_CONSISTENT` (1) <
  `SOURCE_ATTRIBUTION_VERIFIED` (2) < `CRYPTOGRAPHICALLY_VERIFIED` (3)。
- 字段一致性：manifest、provenance、release、descriptor、SBOM/attestation
  字段交叉一致，但无 Git 时只计算为 `FIELD_CONSISTENT`。
- Git commit 验证：`d7c7dff...` 对象类型为 `commit`，非 merge，非
  main baseline，非 candidate head，且是 candidate `5304730...` 的 ancestor。
- tree 验证：源 commit tree = `185b9cde...` = `build_context_tree` 且对象存在。
- Dockerfile blob 验证：`deploy/Dockerfile.api` blob = `902fb86d...`，
  `deploy/Dockerfile.web` blob = `5312a02d...`，与证据副本 SHA256 一致。
- repository 验证：remote origin 与 provenance/manifest 仓库身份规范化一致。
- provenance revision 验证：API/Web attestation `vcs:revision = d7c7dff...`。
- subject digest 验证：API/Web subject 等于 platform manifest digest，并经
  OCI descriptor 对应 index/platform digest；`provenance_revision_matched=true`，
  `subject_digest_matched=true`。
- 签名状态：`cryptographic_attestation.status=UNVERIFIABLE`；
  `signature_present=false`、`signature_verified=false`、
  `trusted_identity_verified=false`（4 个 attestation 全部如此）；无签名不得宣称密码学通过。
- strict 行为：缺 Git 对象库/candidate commit、低证明等级、虚假高等级声明均失败；
  strict + 真实 Git 对象通过且报告 `verification_scope=COMMITTED_GIT_OBJECTS`。
- 历史候选：保持 `source_commit=null`、`SOURCE_ATTRIBUTION_PARTIAL`、
  `PARTIALLY_VERIFIED`，拒绝升级。

## E. 测试结果

- 原有测试数量：35
- 新增测试数量：35
- 总测试数量：70
- passed：70
- failed：0
- skipped：0
- xfailed：0
- collect-only 数量：70
- 静态/编译检查：
  - `python3 -m compileall -q scripts/security` exit 0
  - `ruff check --config backend/pyproject.toml scripts/security/verify_v0111_provenance.py backend/tests/security/test_v0111_provenance_verification.py` exit 0
  - `mypy scripts/security/verify_v0111_provenance.py` exit 0
- 原始测试未删除；旧 strict CLI 测试升级为真实 Git 对象输入。

## F. CI

- 新增 job：`provenance-evidence-gate (strict Git objects)`
- 工作流：`.github/workflows/ci.yml`
- CI 覆盖：clean `git archive`、Git tree vs archive required files、checksums、
  strict validator with local Git object DB、provenance专项 pytest；无
  `continue-on-error` / `|| true` / 仅 artifact。
- 最终推送后验证：
  - PR #48 HEAD：`6979dd90e1f4011b3d5269db06e5ac184b007b6a`（OPEN/MERGEABLE）
  - CI Run：`52253264522`（success，head 同最终 SHA，job 12 个全部 success）
  - Security Run：`52253264553`（success，head 同最终 SHA，job 7 个全部 success）
  - PR checks：19 success / 0 failure / 0 pending
  - 新 job `provenance-evidence-gate (strict Git objects)` job `161589299141` success，8 个实质步骤全部 success
  - 观测日志：`VERIFICATION PASSED (122 checks, strict=True)`；`70 passed in 8.71s`
  - Gate 退出码：strict=0、checksums=0、pytest=0
  - 原始证据：`evidence/ci/ci-run-summary.txt`、`pr48-checks-after-push.txt`、`provenance-gate-job-run.json`、`ci-run-52253264522.json`、`security-run-52253264553.json`、`gate-log-highlights.txt`
- 注意：旧 18/18 CI 不包含新门禁；本次 19/19 中新增门禁已实际执行并成功。
- 说明：后续仅新增 CI 记录文档提交不会改变证据候选 `5304730...`；该文档提交 SHA 的 CI 需按其最终 HEAD 再核对。

## G. 证据归档

- `SHA256SUMS`：53 条，clean archive `sha256sum -c` exit 0。
- archive：`evidence/archive/xiangmu-v0.11.1-provenance-correction-01-evidence.tar.gz`
- archive SHA256：`49ed4c70e8533b287b61298f65eae87b86e1c9e2a0b31fdac65c70fda0b61757`
- archive 成员数：54
- 解包结果：成功；成员路径安全，无绝对/`..`/符号链接；成员内容与源文件一致。
- Git tree 对照：58 = 58，diff 为空；required 集合 56=56=56（archive 54）。
- 旧 archive（SHA `c5d90d23...`）已被新区块替代；历史 `evidence/original/*` 未覆盖。

## H. 风险

- 关闭：JR-01（P0）、JR-02（P1）。
- 保留并准确标注：
  - 未签名 BuildKit provenance（P1，`UNVERIFIABLE`/`PARTIALLY_VERIFIED`）；
  - 浮动基础镜像标签（P2，未改 Dockerfile）；
  - 候选未推 Registry（P2）；
  - GHCR 官方 `v0.11.1` 旧标签/Release（P2，未修改）；
  - 历史候选归因 PARTIAL（P1，保持 superseded）；
  - 历史 SBOM 外部绑定（P3）；
  - Web Trivy OS 标签差异（P3，原调查保留）；
  - 临时 worktree 清理（P3）；
  - 运行时验证范围（P3）。
- 新增流程风险：证据候选与 docs commit 分离、最终 PR HEAD CI 尚未在写本文时执行（见 `RISK_REGISTER.md`）。

## I. 授权状态

```text
PR47_MERGE_AUTHORIZATION = NOT_GRANTED
PR47_MERGE = NOT_EXECUTED

PR48_MERGE_AUTHORIZATION = NOT_GRANTED
PR48_MERGE = NOT_EXECUTED

PR_BASE_CHANGE_AUTHORIZATION = NOT_GRANTED
PR_BASE_CHANGE = NOT_EXECUTED

TAG_MUTATION_AUTHORIZATION = NOT_GRANTED
TAG_MUTATION = NOT_EXECUTED

RELEASE_AUTHORIZATION = NOT_GRANTED
RELEASE_CREATION = NOT_EXECUTED

CANDIDATE_REGISTRY_PUSH_AUTHORIZATION = NOT_GRANTED
CANDIDATE_REGISTRY_PUSH = NOT_EXECUTED

PRODUCTION_IMAGE_PUSH_AUTHORIZATION = NOT_GRANTED
PRODUCTION_IMAGE_PUSH = NOT_EXECUTED

PROJECT_V0_11_1_RELEASE = NOT_READY
```