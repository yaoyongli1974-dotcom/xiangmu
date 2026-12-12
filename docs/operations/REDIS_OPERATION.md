# Redis 运维说明

> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-IMPLEMENTATION（P1-02） | 责任人：主控
> 关联文档：[分布式限流设计](../security/DISTRIBUTED_LOGIN_RATE_LIMIT.md)、[私有化部署](../deployment/PRIVATE_DEPLOYMENT.md)、[生产安全](../deployment/PRODUCTION_SECURITY.md)、[备份恢复](./BACKUP_RESTORE.md)

## 1. 用途与定位

Redis 在 v0.1.0 仅用于**登录限流的共享计数**，是安全控制的状态存储，**不是业务持久化数据**。

- 丢失 Redis 数据不会丢失用户、租户、项目、审计等业务数据（均在 PostgreSQL）。
- 丢失限流计数会短暂削弱防暴力破解强度；应用在 grace 期后 fail-closed，恢复后自动重建计数。
- 严禁把 Redis 当作业务数据库或审计存储使用。

## 2. 部署形态（compose.yaml）

| 项 | 值 | 说明 |
| --- | --- | --- |
| 镜像 | `redis:7-alpine` | 固定主版本；升级路径需评审 |
| 认证 | `--requirepass ${REDIS_PASSWORD}` | 密码来自 `.env` / Secret，禁止提交 |
| 内存 | `--maxmemory ${REDIS_MAXMEMORY:-256mb}` | 限流 key 量级极小，256MB 充足 |
| 淘汰策略 | `--maxmemory-policy noeviction` | **关键**：不得 evict 限流 key，否则安全控制意外失效 |
| 持久化 | `--appendonly no`、`--save ""` | 有意不持久化；限流数据可丢 |
| 网络 | `expose: 6379`（仅 compose 内网） | **不映射到宿主机公网端口** |
| 加固 | `no-new-privileges:true`、`cap_drop: ALL` | 与 api 一致的最小权限 |
| 健康检查 | `redis-cli -a $$REDIS_PASSWORD ping` | api `depends_on: redis: service_healthy` |

配置来源（`.env.example`）：

```
REDIS_URL=redis://:__CHANGE_ME_REDIS_PASSWORD__@redis:6379/0
REDIS_PASSWORD=__CHANGE_ME__
REDIS_MAXMEMORY=256mb
REDIS_MAX_CONNECTIONS=32
REDIS_CONNECT_TIMEOUT_SECONDS=1.0
REDIS_SOCKET_TIMEOUT_SECONDS=1.0
RATE_LIMIT_DEGRADED_GRACE_SECONDS=60
```

## 3. 连接池容量

- `REDIS_MAX_CONNECTIONS`（默认 32）为**单进程**连接池上限。
- 若 API 以 `--workers N` 运行，单实例实际占用 = N × 32；扩容时同步调整 Redis `maxclients`（默认 10000）。
- 连接池由 `app/core/redis.py` 在 `lifespan` 创建/关闭；不随请求创建。
- 连接/读写超时各 1s，避免 Redis 慢响应拖垮 API 线程。

## 4. 命名空间与 Key

- 前缀：`rl:login:{ip|acct|combo}:...`，统一命名，便于 `SCAN` 审计与清理。
- 单 key TTL = 统计窗口（默认 300s），自然过期，无需清理任务。
- 账号维度 key 使用 SHA-256 截断，**不含明文账号**。
- 查看当前 key 数：`redis-cli -a "$REDIS_PASSWORD" --scan --pattern 'rl:login:*' | wc -l`。

## 5. 故障与降级

```mermaid
stateDiagram-v2
    [*] --> Healthy
    Healthy --> Degraded: Redis 连接失败（首次）
    Degraded --> Healthy: Redis 恢复（写权限正常）
    Degraded --> Closed: 超过 RATE_LIMIT_DEGRADED_GRACE_SECONDS
    Closed --> Healthy: Redis 恢复
    note right of Degraded
      grace 内有界放行，
      写 security.auth.rate_limit_degraded
    end note
    note right of Closed
      fail-closed：登录 429
    end note
```

- `Degraded` 期间放行但**有界**（默认 60s）+ 高优先级安全日志，防止长期无防控。
- `Closed` 期间登录被拒，返回 429，提示稍后重试；不泄漏 Redis 内部错误。
- `/readyz` 显示 `redis: down`，供编排系统摘除异常实例。

## 6. 监控与告警

| 指标 | 采集 | 告警建议 |
| --- | --- | --- |
| Redis 可用性 | `/readyz` 或 `PING` | 连续失败 > 1 分钟告警 |
| `rdb:last_save_time` | 不适用（未启用持久化） | — |
| 内存使用 | `INFO memory` `used_memory` | 超过 maxmemory 80% 告警（异常 key 增长信号） |
| 连接数 | `INFO clients` `connected_clients` | 接近 maxclients 告警 |
| 限流触发 | 应用日志 `security.auth.rate_limited` | 突增告警（疑似攻击） |
| 降级 | 应用日志 `security.auth.rate_limit_degraded` | 任意发生即告警（Redis 异常） |

## 7. 运维操作

- **重启 Redis**：限流计数清零，短时防护减弱；grace 期后自动 fail-closed，恢复后重建。重启期间不丢业务数据。
- **扩容实例**：同步确认 Redis maxclients 与各实例连接池容量。
- **清理限流 key**：仅在确认误封时针对性删除，例如
  `redis-cli -a "$REDIS_PASSWORD" DEL 'rl:login:acct:<digest>'`；批量清理需评审，避免大规模解除防护。
- **密码轮换**：更新 Secret → 重启 api 与 redis；轮换窗口内新旧密码不并存，需短维护窗口。

## 8. 待验证

- **时钟来源**：当前窗口时间戳由应用进程生成；多实例时钟漂移影响精度。生产要求 NTP 同步。若改为 Lua `redis.call('TIME')` 需验证兼容性。
- **真实故障注入**：多 worker 栈下停 Redis 容器的端到端行为未做真实演练（当前为单实例 `DownStore` 模拟）。
- **Redis 认证网络**：生产是否叠加 TLS（`rediss://`）与私有网络 ACL 需按客户环境确认。
- **HA 形态**：v0.1.0 不提供 Sentinel/Cluster；大规模 SaaS 前需单列设计。
