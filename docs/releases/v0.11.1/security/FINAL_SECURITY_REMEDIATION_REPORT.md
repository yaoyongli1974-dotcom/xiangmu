# v0.11.1 容器 HIGH 漏洞治理最终报告

- 日期：2026-12-25
- 基线：main `73f0ace9d7097118e386edd25654f7b4b4dfa58e`；v0.11.1 Annotated Tag `a18bd03eb873c0d106c5c4b9bc241b1e80f6e4c9` → `73f0ace...`（未重建/未移动）
- 最终判定：**PASS（候选镜像安全治理通过；等待负责人审查与合并授权，尚未正式发布）**

## 变更摘要
- `deploy/Dockerfile.api`：`python:3.13-slim`（Debian 13）→ `python:3.13-alpine`；builder/runtime 均 `apk update && apk upgrade --no-cache`，runtime 安装 `libpq`；保留原有非 root、HEALTHCHECK、启动命令。
- `deploy/Dockerfile.web`：runtime `apk update` 后再 `apk upgrade --no-cache`，修复 busybox HIGH CVE。

## 漏洞前后对比（Trivy 0.77.0 真实扫描）
| 镜像 | 基线 digest | 基线 HIGH / 唯一 CVE | 候选 digest | 候选 HIGH / CRITICAL |
|---|---|---|---|---|
| API | `sha256:272488e1...` | 53 / 16（FixedVersion=None） | `sha256:3b1578230f81288e4d5a7b3a5a6fd702bf5215e682965622b45b7a26298d7fbc` | 0 / 0 |
| Web | `sha256:469b09cb...` | 6 / 2（有修复版本） | `sha256:0ab19219d71c5caf958206eca99c51b265080abea9a1cbbce034eac50d6ca027` | 0 / 0 |

## 证据与测试
- 基线 Trivy JSON/TXT 与唯一 CVE 清单：`docs/releases/v0.11.1/security/baseline/`
- 候选证据包：`docs/releases/v0.11.1/security/candidate/`（Trivy JSON/TXT、3 份 SPDX SBOM、sbom-manifest、image-manifest、release-manifest、vulnerability-summary、checks/、checksums.sha256）与 `xiangmu-v0.11.1-security-remediation-evidence.tar.gz`（+ `.sha256`），全部校验成功。
- 运行时：API `/healthz`=200、非 root app(10001)；Web `/healthz`=/`/`=SPA 路由=200、非 root nginx(101)；`docker compose --profile ops config --quiet` PASS。
- 应用回归：`ruff check app tests` PASS；`mypy app` PASS(163 files)；`pytest -q` **543 passed**（真实 PG17 + Redis，0 failed/skipped）；Web 镜像构建内含 `npm ci && npm run build`。

## 风险与后续
- P0/P1：无。
- P2：基础镜像从 Debian 切至 Alpine（musl/glibc 差异）需负责人在生产环境灰度确认 psycopg3/SSL/时区行为；本轮容器健康检查与后端全量集成测试通过，但未在完整生产 compose 网络下进行长时稳定性验证。
- 历史 RISK_REGISTER 项状态不变；候选镜像未推送 GHCR、未打正式标签。

## 授权边界
未合并 PR、未重建 v0.11.1 Tag、未创建 GitHub Release、未覆盖既有正式镜像 digest、未修改 v0.11.0 Tag/Release。等待负责人审查 PR 与后续单独授权。
