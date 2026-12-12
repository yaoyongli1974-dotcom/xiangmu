# v0.1.0 门禁闭环基线（P1-02 专项）

> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-IMPLEMENTATION（P1-02 专项） | 责任人：主控（Orchestrator）
> 关联文档：[发布检查清单](./V010_RELEASE_CHECKLIST.md)、[发布报告](./V010_RELEASE_REPORT.md)、[分布式限流设计](../security/DISTRIBUTED_LOGIN_RATE_LIMIT.md)、[多 worker 验证](../security/MULTIWORKER_SECURITY_VALIDATION.md)、[Playwright E2E](../testing/PLAYWRIGHT_E2E.md)

## 1. 本轮起点

| 项 | 值 | 证据 |
| --- | --- | --- |
| 分支 | `main` | `git branch --show-current` |
| 起始 HEAD | `b33ea24` | `git log -1 --oneline` |
| 工作树（起点） | 干净 | `git status --porcelain`（空） |
| 远端 | `origin` → `https://github.com/yaoyongli1974-dotcom/xiangmu`（**公开**仓库） | `gh repo view` |
| 首次远端推送 | `b33ea24` → run `49005505550`，**failure**（仅 `test-unit` 失败） | `gh run view 49005505550` |
| 首个 P1 | P1-02 登录限流为进程内存，多 worker 不共享 | `backend/app/core/rate_limit.py`（原 `LoginThrottle`） |
| VERSION / pyproject / package.json | `0.1.0` | `cat VERSION`、`grep version backend/pyproject.toml frontend/package.json` |
| tag / Release | 均未创建 | `git tag`（空）、`gh release list`（空） |
| GitHub 账号权限 | `yaoyongli1974-dotcom`，public 仓库 `admin=true` | `gh api repos/.. --jq .permissions` |

## 2. 缺陷清单（本轮起点）

| ID | 严重度 | 描述 | 状态（起点） |
| --- | --- | --- | --- |
| P1-02 | P1 | 登录限流 `LoginThrottle` 仅进程内 dict，`uvicorn --workers N` 与多实例不共享；攻击者可对 N 个 worker 各打 limit 次 | 开放 |
| CI-01 | P1（阻断 CI） | `test-unit` job 无 PostgreSQL service，但 conftest 默认连 `localhost:55432`，报 `OperationalError` | 开放 |
| CI-02 | P1（缺口） | 无 `test-multiworker-rate-limit` job | 开放 |
| CI-03 | P1（缺口） | 无 Playwright 浏览器 E2E job | 开放 |
| GH-01 | P1（治理） | main 无分支保护；直接 push 可绕过 CI | 开放 |

## 3. 修改范围（文件级）

| 文件 | 变更 |
| --- | --- |
| `backend/app/core/redis.py`（新） | 模块级连接池 + `init_redis/close_redis/ping_redis`；检测运行 loop 变化时重建池（pytest 每用例新 loop） |
| `backend/app/core/rate_limit.py` | 重写：`LoginRateLimiter` + `RedisSlidingWindowStore`（Lua ZSET 滑动窗口，`client.eval`），三维度 key，fail-closed 降级；保留 `LoginThrottle` 仅给无 Redis 单测 |
| `backend/app/core/config.py` | `redis_url`、连接池/超时、`trusted_proxies`、`rate_limit_degraded_grace_seconds`、`login_success_resets_ip` |
| `backend/app/core/errors.py` | 限流响应写 `Retry-After` |
| `backend/app/main.py` | `lifespan` 管理 Redis；`readyz` 增加 Redis 状态（`disabled/ok/down`） |
| `backend/app/modules/identity/service.py` | `login()` 改 async 走 Redis 限流；限流事件写安全日志（无租户上下文不能写 audit_events，否则被 RLS 拒绝） |
| `backend/app/modules/identity/router.py` | login async；`client_ip_from_request` 处理可信代理 |
| `backend/tests/conftest.py` | 无 DB 时 `requires_db()` skip 而非误连；`clean_state` 清 Redis 测试库；reset 降级计时 |
| `backend/tests/security/test_distributed_login_rate_limit.py`（新） | 11 测试：三维度、规范化绕过、key 不含明文、成功只清 combo、窗口过期、40 并发原子性、可信代理、None IP |
| `backend/tests/integration/test_redis_failure_policy.py`（新） | 6 测试：grace 内降级、fail-closed、grace 过期、不抛基础设施异常 |
| `backend/tests/integration/test_auth_flow.py` | 锁定测试改为 429 + `Retry-After` |
| `backend/scripts/security/multiworker_rate_limit_probe.py`（新） | 真实 `uvicorn --workers N` 单端口并发探测，输出 JSON 断言共享 |
| `backend/pyproject.toml` | `redis==6.4.0`；dev `fakeredis`、`pytest-asyncio`、`pytest-cov` |
| `compose.yaml` | 新增 `redis` 服务（7-alpine、requirepass、noeviction、expose 仅内网、cap_drop、healthcheck）；api 依赖 healthy redis |
| `.env.example` | Redis 变量与被测 TRUSTED_PROXIES |
| `.github/workflows/ci.yml` | 三个 DB job 注入 redis service；新增 `test-multiworker-rate-limit`（阻断，probe 断言 `shared_limit_enforced=true`）；`test-unit` 声明无外部服务 |
| `docs/integration/BUILDORDER_API_CONTRACT.md` | 按只读核验结果重写：区分「已核验事实 / 建议契约」 |

## 4. 验收计划

| 门禁 | 方法 | 通过条件 |
| --- | --- | --- |
| P1-02 关闭 | 单机 Lua 原子性 + 三维度封锁 + 并发 | `pytest` 90 passed |
| 多 worker 共享 | `multiworker_rate_limit_probe.py --workers 3 --attempts 40` | `shared_limit_enforced=true`，`401+429==40` |
| Redis 故障 | `test_redis_failure_policy.py` | grace 内降级可审计，grace 后 fail-closed |
| CI 远端 | push → `gh run view` | 12/12 job success |
| 分支保护 | `PUT .../branches/main/protection` + 直接 push 探测 | 直接推送被拒（PR + 12 必需检查） |
| Playwright | `e2e/` specs | 见 [PLAYWRIGHT_E2E](../testing/PLAYWRIGHT_E2E.md) |
| 版本一致 | `scripts/check_version_consistency.sh` | 全部 = `0.1.0` |

## 5. 未知事项 / 风险

- **Redis 故障真实注入**：当前以 `DownStore`（全抛 `ConnectionError`）+ `redis_client=None` 模拟；未做真实「停 Redis 容器」注入到多 worker 栈（单实例故障注入已覆盖策略分支）。标记 **PARTIAL**。
- **HTTPS 下 Secure Cookie**：本地为 HTTP，`cookie_secure=生产`，测试用 `secure=False`；真实 TLS 下 Secure 行为**未在浏览器 E2E 之外的 HTTPS 环境验证**（CI 内 Playwright 走 HTTP）。标记 **NOT EXECUTED（HTTPS）**。
- **GitHub Actions 权限**：工作流默认 `contents: read`，release job 才有写权限；未使用长期 PAT（用 `GITHUB_TOKEN`）。仓库管理员设置在公库上可写，已验证 `admin=true`。
- **Playwright 浏览器矩阵**：本轮按计划至少 Chromium，Firefox/WebKit 视 CI 资源，实际覆盖以 `docs/testing/PLAYWRIGHT_E2E.md` 为准。
- 生产环境 Redis 持久化/高可用未纳入 v0.1.0（限流数据可丢失性已在 `docs/operations/REDIS_OPERATION.md` 说明）。
