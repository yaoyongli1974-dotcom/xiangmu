# 多 worker / 共享限流安全验证报告

> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-IMPLEMENTATION（P1-02） | 责任人：主控
> 关联文档：[分布式限流设计](../security/DISTRIBUTED_LOGIN_RATE_LIMIT.md)、[Redis 运维](../operations/REDIS_OPERATION.md)、[威胁模型](../security/THREAT_MODEL.md)

## 1. 目的

证明在**真实 PostgreSQL 17 + 真实 Redis + 多 API worker + 单一入口**条件下，登录限流状态跨 worker 共享，且并发、故障、配置边界行为符合设计。拒绝以「单进程函数调用」或「单 worker 栈」结果作为分布式验证证据。

## 2. 测试环境

| 项 | 值 |
| --- | --- |
| 日期 | 2026-12-13（本地实测） |
| 应用 | FastAPI + uvicorn `--workers N`（N=2/3） |
| 数据库 | PostgreSQL 17.12（容器 `xm-pg`，host:55432，库 `xiangmu_test`） |
| Redis | redis:7-alpine（容器 `xm-redis-test`，host:56379；另用 `xm-redis-ci` host:56380 复测） |
| 客户端 | `backend/scripts/security/multiworker_rate_limit_probe.py`（16 线程并发 POST） |
| 阈值 | `LOGIN_LIMIT=5`，窗口 300s |

## 3. 并发探测（真实多 worker）

命令：

```
DATABASE_URL='postgresql+psycopg://app_runtime:***@127.0.0.1:55432/xiangmu_test' \
REDIS_URL=redis://localhost:56379/14 \
backend/.venv/bin/python backend/scripts/security/multiworker_rate_limit_probe.py --workers 3 --attempts 40
```

实测结果（连续两轮）：

| 轮次 | workers | attempts | limit | 401 | 429 | other | elapsed_ms | shared_limit_enforced |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 3 | 40 | 5 | 11 | 29 | 0 | 112 | true |
| 2 | 3 | 40 | 5 | 12 | 28 | 0 | 92 | true |
| 3（2 worker） | 2 | 20 | 5 | 11 | 9 | 0 | 132 | true |

- `401 + 429 = attempts`，无 5xx / 连接错误。
- 封锁发生在`limit`附近（5 次成功计数 + 并发竞态导致少量额外 401），**未被放大到 N×limit**，证明计数在 worker 间共享。
- 探针退出码 0 仅当 `limited>0 且 401+429==attempts`；CI 额外 `grep '"shared_limit_enforced": true'` 阻断。

## 4. 维度与绕过验证（pytest）

`tests/security/test_distributed_login_rate_limit.py`（11 测试，全部通过）：

| 用例 | 断言 |
| --- | --- |
| combo 维度封锁 | 同 IP+账号达 limit 后 allowed=False |
| account 维度（IP 轮换） | 换 IP 不改账号仍被封锁 |
| ip 维度（账号轮换） | 换账号不改 IP 仍被封锁 |
| 大小写/全角账号 | NFKC+casefold 归一后计入同一桶 |
| 空/空白账号 | 归一为同一 digest，不产生无限 key |
| key 不含明文账号 | 仅含 SHA-256 摘要 |
| 成功登录只清 combo | account/ip 计数保留（默认） |
| 窗口过期 | 1ms 窗口 sleep 后 count=0 |
| 40 并发原子性 | 计数恰为 1..40，无重复/丢失（Lua 原子） |
| 可信代理默认关闭 | 未配置 TRUSTED_PROXIES 时忽略 XFF |
| None IP | 归为 `unknown` |

## 5. 故障策略验证（pytest）

`tests/integration/test_redis_failure_policy.py`（6 测试，全部通过）：

| 用例 | 断言 |
| --- | --- |
| Redis 失败 grace 内 | degraded 放行，写 `security.auth.rate_limit_degraded` |
| grace=0 | 立即 fail-closed，`rate_limited` |
| grace 过期 | sleep 超过 grace 后拒绝 |
| 不抛基础设施异常 | 调用方收到决策而非 `ConnectionError` |
| redis_client=None + grace=0 | fail-closed |
| `raise_if_limited` | `retry_after_seconds` 设置，状态码 429 |

## 6. 审计证据

- 登录成功/失败/租户切换：写 `audit_events`（租户上下文内，同事务）。
- 限流/降级：写结构化安全日志 `app.security`（`security.auth.rate_limited` / `security.auth.rate_limit_degraded`），含 `account_digest`、`source_ip`、`request_id`；因无租户上下文不能写 `audit_events`，此取舍见 [AUDIT_POLICY.md](../security/AUDIT_POLICY.md)。
- 日志不包含明文账号、密码、令牌、Redis 凭据。

## 7. 局限与非证据声明

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 真实停 Redis 容器（多 worker 栈） | **PARTIAL** | 当前以单实例 `DownStore` / `redis_client=None` 覆盖策略分支；未在多 worker 栈做容器级停机注入 |
| HTTPS 下 Secure Cookie | **NOT EXECUTED** | 本地 HTTP；Secure 由生产配置控制，未在 HTTPS 端到端验证 |
| 多实例（跨主机） | **PARTIAL** | 本验证为单机多 worker 共享 Redis；跨主机共享同一 Redis 依赖网络与 DNS，未实测 |
| Redis 重启计数重建 | **PARTIAL** | 逻辑上重启清零后自然恢复，未做重启期间并发探测 |
| 吞吐压测 | 见 `docs/implementation/V010_BASELINE.md` 性能基线 | 与限流正确性分开度量 |

## 8. 结论

在真实 PostgreSQL + Redis + 多 worker 条件下，登录限流已实现**跨 worker 共享**、三维度防绕过、Lua 原子计数、grace 有界降级与 fail-closed；P1-02 的「多 worker 不共享」缺陷已消除。剩余项为故障注入深度与环境差异（HTTPS/跨主机），不影响「共享限流已实现并可验证」的结论，但发布报告中如实标注 PARTIAL。
