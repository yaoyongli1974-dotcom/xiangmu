# 分布式登录限流设计（P1-02）

> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-IMPLEMENTATION（P1-02） | 责任人：主控
> 关联文档：[多 worker 验证](../security/MULTIWORKER_SECURITY_VALIDATION.md)、[Redis 运维](../operations/REDIS_OPERATION.md)、[威胁模型](../security/THREAT_MODEL.md)、[审计策略](../security/AUDIT_POLICY.md)

## 1. 背景

v0.1.0 初版登录限流由 `backend/app/core/rate_limit.py::LoginThrottle` 实现：进程内 `dict[str, list[float]]` + `threading.Lock`。缺陷（P1-02）：计数不跨进程、不跨实例。`uvicorn --workers N` 或 N 个副本部署时，攻击者可在每个 worker 上各获得 `limit` 次尝试，实际可试次数放大 N 倍；水平扩容反而削弱防护。

## 2. 目标与非目标

**目标**

- 限流状态跨 worker、跨实例共享，策略一致。
- 原子计数，并发下不丢计数、不超发。
- 多维度（IP、账号、IP+账号组合），防止单维度绕过。
- Redis 故障时**默认拒绝**（fail-closed）或受控、有界、可审计的降级，绝不静默放行。
- 不泄露账号存在性；不记录明文密码/令牌。
- 配置化阈值，可按环境调整。

**非目标**

- 不做 Redis 持久化/高可用（限流数据可丢失，见 `docs/operations/REDIS_OPERATION.md`）。
- 不做全站 API 限流（本轮只覆盖登录入口；通用 API 限流为后续）。
- 不做验证码（captcha）交互（后续增强）。
- 不替代 WAF / 边界防护。

## 3. 架构

```mermaid
flowchart LR
    C[Client] -->|POST /api/v1/auth/login| N[Nginx]
    N --> W1[API worker 1]
    N --> W2[API worker 2]
    N --> W3[API worker N]
    W1 --> L[LoginRateLimiter]
    W2 --> L
    W3 --> L
    L -->|Lua EVAL 原子| R[(Redis 7<br/>限流命名空间)]
    L -->|失败/降级| S[security logger<br/>security.auth.*]
    W1 --> PG[(PostgreSQL 17)]
    W2 --> PG
    W3 --> PG
```

- `LoginRateLimiter` 是统一限流服务抽象，登录业务只依赖 `enforce/record_failure/reset`，不直接发 Redis 命令。
- `RedisSlidingWindowStore` 实现存储协议 `SlidingWindowStore`，便于测试替换（`DownStore`、`fakeredis`）。
- 连接池在 `app/core/redis.py` 统一管理：模块级单例，`lifespan` 启动 `init_redis()`、关闭 `close_redis()`；**不在每个请求新建客户端**。

## 4. 算法：Lua 滑动窗口

采用 Redis ZSET 滑动窗口，Lua 脚本原子执行（`ZREMRANGEBYSCORE` 清理过期 → `ZCARD` 计数 → `ZADD` → `PEXPIRE`）：

```lua
-- _HIT_LUA（示意，实际见 rate_limit.py）
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local member = ARGV[3]
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)
if count < tonumber(ARGV[4]) then
  redis.call('ZADD', key, now, member)
end
redis.call('PEXPIRE', key, window)
return count
```

选择依据：

| 方案 | 原子性 | 精度 | 复杂度 | 结论 |
| --- | --- | --- | --- | --- |
| 固定窗口 INCR+EXPIRE | 原子 | 窗口边界双倍突发 | 低 | 否决（边界放大） |
| 滑动窗口 ZSET | 原子（Lua） | 精确 | 中 | **采用** |
| Token Bucket | 原子（Lua） | 平滑 | 中高 | 备选（后续若需平滑限速） |

- `member = uuid4().hex`，天然去重并发同一时间戳。
- Key 数量恒定为三维度 ×1，TTL=窗口长度，**不会无界增长**。
- 脚本通过 `client.eval(script, 1, key, ...)` 调用，避免 `register_script` 的 `NoScript` 与 loop 绑定问题。

## 5. 限流维度与 Key 设计

| 维度 | Key | 说明 |
| --- | --- | --- |
| 来源 IP | `rl:login:ip:<ip>` | 单 IP 暴力尝试 |
| 规范化账号 | `rl:login:acct:<sha256(acct)[:32]>` | **key 不含明文账号**；跨 IP 撞库 |
| IP+账号组合 | `rl:login:combo:<ip>:<digest>` | 精准定向爆破 |

