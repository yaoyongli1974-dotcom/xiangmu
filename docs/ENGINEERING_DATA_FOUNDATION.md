# 工程数据底座（v0.3.0）

> 状态：v0.3.0 交付 | 关联：[DOMAIN_MODEL](./DOMAIN_MODEL.md)、[API_CONTRACTS](./API_CONTRACTS.md)、[DATABASE_SCHEMA](./DATABASE_SCHEMA.md)、[RBAC_MATRIX](./RBAC_MATRIX.md)
> 与 `app/modules/engineering`、`app/modules/equipment` 及迁移 `0009_v030_engineering_equipment` 完全一致。

## 1. 目标

在 v0.2.0「企业组织 + 项目生命周期 + 任务/问题协同」之上，建立弱电智能化/建筑智能化施工的专业数据底座：**工程系统 → 设备 → 点位 → 施工记录**。所有实体 tenant 隔离、接入 RLS、审计与权限矩阵。

## 2. 边界

- 本平台负责：工程系统树、设备台账、点位、设备-点位绑定、施工记录（执行层记录）。
- 不负责：资料编制/模板/表格导出（筑序 BuildOrder 独立系统）。
- 所有实体均归属 tenant + project，跨租户/跨项目访问由 RLS 与服务层双重拒绝。

## 3. 实体模型

### 3.1 EngineeringSystem（工程系统，`engineering_systems`）
树形结构（弱电系统/子系统/设备组层级）。字段：tenant_id、project_id、parent_id（自引用）、code、name、category、path、sort_no、description、status。约束：`uq_engineering_systems_proj_code(tenant,project,code)`、`uq_engineering_systems_proj_path(tenant,project,path)`、复合外键指向 project 与父系统。软删除；存在子节点时禁止删除（409 `system_has_children`）。

### 3.2 Equipment（设备台账，`equipment`）
字段：tenant_id、project_id、system_id（可选）、code、name、category（material/equipment/main_material/auxiliary/finished）、spec/model/brand/unit、quantity `NUMERIC(18,3)`（≥0）、status（planned/ordered/delivered/installed/accepted）、remark、creator_user_id。约束：`uq_equipment_proj_code(tenant,project,code)`、复合外键（project/system）。

### 3.3 LocationPoint（点位，`location_points`）
字段：tenant_id、project_id、system_id（可选）、code、name、floor/area/room/location、status（open/in_progress/installed/tested）、remark。约束：`uq_location_points_proj_code`、复合外键（project/system）。

### 3.4 EquipmentPointBinding（设备-点位绑定，`equipment_point_bindings`）
字段：tenant_id、equipment_id、point_id、quantity `NUMERIC(18,3)`（≥0）、status。约束：`uq_ep_bindings_equip_point(equipment_id, point_id)`、复合外键（equipment/point）。绑定须同项目。

### 3.5 ConstructionRecord（施工记录，`construction_records`）
字段：tenant_id、project_id、point_id/equipment_id/task_id（可选）、record_type（install/positioning/wiring/test）、content、progress（0–100）、status（recorded/completed）、recorded_by、recorded_at。约束：进度 CheckConstraint、复合外键（project/point/equipment/task）。

## 4. API 契约

| 方法 | 路径 | 权限 |
| --- | --- | --- |
| GET | `/api/v1/projects/{project_id}/systems` | engineering.system.read |
| POST | `/api/v1/projects/{project_id}/systems` | engineering.system.manage |
| PATCH | `/api/v1/systems/{system_id}` | engineering.system.manage |
| DELETE | `/api/v1/systems/{system_id}` | engineering.system.manage |
| GET | `/api/v1/projects/{project_id}/equipment` | equipment.read |
| POST | `/api/v1/projects/{project_id}/equipment` | equipment.manage |
| POST | `/api/v1/projects/{project_id}/equipment/import` | equipment.import |
| GET/PATCH | `/api/v1/equipment/{equipment_id}` | equipment.read / manage |
| GET/POST | `/api/v1/equipment/{equipment_id}/bindings` | equipment.point.read / manage |
| DELETE | `/api/v1/bindings/{binding_id}` | equipment.point.manage |
| GET/POST | `/api/v1/projects/{project_id}/points` | equipment.point.read / manage |
| POST | `/api/v1/projects/{project_id}/points/import` | equipment.point.import |
| GET/PATCH | `/api/v1/points/{point_id}` | equipment.point.read / manage |
| GET/POST | `/api/v1/projects/{project_id}/construction-records` | construction.record.read / manage |
| PATCH | `/api/v1/construction-records/{record_id}` | construction.record.manage |
| POST | `/api/v1/equipment/{equipment_id}/transitions` | equipment.manage |
| POST | `/api/v1/points/{point_id}/transitions` | equipment.point.manage |
| POST | `/api/v1/construction-records/{record_id}/transitions` | construction.record.manage |

> v0.3.1 起：设备/点位/施工记录的状态**只能经 `/transitions` 端点变更**（请求体 `{to_status, reason?}`，
> 响应 `StatusTransitionResult{object_type,object_id,from_status,to_status,status}`）。PATCH 更新**不再接受** `status` 字段，
> 任意 status 字符串被忽略；非法转换 422 `illegal_transition`、no-op 409 `status_noop`。详见
> [ENGINEERING_INTEGRITY_HARDENING_v0.3.1](./ENGINEERING_INTEGRITY_HARDENING_v0.3.1.md)。

批量导入为**全有或全无**：任一行错误则整批 0 写入并返回错误清单。v0.3.1 结果结构向后兼容地扩展为
`ImportResult{imported, errors:list[str], failed, rolled_back, batch_id, error_details:[{row,field,type,message}]}`，
单批上限 `MAX_IMPORT_ROWS=1000`，并发冲突转为稳定 `409`（`equipment_import_conflict` / `point_import_conflict`）。

## 5. 安全

- 5 张新表全部 FORCE RLS + 租户隔离策略 + tenant_id 不可变触发器。
- 服务层校验 project/equipment/point 归属，跨租户/跨项目引用被拒。
- 审计动作：engineering.system.create/update/delete、equipment.create/update/import、equipment.point.create/update/import、equipment.binding.create/delete、construction.record.create/update。

## 6. 前端

项目详情「工程系统」标签页（`ProjectEngineeringTab`）：工程系统树 + 设备台账 + 点位 + 施工记录四个子视图，全部真实 API，含加载/空/错误状态与权限 gating。

## 7. 测试

- 后端集成：`tests/integration/test_v030_engineering.py`（8）
- 跨租户安全：`tests/security/test_v030_cross_tenant.py`（7）
- 前端：`src/test/engineering-tab.test.tsx`（3）
- E2E：`e2e/engineering-workflow.spec.ts`（系统→设备→点位→施工记录 + 隔离 + 审计）
