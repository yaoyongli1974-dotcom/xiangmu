# v0.10.0 数据库与迁移报告

- 迁移 head：`0020_v010_business_tables`
- 历史迁移 0001–0018 未修改；新增 `0019_v010_budget_partners.py`、`0020_v010_business_tables.py`
- 测试库：PostgreSQL 17（容器 `xm-pg-v091`，`127.0.0.1:55440`），迁移由 `postgres` 执行，运行时/测试连接使用 `app_runtime`（非超级、非所有者、`NOBYPASSRLS`）。

## 1. 新增表（56 张）

| 域 | 数量 | 表 |
| --- | --- | --- |
| 往来方 | 1 | `business_partners` |
| 预算 | 6 | `project_budgets`, `project_budget_versions`, `project_budget_items`, `project_budget_adjustments`, `project_budget_adjustment_items`, `project_budget_approvals` |
| 成本归集/对账 | 5 | `cost_commitments`, `cost_commitment_history`, `cost_entries`, `cost_reconciliation_runs`, `cost_reconciliation_issues` |
| 采购 | 9 | `purchase_requests`, `purchase_request_items`, `purchase_orders`, `purchase_order_items`, `purchase_order_changes`, `purchase_receipts`, `purchase_receipt_items`, `purchase_returns`（8 张业务表） |
| 分包 | 7 | `subcontracts`, `subcontract_items`, `subcontract_changes`, `subcontract_measurements`, `subcontract_measurement_items`, `subcontract_settlements`, `subcontract_settlement_items` |
| 材料 | 12 | `material_categories`, `material_units`, `materials`, `warehouses`, `material_stock_balances`, `material_stock_transactions`, `material_receipts`, `material_issues`, `material_issue_items`, `material_returns`, `material_return_items`, `material_adjustments` |
| 劳务 | 10 | `labor_teams`, `labor_contracts`, `labor_contract_items`, `labor_contract_changes`, `labor_work_records`, `labor_measurements`, `labor_measurement_items`, `labor_settlements`, `labor_settlement_items` |
| 应付支付 | 8 | `accounts_payable`, `payable_items`, `payment_applications`, `payment_application_items`, `supplier_payments`, `supplier_payment_items`, `payment_reversals`, `payment_reversal_items` |

实际迁移统计：迁移 head 后 `public` 表总数（不含 `alembic_version`）**112** 张，v0.10.0 新增表经 `pg_tables` 查询为 **56** 张（以迁移 0019/0020 与 `pg_tables` 计数为准）。全部启用并强制 RLS 共 **108** 张（现有 52 + 新 56）；`test_rls_migrations.py` 租户不可变触发器 106 个。

## 2. 完整性约束要点

- 所有项目级业务表：`tenant_id` + 复合外键 `(project_id, tenant_id) -> projects(id, tenant_id)`；往来方/材料/分类/单位/班组为租户级。
- 业务编号唯一：`(tenant_id, project_id, *_no)` 或 `(tenant_id, code)`。
- 幂等键唯一：`purchase_receipts`、`material_issues`、`payment_applications`、`supplier_payments`、`payment_reversals` 均 `UNIQUE (tenant_id, idempotency_key)` + `request_fingerprint`。
- 防重复归集/结算：
  - `cost_commitments`: `UNIQUE (tenant_id, source_domain, source_id, source_line_id)`
  - `cost_entries`: `UNIQUE (tenant_id, source_domain, source_id, source_line_id, entry_type)` + 冲销部分唯一 `reverses_entry_id`
  - `material_stock_transactions`: `UNIQUE (tenant_id, source_domain, source_id, source_line_id, txn_type)`
  - `material_receipts`: `UNIQUE (tenant_id, purchase_receipt_item_id)`
  - `subcontract_settlement_items`: `UNIQUE (tenant_id, measurement_item_id)`
  - `labor_settlement_items`: `UNIQUE (tenant_id, source_kind, source_id)`
  - `accounts_payable`: `UNIQUE (tenant_id, source_domain, source_id)`
- 预算单一生效版本：部分唯一索引 `uq_budget_versions_one_approved (tenant_id, budget_id) WHERE status='approved'`。
- CHECK：数量/金额非负或正数；`received_quantity + cancelled_quantity <= quantity`；`paid_amount <= amount`；库存 `quantity_on_hand >= 0`；`fulfilled_amount <= commitment_amount`。
- 租户不可变触发器 `forbid_tenant_id_change()` 应用于每张新表。

## 3. RLS 与授权（实际 SQL 证据）

- `pg_class` 统计：`public` 中 relkind='r' 表 112 张，其中 **108 张 RLS enabled + forced**（其余为 `alembic_version`、`tenants`、`users`、`permissions` 等既有非租户/特殊策略表）。
- 新表策略统一 `p_<table>_tenant_isolation USING (tenant_id = app_current_tenant()) WITH CHECK (tenant_id = app_current_tenant())`；`pg_policies` 中 `p_%_tenant_isolation` 共 **108** 条。
- 授权：`app_runtime` 可变表 `SELECT, INSERT, UPDATE`（REVOKE DELETE/TRUNCATE）；追加/流水表（`project_budget_approvals`、`cost_commitment_history`、`cost_entries`、`material_stock_transactions`）仅 `SELECT, INSERT` 并从 `restore_operator` 撤销 UPDATE/DELETE/TRUNCATE；`backup_operator` 仅 `SELECT`。
- 角色属性：`app_runtime` rolsuper=f、rolbypassrls=f；`migration_owner` rolsuper=f。
- 运行时测试 `tests/security/test_v010_rls_runtime_evidence.py`（4 通过）：无上下文 0 行、跨租户写入拒绝、tenant_id 更新拒绝、追加表 DELETE/业务表 DELETE/TRUNCATE 拒绝、连接池复用后上下文清零。
- 全表策略/触发器计数断言：`tests/db/test_rls_migrations.py` 通过（106 个租户不可变触发器 = 106 张非 sessions 租户表）。

## 4. 空库迁移与升级/备份恢复演练

- 空库 `alembic upgrade head`：`tests/db/test_migration_fresh_install.py` 通过（head=`0020_v010_business_tables`，权限 111，全部既有 + 新表创建）。
- v0.9.1 → head 升级/历史数据保持：`tests/db/test_v091_migration.py`、`test_v090_migration.py`、`test_v080_document_lifecycle_db.py`、`test_v070_upgrade_drill.py`、`test_v060_upgrade_drill.py`、`test_v050_upgrade_drill.py`、`test_migration_upgrade.py` 全部通过（历史演练测试保持以 v0.9.1 HEAD 为被测目标，验证旧数据/权限保持 77 项；新 head 演练由 fresh install 与 v0.10 测试验证）。
- 迁移影响评估：全部为新建表/索引/权限种子，不修改既有表数据或结构；无表重写；执行时间 < 1s（测试库实测迁移 0019+0020 秒级）。
- 备份恢复演练（真实执行）：
  - `pg_dump -F c` 备份 xiangmu_test（735 KB）→ 新建 `xm_v010_restore_check` → `pg_restore` 成功；
  - 恢复库验证：`public` 表 113（含 alembic_version）、`permissions=111`、`alembic_version=0020_v010_business_tables`。
- 降级说明：`0019/0020` 的 `downgrade()` 删除本次新增表与权限种子；因不可逆地丢失 v0.10.0 业务数据，生产降级仅在已备份且确认无业务数据或按恢复方案执行（MIGRATION_PLAN 已记录）。
