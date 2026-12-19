# v0.11.0 数据库迁移报告 (DATABASE_MIGRATION_REPORT)

> 基线迁移 head：`0020_v010_business_tables`；目标 head：`0023_v011_change_effective_at`。
> 已发布历史迁移 `0001–0020` **未修改**（git diff 确认无改动）。迁移链线性、单一 head。

## 1. 迁移清单

| Revision | down_revision | 内容 |
|----------|---------------|------|
| `0021_v011_alert_tables` | `0020_v010_business_tables` | 3 张预警表 + 11 条全局规则种子 + RLS/触发器/最小授权 |
| `0022_v011_permissions` | `0021_v011_alert_tables` | 3 项权限种子 + 内置角色映射 |
| `0023_v011_change_effective_at` | `0022_v011_permissions` | 3 张变更表 `effective_at` 列 + 回填 |

`alembic heads` → 单一 head `0023_v011_change_effective_at`（验证见 `tests/db/test_migration_fresh_install.py`）。

## 2. 表结构（0021）

### 2.1 `business_alert_rules`
- 列：`id UUID PK`, `tenant_id UUID NULL`（**无 FK**：全局默认规则 `tenant_id IS NULL` 是系统配置，不应被 `TRUNCATE tenants CASCADE` 或租户删除级联清除；租户覆盖行由应用维护）, `code VARCHAR(64)`, `name VARCHAR(200)`, `scope_type VARCHAR(16)` CHECK `project|category|wbs|partner`, `condition_expr JSONB NOT NULL default '{}'`, `severity VARCHAR(16)` CHECK `low|medium|high`, `enabled BOOLEAN default true`, `version INT >=1`, `created_at/updated_at TIMESTAMPTZ`.
- 约束/索引：`UNIQUE(tenant_id, code)`（NULLS DISTINCT，租户内唯一）；`UNIQUE(id, tenant_id)`；部分唯一索引 `uq_business_alert_rules_global_code(code) WHERE tenant_id IS NULL`；`ix_business_alert_rules_code`。
- RLS：ENABLE + FORCE；`p_business_alert_rules_tenant_isolation USING/WITH CHECK (tenant_id = app_current_tenant())`；额外 `p_business_alert_rules_global_read FOR SELECT USING (tenant_id IS NULL)` → 所有租户可读全局规则、不可写（UPDATE 命中 0 行，INSERT 被 WITH CHECK 拒绝，已验证）；租户覆盖行仅本租户可见可写。
- 触发器：`trg_business_alert_rules_tenant_immutable`。
- 授权：`app_runtime` SELECT/INSERT/UPDATE（REVOKE DELETE/TRUNCATE）；`backup_operator` SELECT。

### 2.2 `business_alert_instances`
- 列：`id`, `tenant_id NOT NULL FK tenants`, `project_id`, `rule_code`, `scope_type`, `scope_id UUID NULL`, `fingerprint VARCHAR(64)`, `severity`, `status VARCHAR(16) default OPEN` CHECK `OPEN|ASSIGNED|ESCALATED|RESOLVED|RECOVERED|CLOSED`, `trigger_count INT default 1 >=1`, `first_triggered_at`, `last_evaluated_at`, `last_value NUMERIC(18,2)`, `threshold NUMERIC(18,2)`, `started_at`, `last_triggered_at`, `assignee_user_id FK users`, `resolved_by FK users`, `resolved_at`, `resolve_note VARCHAR(1000)`, `closed_at`, `escalation_level INT default 0`, `created_at/updated_at`.
- 约束/索引：复合 FK `(project_id, tenant_id) → projects(id, tenant_id)`；`UNIQUE(id, tenant_id, project_id)`（供 events 复合 FK）；**部分唯一索引** `uq_business_alert_instances_active_fingerprint(fingerprint) WHERE status IN ('OPEN','ASSIGNED','ESCALATED')`（并发去重核心）；`ix_business_alert_instances_tenant_project_status`；`ix_business_alert_instances_project_rule`。
- RLS/触发器/授权同 0021 通用模式。

### 2.3 `business_alert_events`（append-only）
- 列：`id`, `tenant_id NOT NULL FK tenants`, `project_id`, `instance_id`, `event_type VARCHAR(32)`, `from_status NULL`, `to_status NOT NULL`, `actor_user_id FK users NULL`, `note VARCHAR(1000) NULL`, `snapshot JSONB default '{}'`, `created_at`.
- 约束/索引：复合 FK `(instance_id, tenant_id, project_id) → business_alert_instances(id, tenant_id, project_id)`；`ix_business_alert_events_instance_created`；`ix_business_alert_events_tenant_project`。
- 授权：`app_runtime` 仅 SELECT/INSERT；`REVOKE UPDATE, DELETE, TRUNCATE`（并 REVOKE FROM `restore_operator`）；RLS ENABLE+FORCE；租户不可变触发器存在（虽然 UPDATE 已拒绝）。

