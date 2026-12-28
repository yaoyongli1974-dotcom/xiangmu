# 构建 Provenance 记录（BUILD_PROVENANCE）

## 1. 构建决策（Stage 7）

历史候选镜像的 provenance attestation 虽存在，但记录的是脏工作树构建（`vcs:revision=73f0ace`，实际含未提交 Dockerfile 修改）；无法验证实际源码 commit、Dockerfile blob 与构建上下文一致。依据任务书 Stage 7 第 12.2 条，**执行重新构建**新候选镜像：
- 不修改 Dockerfile、依赖、业务代码或容器运行时行为；
- 从明确的 PR HEAD `d7c7dff` 的干净工作树构建；
- 使用新的本地候选 tag，不覆盖历史镜像 digest，不推送正式标签。

## 2. 构建环境与命令

- Docker 29.10.1；buildx v0.39.1；BuildKit v0.35.1；平台 `linux/amd64`
- 源提交：`d7c7dff1183d140949062bf4e725b1bd31a2c1f2`（tree `185b9cde8e9eefa527923f205c0881b392c0a6c6`）
- 工作树：独立 detached worktree 于 `d7c7dff`，`git status --porcelain` 为空
- 命令（在干净工作树根目录执行）：

```bash
docker buildx build \
  --platform linux/amd64 \
  --provenance=mode=max \
  --sbom=true \
  -f deploy/Dockerfile.api \
  --output "type=oci,dest=/tmp/opencode/provbuild/api-oci.tar" \
  -t xiangmu-api:pr47-d7c7dff-provenance .

docker buildx build \
  --platform linux/amd64 \
  --provenance=mode=max \
  --sbom=true \
  -f deploy/Dockerfile.web \
  --output "type=oci,dest=/tmp/opencode/provbuild/web-oci.tar" \
  -t xiangmu-web:pr47-d7c7dff-provenance .
```

- 构建退出码：API `0`（日志 `evidence/build/api-build.log`）；Web `0`（`evidence/build/web-build.log`）。
- 构建时间（BuildKit provenance runDetails）：
  - API：`2026-12-26T16:20:57+08:00` – `16:22:40+08:00`（`08:20:57Z` – `08:22:40Z`），invocation `qgsgkyrbagr1z12bmntdf2c76`
  - Web：`2026-12-26T16:22:52+08:00` – `16:23:29+08:00`（`08:22:52Z` – `08:23:29Z`），invocation `56rm5npeh643tcv6p8du25x7g`
- OCI tar 随后 `docker load` 得到本地镜像；`docker image inspect` Id 与 OCI index digest 一致（见 `evidence/images/*-image-inspect.json`）。
- OCI tar 原始文件体积较大，未直接提交仓库；其内部 attestation/SPDX blob 已完整提取归档（`evidence/build/*-provenance-attestation.json`、`evidence/sbom/*-sbom-attestation.json`、`evidence/sbom/*-image.spdx.json`、`evidence/images/*`）。

## 3. BuildKit Attestation 核验

| 项目 | API | Web |
|---|---|---|
| provenance predicateType | `https://slsa.dev/provenance/v1` | `https://slsa.dev/provenance/v1` |
| buildType | BuildKit Dockerfile SLSA definitions | 同左 |
| subject digest | `sha256:5f0cb510...d78b`（= platform manifest digest） | `sha256:c7544769...73b6d` |
| vcs:revision | `d7c7dff...` | `d7c7dff...` |
| vcs:source | `https://github.com/yaoyongli1974-dotcom/xiangmu.git` | 同左 |
| configSource.path | `Dockerfile.api` | `Dockerfile.web` |
| vcs:localdir:context / dockerfile | `.` / `deploy` | `.` / `deploy` |
| signature | 未签名（`signature_verified=false`） | 未签名 |
| SBOM attestation predicateType | `https://spdx.dev/Document` | 同左 |
| SBOM attestation subject digest | `sha256:5f0cb510...d78b` | `sha256:c7544769...73b6d` |
| SBOM 工具 | `syft-v1.57.2` + `buildkit-v0.35.1` | 同左 |
| SBOM 包数 | 85 | 72 |
| SBOM created | `2026-12-26T08:22:36Z` | `2026-12-26T08:23:28Z` |

- provenance 与 SBOM attestation 均以 OCI attestation manifest 形式内嵌于镜像 index，其 subject digest 指向 linux/amd64 image manifest（blob SHA256 已复算一致），与 `manifests/image-manifest.json` 的 `platform_manifest_digest` 一致。
- 注意：`docker image Id`（也是本专项主 digest）为 OCI **index** digest（含 attestation manifest），与 platform manifest digest / config digest 不同；三个 digest 均在 manifest 中分别记录并交叉核对。
- Attestation 为本地 BuildKit 生成的 in-toto JSON，**没有密码学签名**（无 DSSE/sigstore）；验证脚本不将其解释为密码学证明（`cryptographic_attestation=false`、`signature_verified=false`）。其可信来源为本地构建过程与 OCI 内容哈希绑定；证明等级记录为 `PARTIALLY_VERIFIED`。

## 4. 构建材料（materials）

新候选 provenance 的 `resolvedDependencies`（实际构建解析的基础镜像 index digest）：

- API：`python@3.13-alpine` → `sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e`；`docker/dockerfile@1.7` → `sha256:a57df69d...`；`docker/buildkit-syft-scanner@stable-1` → `sha256:a190379321cf51fba8c284a1834555b55e7bf58d577d574db23370461defc430`
- Web：`nginx@1.29-alpine` → `sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de`；`node@24-alpine` → `sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f`；`docker/dockerfile@1.7` → `sha256:a57df69d...`；`docker/buildkit-syft-scanner@stable-1` → `sha256:a1903793...`

平台 manifest digest 通过 `docker buildx imagetools inspect <ref>@sha256:<index_digest>`（按不可变 digest 查询）解析，记录于 `evidence/build/base-image-resolution.txt` 与 `BASE_IMAGE_DIGESTS.md`。

## 5. 新候选镜像运行时验证（摘要）

完整输出：`evidence/build/runtime-verification.txt`；配置校验：`evidence/build/compose-config.txt`。

- API `/healthz` 200（`version=0.11.1`）；`/readyz` 200（db ok、redis ok）；`/api/v1/version` 200。
- PostgreSQL 17.12 真实连接：psycopg direct SELECT 1/version、SQLAlchemy Engine/pool/reconnect、故障抛出 OperationalError；API DB 故障 `/readyz` 503。
- Redis 7：ping/SET/GET 正常；Redis 故障 `/readyz` 503 degraded，`/healthz` 200。
- psycopg 3.3.10，`pq.__impl__=binary`，`pq.version()=180007`。
- 非 root：API `uid=10001(app)`；Web `uid=101(nginx)`。
- Web：`/healthz`、`/`、`/enterprise-workbench` 均 200；nginx 1.29.8。
- Docker HEALTHCHECK：API 与 Web 均 `healthy`（ExitCode 0）。
- 优雅退出：Web `docker stop`（`STOPSIGNAL SIGQUIT`）exit 0；API `docker stop`（SIGTERM）exit 0，gunicorn graceful shutdown 完成。
- `docker compose --profile ops config --quiet` exit 0（compose.yaml 与 d7c7dff 一致，diff 为空）。
