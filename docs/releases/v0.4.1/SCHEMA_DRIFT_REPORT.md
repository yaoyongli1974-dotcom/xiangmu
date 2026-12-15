# v0.4.1 ORM / Alembic / PostgreSQL Schema 漂移报告

- 对照对象：SQLAlchemy ORM（`backend/app/modules/*/models.py`）、Alembic 迁移链（`0001`–`0012`）、真实 PostgreSQL 17 catalog（`xiangmu_test`，升级至 head）。
- 数据库为事实来源（ground truth）。所有结论均以 `pg_catalog` / `\d` 输出与迁移测试为准，而非仅静态阅读。

## 1. 结论摘要

| 项 | 结果 |
|---|---|
| 真实数据库约束缺失 | 1 项：`equipment_point_bindings` 无 `project_id` 列与项目级组合外键（P1-05） |
| ORM 与数据库漂移 | 6 处（P1-04，均为 ORM 过时；数据库已正确） |
| Alembic 迁移链完整性 | 完整，`0011` → `0012` 单向向前；无修改历史迁移 |
| 迁移升级演练 | v0.4.0（0011 + 既有数据）→ v0.4.1（0012）通过 |
| fresh 安装 | `alembic upgrade head` 通过，约束/RLS/权限齐全 |

## 2. P1-04：ORM 元数据漂移（已修复）

| 对象 | 数据库事实（0010/0011） | 修复前 ORM | 处理 |
|---|---|---|---|
| `equipment.system_id` | `fk_equipment_system_project_tenant`：(system_id, project_id, tenant_id) → engineering_systems(id, project_id, tenant_id) ON DELETE RESTRICT | tenant-only `fk_equipment_system_tenant` | ORM 改为组合外键、真实名称 |
| `location_points.system_id` | `fk_location_points_system_project_tenant` 组合外键 | tenant-only `fk_location_points_system_tenant` | 同上 |
| `construction_records.point_id` | `fk_construction_records_point_project_tenant` 组合外键 | tenant-only | 同上 |
| `construction_records.equipment_id` | `fk_construction_records_equipment_project_tenant` | tenant-only | 同上 |
| `construction_records.task_id` | `fk_construction_records_task_project_tenant` | tenant-only | 同上 |
| `project_issues.task_id` | 组合外键 `fk_project_issues_task_project_tenant`；旧 `fk_project_issues_task_tenant` 已由 0011 删除 | ORM 同时声明旧 tenant-only 外键 | 移除旧声明 |
| `uq_*_id_project_tenant` | equipment / location_points / construction_records / engineering_systems / project_tasks / project_issues 均存在 | 部分缺失 | ORM 补齐缺失声明 |

> 数据库未做任何变更：漂移仅在 ORM 表达层，修复不产生 DDL，避免重复约束。

## 3. P1-05：真实约束缺失（迁移 0012 修复）

### 3.1 修复前事实

`equipment_point_bindings` 实际列：`id, tenant_id, equipment_id, point_id, quantity, status, created_at, updated_at`。

- **无 `project_id` 列**。
- 外键仅 `(equipment_id, tenant_id)`、`(point_id, tenant_id)`，均指向 `(id, tenant_id)`。
- 唯一约束仅 `uq_ep_bindings_equip_point (equipment_id, point_id)`。
- 后果：同租户跨项目绑定在数据库层**可插入**，仅服务层校验拦截。

### 3.2 迁移 `0012_v041_integrity_hardening` 变更

1. 预检：跨项目绑定（equipment.project_id != point.project_id）、附件重复 active、记录/任务非法时间组合；发现即中止并输出清单。
2. `equipment_point_bindings` 增加 `project_id`（nullable）→ 从 `equipment.project_id` 回填 → 校验无 NULL → `SET NOT NULL`。
3. 新增 `fk_equipment_point_bindings_project_tenant (project_id, tenant_id) → projects(id, tenant_id)`。
4. 删除 tenant-only 绑定外键，新增：
   - `fk_equipment_point_bindings_equipment_project_tenant (equipment_id, project_id, tenant_id) → equipment(id, project_id, tenant_id)`；
   - `fk_equipment_point_bindings_point_project_tenant (point_id, project_id, tenant_id) → location_points(id, project_id, tenant_id)`。
5. 新增索引 `ix_equipment_point_bindings_project_tenant (project_id, tenant_id)`。
6. 新增部分唯一索引 `uq_entity_attachments_active (tenant_id, entity_type, entity_id, file_id) WHERE deleted_at IS NULL`（P2-02）。
7. 新增 CHECK：
   - `construction_records_status_timestamp`；
   - `project_tasks_submitted_at_status`。
8. downgrade：恢复 tenant-only 外键、删除 `project_id` 与新增约束（数据保留列值会丢失 project 归属，已在迁移注释说明不可逆点）。

## 4. Alembic autogenerate 说明

`alembic check` 在既有库上仍报告若干**历史反射噪声**（expression index、索引命名、FK `ondelete` 反射差异），属于 Alembic 对 PostgreSQL 反射的已知局限，非本轮漂移。本轮新增的 ORM 声明（部分唯一索引、绑定索引）已消除对应的真实差异。数据库结构正确性由以下证据保证：

- `tests/db/test_v041_upgrade_drill.py`：真实 catalog 断言（列、外键名、索引、CHECK、RLS、权限）。
- `tests/db/test_v040_constraints.py` / `test_rls_migrations.py` / `test_migration_fresh_install.py`。
- 迁移升级演练 + fresh 安装。

## 5. 索引与约束核对（v0.4.1 head）

| 表 | 关键约束/索引 |
|---|---|
| equipment | `uq_equipment_id_project_tenant`、`uq_equipment_proj_code`、`fk_equipment_system_project_tenant` |
| location_points | `uq_location_points_id_project_tenant`、`fk_location_points_system_project_tenant` |
| construction_records | `uq_construction_records_id_project_tenant`、`uq_construction_records_proj_record_code`、3 个组合外键、`construction_records_status_timestamp` |
| project_tasks | `uq_project_tasks_id_project_tenant`、组合 system/point 外键、`project_tasks_submitted_at_status` |
| project_issues | `uq_project_issues_id_project_tenant`、task/record 组合外键 |
| equipment_point_bindings | `project_id NOT NULL`、3 个项目级外键、`ix_equipment_point_bindings_project_tenant` |
| entity_attachments | `uq_entity_attachments_active`（部分唯一）、`fk_entity_attachments_file_tenant` |
