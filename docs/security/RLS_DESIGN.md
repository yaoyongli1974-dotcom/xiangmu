# RLS 设计
> 状态：as-built（按仓库已实现结构校准） | 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[租户隔离](./TENANT_ISOLATION.md)、[RBAC](./RBAC.md)、[迁移政策](../database/MIGRATION_POLICY.md)、[多租户与授权](../architecture/TENANCY_AND_AUTHORIZATION.md)

## 1. 设计目标

PostgreSQL 行级安全（RLS）是租户隔离的第二道防线。即使应用层漏写 `WHERE tenant_id = ...`，数据库也不得返回或写入他租户数据。v0.1.0 固定：

- schema：`public`，共享 schema。
- 租户表：必须有 `tenant_id uuid NOT NULL`，启用 `ENABLE` 与 `FORCE ROW LEVEL SECURITY`。
- 策略模型：9 张表共 11 条策略。8 张带 `tenant_id` 的业务表各一条 `p_<table>_tenant_isolation` FOR ALL 策略，`USING` 与 `WITH CHECK` 均基于 `app_current_tenant()`；`tenants` 一条 bootstrap 隔离策略；`tenant_memberships` 与 `sessions` 各多一条受控自助策略，见第 3.2 节。
- 应用角色：`app_runtime`，`NOSUPERUSER NOBYPASSRLS`，不是表 owner，只有 DML 权限。
- 上下文：每事务 `set_config('app.tenant_id', $1, true)` 与 `set_config('app.user_id', $1, true)`。
- 失败即拒绝：上下文缺失、为空时策略求值为 false，不返回行、不允许写入；非法 UUID 在 `::uuid` 转换处报错，事务失败，不返回他租户数据。

## 2. 角色与权限边界

| 角色 | 登录 | 超级用户 | BYPASSRLS | 表 owner | 权限 |
| --- | --- | --- | --- | --- | --- |
| `migration_owner` | 是 | 否 | 否 | 是 | DDL、迁移、受控 seed；受 FORCE RLS 约束 |
| `app_runtime` | 是 | 否 | 否 | 否 | 全表 SELECT/INSERT/UPDATE/DELETE（RLS 限制范围）；审计仅 SELECT/INSERT |
| `backup_operator` | 是 | 否 | 是 | 否 | 仅 `pg_dump` 所需读；无 DDL/DML 写 |
| `restore_operator` | 是 | 否 | 否 | 否 | 仅恢复到新库；不接生产流量 |

`migration_owner` 是表 owner，但 `FORCE RLS` 使其同样受策略约束。迁移中的 seed 必须逐租户设置 `app.tenant_id`，不得依赖 owner 身份绕过。DDL 不受 RLS 影响，因此建表、加列、建策略可正常执行。

`app_runtime` 在表级拥有全表 DML 授权（含 DELETE），实际删除范围由 RLS 限定在当前租户。业务删除仍按约定使用软删除（UPDATE `deleted_at`）；物理 DELETE 仅用于关联关系解绑。审计表在权限层被撤销 UPDATE/DELETE/TRUNCATE，仅保留 SELECT/INSERT。

## 3. 表分类

### 3.1 启用 RLS 的业务租户表（8 张）

迁移 `0003_rls_policies_and_triggers` 对下列 8 张带 `tenant_id` 的业务表启用 `ENABLE` + `FORCE ROW LEVEL SECURITY`，每张表一条 `p_<table>_tenant_isolation` FOR ALL 策略：

| 表 | 说明 | 策略名 |
| --- | --- | --- |
| `tenant_memberships` | 用户-租户成员关系 | `p_tenant_memberships_tenant_isolation` |
| `sessions` | 登录会话；租户切换时重指向目标租户 | `p_sessions_tenant_isolation` |
| `organizations` | 组织树 | `p_organizations_tenant_isolation` |
| `projects` | 项目 | `p_projects_tenant_isolation` |
| `project_memberships` | 项目成员 | `p_project_memberships_tenant_isolation` |
| `roles` | 租户/项目角色 | `p_roles_tenant_isolation` |
| `audit_events` | 审计（append-only） | `p_audit_events_tenant_isolation` |
| `file_objects` | 文件元数据 | `p_file_objects_tenant_isolation` |

另有 `tenants`、`tenant_memberships`、`sessions` 三条 bootstrap 策略，见 3.2。`tenants` 同样启用 `ENABLE` + `FORCE`，因此实际启用 RLS 的表为 9 张；`role_permissions`、`membership_roles` 等关联表通过角色/成员的外键与 Service 层校验约束，不单独承载 `tenant_id`，也不启用 RLS。

