# v0.11.1 容器基线与漏洞基线审计

- 审计日期：2026-12-25
- Git 基线：main `73f0ace9d7097118e386edd25654f7b4b4dfa58e`（= origin/main）
- v0.11.1 Tag：Annotated，对象 `a18bd03eb873c0d106c5c4b9bc241b1e80f6e4c9` → `73f0ace...`；版本一致性 PASS；`verify-annotated-tag` PASS。
- 历史发布 run `51636989766`：version-gate / CI / build and push images PASS；`scan images and build supply-chain evidence` FAIL；GitHub Release SKIPPED；Release 未创建。

## 历史镜像与 Trivy 证据

| 镜像 | 历史 digest | Trivy 0.77.0 扫描结果 |
|---|---|---|
| API | `sha256:272488e12b57566e04345f62ab50a3e3b055e654efde52bb46415274194f98cd` | CRITICAL=0、HIGH=53（16 个唯一 CVE，全部 Debian 13 基础系统包且 FixedVersion=None）、MEDIUM=74、LOW=68、UNKNOWN=19 |
| Web | `sha256:469b09cb926d0b1171f7f55192375f7a3c23fb3c4548ec609523186878b0fffa` | CRITICAL=0、HIGH=6（2 个唯一 CVE：CVE-2026-124747、CVE-2026-38754，busybox/ssl_client，有修复版本）、MEDIUM=6、LOW=3 |

原始完整 JSON/TXT 与按唯一 CVE 去重的清单见 `baseline/`（`api-trivy.json`、`web-trivy.json`、`vulnerability-inventory.json|md`）。上述历史 digest 保留为证据基线，不被覆盖。

## Dockerfile 与构建链路审计（治理前）

- API `deploy/Dockerfile.api`：builder `python:3.13-slim`（Debian 13，apt-get 安装 build-essential/libpq-dev）→ runtime `python:3.13-slim`，apt dist-upgrade 并移除 pip/setuptools/urllib3/msgpack，非 root UID 10001，HEALTHCHECK `/healthz`，Gunicorn+uvicorn。基础系统包含 glibc/systemd/util-linux/sqlite/ncurses/perl 等大量运行时库，导致 16 个无 Debian 修复版本的 HIGH CVE。
- Web `deploy/Dockerfile.web`：builder `node:24-alpine` → runtime `nginx:1.29-alpine`，`apk upgrade --no-cache`，非 root nginx，HEALTHCHECK `/healthz`，端口 8080。未固定 Alpine 基础镜像 digest；仓库已有 `apk upgrade` 但缺少显式 `apk update` 获取最新索引，导致 busybox `1.37.0-r31` 未升级至 `1.37.0-r34`。
- `.dockerignore`：排除 .git/.github/docs/node_modules/.venv/日志/备份等，无异常敏感文件进入构建上下文。
- `compose.yaml`：已通过 `docker compose --profile ops config --quiet` 静态校验。
- 发布工作流 `.github/workflows/release.yml`：Annotated Tag 强制校验、全量 CI、digest 级 Trivy CRITICAL/HIGH 阻断、双层 SBOM、checksums、证据包与发布回读均存在；阻断真实漏洞为预期安全行为。

## 基础镜像可替代性评估（Trivy 0.77.0 真实扫描）

| 基础镜像 | CRITICAL | HIGH | 唯一 HIGH | FixedVersion=None 的唯一 HIGH |
|---|---|---|---|---|
| `python:3.13-slim`（Debian 13，当前） | 0 | 58 | 21 | 16 |
| `python:3.13-slim-bookworm`（Debian 12） | 2 | 24 | 21 | 16（且新增 2 CRITICAL） |
| `python:3.13-alpine`（musl） | 0 | 9 | 7 | 0（全部可升级消除） |

结论：Debian 12 带来 2 个 CRITICAL，不可接受；Debian 13 存在 16 个无修复 HIGH；`python:3.13-alpine` 无不可修复 HIGH，但需验证 psycopg3/libpq、Python wheel 与运行时兼容性。