### 2.4 种子规则（迁移内，RLS 启用前插入，ON CONFLICT DO NOTHING）
11 条 (code, scope_type, severity, enabled)：
`COMMITMENT_OVER_BUDGET`(project,high,true)、`ACTUAL_OVER_BUDGET`(project,high,true)、`COST_BURN_EXCEEDS_PROGRESS`(project,medium,**false**)、`CATEGORY_PERSISTENT_OVERSPEND`(category,medium,true)、`OPEN_COMMITMENT_GROWTH`(project,medium,**false**)、`MATERIAL_ISSUE_GROWTH`(project,medium,true)、`SUBCONTRACT_LABOR_OVER_BUDGET`(project,medium,true)、`BUDGET_ADJUST_FREQUENCY`(project,low,true)、`EAC_OVER_BUDGET`(project,high,true)、`OVERDUE_PAYABLE`(project,high,true)、`PAYMENT_APPLICATION_STALE`(project,low,true)。

## 3. 权限种子（0022）

- `INSERT INTO permissions ... ON CONFLICT (code) DO NOTHING` 三条：`business.alert.read`、`business.alert.manage`、`business.cashflow.read`。
- `INSERT INTO role_permissions SELECT ... WHERE r.is_builtin = true AND r.code IN ('tenant_owner','tenant_admin') AND p.code = ANY(...) ON CONFLICT DO NOTHING`；`project_manager` 同样映射三项。
- 新租户注册时从 `catalog.py` 复制内置角色（catalog 已同步 114 项，project_manager 含三项）。
- downgrade：删除 role_permissions 与 permissions 对应行。

## 4. 变更字段（0023）

| 表 | 列 | 类型 | 回填 |
|----|----|------|------|
| `purchase_order_changes` | `effective_at` | TIMESTAMPTZ NULL | `UPDATE ... SET effective_at = reviewed_at WHERE status='approved' AND effective_at IS NULL` |
| `subcontract_changes` | `effective_at` | TIMESTAMPTZ NULL | 同上 |
| `labor_contract_changes` | `effective_at` | TIMESTAMPTZ NULL | 同上 |

- 审批服务层在 approve 分支写 `effective_at = reviewed_at`（`procurement/service.py::review_order_change`、`subcontract/service.py::review_change`、`labor/service.py::review_contract_change`）。
- 未审批（draft/submitted/rejected/cancelled）不变更有效金额，`effective_at` 保持 NULL。
- downgrade：删除三列。

## 5. 迁移验证（本轮本地实际执行）

- `tests/db/test_migration_fresh_install.py`：空库升级到 head `0023_v011_change_effective_at`，权限数 114，表清单与 RLS 策略/租户不可变集合包含 3 张预警表（通过）。
- `tests/db/test_migration_upgrade.py`：历史升级链（0018 head 断言）通过。
- `tests/db/test_rls_migrations.py`：每张租户表 ENABLE+FORCE+策略 `p_<table>_tenant_isolation`，触发器计数一致（`business_alert_rules/instances/events` 已加入 `V010_TENANT_TABLES`），通过。
- `tests/db/test_v011_migration.py`（新增）：0020 → 0083(0023) 升级 drill：构造 approved/draft 采购变更，验证回填（approved `effective_at == reviewed_at`，draft 为 NULL）、3 权限、11 全局规则；`downgrade 0020` 验证列/表已删；再次 `upgrade 0023` 成功（通过）。
- `tests/security/test_v011_rls_runtime_evidence.py`（新增 3 项，app_runtime 角色）：无租户上下文 0 行、全局规则可读、跨租户写入拒绝、events UPDATE/DELETE 拒绝、tenant_id 不可变、全局规则不可写（通过）。
- 全量 `pytest -q`：426 passed（含上述）。
- Compose E2E：compose 栈 `migrate` 服务执行 `alembic upgrade head` 成功并 24 passed。

## 6. 风险与说明

- `business_alert_rules.tenant_id` 无 FK（有意设计，见 §2.1）；租户覆盖规则的完整性由应用层保证；如后续需要 FK 需同时调整 TRUNCATE/清理策略。
- 迁移内种子使用 `ON CONFLICT DO NOTHING`，重复执行幂等；全局规则以 `uq_business_alert_rules_global_code` 保证不重复。
- 回填只针对 `approved`，无 `reviewed_at` 的异常数据保持 NULL（不会伪造时间）；影响视图通过 `effective_at_source='reviewed_at_fallback'` 标注回退来源。
- 迁移均带 downgrade；0022 downgrade 删除权限前先删 role_permissions；顺序 0023 → 0022 → 0021 → 0020 线性可逆。
- 未触碰 `0001–0020`；未修改已有表列定义（除新增三列）。
