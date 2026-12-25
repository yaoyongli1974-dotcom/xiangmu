# API 容器 HIGH 漏洞治理报告

- 基线镜像：`sha256:272488e12b57566e04345f62ab50a3e3b055e654efde52bb46415274194f98cd`（CRITICAL=0、HIGH=53、16 个唯一 CVE，全部 Debian 13 系统包且 FixedVersion=None）。
- 方案比较：`python:3.13-slim-bookworm` 有 2 CRITICAL/24 HIGH（含 16 个不可修复），排除；继续 Debian 13 无法满足 HIGH=0 门禁；`python:3.13-alpine` 基础镜像 0 CRITICAL/9 HIGH 且全部有修复版本。
- 修改：`deploy/Dockerfile.api` 将 builder 与 runtime 基础镜像从 `python:3.13-slim` 切换为 `python:3.13-alpine`；builder 用 `apk update && apk upgrade --no-cache && apk add --no-cache build-base libpq-dev`；runtime 用 `apk update && apk upgrade --no-cache && apk add --no-cache libpq`；保留 pip/setuptools 剥离、非 root UID 10001、HEALTHCHECK、Gunicorn+uvicorn 启动命令与端口 8000。
- 兼容性：psycopg3 通过 `libpq` 支持；alpine wheel 可安装；`/healthz` 返回 200；`id` = `uid=10001(app)`；后端全量 543 passed（真实 PG17 + Redis）；`ruff`/`mypy` 通过；`docker compose --profile ops config --quiet` PASS。
- 候选镜像：`xiangmu-api:sec`，digest `sha256:3b1578230f81288e4d5a7b3a5a6fd702bf5215e682965622b45b7a26298d7fbc`。
- 真实 Trivy 0.77.0 门禁：`trivy image --scanners vuln --severity CRITICAL,HIGH --exit-code 1 xiangmu-api:sec` → exit 0；CRITICAL=0、HIGH=0、MEDIUM=0、LOW=0（基线 16 个唯一 CVE 全部消除，无新增 High）。
