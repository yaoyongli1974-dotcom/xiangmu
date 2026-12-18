# v0.10.0 RLS 运行时证据

- 运行角色：`app_runtime`（`rolsuper=f`, `rolbypassrls=f`，非表所有者）
- 测试：`backend/tests/security/test_v010_rls_runtime_evidence.py`（真实 PostgreSQL 17，`TEST_PG_PORT=55440`）
- 覆盖 55 张 v0.10.0 新表（`V010_TABLES` 列表）+ 追加表 + 业务表授权边界。

## 1. 元数据证据（真实 SQL）
```sql
-- 角色属性
SELECT rolname, rolsuper, rolbypassrls FROM pg_roles
 WHERE rolname IN ('app_runtime','migration_owner','restore_operator','backup_operator');
-- -> app_runtime | f | f
-- -> migration_owner | f | f
-- -> restore_operator | f | f
-- -> backup_operator | f | t

-- 全库 RLS
SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE n.nspname='public' AND c.relkind='r' AND c.relrowsecurity AND c.relforcerowsecurity;
-- -> 108 (共 112 张普通表；alembic_version 等非租户表除外)

SELECT count(*) FROM pg_policies WHERE schemaname='public' AND policyname LIKE 'p_%_tenant_isolation';
-- -> 108
```
测试断言：V010_TABLES 55 张表全部 `relrowsecurity=true AND relforcerowsecurity=true` 且存在 `p_<table>_tenant_isolation` 策略（`test_v010_rls_metadata`）。

## 2. 运行时行为证据（app_runtime 连接执行）
| 检查 | 断言 | 结果 |
| --- | --- | --- |
| 无租户上下文（`app.tenant_id=''`）读取 55 张新表 | 每表 `count(*)=0` | PASS |
| 无上下文写入 `business_partners` | DBAPIError（RLS WITH CHECK 拒绝） | PASS |
| 租户 A 上下文读取 `business_partners` | 仅见 A 行（1 条），不可见 B | PASS |
| 租户 A 上下文插入 tenant_id=B 行 | DBAPIError（RLS 拒绝跨租户写） | PASS |
| 更新 `business_partners.tenant_id = B` | DBAPIError（`forbid_tenant_id_change` 触发器拒绝） | PASS |
| 追加表（`project_budget_approvals`, `cost_commitment_history`, `cost_entries`, `material_stock_transactions`）DELETE | DBAPIError（无 DELETE 权限） | PASS |
| 可变业务表（`business_partners`, `purchase_orders`, `supplier_payments`, `material_stock_balances`）DELETE | DBAPIError（无 DELETE 授权） | PASS |
| 55 张新表 TRUNCATE | ProgrammingError（无 TRUNCATE 权限） | PASS |
| 连接池复用（pool_size=1）：设置租户 A 事务提交归还连接，再次借出无上下文 | `count(*)=0`（reset hook `RESET ALL` 生效） | PASS |

实际执行输出：`4 passed in 1.61s`（`tests/security/test_v010_rls_runtime_evidence.py`）。

## 3. 授权语句（迁移 0019/0020）
- 可变业务表：`GRANT SELECT, INSERT, UPDATE ON <table> TO app_runtime; REVOKE DELETE, TRUNCATE ON <table> FROM app_runtime;`
- 追加表：`GRANT SELECT, INSERT ON <table> TO app_runtime; REVOKE UPDATE, DELETE, TRUNCATE ON <table> FROM app_runtime; REVOKE UPDATE, DELETE, TRUNCATE ON <table> FROM restore_operator;`
- 备份角色：`GRANT SELECT ON <table> TO backup_operator;`
- 策略：`CREATE POLICY p_<table>_tenant_isolation ON <table> USING (tenant_id = app_current_tenant()) WITH CHECK (tenant_id = app_current_tenant())` + `ENABLE/FORCE ROW LEVEL SECURITY` + `trg_<table>_tenant_immutable`。

## 4. 结论
新表的租户隔离、跨租户写/改拒绝、历史不可删、TRUNCATE 拒绝、连接池上下文复位均在非超级/非 owner/非 BYPASSRLS 的真实 `app_runtime` 角色下由 SQL 执行验证通过。