### 3.2 Bootstrap 策略（受控例外）

| 策略 | 表 | 命令 | 作用 |
| --- | --- | --- | --- |
| `p_tenants_tenant_isolation` | `tenants` | ALL | `id = app_current_tenant()`，或 `id IN (SELECT app_user_tenant_ids(app.user_id))`；`WITH CHECK` 仅允许当前租户 |
| `p_tenant_memberships_self_lookup` | `tenant_memberships` | SELECT | `user_id = app.user_id`，用于登录后租户选择器读取本人成员关系 |
| `p_sessions_self_manage` | `sessions` | ALL | `USING/WITH CHECK user_id = app.user_id`，用于租户切换时就地重指向本人会话 |

`app_user_tenant_ids(uuid)` 是 `SECURITY DEFINER` 函数，只返回指定用户的 active 租户 ID 集合，定义者以受控方式读取 `tenant_memberships`。它只被 `p_tenants_tenant_isolation` 使用，不提供跨租户业务数据读取。

`sessions` 被排除在 `tenant_id` 不可变触发器之外：显式租户切换需要在成员校验通过后，把本人会话行从当前租户重指向目标租户。`p_sessions_self_manage` 将可写范围严格限制在 `user_id = app.user_id`。

### 3.3 不启用 RLS 的全局表

| 表 | 原因 | 补偿控制 |
| --- | --- | --- |
| `users` | 全局身份，登录时尚无租户上下文 | 仅认证服务读取；接口不暴露用户目录 |
| `permissions` | 全局权限目录，只读 | `app_runtime` 仅 SELECT |
| `alembic_version` | 迁移版本 | readiness 读取 |

> 全局表不因"没有 tenant_id"而免于授权：它们必须在 Service 层强制用户/平台边界，且不提供跨租户列表接口。

## 4. 策略模板

### 4.1 上下文读取函数

直接 `current_setting(...)::uuid` 在值为非法字符串时会抛错。实际迁移 `0003` 使用 `public.app_current_tenant()`，以 `nullif(..., '')::uuid` 处理空串；缺失或空串得到 NULL，比较结果为 false；非法 UUID 在 `::uuid` 转换处报错。

```sql
CREATE OR REPLACE FUNCTION app_current_tenant() RETURNS uuid
LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('app.tenant_id', true), '')::uuid
$$;
```

策略文本统一写成：

```sql
tenant_id = app_current_tenant()
```

上下文缺失时 NULL 比较为 false；非法 UUID 在 `::uuid` 转换处报错，而不是返回他租户数据。应用侧在绑定上下文前已做 UUID 校验。

### 4.2 单策略模板（以 `projects` 为例）

```sql
ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE projects FORCE ROW LEVEL SECURITY;

CREATE POLICY p_projects_tenant_isolation ON projects
    FOR ALL
    USING (tenant_id = app_current_tenant())
    WITH CHECK (tenant_id = app_current_tenant());
```

一条 FOR ALL 策略同时覆盖 SELECT/INSERT/UPDATE/DELETE：读取只返回当前租户行，写入与更新必须满足当前租户，删除同样只作用于当前租户行。策略不写 `TO app_runtime`，默认作用于 PUBLIC，从而同时约束 `migration_owner`（FORCE）与未来角色。实际可用性由表级 GRANT 进一步限制。

### 4.3 应用到全部租户表

对第 3.1 节 8 张带 `tenant_id` 的表逐一执行同一模板，仅替换表名；`tenants` 使用第 3.2 节的隔离策略。策略名称、命令、表达式必须一致，便于 `pg_policies` 自动校验。

| 表 | 策略名 | 命令 |
| --- | --- | --- |
| `tenant_memberships` | `p_tenant_memberships_tenant_isolation` | FOR ALL |
| `sessions` | `p_sessions_tenant_isolation` | FOR ALL |
| `organizations` | `p_organizations_tenant_isolation` | FOR ALL |
| `projects` | `p_projects_tenant_isolation` | FOR ALL |
| `project_memberships` | `p_project_memberships_tenant_isolation` | FOR ALL |
| `roles` | `p_roles_tenant_isolation` | FOR ALL |
| `audit_events` | `p_audit_events_tenant_isolation` | FOR ALL |
| `file_objects` | `p_file_objects_tenant_isolation` | FOR ALL |

