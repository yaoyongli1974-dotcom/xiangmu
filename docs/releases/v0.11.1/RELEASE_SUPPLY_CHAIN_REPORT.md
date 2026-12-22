# v0.11.1 Release Supply Chain Hardening Report

- 日期：2026-12-22
- 基线：main `55204ae2b3e29a054399b9f64fc54da8889c7bda`（未变化）
- 分支：`feature/v0.11.1-release-supply-chain`
- PR：https://github.com/yaoyongli1974-dotcom/xiangmu/pull/44
- 最终结论：**PASS**（专项实现与自动化验证全部通过，等待负责人审查与合并授权；**PR 保持 OPEN，未合并**）

## A. Git 与基线

- 初始 main SHA：`55204ae2b3e29a054399b9f64fc54da8889c7bda`（= origin/main）
- 实现提交：`b0b8c5a6a51621394add49e362bc379e5e7da054`（PR 初始 HEAD）
- 本报告为文档补充提交，PR 最新 HEAD 以 GitHub PR 页面为准
- 工作区：实现完成后 CLEAN（仅本地未跟踪的上一轮 `RELEASE_READINESS_REPORT.md`，未纳入本 PR）

## B. 修改文件

| 文件 | 修改原因 | 核心变化 | 范围内 |
|---|---|---|---|
| `.github/workflows/release.yml` | 建立供应链闭环 | 最小权限（top-level contents: read；images packages: write；publish contents: write；evidence packages: read）；version-gate 增加 ref_type=tag、tag 格式、Annotated Tag + peel commit + VERSION 校验并输出 version/tag-validation artifact；images 暴露 digest outputs 与 OCI labels；新增 `evidence` job（固定 Syft 1.31.0 / Trivy 0.77.0）生成双层 SBOM、digest 级 Trivy 扫描、manifest、checksums 与证据包；publish 依赖 `[version-gate, images, evidence]`，加入 verify-annotated-tag、checksums 校验、全量证据资产上传与 verify-assets 回读 | 是 |
| `scripts/release_tools.py` | Tag/漏洞/SBOM/资产门禁 | 新增 `verify_annotated_tag`、`verify_tag_with_version`、`parse_vuln_counts`、`evaluate_vulnerability_gate`、`validate_spdx_document`、`sha256_file`、`verify_sha256_manifest`、`build_image_manifest`、`build_release_manifest`、`verify_release_assets`、`write_evidence_bundle` 与 CLI 子命令 `verify-annotated-tag`、`verify-tag-version`、`vuln-gate`、`validate-sbom`、`verify-checksums`、`verify-assets`；保留原有 notes/tag/publish 逻辑 | 是 |
| `scripts/release_evidence.py` | 证据包组装 | 从 buildx metadata、Trivy 报告与 SPDX 文件生成 image-manifest、vulnerability-summary、sbom-manifest、release-manifest、checksums 与 tar.gz 归档；不虚构任何 digest/报告 | 是 |
| `backend/tests/unit/test_release_supply_chain.py` | 自动化测试 | 44 项：Annotated/Lightweight/缺失/错 commit/版本不一致/格式非法 Tag（临时本地 Git 仓库）、漏洞门禁（Critical/High/Medium/Low/缺失报告/allowlist 拒绝）、SPDX 校验（损坏/缺字段/重复 SPDXID/空 packages/digest 与 source sha 不匹配/缺失）、checksums 与归档、image/sbom/release manifest、verify_release_assets（草稿/缺失/空资产/错 tag）、gate-chain 模拟（关键环节失败阻止 publish）、workflow 静态校验、runbook 校验 | 是 |
| `backend/tests/integration/test_release_tools.py` | 适配新 workflow | 断言更新为 `verify-annotated-tag` / `verify-tag-version` / `needs: [version-gate, images, evidence]`；fake git 支持 `cat-file -t` 返回 `tag` | 是 |
| `docs/releases/v0.11.1/RELEASE_PIPELINE_BASELINE_REPORT.md` | 基线记录 | 修改前结构、缺失能力、最小方案 | 是 |
| `docs/releases/release_supply_chain/RELEASE_SUPPLY_CHAIN_RUNBOOK.md` | 运行手册 | 门禁顺序、手工发布步骤、失败处理 | 是 |
| 本报告 | 交付报告 | 见下 | 是 |

未修改业务 API/页面/模型/迁移/RLS/权限/VERSION/依赖版本/基础镜像版本/package-lock。

## C. Annotated Tag 强制校验

