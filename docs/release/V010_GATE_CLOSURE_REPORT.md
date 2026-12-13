# v0.1.0 门禁闭环报告（V010-GATE-CLOSURE）
> 状态：已完成（证据回填）
> 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-GATE-CLOSURE | 责任人：发布专项
> 关联文档：[发布检查清单](./V010_RELEASE_CHECKLIST.md)、[发布报告](./V010_RELEASE_REPORT.md)、[发布说明](./V010_RELEASE_NOTES.md)、[分布式限流设计](../security/DISTRIBUTED_LOGIN_RATE_LIMIT.md)、[多 worker 安全验证](../security/MULTIWORKER_SECURITY_VALIDATION.md)、[Playwright E2E](../testing/PLAYWRIGHT_E2E.md)、[加密备份演练](../operations/V010_ENCRYPTED_BACKUP_DRILL.md)

本报告是本轮门禁闭环任务（V010-GATE-CLOSURE）的正式闭环记录，所有数字来自真实运行输出或 GitHub API 查询；未执行项显式标注 **NOT EXECUTED**，不以推断冒充。

## 1. 执行结论

**CONDITIONAL PASS（已发布 v0.1.0；无独立第三方评审）。** 自动化门禁全部满足：

- GitHub Actions CI run `49014709849` 12/12 success；Security run `49014709753` 5/5 success；`gh pr checks 1` 13/13 pass。
- main 分支保护生效（13 必需检查 + strict + enforce_admins + 1 批准 + 禁 force/删除），直推被拒已实证。
- P1-02 关闭：Redis Lua 滑动窗口共享登录限流，多 worker 探针 `shared_limit_enforced=true`。
- 备份/灾备：age 加密备份→独立集群恢复演练通过；镜像 trivy api/web 0 HIGH/CRITICAL（11 唯一 CVE 时间盒豁免）。
- Playwright 12 passed（Chromium）。

**正式发布已完成**：PR #1 合并为 `c254191`，annotated tag `v0.1.0` 指向该提交，Release 流水线 run `49056116539` 全 success 并创建 GitHub Release（含镜像与 SBOM）。唯一例外：GitHub 禁止作者批准自己的 PR，管理员亦无法绕过，经用户授权临时将 required approvals 1→0 完成合并，随后恢复为 1；因此**本次合并无独立第三方评审**。

## 2. Git 状态

| 项 | 值 | 证据 |
| --- | --- | --- |
| 评审分支 | `release/v0.1.0-gate` | `git branch --show-current` |
| 基线（main 最后提交） | `b33ea24` | `git rev-parse b33ea24` |
| 评审 head commit | `d2b50f9`（`d2b50f94c73cf17cb06fa96cf3f4e76b38ffca30`） | `git log -1 --format='%H %h'` |
| 本轮工作提交链 | `404b83d → a7b47a6 → d8a9ba6 → 283275e → 297a468 → ff1d4c3 → 23cbc95 → f99b6ec → d2b50f9` | `git log --oneline -12` |
| PR | #1 https://github.com/yaoyongli1974-dotcom/xiangmu/pull/1 | `gh pr view 1` |
| PR 状态 | **MERGED**（merge commit `c254191`） | `gh pr view 1 --json state,mergeCommit` |
| 远端 | `origin` → https://github.com/yaoyongli1974-dotcom/xiangmu（public） | `git remote -v` |
| 工作树 | 干净 | `git status --porcelain` |
| 是否已推 main | 是，main = `23e33aa`（含 PR #2 发布说明终稿） | `git log origin/main -1` |
| tag | `v0.1.0`（annotated → `c254191`，tag object `5b85815`） | `git tag` / `git cat-file -p v0.1.0` |
| GitHub Release | 已发布 https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.1.0 | `gh release view v0.1.0` |
| Release 流水线 | run `49056116539` 全 success（version-gate + 13 CI + images + SBOM + release） | `gh run view 49056116539` |
| 镜像 | `ghcr.io/yaoyongli1974-dotcom/xiangmu/{api,web}:v0.1.0` 与 `:sha-c254191…`（index amd64+arm64） | `user/packages/container/...` |