`audit_events` 的写保护不依赖独立 UPDATE/DELETE 策略，而由 `0004_audit_append_only` 的权限撤销与 `trg_audit_append_only` 触发器实现；`sessions` 另有一条 `p_sessions_self_manage`，只允许本人会话行在租户切换时被重指向。

## 5. tenant_id 不可变

仅靠 RLS 的 WITH CHECK 只能保证"更新后仍属当前租户"，不能阻止把行从租户 A 改到租户 B（若攻击者能把上下文设为 B）。因此增加触发器，任何 `tenant_id` 变更一律拒绝。

```sql
CREATE OR REPLACE FUNCTION public.forbid_tenant_id_change()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id THEN
        RAISE EXCEPTION 'tenant_id is immutable'
            USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.forbid_tenant_id_change() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.forbid_tenant_id_change() TO app_runtime, migration_owner;

-- 对 7 张带 tenant_id 的表逐一创建（sessions 与 tenants 除外）
CREATE TRIGGER trg_projects_tenant_immutable
    BEFORE UPDATE ON projects
    FOR EACH ROW
    EXECUTE FUNCTION public.forbid_tenant_id_change();
```

例外：`sessions` 不创建该触发器。租户切换需要在成员校验通过后，把本人会话行从当前租户重指向目标租户；`p_sessions_self_manage` 将范围限制为 `user_id = app.user_id`。其余业务表仍禁止改写 `tenant_id`；若业务需要"迁移数据到另一租户"，必须走受控运维流程（备份、审批、专用脚本、审计），不得由应用角色直接 UPDATE。

## 6. 审计 append-only

审计表除 RLS 外，再加数据库权限与触发器两层：

```sql
-- 权限层：只给插入与查询
GRANT SELECT, INSERT ON audit_events TO app_runtime;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM app_runtime;

-- 触发器层：即使误授权也拒绝
CREATE OR REPLACE FUNCTION public.forbid_audit_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only'
        USING ERRCODE = '42501';
END;
$$;

CREATE TRIGGER trg_audit_append_only
    BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW
    EXECUTE FUNCTION public.forbid_audit_mutation();
```

实际迁移 `0004_audit_append_only` 只创建一个 `BEFORE UPDATE OR DELETE` 触发器；TRUNCATE 由 `REVOKE UPDATE, DELETE, TRUNCATE` 拒绝。`migration_owner` 也受 FORCE RLS 与触发器约束。审计保留期清理若需删除，必须由受控运维角色在审批后临时禁用触发器并记录操作；v0.1.0 不提供自动清理。

## 7. 授权

截至 head `0007_session_rotation`，实际授权如下（来自迁移 `0001`、`0003`、`0004`）：

```sql
-- schema（0001）
GRANT USAGE ON SCHEMA public TO app_runtime, backup_operator, restore_operator;
GRANT USAGE, CREATE ON SCHEMA public TO migration_owner;

-- 运行时角色（0003）：全表 DML，具体可用性由 RLS 策略限制
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_runtime;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_runtime;

-- 审计 append-only（0004）：撤销写权限，仅保留读与插入
REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM app_runtime;
GRANT SELECT, INSERT ON audit_events TO app_runtime;

-- 备份与恢复角色
GRANT SELECT ON ALL TABLES IN SCHEMA public TO backup_operator;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO restore_operator;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO restore_operator;
```

说明：`app_runtime` 的表级授权较宽（全表 DML），真正的租户边界由 RLS 策略保证；业务删除仍按软删除约定，物理 DELETE 只用于关联关系解绑。审计表的 UPDATE/DELETE/TRUNCATE 已在权限层撤销，并由 `trg_audit_append_only` 兜底。`users` 的读取范围由认证服务控制，接口不得输出全量用户。四个集群角色由 `deploy/postgres/init/00_roles.sh` 预置；`0001_extensions_and_roles` 只断言角色存在且属性正确，并执行上述 schema/数据库授权，不在迁移中 `CREATE ROLE` 或 `ALTER ROLE`。

## 8. 迁移中的策略管理

1. 表在 `0002_core_tables` 创建，RLS 在 `0003_rls_policies_and_triggers` 统一 `ENABLE`/`FORCE` 并创建策略；新增表必须在同一迁移内补齐 RLS，不允许"先建表、后续补丁补 RLS"。
2. `downgrade()` 删除表即可连带删除策略；若只删策略，必须显式 `DROP POLICY`。
3. 迁移以 `migration_owner` 执行由部署脚本与 CI 保证；当前迁移脚本未内置 `current_user` 断言，`0001` 通过角色属性断言防止运行角色配置漂移。
4. 禁止在迁移中 `ALTER TABLE ... DISABLE ROW LEVEL SECURITY`；如确需维护窗口，必须单独审批并记录，迁移结束前恢复。
5. seed 逐租户执行：
   ```sql
   SELECT set_config('app.tenant_id', :tenant_id, true);
   INSERT INTO roles (...) VALUES (...) ON CONFLICT (tenant_id, code) DO NOTHING;
   ```
