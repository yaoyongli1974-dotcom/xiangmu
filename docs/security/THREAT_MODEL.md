# 威胁模型
> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[租户隔离](./TENANT_ISOLATION.md)、[RLS 设计](./RLS_DESIGN.md)、[RBAC](./RBAC.md)、[审计政策](./AUDIT_POLICY.md)、[测试策略](../quality/TEST_STRATEGY.md)

## 1. 范围与方法

本模型覆盖 v0.1.0 的认证、租户、成员、组织、项目、角色权限、审计、文件与部署边界。采用 STRIDE 分类，逐条给出资产、威胁、攻击路径、影响、缓解、验证方式与残余风险。**"已缓解"不等于"已验证"**：每条缓解必须对应测试或运维检查，未执行即视为未验证。

不在本轮范围：合同、成本、采购、库存、计划、质量、安全、调试、设备、筑序同步、BIM、AI、离线、原生应用。相关威胁在对应版本补充。

### 1.1 信任边界

```mermaid
flowchart LR
    U[浏览器/客户端] -->|HTTPS| N[Nginx]
    N -->|/api/v1| A[FastAPI app_runtime]
    A -->|SQL| P[(PostgreSQL 17 RLS)]
    A -->|文件读写| F[(本地文件存储)]
    A -->|审计插入| P
    O[运维/备份] -->|pg_dump| P
    O -->|恢复| P
    S[平台管理员/CLI] -->|DDL/seed| P
    X[攻击者] -.->|伪造请求/猜测 ID| N
    X -.->|窃取备份/密钥| O
```

信任边界：浏览器不可信；Nginx 到 API 视为内网但请求内容仍不可信；API 到数据库以 `app_runtime` 最小权限连接；备份文件与密钥属于高敏资产；平台管理员与迁移角色属于特权边界。

### 1.2 资产分级

| 资产 | 级别 | 说明 |
| --- | --- | --- |
| 租户业务数据 | 高 | 项目、组织、成员、文件元数据 |
| 用户凭据与会话 | 极高 | 密码哈希、refresh token、JWT 签名密钥 |
| 审计日志 | 高 | 不可篡改的追责证据 |
| 文件字节 | 高 | 可能含客户资料与个人信息 |
| 备份文件 | 极高 | 全量数据副本 |
| 数据库角色凭据 | 极高 | `migration_owner`、`backup_operator` |
| 部署密钥 | 极高 | JWT、数据库、加密密钥 |

## 2. 威胁清单（24 条）

