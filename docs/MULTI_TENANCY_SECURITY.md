# 多租户安全 (MULTI_TENANCY_SECURITY) — v0.2.0

> 本文档与实现一致。安全基线沿用 v0.1.0（`docs/security/TENANT_ISOLATION.md`、`docs/security/THREAT_MODEL.md`），
> 本版在全部新增业务域上落实并补充了 v0.2.0 专项攻击测试。

---

## 一、安全分层模型

| 层 | 机制 | 实现 |
|----|------|------|
| 传输 | HTTPS | 生产反代 TLS（本仓库测试环境 HTTP） |
| 认证 | JWT Bearer | `app/core/tenant_dependencies.py::get_principal` |
| 租户隔离 | PostgreSQL RLS + FORCE | 19 张租户表全部 FORCE ROW LEVEL SECURITY |
| 租户上下文 | `set_config('app.tenant_id',...)` | `bind_tenant_tx`，事务级，连接池 `RESET ALL` |
| 授权 | RBAC 权限码 | `tenant_access(permission)` 依赖，服务端强制 |
| 审计 | append-only | `audit_events`（只读/插入，禁止更新删除） |

---

## 二、租户上下文与 RLS

- 每个请求绑定当前租户：`bind_tenant_tx(session, tenant_id, user_id[, membership_id])` 执行
  `set_config('app.tenant_id', ...)`, `set_config('app.user_id', ...)`（事务级）。
- 所有租户表强制 RLS，策略 `p_{table}_tenant_isolation`：
  `USING (tenant_id = app_current_tenant()) WITH CHECK (tenant_id = app_current_tenant())`。
  → 查询只见本租户行；跨租户写入被 `WITH CHECK` 拒绝。
- `forbid_tenant_id_change()` / `trg_{table}_tenant_immutable`：租户字段写入后不可改，防越权转移行。
- `app_runtime` 非 owner 角色运行，无 `BYPASSRLS`，无法绕过 RLS。
- 连接归还时 `RESET ALL` 清除租户配置，防止连接复用泄漏（`test_rls_connection_pool`）。

---

## 三、身份与授权

- **JWT**：登录签发，Bearer 解码得 `Principal{user_id, tenant_id, membership_id, jti, email, full_name, permissions, roles}`。
- **RBAC**：`load_permissions` 联合 `Permission↔RolePermission↔Role↔MembershipRole`
  （成员级 + 项目成员级），在服务端实时装载，不用缓存旧权限。
- **项目级授权**：`project_participants.role` 标识项目角色（负责人/技术/施工/安全/质量/资料/普通/只读），
  但**不替代系统级 RBAC**；系统权限（`project.task.manage` 等）决定可执行动作。项目权限不得超过租户权限。
- 移除参与人即删除对应 `ProjectMembership` → 下一请求该项目访问即时失效。

---

## 四、v0.2.0 新增权限码（12 个）

`organization.member.read/manage`、`organization.position.manage`、`project.milestone.manage`、
`project.lifecycle.manage`、`project.participant.read/manage`、`project.task.read/manage`、
`project.issue.read/manage`、`workbench.read`。角色矩阵见 `docs/RBAC_MATRIX.md`。

---

## 五、攻击面与测试（`tests/security/`、`tests/db/`）

| # | 攻击 | 防护 | 测试 |
|---|------|------|------|
| 1 | 篡改 project_id 越权 | RLS 行不可见 → 404 | `test_v020_cross_tenant.py` |
| 2 | 篡改 task_id 越权读取 | RLS → 404 | 同上 |
| 3 | 篡改 issue_id 越权更新 | RLS → 404 | 同上 |
| 4 | 跨租户建外键关联 | RLS `WITH CHECK` 拒绝 → DB 异常 | `test_v020_constraints.py` |
| 5 | 普通成员访问企业管理接口 | RBAC → 403 | `test_v020_cross_tenant.py` |
| 6 | 项目成员访问其他项目 | RLS + 授权 → 404 | 同上 |
| 7 | 已移除成员继续访问 | 参与人/成员即时撤销 → 无权限/404 | 同上 |
| 8 | 归档项目被普通修改 | 生命周期终态 + RBAC | 同上 |
| 9 | 并发状态更新非法状态 | 领域服务事务内读-判-写 | `test_v020_constraints.py` |
| 10 | 批量操作绕过授权 | 列表端点按租户 RLS 过滤，无批量特权接口 | 同上 |
| - | 缺少租户上下文 | RLS 拒绝（无策略行可见） | `test_rls_missing_context.py` |
| - | RLS 写策略绕过 | `WITH CHECK` 拒跨租户写 | `test_rls_write_policy.py` |
| - | 连接池上下文泄漏 | `RESET ALL` | `test_rls_connection_pool.py` |

---

## 六、敏感信息

- 审计日志禁止记录：密码、完整 Token、Cookie、刷新令牌等认证敏感数据（`test_v020_constraints` 扫描 `metadata::text` 验证）。
- 错误响应不泄露跨租户对象名称（404 防枚举）。

---

## 七、结论

v0.2.0 全部 10 项攻击测试 + RLS 专项测试通过；P0 跨租户数据泄露 = 0。
