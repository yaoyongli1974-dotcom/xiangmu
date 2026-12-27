# SBOM 与镜像 Digest 绑定（SBOM_BINDING）

## 1. 历史 SBOM（原候选镜像）

| 项目 | API | Web |
|---|---|---|
| 文件 | `evidence/original/api-original-image.spdx.json`（原件 `docs/releases/v0.11.1/security/candidate/api-image.spdx.json`） | `evidence/original/web-original-image.spdx.json` |
| SPDX 版本 | SPDX-2.3 | SPDX-2.3 |
| 生成工具 | syft 1.31.0（`Tool: syft-1.31.0`） | syft 1.31.0 |
| created | `2026-12-25T08:22:01Z` | `2026-12-25T08:22:04Z` |
| 包数量 | 70 | 72 |
| SHA256 | `53e015bd4c2490c3b117866c1b95bd6957cd6b9e001a1f5faf7a630b608c8dbb` | `2d76d01221800958c90b45cbe5b72d914ae1760582f6ed3527a39c982ae35d5a` |
| 对应镜像 index digest | `sha256:3b1578...d7fbc` | `sha256:0ab192...ca027` |
| 镜像内 SBOM attestation | **无**（历史镜像仅含 provenance attestation layer） | **无** |
| 绑定记录类型 | `external-digest-and-file-hash-reference` | 同左 |
| 密码学证明 | `false` | `false` |
| 验证状态 | `PARTIALLY_VERIFIED` | `PARTIALLY_VERIFIED` |

- 历史 SBOM 文件本身不含镜像 digest/RepoDigest 注解；通过本专项 `evidence/sbom/{api,web}-historical-sbom-binding.json` 记录“镜像 digest + SBOM 文件 sha256”的外部关联，并引用原 `candidate/sbom-manifest.json` 映射。
- 包级内容与前次独立审查的实测一致（API 70 包、Web 72 包，与镜像实际包清单对应）。这是外部关联记录，**不是镜像签名或可信构建证明**。

## 2. 新候选 SBOM（本次构建，来自镜像内嵌 attestation）

| 项目 | API | Web |
|---|---|---|
| 文件（SPDX predicate） | `evidence/sbom/api-image.spdx.json` | `evidence/sbom/web-image.spdx.json` |
| 原始 attestation | `evidence/sbom/api-sbom-attestation.json` | `evidence/sbom/web-sbom-attestation.json` |
| SPDX 版本 | SPDX-2.3 | SPDX-2.3 |
| 生成工具 | syft-v1.57.2 via buildkit-v0.35.1（`docker/buildkit-syft-scanner:stable-1`） | 同左 |
| created | `2026-12-26T08:22:36Z` | `2026-12-26T08:23:28Z` |
| 包数量 | 85 | 72 |
| SBOM 文件 SHA256 | `c6241100f69e9fccfc217b624fff3c5f53889aa34c8f7b65d02e6bc8e1e50a74` | `993b8dc66bb1f53d89de1d10e1b2530bf4d8f50158acb482877e269cdfd735ef` |
| 镜像 index digest | `sha256:54d26b...ffd97` | `sha256:e31e677...987ff` |
| platform manifest digest | `sha256:5f0cb5...4d78b` | `sha256:c75447...873b6d` |
| attestation subject digest | `sha256:5f0cb5...4d78b`（匹配 platform manifest） | `sha256:c75447...873b6d` |
| attestation predicateType | `https://spdx.dev/Document` | 同左 |
| 绑定类型 | `buildkit-sbom-attestation+external-digest-and-file-hash-reference` | 同左 |
| 密码学证明 | `false`（in-toto attestation 未签名） | `false` |
| 验证状态 | `PARTIALLY_VERIFIED` | `PARTIALLY_VERIFIED` |

- 新候选 SBOM 来自镜像 OCI index 内嵌 attestation manifest（subject digest = linux/amd64 image manifest digest），并额外保存外部绑定记录 `evidence/sbom/{api,web}-sbom-binding.json`（含镜像 digest、manifest digest、SBOM sha256、generator、attestation 引用）。
- 已实测：attestation subject digest 与镜像 index 内 platform manifest 的 SHA256 复算一致；SPDX `creators` 含 syft 工具；包数与 manifest 记录一致。
- 因 attestation 未签名，本专项**不声明**密码学签名证明；`cryptographic_attestation=false`，验证脚本明确规定该字段为 false 时不得把绑定标记为 VERIFIED。证明等级如实记为 `PARTIALLY_VERIFIED`。

## 3. 独立验证

验证脚本 `scripts/security/verify_v0111_provenance.py` 对每个 SBOM 检查：
- 文件存在、路径安全（无穿越/符号链接逃逸）；
- SBOM sha256 与 binding/manifest 一致；
- SPDX 结构合法（SPDX-2.3、name、documentNamespace、creators 含 syft、packages 非空、包数一致）；
- 镜像 digest / platform manifest digest 与 image-manifest 一致，API/Web 不得错配；
- attestation 存在时 subject digest 必须等于 platform manifest digest；
- binding_type 语义准确；`cryptographic_attestation=false` 不得标记为 VERIFIED；
- 历史 SBOM 必须保留且绑定状态为 PARTIALLY_VERIFIED。
