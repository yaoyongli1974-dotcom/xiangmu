# 工程数据完整性与可靠性加固（v0.3.1）

> 状态：v0.3.1 交付 | 基线：v0.3.0 (`1743d92`) | 分支：`fix/v0.3.1-integrity-hardening`
> 关联：[ENGINEERING_DATA_FOUNDATION](./ENGINEERING_DATA_FOUNDATION.md)、[API_CONTRACTS](./API_CONTRACTS.md)、[DATABASE_SCHEMA](./DATABASE_SCHEMA.md)、[AUDIT_POLICY](./AUDIT_POLICY.md)、[RBAC_MATRIX](./RBAC_MATRIX.md)
> 迁移：`0010_v031_integrity_hardening`

本版本对 v0.3.0 工程数据底座（工程系统 / 设备 / 点位 / 施工记录）做**安全与可靠性加固**，不新增业务模块，不破坏 API 兼容性（除状态字段写入方式改为专用状态转换端点，见 §2）。

---

## 1. 跨项目关联完整性

### 1.1 消除的漏洞

v0.3.0 的外键仅按 `(fk_id, tenant_id)` 组合，只能防跨租户，**无法阻止同租户跨项目**错误关联：

| 对象 | 引用字段 | v0.3.0 问题 | v0.3.1 修复 |
| --- | --- | --- | --- |
| Equipment | `system_id` | 可指向同租户其它项目的工程系统 | 服务层 + 复合外键强制同项目 |
| LocationPoint | `system_id` | 同上 | 同上 |
| ConstructionRecord | `point_id` | 可指向同租户其它项目的点位 | 服务层 + 复合外键强制同项目 |
| ConstructionRecord | `equipment_id` | 可指向同租户其它项目的设备 | 同上 |
| ConstructionRecord | `task_id` | **完全未校验**，任意任务可写入 | 服务层 + 复合外键强制同项目 |

### 1.2 双层保证

1. **服务层强校验**（`app/modules/equipment/integrity.py`）：
   - `ensure_system_in_project(session, tenant_id, project_id, system_id)`：系统必须存在、未删除、属于当前项目。空值 `None` 允许（显式解绑）；失败码 `system_not_found` / `system_project_mismatch`（422）。
   - `ensure_task_in_project(...)`：任务必须存在、属于当前项目、属于当前租户。失败码 `task_not_found` / `task_project_mismatch`。
   - 创建与更新（含 PATCH 改 `system_id` / `task_id`）均走校验，无法通过伪造 ID、批量导入或 PATCH 绕过。
   - 项目归属（`project_id`）不可通过更新接口迁移；对象创建后不提供跨项目迁移入口。
2. **数据库复合外键**（迁移 0010）：为 `engineering_systems`、`equipment`、`location_points`、`construction_records`、`project_tasks` 增加 `UNIQUE(id, project_id, tenant_id)`，随后将 `(system_id, tenant_id)`、`(task_id, tenant_id)` 等外键升级为 `(fk_id, project_id, tenant_id)` 复合外键，`ON DELETE RESTRICT`。即使服务层被绕过，数据库仍拒绝跨项目引用。

> 说明：`engineering_status_history` 为多态历史表（`object_type` + `object_id`），无法用单一 SQL 外键表达，改用 `BEFORE INSERT/UPDATE` 触发器 `check_engineering_status_history_parent()` 校验目标对象在同一租户同一项目下存在，等价实现多态外键完整性。

### 1.3 历史数据

迁移 0010 在建立约束前执行**只读**扫描 `_assert_no_cross_project()`；若发现任何跨项目/跨租户历史关联，迁移**中止**并打印清单，不会自动改写历史数据。运营侧先用 `scripts/scan_data_integrity.py` 诊断并按建议人工处理，再重跑迁移。

---

## 2. 工程对象状态机

### 2.1 状态定义与转换矩阵

状态为强类型 `Literal`（`app/modules/equipment/schemas.py`）；转换表集中管理（`*_TRANSITIONS`），**普通 PATCH 不再接受 `status` 字段**，任意 status 字符串均被忽略；状态变更只能经领域服务 `transition_*()`。

#### Equipment（设备）

| 当前 | 允许目标 | 说明 |
| --- | --- | --- |
| planned | ordered / delivered / installed / accepted | 计划可跳级至任意推进阶段 |
| ordered | delivered / installed / accepted | |
| delivered | installed / accepted | |
| installed | accepted | |
| accepted | —（终态） | |

操作者：`equipment.manage`。`reason` 可选。前置条件：对象存在、属于当前租户/项目。

#### Point（点位）

| 当前 | 允许目标 |
| --- | --- |
| open | in_progress / installed / tested |
| in_progress | installed / tested |
| installed | tested |
| tested | —（终态） |

操作者：`equipment.point.manage`。`reason` 可选。

#### ConstructionRecord（施工记录）

| 当前 | 允许目标 | 说明 |
| --- | --- | --- |
| recorded | in_progress / completed / cancelled | |
| in_progress | completed / cancelled | |
| completed | —（终态） | 转换至 completed 时进度置 100 |
| cancelled | —（终态） | |

操作者：`construction.record.manage`。`reason` 可选。

> 兼容性：v0.3.0 设备目标值集（planned/ordered/delivered/installed/accepted）与点位（open/in_progress/installed/tested）保持不变；施工记录新增 `in_progress`/`cancelled`，保留 `recorded`→`completed` 原路径，前端「标记完成」语义不变。

### 2.2 API

