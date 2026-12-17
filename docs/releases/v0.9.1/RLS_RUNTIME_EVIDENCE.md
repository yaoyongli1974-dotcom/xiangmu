# v0.9.1 RLS 运行时验证证据（真实 PostgreSQL + 应用运行角色）

- 生成方式：本报告由 `docs/releases/v0.9.1/evidence/rls-runtime-evidence.json` 渲染，该 JSON 由 `backend/tests/security/test_v091_rls_runtime_evidence.py` 在执行时逐条写入。
- 复现命令：`cd backend && pytest -q tests/security/test_v091_rls_runtime_evidence.py` → `python3 scripts/security/render_rls_evidence.py`（CI 的 `test-security-rls` job 执行同一测试）。
- 生成时间：2026-12-17 05:29:14Z（UTC）
- 证据条目：98 条，其中 FAIL 0 条；全部检查均以 `app_runtime` 角色执行（非 superuser、非表 owner、无 BYPASSRLS）。

## 1. 验证方式与角色约束

| 约束 | 落实方式 |
| --- | --- |
| 使用真实 PostgreSQL 17 | 测试专用 `xiangmu_test` 库，Alembic head `0018_v091_receipt_fingerprint`，无 mock、无 SQLite |
| 使用真实应用运行角色 | 连接串 `RUNTIME_TEST_URL`（`app_runtime`），与 `settings.database_url` 同一角色语义 |
| 禁止用迁移/表 owner/superuser 代替 | 本文件所有证据条目 `role` 字段均为 `app_runtime`；迁移仅用于建库，RLS 断言不经 `postgres`/`migration_owner` |
| 逐租户上下文 | `SELECT set_config('app.tenant_id', :value, true)`（SET LOCAL，与 `bind_tenant_tx` 一致） |
| 追加式证据 | 每条 SQL、期望值、实际返回值均落盘为 JSON，不由人工撰写 |

## 2. 会话与角色前提

| 检查 | SQL | 期望 | 实际 | 结果 |
| --- | --- | --- | --- | --- |
| PostgreSQL server version | `SELECT version()` | `PostgreSQL 17.x` | `PostgreSQL 17.12 (Debian 17.12-1.pgdg13+1) on x86_64-pc-linux-gnu, compiled by gcc (Debian 14.2.0-19) 14.2.0, 64-bit` | PASS |
| row_security session GUC | `SHOW row_security` | `on` | `on` | PASS |
| runtime role identity | `SELECT current_user, session_user, current_setting('is_superuser'), rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user` | `current_user=session_user=app_runtime, superuser=false, bypassrls=false` | `current_user=app_runtime, session_user=app_runtime, is_superuser=off, rolsuper=False, rolbypassrls=False` | PASS |

## 3. 逐表 RLS 配置（v0.9.0 新增 8 张业务表）

