# v0.5.0 数据迁移报告 (MIGRATION REPORT)

> 版本：v0.4.1 → v0.5.0 | 迁移：`0013_v050_project_execution`（`down_revision = 0012_v041_integrity_hardening`）
> 本文档与 Alembic 迁移实现及自动化测试一致。

---

## 1. 迁移总览

| 项 | 说明 |
|----|------|
| Revision | `0013_v050_project_execution` |
| Down revision | `0012_v041_integrity_hardening` |
| 历史迁移是否修改 | 否 |
| 新表数量 | 8 |
| 既有表变更 | `project_tasks.wbs_node_id`（可空 + 复合外键 + 索引） |
| 权限种子 | 53 → 59（新增 6 项） |
| 是否自动删除文件 | 否（初始 GC 候选仅登记，不删除） |

---

## 2. 新表

| 表 | 领域 | 关键约束 |
|----|------|---------|
| `wbs_nodes` | WBS 工程分解 | 同项目 `code` 唯一；父节点复合外键 `(parent_id, project_id, tenant_id)`；CHECK `node_type`/`status`/`version>=1`；`(id, project_id, tenant_id)` 唯一 |
| `wbs_node_history` | WBS 变更历史（append-only） | JSONB `before`/`after`；仅 `SELECT,INSERT` 授权 |
| `quantity_items` | 工程量 | Numeric(18,4) 计划/批准/完成；CHECK 非负；CHECK `completed_quantity <= approved_quantity`（`approved_quantity IS NULL` 豁免）；可选 WBS 复合外键；`(id, project_id, tenant_id)` 唯一 |
| `quantity_revisions` | 工程量变更历史（append-only） | `seq` 递增；`before`/`after` JSONB |
| `quantity_progress_entries` | 工程量完成登记 | `entry_no` 租户内唯一；状态 `declared|confirmed|rejected|cancelled`；CHECK 已确认须有审核人/时间；`(id, project_id, tenant_id)` 唯一 |
| `quantity_progress_history` | 完成量流转历史（append-only） | 状态/审核/审计摘要 |
| `task_quantity_links` | 任务—工程量关联 | `(tenant_id, task_id, quantity_id)` 唯一 |
| `file_gc_jobs` | 附件物理回收任务 | `(tenant_id, file_object_id)` 唯一；状态 CHECK 9 种；租约字段；attempt_count/next_retry_at/last_error_code |

## 3. 既有表变更

- `project_tasks` 新增 `wbs_node_id UUID NULL`，复合外键 `fk_project_tasks_wbs_project_tenant (wbs_node_id, project_id, tenant_id) → wbs_nodes(id, project_id, tenant_id)`（`ON DELETE RESTRICT`），索引 `ix_project_tasks_wbs_node_id`。
- 既有任务 `wbs_node_id` 均保持 `NULL`（兼容旧数据，无跨项目风险）。

## 4. RLS / FORCE RLS / 授权

- 8 张新表全部 `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY`，策略 `p_<table>_tenant_isolation USING/WITH CHECK (tenant_id = app_current_tenant())`，`tenant_id` 不可变触发器 `trg_<table>_tenant_immutable`。
- `app_runtime`：业务表 `SELECT/INSERT/UPDATE/DELETE`；append-only 历史表仅 `SELECT/INSERT` 并 `REVOKE UPDATE/DELETE/TRUNCATE`（含 `restore_operator` 对应撤销）。
- `backup_operator`：`SELECT`。
- 后台 GC 以迁移/应用连接在显式 `set_config('app.tenant_id', ...)` 租户上下文下执行，逐函数入口 `_bind_tenant`，事务提交后上下文自动清除。

## 5. 权限种子（53 → 59）

新增权限：`wbs.read`、`wbs.manage`、`quantity.read`、`quantity.manage`、`quantity.approve`、`gc.admin`。

| 内置角色 | 新增授权 |
|---------|---------|
| `tenant_owner` / `tenant_admin` | 全部 6 项（含 `gc.admin`） |
| `project_manager` | `wbs.*`、`quantity.*`（不含 `gc.admin`） |
| `quality_inspector` / `member` / `viewer` | `wbs.read`、`quantity.read` |

种子在所有租户上幂等插入/授权（含存量租户）。

## 6. 升级兼容性验证

| 场景 | 测试 | 结果 |
|------|------|------|
| 空库升级至 head | `tests/db/test_migration_fresh_install.py`（HEAD=0013，59 权限，表存在） | PASS |
| v0.4.1 库 → head（含既有数据） | `tests/db/test_migration_upgrade.py` | PASS |
| v0.4.1 带业务数据升级演练 | `tests/db/test_v050_upgrade_drill.py`：既有 tenant/project/task/file 保留；`wbs_node_id=NULL`；59 权限；**无自动 GC job**；新表 FORCE RLS；CHECK 生效 | PASS |
| 升级后可重复执行/降级 | 迁移 `downgrade()` 删除 8 表与 `wbs_node_id`、权限种子 | PASS（测试覆盖 upgrade 重复） |
| RLS 回归 | `tests/security/test_rls_migrations.py`（TENANT_TABLES 含 8 新表） | PASS |
| ORM 与 catalog 一致性 | `tests/db/test_v050_upgrade_drill.py` 校验复合外键、CHECK、唯一约束 | PASS |

## 7. 首次上线 GC 演练流程

1. 部署并执行 `alembic upgrade head`（不会自动删除任何文件）。
2. 以 `gc.admin` 身份或 CLI 执行 `python -m scripts.gc_admin scan --tenant <id>` 登记候选。
3. 执行 `dry-run` 审查 `would_delete` 列表与跳过原因。
4. 明确授权后 `enqueue` → `execute`（HTTP `POST /api/v1/gc/execute` 或 CLI `execute --confirm`），按批次执行。
5. 检查 `report` 与审计事件 `gc.*`。

> 迁移不创建任何 `deleting`/`deleted` 状态任务；所有物理删除均需显式执行。