- `normalize_account()`：NFKC 规范化 → `strip()` → `casefold()`；大小写、全角字符归一，防止绕过。
- 空/纯空白账号归一为同一 digest，避免无限 key。
- `client_ip_from_request()`：**仅当配置 `TRUSTED_PROXIES` 时**才信任 `X-Forwarded-For` 首个地址，否则取 socket peer（`request.client.host`），防止伪造 XFF 绕过。

## 6. 阈值

| 配置 | 默认 | 依据 |
| --- | --- | --- |
| `login_limit` | 5 | 5 次连续失败后封锁，兼顾误输入容忍与暴力破解成本 |
| `login_window_seconds` | 300 | 5 分钟统计窗口 |
| `login_lockout_seconds` | 900 | 15 分钟封锁 |

- 全部可通过环境变量调整；**默认值不作为「适合所有生产环境」的承诺**，需在试点中按真实误报率校准（标注 **待验证**）。
- 成功登录：默认仅清 combo 维度；`login_success_resets_ip=True` 时才清 IP/账号维度，避免攻击者用一次正确登录重置 IP 攻击计数。
- 防持续锁定：封锁按滑动窗口自然过期，不因攻击者持续请求无限延长；如未来引入递增封禁需单独评审。

## 7. 故障策略

| 场景 | 行为 |
| --- | --- |
| `REDIS_URL` 未配置 | 警告日志，限流禁用（仅开发/单测环境；生产必须配置），`/readyz` 显示 `redis: disabled` |
| Redis 连接失败，首次 | 记录 `_degraded_since`，`< grace` 内放行但标 `degraded=True`，写 `security.auth.rate_limit_degraded` |
| Redis 持续失败超过 grace（默认 60s） | **fail-closed**：拒绝登录，`rate_limited` + `limited_dimension="degraded"` |
| Redis 恢复 | 自动恢复正常计数，无需重启 |
| Redis 超时 | 连接/读写超时各 1s，失败按上述降级处理，不无限等待 |

## 8. 响应与审计

- 触发限流：HTTP `429`，统一错误体 `{code:"rate_limited", message, request_id}`，响应头 `Retry-After`（秒）。
- 不区分「账号存在/不存在」的响应差异；失败消息统一为「凭据无效」。
- 审计：由于登录失败时无租户上下文，`audit_events`（受 RLS `WITH CHECK` 约束）不能写入 `tenant_id=NULL` 行；因此限流/降级事件写结构化安全日志 `app.security`（`security.auth.rate_limited`、`security.auth.rate_limit_degraded`），仅含 `account_digest`、`source_ip`、`request_id`，**不含明文账号、密码、令牌**。登录成功/失败的正式审计仍由 `identity` 在租户上下文建立后写入。
- 该「限流事件在 audit_events 之外」的取舍与 RLS 约束的关系记录于 [AUDIT_POLICY.md](../security/AUDIT_POLICY.md)。

## 9. 测试映射

| 要求 | 测试 |
| --- | --- |
| 三维度封锁 | `tests/security/test_distributed_login_rate_limit.py` |
| 规范化绕过 | 同上（大小写/全角/空白） |
| key 不含明文 | 同上 |
| 成功只清 combo | 同上 |
| 窗口过期恢复 | 同上（1ms 窗口） |
| 并发原子性 | 同上（40 并发，count 恰为 1..40） |
| 可信代理 | 同上 |
| Redis 故障 grace/fail-closed | `tests/integration/test_redis_failure_policy.py` |
| 真实多 worker 共享 | `scripts/security/multiworker_rate_limit_probe.py` + CI job |

## 10. 残余风险

| 项 | 说明 | 处置 |
| --- | --- | --- |
| 真实停 Redis 注入 | 多 worker 栈下未做真实容器停机注入 | 标记 **PARTIAL**，已在单实例用 `DownStore` 覆盖策略分支；建议 CI 增故障注入 job |
| Redis 单点 | 无 HA；Redis 不可用时 grace 后拒绝登录 | 已知可用性权衡；`docs/operations/REDIS_OPERATION.md` 说明 |
| 阈值误封 | 默认 5/5min 可能误封正常用户 | 试点校准；`login_success_resets_ip` 开关 |
| 时钟来源 | 当前 `now_ms` 由应用进程 `time.time()` 生成（非 Redis `TIME`），多实例间存在时钟偏差，窗口边界可能轻微漂移（毫秒级）。若实例时钟漂移严重会削弱计数精度 | 已知限制；生产要求 NTP 同步；若需强一致可改为 Lua 内 `redis.call('TIME')`（**待验证**，会增加运维约束） |