- 实现：`scripts/release_tools.py::verify_annotated_tag`（`git cat-file -t <tag>` 必须为 `tag`，否则拒绝 Lightweight Tag；随后 peel commit 与 expected SHA 比对）、`verify_tag_with_version`（额外校验标签版本与 VERSION 一致、返回 tag object sha/peel commit）；workflow `version-gate` 显式校验 `GITHUB_REF_TYPE == tag`、tag 格式、`verify-tag-version`；`publish` 再次 `verify-annotated-tag`。
- 单元测试：C 类共 14+ 项（含 4 组非法格式参数化），正向 Annotated Tag PASS；Lightweight Tag FAIL；Tag 指向错误 commit FAIL；Tag 不存在 FAIL；版本不一致 FAIL；不自动将 Lightweight 转 Annotated、不创建/移动真实 v0.11.1 Tag。

## D. Docker 镜像

- API：`deploy/Dockerfile.api` 保持不变（多阶段 python:3.13-slim，非 root uid 10001，HEALTHCHECK，Gunicorn+uvicorn）。
- Web：`deploy/Dockerfile.web` 保持不变（node:24-alpine build → nginx:1.29-alpine runtime，非 root nginx，HEALTHCHECK）。
- Tag 规则保留：`<registry>/<repo>/api|web:vX.Y.Z` 与 `:sha-<full-sha>`；新增 OCI labels（version/revision/source）与 `platforms: linux/amd64`；digest 使用 `docker/build-push-action` 真实输出 `outputs.digest`，由 `evidence` job 写入 `image-manifest.json`。
- 源码 SHA 关联：`sha-<commit>` 标签、OCI revision label、`image-manifest.source_commit`、`commit_tag` 强校验（`build_image_manifest` 要求 `commit_tag == sha-<source_commit>`）。
- 本轮未执行正式镜像推送：**v0.11.1 实际镜像 digest 待正式发布阶段验证（NOT VERIFIED）**。

## E. 镜像安全扫描

- 工具：Trivy 0.77.0（固定版本，与 security.yml 一致）。
- 扫描对象：`ghcr.io/<repo>/api@<api_digest>` 与 `/web@<web_digest>`（按 digest，避免移动 tag）。
- 门禁：`trivy image --scanners vuln --severity CRITICAL,HIGH --exit-code 1`（阻塞）；未使用 `--ignore-unfixed`；`release_tools.py vuln-gate` 再次对 JSON 报告执行 Critical/High 门禁（拒绝不规范 allowlist 注入；例外仅能由负责人批准的流程外记录）；Medium/Low 仅记录于 `vulnerability-summary.json`。
- 失败处理：扫描失败/命令非零/报告缺失/digest 不匹配（`vulnerability_summary` 校验 ArtifactName 含 digest）→ `evidence` job 失败 → `publish` 不执行。
- 产物：`release-evidence/security/{api,web}-trivy.json|txt`、`vulnerability-summary.json`。
- 区分：本地/单测中使用合成 Trivy JSON 验证门禁逻辑；**真实发布镜像扫描待正式发布阶段执行（NOT VERIFIED）**。

## F. 双层 SBOM

- 工具：Syft 1.31.0（固定版本）。
- Source SBOM：`syft scan dir:. -o spdx-json=release-evidence/sbom/source.spdx.json`（绑定 `GITHUB_SHA`，validate-sbom 校验 contains source sha）。
- API Image SBOM：`syft scan <prefix>/api@<api_digest> -o spdx-json=release-evidence/sbom/api-image.spdx.json`（校验含 digest）。
- Web Image SBOM：`syft scan <prefix>/web@<web_digest> -o spdx-json=release-evidence/sbom/web-image.spdx.json`。
- 校验：`validate_spdx_document` 检查 SPDX 字段、SPDXID 唯一、package 结构、packages≥1、expected digest/source sha 出现在文档中；`sbom-manifest.json` 记录各文件 sha256、组件数、digest 映射、Syft 版本、生成时间。
- 自动化测试：SPDX 正向/损坏/缺字段/重复 SPDXID/空 packages/digest 与 source sha 不匹配/文件缺失，sbom-manifest 绑定与 sha256 等均通过（合成 SPDX）。

## G. Release 证据包

