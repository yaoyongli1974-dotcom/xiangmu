# Manifest Schema 与字段语义（MANIFEST_SCHEMA）

所有 manifest 使用 `schema_version: "1.0"`，`generated_at` 为真实 UTC 时间（`YYYY-MM-DDTHH:MM:SSZ`），禁止占位值。

## 1. 通用 Digests 语义

| 字段 | 含义 |
|---|---|
| `digest` / `index_digest` | OCI image index digest；与 `docker image inspect .Id` 及 Trivy `ImageID` 一致（本专项主 digest） |
| `platform_manifest_digest` | linux/amd64 镜像 manifest digest；BuildKit attestation subject 指向此值 |
| `config_digest` | 镜像 config blob digest |
| `base_images[].index_digest` | BuildKit provenance materials 中记录的基础镜像 index digest |
| `base_images[].platform_manifest_digest` | 按 index digest 解析的基础镜像 linux/amd64 manifest digest |

## 2. `manifests/image-manifest.json`

- `images.{api,web}`：当前新候选镜像核心事实。
  - `repository`/`tag`/`digest`/`index_digest`/`platform_manifest_digest`/`config_digest`/`platform`
  - `image_inspect_file`/`descriptor_file`：镜像元数据证据文件
  - `source_attribution`：
    - `source_commit`、`source_ref`、`main_baseline`、`pr_number`、`pr_head`
    - `dockerfile_path`、`dockerfile_blob_sha`（Git blob SHA1）、`dockerfile_sha256`
    - `build_context_commit`、`build_context_tree`、`build_context_clean`
    - `provenance_attestation_file`、`provenance_subject_digest`、`provenance_predicate_type`
    - `provenance_vcs_revision`、`provenance_vcs_source`、`provenance_signature_verified`、`provenance_source`
    - `source_attribution_status`（主候选必须 `SOURCE_ATTRIBUTION_VERIFIED`）、`verification_status`（`VERIFIED`）
  - `base_images[]`：见 `BASE_IMAGE_DIGESTS.md` 字段
  - `security_scan`：扫描文件、digest、工具、各级别计数
- `historical_images.{api,web}`：历史候选（不可覆盖）。
  - `digest`/`index_digest`/`platform_manifest_digest`/`config_digest`/`platform`
  - `provenance_attestation_file`/`provenance_subject_digest`/`provenance_vcs_revision`
  - `source_commit: null`（不推测）、`source_commit_verification: "UNVERIFIABLE"`（记录在历史条目说明中）
  - `source_attribution_status: "SOURCE_ATTRIBUTION_PARTIAL"`、`verification_status: "PARTIALLY_VERIFIED"`
  - `superseded_by`：指向新候选 digest

## 3. `manifests/sbom-manifest.json`

- `sboms.{api,web}`：新候选 SBOM 文件、SPDX 格式、generator、generated_at、sha256、packages、image_digest、image_manifest_digest、binding_file、binding_type、attestation_file、attestation_subject_digest、`cryptographic_attestation`、`verification_status`。
- `historical_sboms.{api,web}`：历史 SBOM 文件、sha256、包数、image_digest、binding_file、binding_type、`cryptographic_attestation: false`、`verification_status: PARTIALLY_VERIFIED`。

## 4. `manifests/release-manifest.json`

- `release_version`、`tag_name`、`tag_object_sha`、`tag_peeled_commit`、`main_baseline`
- `pr`：`number`、`state`、`head_sha`、`base_sha`、`merged: false`
- 发布状态（必须保持）：
  - `release_status: "NOT_RELEASED"`
  - `release_authorized: false`
  - `tag_mutation_authorized: false`
  - `registry_push_authorized: false`
- `images.{api,web}`：候选 digest/source_commit/状态
- `historical_images.{api,web}`：历史 digest/superseded 状态
- `sbom_files`、`scan_files`、`provenance_manifest`、`image_manifest`、`sbom_manifest`、`checksums_file`、`release_notes`、`validation_report`
- `evidence_archive`: `path`、`checksum_file`（归档 SHA256 侧车位于归档外部，避免循环引用）
- `historical_original_evidence[]`：原始证据副本路径、原始来源路径（相对 `security/`）、sha256

## 5. `manifests/provenance-manifest.json`

统一证据入口：
- `git`: `main_baseline`、`pr_number`、`pr_head`、`source_commit`、`source_tree`、`tag_object_sha`、`tag_peeled_commit`
- `images[]`：候选镜像摘要与来源状态（VERIFIED）
- `historical_images[]`：历史镜像摘要、来源状态（PARTIAL）、`superseded_by`
- `sboms[]`、`attestations[]`（provenance + SBOM，`signature_verified: false`）、`security_scans[]`
- `historical_original_evidence[]`
- `evidence_files[]`：证据目录内所有非归档文件的 path/sha256/size（需完整覆盖、无遗漏）
- `checksums_file`、`evidence_archive`、`verification_status`（`PARTIALLY_VERIFIED`：因 attestation 未签名且历史镜像来源仅 PARTIAL）、`release_authorized: false`

## 6. 交叉一致性规则（验证脚本强制）

1. 四个 manifest 的 API/Web digest 必须一致且互不混淆（API≠Web）。
2. 新候选 `source_commit` 必须 40 位 SHA，且不等于 `main_baseline`；须等于 provenance attestation 的 `vcs:revision` 与 `build_context_commit`。
3. `build_context_clean` 必须为 `true`；Dockerfile 证据副本的 git blob SHA 与 sha256 必须匹配 manifest。
4. base image `index_digest` 必须出现在对应 provenance materials 中；状态为 VERIFIED 时 digest 不得为空。
5. SBOM binding 中 digest 必须与 image-manifest 一致；attestation subject 必须等于 `platform_manifest_digest`；`cryptographic_attestation=false` 不得标记为 VERIFIED。
6. `release_status` 必须为 `NOT_RELEASED`，所有授权字段必须为 `false`。
7. checksums 路径不得为绝对路径/含 `..`/重复/指向自身/包含归档目录/符号链接逃逸；所有哈希必须匹配。
8. `evidence_archive` 存在时，其 sha256 必须与外部侧车一致，tar.gz 可读，包含 `checksums/SHA256SUMS` 与 `manifests/provenance-manifest.json`，且内部 checksums 与磁盘一致。
9. 历史原始证据副本及 `security/candidate|baseline` 原位置文件必须存在且哈希未变。