6. `0007_session_rotation` 是当前 head，只增加 `sessions.family_id`、`sessions.remember`、回填与 `ix_sessions_family_id`；权限目录与内置角色由 `0006_seed_permissions_roles` 负责，角色本身由 `deploy/postgres/init/00_roles.sh` 预置。任何新表必须在 CI 的 RLS 清单中登记。

## 9. 连接池复位

事务级 `set_config(..., true)` 会在 COMMIT/ROLLBACK 时自动恢复。仍增加连接归还时的显式清理，防止驱动或异常路径残留。

```python
# app/core/db.py（实际实现）
@event.listens_for(engine, "checkin")
def _reset_on_checkin(dbapi_connection, _connection_record):
    try:
        dbapi_connection.rollback()
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("RESET ALL")
        finally:
            cursor.close()
        dbapi_connection.commit()
    except Exception:  # pragma: no cover - defensive, connection is discarded
        logger.exception("failed to reset connection on checkin")
```

`get_session()` 在请求开始时立即 `session.begin()`，确保 `set_config(..., is_local=true)` 在活动事务内执行；请求结束 `session.close()` 触发 `checkin`，以 rollback + `RESET ALL` 清理 GUC。v0.1.0 未额外安装 `checkout` 断言，连接复用安全由 `checkin` 清理与事务级 `SET LOCAL` 共同保证。

## 10. 验证策略存在

### 10.1 策略总数与强制标志

在 compose prod-like 栈上以迁移角色执行：

```sql
SELECT tablename, policyname, cmd
FROM pg_policies
WHERE schemaname = 'public'
ORDER BY tablename, policyname;
```

2026-12-12 观测：**11 行策略，覆盖 9 张表**。

| 策略 | 表 | 命令 |
| --- | --- | --- |
| `p_tenant_memberships_tenant_isolation` | `tenant_memberships` | ALL |
| `p_tenant_memberships_self_lookup` | `tenant_memberships` | SELECT |
| `p_sessions_tenant_isolation` | `sessions` | ALL |
| `p_sessions_self_manage` | `sessions` | ALL |
| `p_organizations_tenant_isolation` | `organizations` | ALL |
| `p_projects_tenant_isolation` | `projects` | ALL |
| `p_project_memberships_tenant_isolation` | `project_memberships` | ALL |
| `p_roles_tenant_isolation` | `roles` | ALL |
| `p_audit_events_tenant_isolation` | `audit_events` | ALL |
| `p_file_objects_tenant_isolation` | `file_objects` | ALL |
| `p_tenants_tenant_isolation` | `tenants` | ALL |

即：8 张带 `tenant_id` 的租户表各有 1 条 `p_<table>_tenant_isolation`；`tenants` 有 1 条 bootstrap 隔离；`tenant_memberships` 与 `sessions` 各多 1 条自助策略。合计 9 张表、11 条策略，其中 3 条为 bootstrap 策略。

强制标志查询：

```sql
SELECT c.relname,
       c.relrowsecurity AS rls_enabled,
       c.relforcerowsecurity AS rls_forced
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relname IN (
    'tenant_memberships','sessions','organizations','projects',
    'project_memberships','roles','audit_events','file_objects','tenants'
  )
ORDER BY c.relname;
```

观测：上述 9 张表 `rls_enabled = true`、`rls_forced = true`。

### 10.2 命令覆盖

```sql
SELECT p.polrelid::regclass AS table_name,
       p.polcmd,
       p.polname,
       pg_get_expr(p.polqual, p.polrelid) AS using_expr,
       pg_get_expr(p.polwithcheck, p.polrelid) AS check_expr
FROM pg_policy p
JOIN pg_class c ON c.oid = p.polrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
ORDER BY 1, 2;
```

`polcmd` 取值：`*`=ALL、`r`=SELECT、`a`=INSERT、`w`=UPDATE、`d`=DELETE。实际 8 条隔离策略与 `p_tenants_tenant_isolation`、`p_sessions_self_manage` 均为 `*`；`p_tenant_memberships_self_lookup` 为 `r`。