| 表 | 检查 | 期望 | 实际 | 结果 |
| --- | --- | --- | --- | --- |
| `contract_changes` | RLS enabled + forced, non-owner table owner | `relrowsecurity=true, relforcerowsecurity=true, owner != app_runtime` | `enabled=True, forced=True, owner=postgres` | PASS |
| `contract_changes` | TRUNCATE denied to the runtime role | `rejected with SQLSTATE 42501` | `SQLSTATE 42501: permission denied for table contract_changes` | PASS |
| `contract_changes` | app_runtime table privileges | `append-only tables: SELECT,INSERT only; business tables: no TRUNCATE` | `DELETE, INSERT, SELECT, UPDATE` | PASS |
| `contract_changes` | read with no tenant context returns no rows | `0 rows when app.tenant_id is unset` | `app.tenant_id=None, rows=0` | PASS |
| `contract_changes` | tenant A cannot insert rows owned by tenant B | `rejected with SQLSTATE 42501 (RLS WITH CHECK violation)` | `SQLSTATE 42501: new row violates row-level security policy for table "contract_changes"` | PASS |
| `contract_changes` | tenant A cannot update or delete tenant B rows | `UPDATE rowcount=0 and DELETE rowcount=0` | `update_rowcount=0, delete_rowcount=0` | PASS |
| `contract_changes` | tenant A reads only its own rows | `>= 1 own rows and 0 rows of tenant B` | `own_rows=1, other_tenant_rows_visible=0` | PASS |
| `contract_changes` | tenant B context reads its own rows | `>= 1 rows under tenant B context` | `own_rows=1` | PASS |
| `contract_changes` | tenant isolation policy present (USING + WITH CHECK) | `p_contract_changes_tenant_isolation using tenant_id = app_current_tenant()` | `policy=p_contract_changes_tenant_isolation, cmd=ALL, using=(tenant_id = app_current_tenant()), with_check=(tenant_id = app_current_tenant())` | PASS |
| `contract_changes` | tenant_id immutability trigger | `BEFORE UPDATE trigger executing forbid_tenant_id_change()` | `trg_contract_changes_tenant_immutable` | PASS |
| `contract_changes` | tenant_id is immutable for the runtime role | `rejected with SQLSTATE 42501 (forbid_tenant_id_change trigger)` | `SQLSTATE 42501: tenant_id is immutable on table contract_changes CONTEXT:  PL/pgSQL function forbid_tenant_id_change() line 4 at RAISE` | PASS |
| `contract_versions` | RLS enabled + forced, non-owner table owner | `relrowsecurity=true, relforcerowsecurity=true, owner != app_runtime` | `enabled=True, forced=True, owner=postgres` | PASS |
| `contract_versions` | TRUNCATE denied to the runtime role | `rejected with SQLSTATE 42501` | `SQLSTATE 42501: permission denied for table contract_versions` | PASS |
| `contract_versions` | app_runtime table privileges | `append-only tables: SELECT,INSERT only; business tables: no TRUNCATE` | `INSERT, SELECT` | PASS |
| `contract_versions` | append-only INSERT still allowed for the runtime role | `insert succeeds (then rolled back by the probe)` | `inserted version_no=3` | PASS |
| `contract_versions` | append-only history protection | `rejected with SQLSTATE 42501 (privilege revoked from app_runtime)` | `SQLSTATE 42501: permission denied for table contract_versions` | PASS |
| `contract_versions` | append-only history protection | `rejected with SQLSTATE 42501 (privilege revoked from app_runtime)` | `SQLSTATE 42501: permission denied for table contract_versions` | PASS |
| `contract_versions` | append-only history protection | `rejected with SQLSTATE 42501 (privilege revoked from app_runtime)` | `SQLSTATE 42501: permission denied for table contract_versions` | PASS |
| `contract_versions` | read with no tenant context returns no rows | `0 rows when app.tenant_id is unset` | `app.tenant_id=None, rows=0` | PASS |
| `contract_versions` | tenant A cannot insert rows owned by tenant B | `rejected with SQLSTATE 42501 (RLS WITH CHECK violation)` | `SQLSTATE 42501: new row violates row-level security policy for table "contract_versions"` | PASS |
| `contract_versions` | tenant A reads only its own rows | `>= 1 own rows and 0 rows of tenant B` | `own_rows=2, other_tenant_rows_visible=0` | PASS |
| `contract_versions` | tenant B context reads its own rows | `>= 1 rows under tenant B context` | `own_rows=2` | PASS |
| `contract_versions` | tenant isolation policy present (USING + WITH CHECK) | `p_contract_versions_tenant_isolation using tenant_id = app_current_tenant()` | `policy=p_contract_versions_tenant_isolation, cmd=ALL, using=(tenant_id = app_current_tenant()), with_check=(tenant_id = app_current_tenant())` | PASS |
| `contract_versions` | tenant_id immutability trigger | `BEFORE UPDATE trigger executing forbid_tenant_id_change()` | `trg_contract_versions_tenant_immutable` | PASS |
| `contract_versions` | tenant_id is immutable for the runtime role | `rejected with SQLSTATE 42501 (forbid_tenant_id_change trigger)` | `SQLSTATE 42501: permission denied for table contract_versions` | PASS |
| `contracts` | RLS enabled + forced, non-owner table owner | `relrowsecurity=true, relforcerowsecurity=true, owner != app_runtime` | `enabled=True, forced=True, owner=postgres` | PASS |
| `contracts` | TRUNCATE denied to the runtime role | `rejected with SQLSTATE 42501` | `SQLSTATE 42501: permission denied for table contracts` | PASS |
| `contracts` | app_runtime table privileges | `append-only tables: SELECT,INSERT only; business tables: no TRUNCATE` | `DELETE, INSERT, SELECT, UPDATE` | PASS |
| `contracts` | read with no tenant context returns no rows | `0 rows when app.tenant_id is unset` | `app.tenant_id=None, rows=0` | PASS |
| `contracts` | tenant A cannot insert rows owned by tenant B | `rejected with SQLSTATE 42501 (RLS WITH CHECK violation)` | `SQLSTATE 42501: new row violates row-level security policy for table "contracts"` | PASS |
| `contracts` | tenant A cannot update or delete tenant B rows | `UPDATE rowcount=0 and DELETE rowcount=0` | `update_rowcount=0, delete_rowcount=0` | PASS |
| `contracts` | tenant A reads only its own rows | `>= 1 own rows and 0 rows of tenant B` | `own_rows=1, other_tenant_rows_visible=0` | PASS |
| `contracts` | tenant B context reads its own rows | `>= 1 rows under tenant B context` | `own_rows=1` | PASS |
| `contracts` | tenant B contract is unchanged after tenant A attempts | `contract_name != 'HIJACKED'` | `contract_name=合同 RB` | PASS |
| `contracts` | tenant isolation policy present (USING + WITH CHECK) | `p_contracts_tenant_isolation using tenant_id = app_current_tenant()` | `policy=p_contracts_tenant_isolation, cmd=ALL, using=(tenant_id = app_current_tenant()), with_check=(tenant_id = app_current_tenant())` | PASS |
| `contracts` | tenant_id immutability trigger | `BEFORE UPDATE trigger executing forbid_tenant_id_change()` | `trg_contracts_tenant_immutable` | PASS |
| `contracts` | tenant_id is immutable for the runtime role | `rejected with SQLSTATE 42501 (forbid_tenant_id_change trigger)` | `SQLSTATE 42501: tenant_id is immutable on table contracts CONTEXT:  PL/pgSQL function forbid_tenant_id_change() line 4 at RAISE` | PASS |
| `cost_categories` | RLS enabled + forced, non-owner table owner | `relrowsecurity=true, relforcerowsecurity=true, owner != app_runtime` | `enabled=True, forced=True, owner=postgres` | PASS |
| `cost_categories` | TRUNCATE denied to the runtime role | `rejected with SQLSTATE 42501` | `SQLSTATE 42501: permission denied for table cost_categories` | PASS |
| `cost_categories` | app_runtime table privileges | `append-only tables: SELECT,INSERT only; business tables: no TRUNCATE` | `DELETE, INSERT, SELECT, UPDATE` | PASS |
| `cost_categories` | read with no tenant context returns no rows | `0 rows when app.tenant_id is unset` | `app.tenant_id=None, rows=0` | PASS |
| `cost_categories` | tenant A cannot insert rows owned by tenant B | `rejected with SQLSTATE 42501 (RLS WITH CHECK violation)` | `SQLSTATE 42501: new row violates row-level security policy for table "cost_categories"` | PASS |
| `cost_categories` | tenant A cannot update or delete tenant B rows | `UPDATE rowcount=0 and DELETE rowcount=0` | `update_rowcount=0, delete_rowcount=0` | PASS |
| `cost_categories` | tenant A reads only its own rows | `>= 1 own rows and 0 rows of tenant B` | `own_rows=7, other_tenant_rows_visible=0` | PASS |
| `cost_categories` | tenant B context reads its own rows | `>= 1 rows under tenant B context` | `own_rows=7` | PASS |
| `cost_categories` | tenant isolation policy present (USING + WITH CHECK) | `p_cost_categories_tenant_isolation using tenant_id = app_current_tenant()` | `policy=p_cost_categories_tenant_isolation, cmd=ALL, using=(tenant_id = app_current_tenant()), with_check=(tenant_id = app_current_tenant())` | PASS |
| `cost_categories` | tenant_id immutability trigger | `BEFORE UPDATE trigger executing forbid_tenant_id_change()` | `trg_cost_categories_tenant_immutable` | PASS |
| `cost_categories` | tenant_id is immutable for the runtime role | `rejected with SQLSTATE 42501 (forbid_tenant_id_change trigger)` | `SQLSTATE 42501: tenant_id is immutable on table cost_categories CONTEXT:  PL/pgSQL function forbid_tenant_id_change() line 4 at RAISE` | PASS |
| `cost_record_history` | RLS enabled + forced, non-owner table owner | `relrowsecurity=true, relforcerowsecurity=true, owner != app_runtime` | `enabled=True, forced=True, owner=postgres` | PASS |
| `cost_record_history` | TRUNCATE denied to the runtime role | `rejected with SQLSTATE 42501` | `SQLSTATE 42501: permission denied for table cost_record_history` | PASS |
| `cost_record_history` | app_runtime table privileges | `append-only tables: SELECT,INSERT only; business tables: no TRUNCATE` | `INSERT, SELECT` | PASS |
| `cost_record_history` | append-only history protection | `rejected with SQLSTATE 42501 (privilege revoked from app_runtime)` | `SQLSTATE 42501: permission denied for table cost_record_history` | PASS |
| `cost_record_history` | append-only history protection | `rejected with SQLSTATE 42501 (privilege revoked from app_runtime)` | `SQLSTATE 42501: permission denied for table cost_record_history` | PASS |
| `cost_record_history` | append-only history protection | `rejected with SQLSTATE 42501 (privilege revoked from app_runtime)` | `SQLSTATE 42501: permission denied for table cost_record_history` | PASS |
| `cost_record_history` | read with no tenant context returns no rows | `0 rows when app.tenant_id is unset` | `app.tenant_id=None, rows=0` | PASS |
| `cost_record_history` | tenant A cannot insert rows owned by tenant B | `rejected with SQLSTATE 42501 (RLS WITH CHECK violation)` | `SQLSTATE 42501: new row violates row-level security policy for table "cost_record_history"` | PASS |
| `cost_record_history` | tenant A reads only its own rows | `>= 1 own rows and 0 rows of tenant B` | `own_rows=3, other_tenant_rows_visible=0` | PASS |
| `cost_record_history` | tenant B context reads its own rows | `>= 1 rows under tenant B context` | `own_rows=3` | PASS |
| `cost_record_history` | tenant isolation policy present (USING + WITH CHECK) | `p_cost_record_history_tenant_isolation using tenant_id = app_current_tenant()` | `policy=p_cost_record_history_tenant_isolation, cmd=ALL, using=(tenant_id = app_current_tenant()), with_check=(tenant_id = app_current_tenant())` | PASS |
| `cost_record_history` | tenant_id immutability trigger | `BEFORE UPDATE trigger executing forbid_tenant_id_change()` | `trg_cost_record_history_tenant_immutable` | PASS |
| `cost_record_history` | tenant_id is immutable for the runtime role | `rejected with SQLSTATE 42501 (forbid_tenant_id_change trigger)` | `SQLSTATE 42501: permission denied for table cost_record_history` | PASS |
| `payment_plans` | RLS enabled + forced, non-owner table owner | `relrowsecurity=true, relforcerowsecurity=true, owner != app_runtime` | `enabled=True, forced=True, owner=postgres` | PASS |
| `payment_plans` | TRUNCATE denied to the runtime role | `rejected with SQLSTATE 42501` | `SQLSTATE 42501: permission denied for table payment_plans` | PASS |
| `payment_plans` | app_runtime table privileges | `append-only tables: SELECT,INSERT only; business tables: no TRUNCATE` | `DELETE, INSERT, SELECT, UPDATE` | PASS |
| `payment_plans` | read with no tenant context returns no rows | `0 rows when app.tenant_id is unset` | `app.tenant_id=None, rows=0` | PASS |
| `payment_plans` | tenant A cannot insert rows owned by tenant B | `rejected with SQLSTATE 42501 (RLS WITH CHECK violation)` | `SQLSTATE 42501: new row violates row-level security policy for table "payment_plans"` | PASS |
| `payment_plans` | tenant A cannot update or delete tenant B rows | `UPDATE rowcount=0 and DELETE rowcount=0` | `update_rowcount=0, delete_rowcount=0` | PASS |
| `payment_plans` | tenant A reads only its own rows | `>= 1 own rows and 0 rows of tenant B` | `own_rows=1, other_tenant_rows_visible=0` | PASS |
| `payment_plans` | tenant B context reads its own rows | `>= 1 rows under tenant B context` | `own_rows=1` | PASS |
| `payment_plans` | tenant isolation policy present (USING + WITH CHECK) | `p_payment_plans_tenant_isolation using tenant_id = app_current_tenant()` | `policy=p_payment_plans_tenant_isolation, cmd=ALL, using=(tenant_id = app_current_tenant()), with_check=(tenant_id = app_current_tenant())` | PASS |
| `payment_plans` | tenant_id immutability trigger | `BEFORE UPDATE trigger executing forbid_tenant_id_change()` | `trg_payment_plans_tenant_immutable` | PASS |
| `payment_plans` | tenant_id is immutable for the runtime role | `rejected with SQLSTATE 42501 (forbid_tenant_id_change trigger)` | `SQLSTATE 42501: tenant_id is immutable on table payment_plans CONTEXT:  PL/pgSQL function forbid_tenant_id_change() line 4 at RAISE` | PASS |
| `payment_receipts` | RLS enabled + forced, non-owner table owner | `relrowsecurity=true, relforcerowsecurity=true, owner != app_runtime` | `enabled=True, forced=True, owner=postgres` | PASS |
| `payment_receipts` | TRUNCATE denied to the runtime role | `rejected with SQLSTATE 42501` | `SQLSTATE 42501: permission denied for table payment_receipts` | PASS |
| `payment_receipts` | app_runtime table privileges | `append-only tables: SELECT,INSERT only; business tables: no TRUNCATE` | `DELETE, INSERT, SELECT, UPDATE` | PASS |
| `payment_receipts` | read with no tenant context returns no rows | `0 rows when app.tenant_id is unset` | `app.tenant_id=None, rows=0` | PASS |
| `payment_receipts` | tenant A cannot insert rows owned by tenant B | `rejected with SQLSTATE 42501 (RLS WITH CHECK violation)` | `SQLSTATE 42501: new row violates row-level security policy for table "payment_receipts"` | PASS |
| `payment_receipts` | tenant A cannot update or delete tenant B rows | `UPDATE rowcount=0 and DELETE rowcount=0` | `update_rowcount=0, delete_rowcount=0` | PASS |
| `payment_receipts` | tenant A reads only its own rows | `>= 1 own rows and 0 rows of tenant B` | `own_rows=1, other_tenant_rows_visible=0` | PASS |
| `payment_receipts` | tenant B context reads its own rows | `>= 1 rows under tenant B context` | `own_rows=1` | PASS |
| `payment_receipts` | tenant isolation policy present (USING + WITH CHECK) | `p_payment_receipts_tenant_isolation using tenant_id = app_current_tenant()` | `policy=p_payment_receipts_tenant_isolation, cmd=ALL, using=(tenant_id = app_current_tenant()), with_check=(tenant_id = app_current_tenant())` | PASS |
| `payment_receipts` | tenant_id immutability trigger | `BEFORE UPDATE trigger executing forbid_tenant_id_change()` | `trg_payment_receipts_tenant_immutable` | PASS |
| `payment_receipts` | tenant_id is immutable for the runtime role | `rejected with SQLSTATE 42501 (forbid_tenant_id_change trigger)` | `SQLSTATE 42501: tenant_id is immutable on table payment_receipts CONTEXT:  PL/pgSQL function forbid_tenant_id_change() line 4 at RAISE` | PASS |
| `project_cost_records` | RLS enabled + forced, non-owner table owner | `relrowsecurity=true, relforcerowsecurity=true, owner != app_runtime` | `enabled=True, forced=True, owner=postgres` | PASS |
| `project_cost_records` | TRUNCATE denied to the runtime role | `rejected with SQLSTATE 42501` | `SQLSTATE 42501: permission denied for table project_cost_records` | PASS |
| `project_cost_records` | app_runtime table privileges | `append-only tables: SELECT,INSERT only; business tables: no TRUNCATE` | `DELETE, INSERT, SELECT, UPDATE` | PASS |
| `project_cost_records` | read with no tenant context returns no rows | `0 rows when app.tenant_id is unset` | `app.tenant_id=None, rows=0` | PASS |
| `project_cost_records` | tenant A cannot insert rows owned by tenant B | `rejected with SQLSTATE 42501 (RLS WITH CHECK violation)` | `SQLSTATE 42501: new row violates row-level security policy for table "project_cost_records"` | PASS |
| `project_cost_records` | tenant A cannot update or delete tenant B rows | `UPDATE rowcount=0 and DELETE rowcount=0` | `update_rowcount=0, delete_rowcount=0` | PASS |
| `project_cost_records` | tenant A reads only its own rows | `>= 1 own rows and 0 rows of tenant B` | `own_rows=1, other_tenant_rows_visible=0` | PASS |
| `project_cost_records` | tenant B context reads its own rows | `>= 1 rows under tenant B context` | `own_rows=1` | PASS |
| `project_cost_records` | tenant isolation policy present (USING + WITH CHECK) | `p_project_cost_records_tenant_isolation using tenant_id = app_current_tenant()` | `policy=p_project_cost_records_tenant_isolation, cmd=ALL, using=(tenant_id = app_current_tenant()), with_check=(tenant_id = app_current_tenant())` | PASS |
| `project_cost_records` | tenant_id immutability trigger | `BEFORE UPDATE trigger executing forbid_tenant_id_change()` | `trg_project_cost_records_tenant_immutable` | PASS |
| `project_cost_records` | tenant_id is immutable for the runtime role | `rejected with SQLSTATE 42501 (forbid_tenant_id_change trigger)` | `SQLSTATE 42501: tenant_id is immutable on table project_cost_records CONTEXT:  PL/pgSQL function forbid_tenant_id_change() line 4 at RAISE` | PASS |

