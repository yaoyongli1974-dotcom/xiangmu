# 生产安全配置
> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[私有化部署](./PRIVATE_DEPLOYMENT.md)、[威胁模型](../security/THREAT_MODEL.md)、[RLS 设计](../security/RLS_DESIGN.md)、[审计政策](../security/AUDIT_POLICY.md)

## 1. 安全基线

生产环境必须满足以下基线；任一未满足即为发布阻断项：

1. 全站 HTTPS；HTTP 301 跳转；HSTS 在确认全站 HTTPS 后启用。
2. `APP_DEBUG=false`；错误响应不含堆栈、SQL、文件路径。
3. CORS 显式白名单；禁止 `*` 与 credentials 组合。
4. Cookie 使用 `Secure`、`HttpOnly`、`SameSite=Strict`。
5. 登录、刷新、上传、审计查询均有限流。
6. 密码使用 Argon2id；最小长度 12；首次登录强制改密。
7. 密钥仅运行时注入；镜像与仓库无密钥；缺失即启动失败。
8. 容器非 root、只读根文件系统、`cap_drop: ALL`。
9. 数据库 `app_runtime` 无 DDL、业务表无 DELETE、无 BYPASSRLS；仅三张关联表可 DELETE。
10. 依赖扫描无未豁免的 HIGH/CRITICAL。

## 2. 安全响应头

由 Nginx 统一添加，API 不重复设置以免冲突。

> **实现要点（已验证）**：nginx 的 `add_header` 一旦在某个 `location` 内出现，就会**丢弃**外层继承的响应头。因此 `deploy/nginx.conf` 在针对静态资源（`add_header Cache-Control`）与 SPA 回退（`no-store`）的 location 中**重复声明**同一组安全头；`/api/` 代理与静态 shell 同样声明。实测 `curl -D -` 在 `/`、`/api/v1/version`、指纹资源三个路径均返回 `X-Frame-Options`、`Content-Security-Policy`、`Referrer-Policy`。新增任何带 `add_header` 的 location 时必须同步复制该组头部，否则安全头会静默丢失——这属于已发现并修复的真实缺陷。

| 头 | 值 | 说明 |
| --- | --- | --- |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains` | 仅 HTTPS 站点；确认子域全 HTTPS 后再加 `preload` |
| `X-Content-Type-Options` | `nosniff` | 禁止 MIME 嗅探 |
| `X-Frame-Options` | `DENY` | 禁止被嵌入；与 CSP `frame-ancestors 'none'` 并用 |
| `Content-Security-Policy` | `default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'` | Ant Design 需要内联样式；禁止内联脚本 |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | 限制 Referer 泄露 |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` | 关闭不需要的浏览器能力 |
| `Cross-Origin-Opener-Policy` | `same-origin` | 隔离窗口 |
| `Cross-Origin-Resource-Policy` | `same-origin` | 禁止跨源读取 |
| `X-Permitted-Cross-Domain-Policies` | `none` | 限制跨域策略文件 |

`Server` 与 `X-Powered-By` 必须隐藏或移除。CSP 若因前端构建产物需要调整，必须经安全评审并记录原因。

## 3. CORS

```python
# 示例：显式白名单
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,        # 仅 https://xiangmu.example.com
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-CSRF-Token", "Idempotency-Key"],
    expose_headers=["X-Request-ID", "X-RateLimit-Limit", "X-RateLimit-Remaining", "Retry-After"],
    max_age=600,
)
```

规则：

1. 生产环境 `CORS_ORIGINS` 必须是完整 origin（含 scheme 与端口），不得为 `*`。
2. 允许 credentials 时不得使用通配符；FastAPI 会拒绝 `*` + credentials，但仍需配置审查。
3. 本地开发可使用 `http://localhost:5173`，但不得带入生产配置。
4. 预检请求缓存 10 分钟；变更白名单后需重启 API。
5. 非白名单 Origin 不返回 CORS 头；浏览器侧失败，服务端不处理业务。

## 4. CSRF 策略

v0.1.0 的令牌布局：

| 令牌 | 存放 | 用途 |
| --- | --- | --- |
| access token | 前端内存（不落 localStorage） | `Authorization: Bearer` |
| refresh token | `HttpOnly` Cookie | 仅 `/api/v1/auth/refresh` 与 `/logout` |

因为 access token 走 Authorization 头，业务 API 不依赖 Cookie，**不存在传统 CSRF**。refresh/logout 使用 Cookie，需要：

1. `SameSite=Strict`，跨站请求不携带。
2. 校验 `Origin`/`Referer` 必须命中白名单；缺失或不在白名单拒绝。
3. 双提交 CSRF：登录时下发 `X-CSRF-Token`（非 HttpOnly，随机 256-bit），refresh/logout 必须回传；服务端比对会话绑定值。
4. refresh token 轮换；旧 token 立即失效；检测到重复使用则撤销整条会话链。
5. Cookie `Path=/api/v1/auth`，缩小暴露面。