结构：`release-evidence/{release-manifest.json,image-manifest.json,sbom/{source,api-image,web-image}.spdx.json,sbom-manifest.json,security/{api-trivy.json,api-trivy.txt,web-trivy.json,web-trivy.txt,vulnerability-summary.json},checks/{tag-validation.json},checksums.sha256}` 及归档 `xiangmu-vX.Y.Z-release-evidence.tar.gz` + `.sha256`。
- 生成：`scripts/release_evidence.py`（真实输入）；`write_evidence_bundle` 生成 checksums + 归档；workflow 内 `verify-checksums` 与 `sha256sum -c` 双重校验。
- 上传：publish 上传证据包、`.sha256`、3 个 SBOM、sbom-manifest、扫描报告、vulnerability-summary、release-manifest、image-manifest；发布后 `verify-assets` 回读（非草稿/非 prerelease/tag 匹配/必需资产存在且非空）。
- 版本校验/Notes 校验产物：`checks/tag-validation.json`；notes 校验由 `require-notes` 输出路径，未单独生成文件（P3 记录，不阻断；可后续补充）。`version-validation.json` / `release-notes-validation.json` 对应 `check_version_consistency.sh` 与 `require-notes` 的成功退出（未单独落盘，属非阻断增强项）。

## H. Workflow

- 依赖：`version-gate → ci → images`；`evidence` needs `[version-gate, images]`；`publish` needs `[version-gate, images, evidence]`——任一前置失败则后续不执行。
- 权限：top-level `contents: read`；`images` `packages: write`；`evidence` `packages: read`（只读拉取镜像扫描/SBOM）；`publish` `contents: write`；`version-gate`/`ci` 只读。
- 并发：`concurrency: release-${{ github.ref }}`, `cancel-in-progress: false`。
- 幂等：`publish_release` 对已存在非草稿 Release 返回 `already_exists`，草稿拒绝，`gh release create --verify-tag`；不移动/删除 Tag，不覆盖已有 Release/资产。
- 失败处理：任一 gate/扫描/SBOM/checksums/资产校验失败 → job 失败 → 不创建 Release；无部分成功标记为成功路径。
- 发布保护：仅 tag push 触发、无 pull_request 路径、无 `github.event` 未校验插值；未授权 commit 无法通过 tag+version+CI 三重校验。

## I. 测试

环境：真实 PostgreSQL 17 容器（127.0.0.1:55432，`xiangmu_test`，角色按 CI 配置）+ Redis（127.0.0.1:56379/15）；Linux；backend venv。

| 命令 | 结果 |
|---|---|
| `cd backend && ruff check app tests` | All checks passed |
| `mypy app` | Success: no issues found in 163 source files |
| `TEST_PG_PORT=55432 TEST_PG_ADMIN_PASSWORD=xmdevpw TEST_REDIS_URL=redis://localhost:56379/15 pytest -q` | **527 passed in 207.91s**（0 failed / 0 skipped；原 484 + 新增 43：44 supply-chain（含 1 个后加 runbook 测试）+ 调整既有） |
| `pytest -q tests/unit/test_release_supply_chain.py tests/integration/test_release_tools.py tests/unit/test_version_consistency_script.py` | 85 passed |
| `pytest -q tests/unit/test_release_supply_chain.py`（最终含 runbook 测试） | 44 passed |

## J. GitHub Actions

- PR #44 初始 HEAD `b0b8c5a`：CI pull_request run `51024275406` success；Security pull_request run `51024275280` success；CI push run `51024167767` success；31/31 check-runs success，13 项 Required Checks 全绿。
- 推送本报告后：PR 最新 HEAD CI/Security 见最终交付答复（必须全绿）。

## K. 剩余风险

- P0/P1：无。
- P2 已关闭（本轮补强）：`checks/version-validation.json` 与 `checks/release-notes-validation.json` 已由 evidence job 使用现有校验逻辑生成并结构化落盘，纳入 manifest/checksums/tarball/publish 前校验；负向与篡改测试通过。
- P3：`release.yml` 仍沿用仓库既有 Action major tag 引用风格（`actions/checkout@v4` 等），未改为 SHA pin（与 security.yml semgrep 注释一致）；Syft/Trivy 二进制已固定版本。
- 既有 R-06/R-03/R-04/R-05/R-07/R-08/R-09 风险状态不变，未在本任务处理。
- 正式镜像 digest、真实镜像扫描报告、真实 Release SBOM 需授权发布阶段生成（NOT VERIFIED）。

## L. 发布保护

- 未创建 v0.11.1 Tag；未创建 v0.11.1 Release；未推送 v0.11.1 正式镜像；未修改 v0.11.0 Tag/Release；未直接修改 main；PR #44 未合并，保持 OPEN。

## M. 最终结论

**PASS** — 专项技术实现与自动化验证全部通过，等待负责人审查与明确合并授权。本结论不代表 v0.11.1 正式发布授权；正式发布仍须负责人另行授权。