| ID | STRIDE | 资产 | 威胁 | 攻击路径 | 影响 | 缓解 | 验证 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 | 信息泄露 | 租户数据 | 跨租户读取 | 用他租户项目 ID 调详情/列表；漏写 WHERE | 数据泄露 | 租户上下文 + RLS 四策略 + 404 统一 | `test_tenant_isolation_api.py::test_cross_tenant_project_read_returns_404` |
| T-02 | 篡改 | 租户数据 | 跨租户写入/删除 | 伪造 ID 更新项目；批量混合 ID | 数据破坏 | 租户过滤 + WITH CHECK + 业务表无 DELETE 授权 | `test_tenant_isolation_api.py::test_cross_tenant_project_update_returns_404` |
| T-03 | 仿冒 | 租户上下文 | 伪造 `tenant_id`/`project_id` | 请求体、Header、Query 传入他租户 ID | 越权 | 只信任 JWT；客户端值仅做一致性校验；不一致 403 | `test_forged_tenant_id_in_body_is_rejected` |
| T-04 | 信息泄露 | 全量对象 | IDOR/枚举 | 顺序或可预测 ID 遍历 | 批量泄露 | UUIDv4 + 租户过滤 + 404 + 限流 | `test_project_scope.py::test_non_member_project_access_denied` |
| T-05 | 仿冒 | 会话 | 会话固定/刷新令牌窃取 | 预置 session id 诱导受害者使用；XSS/网络窃取刷新 Cookie | 账户接管 | 登录创建新会话；每次 refresh 轮换并撤销旧会话行；刷新令牌仅 HttpOnly+Secure+SameSite=Strict Cookie；复用即撤销家族 | `test_session_revocation.py::test_refresh_rotation_invalidates_previous_token`；Cookie E2E |
| T-06 | 仿冒 | 会话 | 撤销失效/离职仍访问 | 停用成员但旧 token 可用；旧刷新令牌重放 | 未授权访问 | `pwd_ver` + `jti` 撤销 + 每请求成员校验 + 家族撤销；access token 残余窗口 ≤15 分钟 | `test_session_revocation.py::test_disabled_membership_invalidates_live_token` |
| T-07 | 拒绝服务 | 凭据 | 暴力破解/撞库 | 高频尝试密码 | 账户接管/锁定 | 失败计数、指数退避、429、账户锁定、统一错误 | `test_auth_flow.py::test_login_lockout_after_repeated_failures`（当前为进程内限流，多 worker 未覆盖） |
| T-08 | 信息泄露 | 连接池 | 连接复用串租 | 上一请求上下文残留 | 跨租户读写 | 事务级 `set_config(...,true)` + checkin 回滚/RESET ALL + checkout 断言 | `test_pool_reset.py::test_pool_checkin_clears_context` |
| T-09 | 提权 | 数据库 | RLS 被 owner/超级用户绕过 | 应用误用高权限连接 | 全库泄露 | `app_runtime` NOBYPASSRLS、非 owner；FORCE RLS；凭据隔离 | `test_rls_direct_db.py::test_app_runtime_cannot_bypass_rls` |
| T-10 | 提权 | 数据库 | 迁移角色被应用复用 | 应用配置误填 migration_owner | 绕过 RLS/改结构 | 不同凭据、不同 secret、启动断言角色名 | `test_missing_secret_fails_fast` + 启动自检 |
| T-11 | 篡改 | 文件 | 路径穿越 | 文件名含 `../`、绝对路径、符号链接 | 读写任意文件 | 服务端存储键、realpath 校验、拒绝链接 | `test_path_traversal_and_spoofed_mime_rejected` |
| T-12 | 篡改 | 文件 | 类型伪造/恶意文件 | 改扩展名、伪造 Content-Type、双扩展名 | 恶意内容传播 | 魔数校验、允许列表、大小限制、下载 nosniff | 同上 |
| T-13 | 抵赖 | 审计 | 审计篡改/删除 | 应用角色 UPDATE/DELETE；TRUNCATE | 失去追责证据 | 仅 INSERT/SELECT；拒绝策略；触发器；备份 | `test_audit_update_delete_rejected` |
| T-14 | 信息泄露 | 报表/列表 | 导出或列表越权 | 导出未按范围过滤；total 泄露数量 | 批量泄露 | 单租户单项目导出；范围过滤；禁用跨租户批量 | `test_rbac.py::test_member_cannot_call_admin_endpoints` + 导出专项 |
| T-15 | 信息泄露 | 密钥 | 密钥入库/入镜像 | 提交 `.env`、Dockerfile 写死、日志打印 | 全系统接管 | `.gitignore`/`.dockerignore`、secret 扫描、运行时注入 | `test_missing_secret_fails_fast` + CI secret scan |
| T-16 | 信息泄露 | 调试面 | 调试模式/文档暴露 | `DEBUG=true`、`/docs` 公网开放、堆栈返回 | 内部信息泄露 | 生产 `debug=false`；文档端点可关闭；统一错误 | `test_http_hardening.py::test_security_headers_cors_and_error_masking` |
| T-17 | 仿冒 | 浏览器 | CORS 配置过宽 | `*` + credentials | 跨站读取 | 显式白名单；禁止 `*` 与 credentials 并用 | 同上 |
| T-18 | 仿冒 | 会话 | CSRF（refresh cookie） | 第三方站点触发 refresh/logout；跨站携带 Cookie | 会话被利用 | 刷新 Cookie 设 `SameSite=Strict` 且限定路径 `/api/v1/auth`，其他路径不发送，跨站请求默认不携带 | Cookie 属性检查 + 浏览器级 CSRF 测试未执行 |
| T-19 | 信息泄露 | 日志 | 日志含密码/token/文件内容 | 异常日志、请求体日志 | 凭据泄露 | 结构化日志白名单；脱敏；禁止记录 body | 日志抽查 + `test_http_hardening.py` |
| T-20 | 信息泄露 | 备份 | 备份泄露 | 备份未加密、权限过宽、误传 | 全量泄露 | 加密、0600、独立账号、传输加密、保留策略 | `test_backup.py::test_backup_checksum_and_encryption` |
| T-21 | 篡改 | 备份 | 恢复误操作覆盖生产 | 恢复到错误库/实例 | 数据丢失 | 只恢复到新库；二次确认；恢复前快照；双人复核 | `test_restore.py::test_restore_to_new_database_and_verify` |
| T-22 | 篡改 | 数据库 | SQL 注入 | 拼接排序/过滤/搜索参数 | 数据泄露/破坏 | 参数化查询；字段白名单；禁止透传 SQL | 代码审查 + 注入用例 |
| T-23 | 提权 | 供应链 | 依赖投毒/漏洞 | 恶意包、过期依赖 | 代码执行/泄露 | 锁文件、`pip-audit`/`npm audit`、镜像扫描、最小依赖 | `security.yml::dependency-scan` |
| T-24 | 拒绝服务 | 服务 | 大文件/大查询拖垮 | 超大上传、超深分页、复杂过滤 | 可用性下降 | 大小限制、分页上限、超时、限流、上传类型限制 | `test_file_upload_security.py` + 压测 |

