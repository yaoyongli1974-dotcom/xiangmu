# 基础镜像 Digest 追溯（BASE_IMAGE_DIGESTS）

所有 digest 均区分 **index digest**（OCI image index / manifest list）与 **platform manifest digest**（linux/amd64 镜像 manifest），不混写。

## 1. 新候选镜像（本次构建）

构建时解析记录来源：BuildKit provenance `resolvedDependencies`（实际构建材料）+ `docker buildx imagetools inspect <ref>@sha256:<index_digest>` 按不可变 digest 解析平台 manifest（时间 `2026-12-27T01:40:00Z`，输出 `evidence/build/base-image-resolution.txt`）。

| 镜像 | 使用方 | requested_reference | registry/repository | index_digest | platform | platform_manifest_digest | verification_status |
|---|---|---|---|---|---|---|---|
| python:3.13-alpine | API | `python:3.13-alpine`（ARG `PYTHON_VERSION=3.13`） | docker.io/library/python | `sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e` | linux/amd64 | `sha256:8f4d8ec8d5b2dfa4e337d6d8daf296a1f71203635ba2a1986873e3f617ec8391` | VERIFIED |
| nginx:1.29-alpine | Web | `nginx:1.29-alpine`（ARG `NGINX_VERSION=1.29-alpine`） | docker.io/library/nginx | `sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de` | linux/amd64 | `sha256:3bcf852aed06467cf075c6105892e4d5a6ebbbafa0ce22d35062db9e90ddef4c` | VERIFIED |
| node:24-alpine | Web (builder) | `node:24-alpine`（ARG `NODE_VERSION=24`） | docker.io/library/node | `sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f` | linux/amd64 | `sha256:315dfd2667ee8871f17e3ff68ceb3712a85c42f50356853103d1d341e7b5fb70` | VERIFIED |

证据引用：`evidence/build/{api,web}-provenance-attestation.json`、`evidence/build/base-image-resolution.txt`。

说明：`python:3.13-alpine` 的 index digest 与本地已拉取镜像的 `RepoDigest/Id` 相同（`2dafa4...`）；platform manifest digest 为 `8f4d8ec8...`。provenance materials 中的 digest 记录的是 **index digest**（与 `?platform=linux/amd64` 关联），不得误写为 platform manifest digest。

## 2. 历史候选镜像（原 digest）

历史候选镜像的 OCI index 内嵌 BuildKit provenance attestation，其 `resolvedDependencies` 记录了实际构建时的基础镜像 index digest（非本次重新拉取标签推断）；平台 manifest digest 通过按该 index digest 的不可变查询核对。

| 镜像 | 使用方 | requested_reference | index_digest（provenance 材料） | platform | platform_manifest_digest | verification_status |
|---|---|---|---|---|---|---|
| python:3.13-alpine | 历史 API | `python:3.13-alpine` | `sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e` | linux/amd64 | `sha256:8f4d8ec8d5b2dfa4e337d6d8daf296a1f71203635ba2a1986873e3f617ec8391` | VERIFIED（provenance 材料，未签名） |
| nginx:1.29-alpine | 历史 Web | `nginx:1.29-alpine` | `sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de` | linux/amd64 | `sha256:3bcf852aed06467cf075c6105892e4d5a6ebbbafa0ce22d35062db9e90ddef4c` | VERIFIED（provenance 材料，未签名） |
| node:24-alpine | 历史 Web builder | `node:24-alpine` | `sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f` | linux/amd64 | `sha256:315dfd2667ee8871f17e3ff68ceb3712a85c42f50356853103d1d341e7b5fb70` | VERIFIED（provenance 材料，未签名） |

历史证据：`evidence/original/api-original-provenance-attestation.json`、`evidence/original/web-original-provenance-attestation.json`。

说明：历史 attestation 未签名；其 subject digest 已与历史镜像 platform manifest blob SHA256 复算一致。历史镜像的**源码 commit** 不可验证（见 `SOURCE_ATTRIBUTION.md`），但基础镜像 digest 由 provenance 材料提供，非事后推断。

## 3. 风险说明

- Dockerfile 仍使用浮动标签（`python:3.13-alpine`、`nginx:1.29-alpine`、`node:24-alpine`），且执行 `apk upgrade`。本专项按授权未修改 Dockerfile；通过记录实际构建解析的 index/platform digest 与 provenance 材料，使**本次构建产物**可追溯。
- 未来重新构建会解析到当时标签对应的 digest，必须重新生成 manifest/checksums/扫描证据；不得复用本专项 digest 记录。