## 5. Cookie 属性

| 属性 | 值 | 说明 |
| --- | --- | --- |
| 名称 | `__Secure-xiangmu_refresh` | `__Secure-` 要求 Secure |
| `Secure` | 是 | 仅 HTTPS |
| `HttpOnly` | 是 | JS 不可读 |
| `SameSite` | `Strict` | 防跨站 |
| `Path` | `/api/v1/auth` | 仅认证端点 |
| `Max-Age` | 604800 | 7 天，与服务端过期一致 |
| `Domain` | 不设置 | 主机级，避免子域共享 |

不使用 `__Host-` 前缀，因为其要求 `Path=/` 且无 Domain，与最小路径冲突；改用 `__Secure-` 并严格校验 Origin。

## 6. TLS

1. 协议：TLS 1.2 与 1.3；禁用 1.0/1.1、SSLv3。
2. 套件：仅 AEAD（ECDHE + AES-GCM/ChaCha20）；禁用 CBC、RC4、3DES。
3. 证书：可信 CA 签发；私钥 `0600`；到期前 30 天告警；自动续期需验证重载。
4. HSTS：确认全站 HTTPS 后启用；`includeSubDomains` 需确认无 HTTP 子域。
5. OCSP Stapling 可选；启用需验证。
6. 内网明文 8080 仅限回环或受控内网；不得直接映射公网。
7. 禁止 mixed content；前端 API 基址使用相对路径 `/api/v1`。

## 7. 限流

| 端点 | 维度 | 阈值（初始） | 超限 |
| --- | --- | --- | --- |
| 登录 | IP + login_name | 5 次/分钟；20 次/小时 | 429 + `Retry-After` |
| 登录失败锁定 | 账户 | 10 次失败锁 15 分钟 | 423/429，统一错误 |
| refresh | 会话 + IP | 30 次/分钟 | 429 |
| 通用 API | 用户 | 120 次/分钟 | 429 |
| 上传 | 用户 | 20 次/小时；总量 500 MB/小时 | 429/413 |
| 审计查询 | 用户 | 30 次/分钟 | 429 |
| 平台租户管理 | 平台账号 | 10 次/分钟 | 429 |

实现：v0.1.0 使用 PostgreSQL 计数表 + 固定窗口/滑动窗口；Nginx 做 IP 级粗粒度兜底。阈值待压测校准，但不得关闭。响应头返回 `X-RateLimit-Limit`、`X-RateLimit-Remaining`、`Retry-After`。

## 8. 密码策略

| 项 | 要求 |
| --- | --- |
| 算法 | Argon2id（memory 64 MB、iterations 3、parallelism 1） |
| 最小长度 | 12 字符 |
| 最大长度 | 128 字符（防止 DoS） |
| 复杂度 | 不强制大小写符号组合；要求长度与常见密码黑名单 |
| 黑名单 | 常见弱密码、用户名、租户 code、邮箱本地部分 |
| 首次登录 | 必须修改初始密码 |
| 修改密码 | 校验旧密码；撤销其他会话 |
| 重置 | 一次性令牌，30 分钟有效，单次使用；不通过日志/响应泄露 |
| 失败响应 | 统一"用户名或密码错误"，不区分账号是否存在 |
| 存储 | 仅 Argon2id 哈希；禁止明文、可逆加密、MD5/SHA1 |
| 日志 | 禁止记录密码、哈希、重置令牌 |

## 9. 密钥管理

| 密钥 | 生成 | 存储 | 轮换 |
| --- | --- | --- | --- |
| `JWT_SECRET` | `openssl rand -base64 48` | Docker secret / 密钥管理 | 按事件或 12 个月；轮换使旧 token 失效 |
| 数据库密码 | `openssl rand -base64 32` | 按角色独立 secret | 90 天或泄露时 |
| `BACKUP_GPG` 公钥 | 运维生成 | 备份机 | 私钥离线 |
| 初始化管理员密码 | 一次性随机 | 一次性 secret | 首次登录后删除 |

要求：

1. 应用启动时校验关键密钥存在且长度足够；缺失即失败，不使用默认值。
2. 不在 `docker-compose.yml`、Dockerfile、代码、测试夹具中写密钥。
3. 不把密钥作为构建参数（会进入镜像历史）。
4. CI 使用临时密钥，且与生产不同。
5. 泄露响应：撤销、轮换、审计、通知、复盘。

## 10. 调试与错误

1. `APP_DEBUG=false`；生产禁用交互式调试器。
2. FastAPI `/docs`、`/redoc`、`/openapi.json` 在生产默认关闭；如客户需要，仅内网/白名单开放。
3. 统一错误结构：`code`、`message`、`details`、`trace_id`；不返回堆栈、SQL、表名、文件路径。
4. 500 错误记录完整堆栈到服务端日志，响应只给 `trace_id`。
5. 404 与 403 按既定策略返回，避免通过差异枚举资源。
6. 关闭 Uvicorn `--reload`、`--access-log` 中的敏感查询参数（或脱敏）。