## 3. 重点威胁分析

### 3.1 跨租户读写（T-01/T-02/T-03）

这是 v0.1.0 的一票否决项。三层防线缺一不可：

1. **路由层**：所有受保护路由依赖 `require_tenant`，无上下文直接 403。
2. **Service 层**：按 ID 查询必须同时带 `tenant_id`；项目资源再带项目成员校验。
3. **数据库层**：RLS FORCE + 四策略；`app_runtime` 无 BYPASSRLS。

攻击者可能尝试：

- 在 JSON body 中塞 `tenant_id`：服务端忽略，强制用上下文值。
- 修改 JWT 的 `tenant_id`：签名校验失败。
- 用另一个租户的 UUID：应用层 404，数据库层零行。
- 直接连数据库：需要 `app_runtime` 凭据；即使拿到，也必须显式 `set_config` 才能看到数据，且无法越过 RLS 写其他租户。

残余风险：应用若提供"按 ID 全表搜索"接口会扩大枚举面；v0.1.0 不提供全局搜索。

### 3.2 连接池串租（T-08）

连接池是"应用层看起来正确、运行时偶发泄漏"的典型来源。缓解组合：

- `set_config(..., true)` 是事务级，提交/回滚自动恢复。
- 连接归还时 `rollback()` + `RESET ALL`。
- 取出连接时断言 `current_setting('app.tenant_id', true)` 为空；不为空则丢弃连接并告警。
- 禁止在连接级别使用 `SET`（非 LOCAL）设置租户。
- 并发测试必须包含"租户 A 请求结束后立即复用连接到租户 B"的用例。

### 3.3 RLS 绕过与超级用户误用（T-09/T-10）

常见错误：

| 错误 | 后果 | 防护 |
| --- | --- | --- |
| 应用连接使用表 owner | FORCE 前可绕过 RLS | `app_runtime` 非 owner |
| 应用连接使用超级用户 | 完全绕过 | 角色属性检查 + 启动断言 |
| 迁移连接被应用复用 | 可 DDL/绕过 | 独立 secret + 网络策略 + 启动断言 |
| `SECURITY DEFINER` 函数 | 以定义者身份绕过 | 除策略辅助函数外禁用；新增需评审 |
| 视图未设置 `security_invoker` | 视图 owner 权限读取 | v0.1.0 不使用视图；如用须 `security_invoker=true` |

### 3.4 文件链路（T-11/T-12）

文件是唯一"数据库之外"的数据面。v0.1.0 采用本地存储，必须：

1. 存储键由服务端生成，不使用原始文件名。
2. 上传先写临时文件，校验魔数与大小后再原子移动。
3. 下载先授权后读字节；路径 `resolve()` 后确认在根目录内。
4. 不把上传目录交给 Nginx 静态托管。
5. 只允许白名单类型（PDF、图片、Office、文本、压缩包需评审），可执行文件拒绝。
6. 元数据与字节一致性由 `sha256` 校验；失败文件标记 `quarantined`。

### 3.5 审计与备份（T-13/T-20/T-21）

审计和备份是"事后追责"与"灾难恢复"的最后资产。审计表仅 INSERT/SELECT，触发器拒绝 UPDATE/DELETE/TRUNCATE；备份加密且权限 0600；恢复只允许新库，恢复后先验证再切换。任何"临时关闭审计触发器"的操作必须审批并记录。

### 3.6 刷新令牌、轮换与复用检测（T-05/T-06/T-18）

v0.1.0 的会话链路已从"共享 jti、刷新不轮换"改为"轮换 + 家族撤销"：