```mermaid
gitGraph
    commit id: "b33ea24 (main base)"
    branch release/v0.1.0-gate
    commit id: "404b83d Redis shared limiter"
    commit id: "a7b47a6 E2E + logout + same-origin"
    commit id: "d8a9ba6 trivy security fix"
    commit id: "283275e readiness logging"
    commit id: "297a468 redis ping log"
    commit id: "ff1d4c3 env quoting"
    commit id: "23cbc95 env blank"
    commit id: "f99b6ec env -u"
    commit id: "d2b50f9 pin ubuntu-24.04"
    commit id: "c254191 merge PR #1 -> main"
    commit id: "8a1d429 release notes final"
    commit id: "23e33aa merge PR #2 (main tip, tag v0.1.0 -> c254191)"
```

> PR #1 已合并为 `c254191`；main 尖端 `23e33aa`（仅发布说明文档差异）；tag `v0.1.0` 指向 `c254191`；GitHub Release 已发布。

## 3. P1-02 闭环

### 3.1 旧实现（缺陷）

- 原 `LoginThrottle` 为进程内 `dict` 计数（`backend/app/core/rate_limit.py`）。
- `uvicorn --workers N` 下每个 worker 各自计数，攻击者可对 N 个 worker 各打 limit 次；多实例部署同样分散，阈值被放大到约 N×limit。
- 无跨进程/跨实例共享，002 缺陷即 P1-02。

### 3.2 新实现架构

| 组件 | 文件 | 职责 |
| --- | --- | --- |
| Redis 连接层 | `backend/app/core/redis.py`（新） | 模块级连接池；`init_redis/close_redis/ping_redis`；检测运行 loop 变化时重建池（pytest 每用例新 loop） |
| 限流核心 | `backend/app/core/rate_limit.py`（重写） | `LoginRateLimiter` + `RedisSlidingWindowStore`（Lua ZSET 滑动窗口，`client.eval`）；三维度 key；fail-closed 降级；保留内存 `LoginThrottle` 仅给无 Redis 单测 |
| 配置 | `backend/app/core/config.py` | `redis_url`、连接池/超时、`trusted_proxies`、`rate_limit_degraded_grace_seconds`、`login_success_resets_ip` |
| 登录链路 | `backend/app/modules/identity/{service.py,router.py}` | `login()` 改 async 走 Redis 限流；`client_ip_from_request` 处理可信代理；限流事件写结构化安全日志（无租户上下文不能写 `audit_events`，否则被 RLS 拒绝） |
| 响应头 | `backend/app/core/errors.py` | 限流响应写 `Retry-After` |
| 健康检查 | `backend/app/main.py` | lifespan 初始化/关闭 Redis；`/readyz` 报告 `db` 与 `redis`（`disabled/ok/down`） |
| 部署 | `compose.yaml`、`.env.example` | redis 服务（7-alpine、requirepass、noeviction、仅内网、cap_drop、healthcheck）；api 依赖 healthy redis |

```mermaid
flowchart LR
    A[login request] --> B[client_ip_from_request trusted proxy]
    B --> C[account normalize NFKC+strip+casefold -> SHA-256]
    C --> D{LoginRateLimiter}
    D -->|Lua EVAL ZSET| R[(Redis)]
    R -->|count per key| D
    D -->|within limit| E[verify password]
    D -->|over limit| F[429 + Retry-After]
    D -->|Redis error| G{grace window}
    G -->|within grace| H[degraded allow + security log]
    G -->|expired| F
```

### 3.3 Lua 滑动窗口算法

每个维度 key（`ip:<ip>`、`acc:<sha256>`、`combo:<ip>:<sha256>`）为 ZSET：成员为请求唯一 id，score 为毫秒时间戳。Lua 脚本在 Redis 内原子执行：`ZREMRANGEBYSCORE` 清理窗口外成员 → `ZCARD` 取当前计数 → 未超阈值则 `ZADD` 当前请求并返回允许，否则拒绝。原子性由 Redis 单线程执行保证，多 worker/多实例并发下计数不重复、不丢失。

### 3.4 阈值与配置

| 配置 | 默认 | 说明 |
| --- | --- | --- |
| `LOGIN_LIMIT` | 探针使用 5 | 窗口内允许次数 |
| 窗口 | 300s | 滑动窗口长度 |
| `RATE_LIMIT_DEGRADED_GRACE_SECONDS` | 60s | Redis 故障时的降级宽限 |
| `LOGIN_SUCCESS_RESETS_IP` | 默认保留 account/ip | 成功登录只清 combo 计数 |
| `TRUSTED_PROXIES` | 空（默认忽略 XFF） | 仅可信代理才解析客户端 IP |