## 11. 日志脱敏

| 字段 | 处理 |
| --- | --- |
| `password`、`password_hash` | 永不记录 |
| `Authorization`、`Cookie`、`Set-Cookie` | 永不记录 |
| `token`、`refresh_token`、`jti` | 永不记录 |
| `secret`、`api_key` | 永不记录 |
| 请求体 | 默认不记录；仅记录字段名 |
| 邮箱 | `a***@example.com` |
| 手机号 | `138****0000` |
| IP | 安全日志保留；业务日志可截断 |
| 文件路径 | 只记录 `file_id`，不记录绝对路径 |
| SQL 参数 | 不记录；只记录语句模板与耗时 |

结构化日志使用 JSON；`request_id` 贯穿；日志级别生产为 INFO，禁止 DEBUG。日志文件权限 `0600`，轮转与保留按运维策略。

## 12. 依赖与供应链

1. 后端使用 `pyproject.toml` + 锁文件；前端使用 `package-lock.json`；CI 使用 `npm ci`。
2. `pip-audit`、`npm audit --omit=dev`、Trivy 镜像扫描在 CI 执行。
3. HIGH/CRITICAL 未修复即阻断；豁免需安全负责人签字、到期日、补偿控制。
4. 生成 SBOM（CycloneDX），随发布证据归档。
5. 基础镜像固定主版本/ digest；不使用 `latest`。
6. 禁止从非官方源安装；私有源需校验。
7. 依赖升级按月窗口执行；紧急漏洞随时。

## 13. 容器加固

| 项 | 要求 |
| --- | --- |
| 用户 | 非 root（后端 10001，前端 101） |
| 根文件系统 | `read_only: true`；可写目录用 tmpfs/卷 |
| 能力 | `cap_drop: ALL` |
| 提权 | `no-new-privileges:true` |
| 特权模式 | 禁止 |
| Docker socket | 禁止挂载 |
| 宿主网络 | 禁止 |
| 资源限制 | CPU/内存/文件描述符上限 |
| 镜像 | 固定 digest；最小基础镜像 |
| 健康检查 | healthz/readyz |

## 14. 管理接口控制

1. 平台租户管理仅 `is_platform_admin=true` 可访问；该标志只通过 CLI/seed 授予。
2. 不提供公开注册；邀请制加入租户。
3. 管理接口与业务接口同源但独立权限点；不得仅靠前端隐藏。
4. 管理操作必须填写 `reason`，写审计。
5. 生产不开放 `/docs`；如开放，仅内网并加认证。
6. 数据库管理端口不暴露；迁移仅通过 `migrate` 服务。
7. 备份/恢复接口不通过 API 暴露，仅运维脚本。

## 15. 数据库最小权限

| 角色 | 权限 | 禁止 |
| --- | --- | --- |
| `app_runtime` | SELECT/INSERT/UPDATE；三张关联表 DELETE；审计仅 SELECT/INSERT | DDL、业务表 DELETE、TRUNCATE、BYPASSRLS、CREATEROLE |
| `migration_owner` | 表 owner、DDL、迁移 | 应用流量、长期在线 |
| `backup_operator` | 只读导出 | DDL、写入业务表 |
| `restore_operator` | 恢复到新库 | 生产写路径、应用连接 |

补充：

- `pg_hba.conf` 使用 `scram-sha-256`，禁止 `trust`。
- 数据库仅监听内网；连接数按角色限制。
- 设置 `statement_timeout`、`lock_timeout`、`idle_in_transaction_session_timeout`。
- 不授予 `PUBLIC` schema CREATE；`public` schema owner 为 `migration_owner`。
- 定期审计角色属性与授权变更。

## 16. 发布前安全检查清单

- [ ] HTTPS 与证书有效；HTTP 跳转；HSTS 策略确认。
- [ ] 安全响应头齐全；CSP 无 `unsafe-eval`。
- [ ] CORS 白名单无 `*`；credentials 配置正确。
- [ ] Cookie 属性正确；refresh 仅认证路径。
- [ ] CSRF Origin + 双提交校验生效。
- [ ] 登录限流、锁定、统一错误已测试。
- [ ] 密码策略与 Argon2id 参数符合基线。
- [ ] 密钥未入库/镜像；缺失即启动失败。
- [ ] `APP_DEBUG=false`；`/docs` 关闭；错误无堆栈。
- [ ] 日志脱敏抽查通过；无 token/密码。
- [ ] 依赖扫描与镜像扫描无未豁免高危。
- [ ] 容器非 root、只读、cap_drop。
- [ ] 数据库角色属性与授权符合最小权限。
- [ ] 备份加密、权限、恢复验证完成。
- [ ] 管理接口仅平台管理员；无公开注册。
- [ ] 安全测试 B/D 表全部执行并有证据。

未满足任一项，发布状态为 NOT READY，不得以"后续补"放行。
