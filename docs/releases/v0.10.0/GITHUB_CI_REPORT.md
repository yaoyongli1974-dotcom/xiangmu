# v0.10.0 GitHub Actions 远程 CI 报告

- 仓库：`yaoyongli1974-dotcom/xiangmu`
- 分支：`feature/v0.10.0-enterprise-cost`
- 远程分支 SHA：`c3c560e8eb3965252ee4d3d2f9649d4fbc8fc225`（报告提交前取证 SHA 为 `92f1bc8`）
- CI 触发调整：`.github/workflows/ci.yml` 的 `push.branches` 增加 `'feature/v0.**'` 并增加 `workflow_dispatch`（此前仅 main push + pull_request，特性分支推送未触发生效；不修改触发语义以外的流程）。

## 真实 CI 运行记录
| 运行 | SHA | 结果 | 地址 |
| --- | --- | --- | --- |
| #50202118447 | `7e1100a5c2eea3eb1162b9d2ee88d17ca93b1962` | success（13 jobs） | https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/50202118447 |
| #50203805777 | `19f609bd119dcbca0bb6dbee142cfd50405da2a2` | success（13 jobs） | https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/50203805777 |
| #50205306669 | `92f1bc87ffd569bdae81ec6c079a08949cbaf390` | success（13 jobs） | https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/50205306669 |
| #50206635555（最终文档提交） | `c3c560e8eb3965252ee4d3d2f9649d4fbc8fc225` | success（13 jobs） | https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/50206635555 |

最终运行（#50205306669，`gh run view` 输出）全部 13 个 job 成功：
```
test-multiworker-rate-limit (2 workers, shared redis)  success
typecheck-backend (mypy)                                success
test-integration (postgres:17)                          success
build-frontend                                          success
lint-backend (ruff)                                     success
sbom (syft)                                             success
e2e-playwright (nginx + FastAPI + postgres:17 + redis)  success
build-docker (api + web)                                success
test-unit (no external services)                        success
test-security-rls (postgres:17)                         success
test-migrations (fresh + upgrade)                       success
secret-scan (gitleaks)                                  success
dependency-scan (pip-audit + npm audit)                 success
```
覆盖：Ruff、Mypy、单元测试、集成测试（PG17）、安全/RLS 测试、迁移测试（空库+升级）、多 worker 限流测试、前端构建/类型检查、Docker 构建、SBOM、gitleaks、pip-audit/npm audit、Playwright 真实 compose 栈 E2E。

- 特性分支远程 SHA 与本地 HEAD 一致（当前 `c3c560e`）；报告提交更新将再触发一次文档推送 CI，以其结果为准，代码与测试提交 `92f1bc8` 的 CI 已 success。
- `origin/main` 仍为 `b833dff2e2ece322b1c911f14d4f1c64899c09ad`（未被本轮修改）。