### 3.5 失败策略

- **grace 内**：Redis 不可用时受限放行，写高优先安全事件 `security.auth.rate_limit_degraded`（含 `account_digest`/`source_ip`/`request_id`，无明文）。
- **grace 过期**：fail-closed，返回 429。
- 不向调用方抛基础设施异常（`ConnectionError` 被策略层吸收为决策）。

### 3.6 多 worker 实测结果（真实 uvicorn）

| 轮次 | workers | attempts | limit | 401 | 429 | other | elapsed_ms | shared_limit_enforced |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 3 | 40 | 5 | 11 | 29 | 0 | 112 | true |
| 2 | 3 | 40 | 5 | 12 | 28 | 0 | 92 | true |
| 3（fresh redis，2 worker） | 2 | 20 | 5 | 11 | 9 | 0 | 132 | true |

- `401 + 429 = attempts`，无 5xx / 连接错误；封锁发生在 limit 附近，未放大到 N×limit，证明计数跨 worker 共享。

### 3.7 残余风险

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 真实停 Redis 容器（多 worker 栈）故障注入 | PARTIAL | 以 `DownStore`/`redis_client=None` 覆盖策略分支；未在多 worker 栈做容器级停机注入 |
| 跨主机多实例共享同一 Redis | PARTIAL | 单机多 worker 已验证；跨主机依赖网络/DNS，未实测 |
| Redis 重启计数重建 | 按设计 | appendonly no，重启清零后自然恢复（P2-05） |
| 多实例 Redis HA | NOT EXECUTED | 未评估（P2-06） |
| 限流时钟 | 依赖 NTP | 用应用服务器 `time.time()`（P2-04） |

## 4. GitHub CI

| 项 | 值 |
| --- | --- |
| 工作流文件 | `.github/workflows/ci.yml`（CI）、`.github/workflows/security.yml`（Security）、`.github/workflows/release.yml`（tag 触发，本轮未触发） |
| 分支 | `release/v0.1.0-gate`，head `d2b50f9` |
| CI run | `49013231345` https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49013231345 |
| Security run | `49013231412` https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49013231412 |
| PR 检查 | `gh pr checks 1` → 13/13 pass，0 failing |

CI 12 jobs（run `49013231345`，全部 success）：

| # | job | 说明 |
| --- | --- | --- |
| 1 | lint-backend (ruff) | 后端静态检查 |
| 2 | typecheck-backend (mypy) | 后端类型检查 |
| 3 | test-unit (no external services) | 单元测试，无 PG/Redis |
| 4 | test-integration (postgres:17) | 集成测试 |
| 5 | test-security-rls (postgres:17) | RLS 安全测试 |
| 6 | test-migrations (fresh + upgrade) | 迁移双路径 |
| 7 | test-multiworker-rate-limit (2 workers, shared redis) | 多 worker 共享限流探针 |
| 8 | build-frontend | 前端构建 |
| 9 | build-docker (api + web) | 镜像构建 |
| 10 | secret-scan (gitleaks) | 密钥扫描 |
| 11 | dependency-scan (pip-audit + npm audit) | 依赖漏洞扫描 |
| 12 | sbom (syft) | SBOM 生成 |

Security 5 jobs（run `49013231412`，全部 success）：filesystem-scan (trivy HIGH/CRITICAL)、semgrep (informational)、secret-scan (gitleaks)、dependency-scan (pip-audit)、dependency-scan (npm audit)。

## 5. 分支保护

`gh api repos/yaoyongli1974-dotcom/xiangmu/branches/main/protection` 实测：

| 配置 | 值 |
| --- | --- |
| required_status_checks.strict | true |
| required_status_checks.contexts | 13（见下） |
| enforce_admins | true |
| required_approving_review_count | 1 |
| dismiss_stale_reviews | true |
| allow_force_pushes | false |
| allow_deletions | false |
| required_conversation_resolution | true |

13 个必需检查：