### 10.3 角色属性

```sql
SELECT rolname, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole
FROM pg_roles
WHERE rolname IN ('migration_owner','app_runtime','backup_operator','restore_operator');
```

期望：`app_runtime` 的 `rolsuper=false`、`rolbypassrls=false`；`migration_owner` 同样；`backup_operator` 允许 `rolbypassrls=true`；`restore_operator` 允许 `rolcreatedb=true`。

2026-12-12 在 compose prod-like 栈上以 `app_runtime` 直连观测：`current_user=app_runtime`，`rolsuper=false`，`rolbypassrls=false`；无 `app.tenant_id` 时 `tenants` 返回 0 行，伪造租户 UUID 时 `tenants`/`projects` 均为 0 行，设置为租户 A 时 `projects` 返回 1 行。证据见 [TENANT_ISOLATION](./TENANT_ISOLATION.md) 第 9.1 节。

## 11. 失败即拒绝的行为矩阵

| 情况 | SELECT | INSERT | UPDATE | DELETE |
| --- | --- | --- | --- | --- |
| 未设置 `app.tenant_id` | 零行 | WITH CHECK 失败 | 零行 | 零行 |
| 设置为空串 | 零行 | 失败 | 零行 | 零行 |
| 设置为非法 UUID | 查询报错（`::uuid` 转换失败） | 失败 | 失败 | 失败 |
| 设置为租户 A，读 A 行 | 返回 | 允许 | 允许 | 允许（仅本租户行；审计表与 TRUNCATE 拒绝） |
| 设置为租户 A，读 B 行 | 零行 | 失败 | 零行 | 零行 |
| 无表级 SELECT 权限 | 权限错误 | 权限错误 | 权限错误 | 权限错误 |

> 注意：RLS 不替代表级 GRANT。`app_runtime` 不应拥有 schema 的 CREATE 权限，也不应是任何表的 owner。

## 12. 测试与证据

| 测试 | 内容 | 证据 |
| --- | --- | --- |
| `tests/db/test_rls_migrations.py::test_every_tenant_table_has_forced_rls_and_policy` | 第 10.1 节 RLS 强制标志与隔离策略 | pytest 日志 |
| `tests/db/test_rls_migrations.py::test_tenants_and_membership_bootstrap_policies` | `tenants` 与成员自助 bootstrap 策略 | pytest 日志 |
| `tests/security/test_rls_runtime_role.py::test_runtime_role_is_not_superuser_or_bypassrls` | 直连 `app_runtime`，`rolsuper=false`、`rolbypassrls=false` | pytest 日志 |
| `tests/security/test_rls_isolation.py` | 跨租户读隔离与租户列表限制 | pytest 日志 |
| `tests/security/test_rls_write_policy.py::test_tenant_id_is_immutable` | 触发器拒绝改写 | pytest 日志 |
| `tests/security/test_rls_runtime_role.py::test_runtime_role_cannot_update_or_delete_audit` | 权限与触发器双拒 | pytest 日志 |
| `tests/security/test_rls_connection_pool.py::test_pool_reuse_never_leaks_tenant_context` | 归还连接后无残留 | pytest 日志 |
| `tests/security/test_rls_missing_context.py` | 无上下文/空串/非法 UUID 零行或拒绝 | pytest 日志 |

## 13. 已知限制与后续

1. RLS 不防 SQL 注入；参数化查询与最小权限仍是前提。
2. 表 owner 可 `ALTER TABLE ... NO FORCE`；迁移角色凭据必须严格管控，生产不用于应用。
3. `SECURITY DEFINER` 函数会绕过 RLS（以定义者身份）。v0.1.0 仅存在 `app_user_tenant_ids(uuid)`，只返回指定用户的 active 租户 ID，供 `p_tenants_tenant_isolation` 在登录后租户选择时使用；它不返回业务行。未来新增 SECURITY DEFINER 函数须单独评审。
4. 逻辑备份需 `BYPASSRLS` 或 owner 权限，见 [BACKUP_RESTORE](../operations/BACKUP_RESTORE.md)；物理备份不受 RLS 影响。
5. 分区表、物化视图、外部表未在 v0.1.0 使用；引入时必须逐项验证 RLS 继承行为。

## 更新记录

- 2026-12-12: 按真实测试与演练结果回填。
- 2026-12-13: 校准 head 职责、角色初始化方式与 RLS 表/策略计数，明确 0007 只负责会话轮换。