| 方法 | 路径 | 权限 | 请求体 | 响应 |
| --- | --- | --- | --- | --- |
| POST | `/api/v1/equipment/{id}/transitions` | equipment.manage | `{to_status, reason?}` | `StatusTransitionResult` |
| POST | `/api/v1/points/{id}/transitions` | equipment.point.manage | `{to_status, reason?}` | `StatusTransitionResult` |
| POST | `/api/v1/construction-records/{id}/transitions` | construction.record.manage | `{to_status, reason?}` | `StatusTransitionResult` |

`StatusTransitionResult{object_type, object_id, from_status, to_status, status}`。

稳定错误：

| 场景 | HTTP | code |
| --- | --- | --- |
| 非法转换 | 422 | `illegal_transition`（details: from/to） |
| 目标等于当前（no-op） | 409 | `status_noop` |
| 对象不存在 / 跨租户不可见 | 404 | `not_found` |
| 权限不足 | 403 | `forbidden` |

### 2.3 并发安全

状态转换在**单个事务内**使用 `SELECT ... FOR UPDATE` 行锁（`repository.get_{equipment,point,record}_for_update`）：先锁行、读取当前状态、校验转换、写入新状态与历史、写审计，一起提交。并发发起同一转换时只有一个成功，另一个看到已变更的状态并得到 `illegal_transition`/`status_noop`，不会丢失更新或产生非法状态。冲突不静默覆盖；重试策略为「重新拉取对象当前状态后再决定」。

### 2.4 状态历史

表 `engineering_status_history`（与状态变更同事务写入）：`id, tenant_id, project_id, object_type(equipment|point|construction_record), object_id, from_status, to_status, reason, actor_user_id, request_id, created_at`。`request_id` 复用现有请求关联 ID。同时写审计事件 `{object_type}.status.change`（含 from/to）。

---

## 3. 批量导入

### 3.1 事务策略（全批原子）

沿用 v0.3.0「全有或全无」契约：任一行阻断性错误 → 整批 0 落库，返回错误清单。流程：请求级权限/项目归属 → 行数与结构校验（`MAX_IMPORT_ROWS = 1000`）→ 批次内重复检测 → 数据库已有编码冲突检测（`IN` 查询，按唯一索引，**不再无界预加载**）→ 外键/项目归属校验 → 事务内写入 → 提交。任何异常 / `IntegrityError` 回滚全部本批。

### 3.2 并发与唯一约束

数据库唯一约束 `uq_equipment_proj_code` / `uq_location_points_proj_code` 为最终防线；并发导入相同编码触发 `IntegrityError`，服务捕获后回滚本批、写失败审计、转换为稳定 `ConflictError`（code `equipment_import_conflict` / `point_import_conflict`），不泄露 SQL/原始异常。当前不做跨请求幂等键（无需持久化 idempotency key 的契约变更）；重复提交相同批次等价于再次导入并按唯一约束拒绝重复行。

### 3.3 结果结构（向后兼容）

```jsonc
{
  "imported": 0,
  "errors": ["row 3: code 重复（批次内）"],   // 保留原字符串列表
  "failed": 3,
  "rolled_back": true,
  "batch_id": "<uuid>",
  "error_details": [
    {"row": 3, "field": "code", "type": "duplicate_in_batch", "message": "..."}
  ]
}
```

错误类型：`too_many_rows`、`duplicate_in_batch`、`duplicate_existing`、`invalid_reference`、`conflict`。不含堆栈或敏感参数。

### 3.4 审计

导入成功/失败均写审计，含 `batch_id`、`row_count`、`imported`、`rolled_back`、`result`；不复制整批业务数据进日志。

---

## 4. 审计与可追溯性

- 更新操作审计 metadata 含 `changed_fields` 与实际 `before`/`after`（仅变更字段），由 `app/modules/audit/diff.py:build_diff()` 生成。无变更时不记录冗余值。
- 敏感字段（password/secret/token/credential/private_key/api_key/signature/signed_url/authorization）值脱敏为 `***redacted***`。
- 审计与业务操作同事务；审计写失败则业务变更不静默成功（同一事务回滚）。
- `audit_events` 保持只追加（REVOKE UPDATE/DELETE，迁移 0004）；普通业务 API 不可读写篡改。跨租户不可见（RLS）。
- 覆盖：设备/点位/施工记录 创建、更新、状态转换、批量导入成功与失败、绑定关系变更。

---

## 5. 历史数据扫描

`backend/scripts/scan_data_integrity.py`（默认只读、仅 SELECT）：

- 检测跨项目关联、孤儿引用、租户/项目不一致、非法状态值。
- 逐条输出 `object_id / tenant_id / project_id / detail / suggestion`；`--json` 结构化输出；有发现时退出码 1。
- **不自动修复**；修复须显式授权、可审计、可回滚，禁止猜测正确项目批量改写。

用法：

```bash
MIGRATION_DATABASE_URL=postgresql+psycopg://<migration-role>@host/db \
  python backend/scripts/scan_data_integrity.py [--json]
```

---

## 6. 测试

- 跨项目隔离：`tests/integration/test_v031_integrity.py`（9）
- 状态机与并发：`tests/integration/test_v031_state_machine.py`（11）
- 批量导入：`tests/integration/test_v031_import.py`（8）
- 审计：`tests/integration/test_v031_audit.py`（8）
- 迁移：`tests/db/test_migration_fresh_install.py`、`tests/db/test_migration_upgrade.py`（HEAD → 0010）
- RLS/租户：`tests/db/test_rls_migrations.py`（含 `engineering_status_history`）