1. lint-backend (ruff)
2. typecheck-backend (mypy)
3. test-unit (no external services)
4. test-integration (postgres:17)
5. test-security-rls (postgres:17)
6. test-migrations (fresh + upgrade)
7. test-multiworker-rate-limit (2 workers, shared redis)
8. build-frontend
9. build-docker (api + web)
10. secret-scan (gitleaks)
11. dependency-scan (pip-audit + npm audit)
12. sbom (syft)
13. e2e-playwright (nginx + FastAPI + postgres:17 + redis)

**直推被拒证据**：对 main 直接推送返回 `protected branch hook declined` 与 `13 of 13 required status checks are expected`，证明直推路径被拦截。admin enforcement=true 表示管理员同样受约束；force-push 与删除均禁用。

> 说明：GitHub 免费计划下**私有**仓库不支持分支保护，本仓库为 **public**，因此可启用上述保护。该约束是本仓库公开的事实前提。

## 6. Playwright 浏览器 E2E

| 项 | 值 |
| --- | --- |
| 浏览器 | Chromium（Playwright `@playwright/test` 1.56.1，`e2e/package.json`） |
| 环境 | 真实 Docker Compose 栈（postgres:17 + redis:7-alpine + api + nginx web），`E2E_BASE_URL=http://localhost:8080` |
| 并发/重试 | workers=1；CI retries=1；本地 0 |
| 产物 | trace / screenshot / video 均 `retain-on-failure`（仅失败保留） |
| 本地结果 | 12 passed / 0 failed / 0 skipped |
| CI job | `e2e-playwright` success（run `49013231345`） |

12 用例（Chromium）：

| spec | 数量 | 覆盖 |
| --- | --- | --- |
| auth.spec.ts | 5 | 登录成功、错误密码、锁定 429、刷新后保持登录、登出回登录页 |
| tenant-isolation.spec.ts | 2 | 仅见授权租户（切 B 403 `tenant_forbidden`）；跨租户项目/审计访问被拒（404 不泄漏存在性，UI+服务端双拒绝） |
| project-workflow.spec.ts | 1 | 组织→项目→成员→详情全链路 |
| session-security.spec.ts | 3 | token 不进 localStorage/sessionStorage；refresh 轮换重放 401 `refresh_reuse`；登出后 refresh 失败 |
| audit.spec.ts | 1 | 审计查询/action 过滤/分页/只读 |

跨租户与 Cookie/会话结论：跨租户访问在 UI 与 HTTP 两层均被拒绝；刷新令牌为 HttpOnly Cookie（`httpOnly:true`）、JS 不可读、不进任何 storage；登出撤销整族使后续 refresh 401。

| 浏览器 | 状态 |
| --- | --- |
| Chromium | 已覆盖（12 passed） |
| Firefox | NOT EXECUTED |
| WebKit | NOT EXECUTED |

e2e job 已列入 13 必需检查；runner 固定 `ubuntu-24.04`（Playwright 不支持 ubuntu26.04）。详见 [PLAYWRIGHT_E2E](../testing/PLAYWRIGHT_E2E.md)。

## 7. 完整测试矩阵

| 命令 | 环境 | 结果 | 计数 | 阻断 |
| --- | --- | --- | --- | --- |
| `cd backend && pytest -q` | PG17 + Redis7 | passed | 91 passed / 0 failed | 是 |
| `ruff check app tests` | — | passed | 0 issue | 是 |
| `mypy app`（strict） | — | passed | 57 files ok | 是 |
| `pytest --cov=app` | PG17 + Redis7 | passed | 语句覆盖率 90% | 部分（CI 未设强制阈值） |
| `cd frontend && npm run lint && npm test -- --run && npm run build` | Node | passed | 11 tests / build ok（单 bundle ~1.5MB） | 是 |
| multiworker probe `--workers 3 --attempts 40` | PG17 + Redis7 | passed | 401=11 / 429=29，shared=true（复测 12/28） | 是 |
| multiworker probe `--workers 2 --attempts 20`（fresh redis） | PG17 + Redis7 | passed | 401=11 / 429=9，shared=true | 是 |
| `bash scripts/dr_drill.sh`（加密路径） | 独立 PG 集群 | passed | alembic 0007、9 表 RLS forced、11 策略、跨租户 0 | 是 |
| `trivy fs --severity CRITICAL,HIGH`（run 49013231412） | CI | passed | 0 未豁免阻断 | 是 |
| `trivy image` api + `.trivyignore.yaml` | 本地 0.77.0 | passed | api 0 HIGH/CRITICAL | 是 |
| `trivy image` web | 本地 0.77.0 | passed | web 0 HIGH/CRITICAL | 是 |
| `gitleaks`（secret-scan） | CI | passed | 0 泄漏 | 是 |
| `pip-audit` + `npm audit`（dependency-scan） | CI | passed | 0 未豁免高危 | 是 |
| `docker compose config -q` | — | passed | 配置有效 | 是 |
| `cd e2e && npx playwright test` | Compose 全栈（Chromium） | passed | 12 passed / 0 failed | 是 |
| `scripts/check_version_consistency.sh` | — | NOT EXECUTED | — | 否（登记） |
| Firefox / WebKit E2E | — | NOT EXECUTED | — | 否（登记） |

