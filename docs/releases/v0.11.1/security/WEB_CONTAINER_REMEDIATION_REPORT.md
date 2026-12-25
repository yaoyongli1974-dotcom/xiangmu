# Web 容器 HIGH 漏洞修复报告

- 基线镜像：`sha256:469b09cb926d0b1171f7f55192375f7a3c23fb3c4548ec609523186878b0fffa`（CRITICAL=0、HIGH=6、2 个唯一 CVE：CVE-2026-124747 busybox/ssl_client/busybox-binsh `1.37.0-r31 -> 1.37.0-r34`；CVE-2026-38754 `1.37.0-r31 -> 1.37.0-r32`）。
- 修改：`deploy/Dockerfile.web` 在 runtime `apk upgrade --no-cache` 前显式执行 `apk update`，确保获取最新 Alpine 安全仓库索引并升级 busybox 至安全版本；保留非 root `nginx`、HEALTHCHECK、8080 端口与最小化运行时。
- 候选镜像：`xiangmu-web:sec`，digest `sha256:0ab19219d71c5caf958206eca99c51b265080abea9a1cbbce034eac50d6ca027`。
- 真实 Trivy 0.77.0 门禁：`trivy image --scanners vuln --severity CRITICAL,HIGH --exit-code 1 xiangmu-web:sec` → exit 0；CRITICAL=0、HIGH=0（原 2 个唯一 CVE 全部消除，无新增 High）。
- 运行时验证：容器启动后 `/healthz`=200、`/`=200、`/enterprise-workbench`=200（SPA 路由），运行身份 `uid=101(nginx)`，`docker compose --profile ops config --quiet` PASS。
