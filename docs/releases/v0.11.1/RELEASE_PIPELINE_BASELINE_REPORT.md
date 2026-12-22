# v0.11.1 Release Pipeline Baseline Report

- 审查日期：2026-12-22
- 审查基线：main `55204ae2b3e29a054399b9f64fc54da8889c7bda`（= origin/main，ahead/behind 0/0）
- 工作区：初始仅未跟踪 `docs/releases/v0.11.1/RELEASE_READINESS_REPORT.md`（来自上一轮准入复审）；无未提交修改。

## 当前 Release Workflow 结构（修改前）

`.github/workflows/release.yml`：`on.push.tags: ["v*"]`；top-level `permissions: contents: write, packages: write`（所有 job 继承写权限）；`concurrency: release-${{ github.ref }}`（cancel-in-progress false）；env `REGISTRY=ghcr.io`、`IMAGE_PREFIX=ghcr.io/${{ github.repository }}`。

jobs：
1. `version-gate`：checkout depth 0 → `scripts/check_version_consistency.sh --tag ${GITHUB_REF_NAME}`。
2. `ci`：`uses: ./.github/workflows/ci.yml`（全量 CI gate）。
3. `images`（needs ci）：buildx；GHCR 登录；`docker/build-push-action@v6` 构建推送 `api`、`web`，tags `vX.Y.Z` + `sha-<sha>`，不设置 platforms/metadata outputs/labels。
4. `sbom`（needs ci）：`anchore/sbom-action@v0`（浮动 `@v0`）对源码路径 `.` 生成 `sbom-<tag>.spdx.json`（SPDX JSON），upload-artifact `sbom-release`。
5. `publish`（needs `[version-gate, images, sbom]`）：checkout depth 0 → `release_tools.py verify-tag`（仅 `git rev-parse tag^{commit}` 比对 GITHUB_SHA）→ `release_tools.py require-notes` → 下载 `sbom-release` → `release_tools.py publish`（`gh release view` 幂等/草稿拒绝，`gh release create --verify-tag --title Xiangmu <tag> --notes-file <notes>` + sbom 资产）。无发布后资产回读验证。

`scripts/release_tools.py`（修改前）：`validate_version`、`notes_candidates`、`resolve_release_notes`、`verify_tag`、`publish_release`、`_cli`。
`scripts/check_version_consistency.sh`：VERSION/pyproject/package.json/lockfile/tag 一致性（已含 BLOCK-01 修复）。
Dockerfile：`deploy/Dockerfile.api`（多阶段 python:3.13-slim，非 root uid 10001，HEALTHCHECK）；`deploy/Dockerfile.web`（node:24-alpine build → nginx:1.29-alpine，非 root nginx，HEALTHCHECK）。`.dockerignore` 排除 .git/.github/docs/节点模块/venv/日志等。
安全扫描：`.github/workflows/security.yml` 含 gitleaks、pip-audit、npm audit、`trivy fs`（HIGH/CRITICAL，源码文件系统；仅 pull_request/schedule/workflow_dispatch，不在 tag release 流程运行）、semgrep（informational）。`ci.yml` Required Checks 含依赖扫描与 gitleaks。

## 缺失能力（对应准入复审缺口）

1. 无 Annotated Tag 强制校验（`verify_tag` 只解析 peel commit，lightweight tag 也能通过）。
2. 无镜像层漏洞扫描（无 `trivy image`），无漏洞门禁与报告。
3. 仅有源码级 SBOM（仓内路径 `.`，不是镜像 SBOM，不绑定镜像 digest）。
4. 无镜像 digest 固化与证据清单（image-manifest / release-manifest / sbom-manifest / checksums）。
5. 无 Release 证据包上传与发布后资产回读验证。
6. 权限为 workflow 级写权限，未按 job 最小化；无 `github.ref_type == tag` 显式校验；SBOM 使用浮动 Action `anchore/sbom-action@v0`。

## 拟修改文件与最小方案

- `.github/workflows/release.yml`：job 级最小权限；`version-gate` 增加 `GITHUB_REF_TYPE=tag` 与 tag 格式、Annotated Tag + dot-version + VERSION 校验（`verify-tag-version`），输出 version 并上传 tag-validation artifact；`images` 增加 platforms/OCI labels 与 digest outputs；新增 `evidence` job（needs version-gate+images，packages: read）：按 digest 用 Syft（固定版本 1.31.0）生成 source / api-image / web-image SPDX JSON，用 Trivy（固定版本 0.77.0）按 digest 扫描 api/web 镜像（Critical/High 阻断，报告 JSON+TXT），生成 vulnerability-summary / sbom-manifest / image-manifest / release-manifest，生成 checksums.sha256 与 `xiangmu-<tag>-release-evidence.tar.gz`，上传 artifact；`publish`（needs version-gate,images,evidence，contents: write）：verify-annotated-tag → require-notes → 下载证据 → 校验 checksums → publish（含全部证据资产）→ verify-assets 回读。
- `scripts/release_tools.py`：新增 `verify_annotated_tag`、`verify_tag_with_version`、`parse_vuln_counts`、`evaluate_vulnerability_gate`、`validate_spdx_document`、`sha256_file`、`verify_sha256_manifest`、`build_image_manifest`、`build_release_manifest`、`verify_release_assets`、`write_evidence_bundle` 及 CLI 子命令 `verify-annotated-tag`、`verify-tag-version`、`vuln-gate`、`validate-sbom`、`verify-checksums`、`verify-assets`。
- `scripts/release_evidence.py`（新增）：从 buildx metadata/扫描报告/SBOM 组装 image-manifest、vulnerability-summary、sbom-manifest、release-manifest、checksums 与证据归档。
- 测试：`backend/tests/unit/test_release_supply_chain.py`（新增 41+ 项）与 `backend/tests/integration/test_release_tools.py` 更新工作流断言。
- 文档：本报告、`docs/releases/release_supply_chain/RELEASE_SUPPLY_CHAIN_RUNBOOK.md`、`docs/releases/v0.11.1/RELEASE_SUPPLY_CHAIN_REPORT.md`。

不修改业务 API/模型/迁移/RLS/依赖版本/基础镜像版本/VERSION/package-lock。