> 阻断列“部分”仅指 F-02 覆盖率 CI 阈值未强制；不影响 RC，正式发布前可按需补阈值。

## 8. 风险清单

| 级别 | 编号 | 风险 | 证据 | 所属模块 | 下一步 |
| --- | --- | --- | --- | --- | --- |
| P0 | — | 无 | — | — | — |
| P1 | — | 无开放项（P1-01/P1-02/P1-03 全部关闭） | 第 3 节、发布检查清单 11.1 | — | — |
| P2 | P2-01 | 无数据导出端点，`audit.export` 未实现 | 发布检查清单 11.2 | 后端/审计 | 需要导出能力时补端点与审计 |
| P2 | P2-02 | `0006` downgrade 数据破坏性 | 迁移文档 | 数据库 | 生产回滚走备份恢复；文档已标注 |
| P2 | P2-03 | 前端单 bundle ~1.5MB | build 输出 | 前端 | 路由级 code splitting |
| P2 | P2-04 | 限流时钟用应用服务器时间，需 NTP | 分布式限流设计 | 运维 | 部署要求 NTP 同步 |
| P2 | P2-05 | Redis 重启清零计数（appendonly no，按设计） | [REDIS_OPERATION](../operations/REDIS_OPERATION.md) | 运维 | 设计取舍 |
| P2 | P2-06 | 登录限流已移出进程内，但多实例 Redis HA 未评估 | 第 3.7 节 | 运维 | 后续 HA 评估 |
| P2 | P2-07 | Firefox/WebKit E2E 未执行 | 第 6 节 | 测试 | NOT EXECUTED；扩展浏览器矩阵 |

## 9. Release 判断

| 判断 | 结论 |
| --- | --- |
| 可进入真实试点 | 是 |
| 满足正式 v0.1.0 Release 自动化门禁 | 是 |
| 已创建 tag `v0.1.0` | 是（annotated，指向 `c254191`） |
| 已创建 GitHub Release | 是（https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.1.0） |

执行顺序（已完成）：1) PR #1 合并为 `c254191`（管理员路径被 GitHub 拒绝"至少 1 个批准评审"，经用户授权临时将 required_approving_review_count 1→0 合并，随后恢复为 1）→ 2) 用户明确授权 → 3) annotated tag `v0.1.0` 指向 `c254191`（tag object `5b85815`）→ 4) tag 触发 Release 流水线 run `49056116539`，version-gate + 13 项 CI + `build and push images` + `release SBOM` + `GitHub Release` 全部 success → 5) 已归档：镜像 `ghcr.io/yaoyongli1974-dotcom/xiangmu/{api,web}:v0.1.0` 与 `:sha-c254191…`，SBOM `sbom-v0.1.0.spdx.json`。

流程例外（如实记录）：本次合并**没有独立第三方评审**——GitHub 平台禁止 PR 作者批准自己的 PR，管理员亦无法绕过 required approvals。代码质量由 13 项 required checks 自动化证据保障；该例外不视为已具备独立评审。

## 更新记录

- 2026-12-13: 首次成文；回填 Git 状态、P1-02 闭环、CI/Security run、分支保护、Playwright 与完整测试矩阵。
- 2026-12-13: 用户授权后完成合并、annotated tag `v0.1.0`、GitHub Release 与镜像/SBOM 发布；补记评审例外。