1. **Cookie 窃取**：刷新令牌只写入 `HttpOnly`、`Secure`（非 local/test/dev）、`SameSite=Strict`、路径 `/api/v1/auth` 的 Cookie；JavaScript 不可读。access token 仅保存在前端内存，不落 `localStorage`/`sessionStorage`。
2. **CSRF**：`SameSite=Strict` 阻止第三方站点发起携带刷新 Cookie 的请求；Cookie 路径限定在认证端点，业务路径不会收到该 Cookie。未实现自定义 CSRF 头或 Origin 白名单校验，浏览器级 CSRF 用例未执行。
3. **XSS**：即使发生 XSS，攻击脚本无法读取刷新令牌；可窃取的内存 access token 最长 15 分钟。刷新令牌不复用于业务请求，降低被日志/代理截获的面。
4. **重放**：每次刷新轮换令牌并撤销被消费的会话行；旧令牌再次出现即判定复用，撤销同一 `family_id` 下全部未撤销会话，写审计 `auth.refresh_reuse_detected`（`metadata.revoked_sessions`），返回 401 `refresh_reuse`。
5. **残余窗口**：轮换或家族撤销不会追溯作废已签发的 access token；该 token 仍可用至 `exp`（≤15 分钟）。这是已记录的限制，需通过短 TTL 与高风险操作二次校验缓解。

2026-12-12 的 Cookie E2E 实际观测：注册响应通过 Cookie jar 写入 `#HttpOnly_xiangmu_refresh`；刷新一次成功；重放旧 Cookie 返回 401 `{"code":"refresh_reuse"}`，随后新链也因家族撤销而失效。

## 4. 威胁与测试映射汇总

| 测试文件 | 覆盖威胁 |
| --- | --- |
| `tests/security/test_tenant_isolation_api.py` | T-01、T-02、T-03、T-04 |
| `tests/security/test_project_scope.py` | T-04、T-14 |
| `tests/security/test_rbac.py` | T-03、T-14 |
| `tests/security/test_session_revocation.py` | T-05、T-06 |
| `tests/security/test_login_throttle.py` | T-07 |
| `tests/security/test_pool_reset.py` | T-08 |
| `tests/security/test_rls_direct_db.py` | T-09、T-10 |
| `tests/security/test_file_upload_security.py` | T-11、T-12、T-24 |
| `tests/security/test_file_authz.py` | T-01、T-11 |
| `tests/security/test_audit_immutability.py` | T-13 |
| `tests/security/test_http_hardening.py` | T-16、T-17、T-18、T-19 |
| `tests/ops/test_secrets.py` | T-15、T-20 |
| `tests/ops/test_backup.py` | T-20 |
| `tests/ops/test_restore.py` | T-21 |
| `.github/workflows/security.yml` | T-15、T-23 |

## 5. 安全假设

1. 生产环境 TLS 终止于 Nginx 或上游负载均衡，HTTP 强制跳转 HTTPS。
2. 数据库不暴露公网；应用与数据库之间网络受控。
3. `app_runtime`、`migration_owner`、`backup_operator` 凭据由不同 secret 管理，不共享。
4. 服务器时间同步；JWT `exp`、审计时间、限流窗口依赖时钟。
5. 文件存储目录权限仅应用用户可读写，备份账号可读。
6. 运维人员可信但操作需双人复核；平台管理员不默认拥有租户业务数据访问权。
7. 依赖源使用官方索引；锁文件与哈希校验启用。

## 6. 残余风险登记

| ID | 残余风险 | 接受条件 | 后续动作 |
| --- | --- | --- | --- |
| RR-01 | v0.1.0 无 MFA | 私有化首期客户接受 | v0.3 评估 TOTP |
| RR-02 | 无 WAF/IPS | 依赖 Nginx 限流与网络边界 | 生产部署评估 |
| RR-03 | 本地文件存储无对象级加密 | 依赖磁盘加密与目录权限 | v0.3 引入 S3 时评估 SSE |
| RR-04 | 无集中日志与 SIEM | 单机日志轮转 | v0.9 可观测建设 |
| RR-05 | 备份加密密钥与备份同机 | 首期私有化部署约束 | 密钥分离与托管评估 |
| RR-06 | 无自动依赖更新 | 发布前扫描 | 建立月度升级窗口 |
| RR-07 | 轮换/家族撤销后 access token 仍存活至 `exp`（≤15 分钟） | 短 TTL + 高风险操作二次校验 | v0.2 评估 token 版本号或会话黑名单 |

## 7. 评审与更新

1. 本模型在每个版本设计门禁前复核一次；新增外部接口、文件类型、导出能力、异步任务时必须更新。
2. 新增威胁必须分配 ID、验证方式与责任；无验证方式的缓解视为未完成。
3. 威胁模型不替代渗透测试；v0.1.0 发布前至少完成一次自动化安全用例与一次人工配置核查。
4. 所有"已缓解"结论必须链接到测试证据；未执行时保持"未验证"。