## 4. 连接池复用与租户上下文泄漏

| 检查 | SQL | 期望 | 实际 | 结果 |
| --- | --- | --- | --- | --- |
| pooled runtime connection reuse leaks no tenant data | `SELECT contract_no FROM contracts / SELECT count(*) FROM <each new table> on a pool_size=1 engine with the checkin reset listener` | `tenant A -> RA-HT only; after checkin reset -> 0 rows; tenant B -> RB-HT only` | `pid_reused=True, tenant_a_contracts=['RA-HT'], rows_after_reset={'contracts': 0, 'contract_versions': 0, 'contract_changes': 0, 'payment_plans': 0, 'payment_receipts': 0, 'cost_categories': 0, 'project_cost_records': 0, 'cost_record_history': 0}, tenant_b_contracts=['RB-HT']` | PASS |

## 5. 结论

**全部运行时检查通过**：8 张新增业务表在 `app_runtime` 角色下均满足 RLS ENABLE + FORCE、租户隔离策略（USING + WITH CHECK = `app_current_tenant()`）、跨租户读/改/删不可达、跨租户写入被策略拒绝（SQLSTATE 42501）、无租户上下文时零行、`tenant_id` 不可篡改、历史表 append-only（GRANT 仅 SELECT/INSERT）、`TRUNCATE` 未授予运行角色，且连接池复用不泄漏租户上下文。

补充：本文件的负向结论与 `tests/integration/test_v090_integrity.py`、`tests/security/test_rls_write_policy.py`、`tests/security/test_rls_runtime_role.py` 的应用层测试互为印证；不存在以单元测试或 mock 替代运行时验证的情况。
