# v0.7.0 领域设计（DOMAIN_DESIGN）

- 版本：v0.7.0（项目级角色权限生效 + 设备型号与位置层级主数据）
- 分支：`feature/v0.7.0-permissions-and-masterdata`
- 日期：2026-12-16
- 关联：[ADR-022 设备型号定义与现场实例分离](../../adr/ADR_LOG.md)、[ADR-023 位置物化路径树](../../adr/ADR_LOG.md)、[BASELINE_REPORT.md](./BASELINE_REPORT.md)、[DOMAIN_GAP_ANALYSIS.md](./DOMAIN_GAP_ANALYSIS.md)

本文件只描述**本版本真实交付**的模型与规则；v0.6.0 的调试验收闭环见 [`docs/releases/v0.6.0/DOMAIN_DESIGN.md`](../v0.6.0/DOMAIN_DESIGN.md)。

---

## 1. 本版本交付的两个领域能力

### 1.1 项目级角色权限真正生效（GAP-060-001 关闭）

权限解析从「只看租户级 membership」变为「租户级 + 请求所指项目的 project-scope 角色」两层合并。

| 机制 | 适用路由 | 实现 |
| --- | --- | --- |
| `project_access(permission)` | 路径含 `{project_id}` 的路由（约 45 条） | `ensure_project_in_tenant` → 404；合并该项目 active 成员的 project-scope 角色权限；`_check_permission` |
| `project_access_by_row(...)` | 资源 id 型路由（8 个 router 共 68 处） | 从 `Request.path_params` 取 id → `row_project_id(Model)` 按 `(id, tenant_id)` 查行的 `project_id` → 查不到 = 404 `{label} not found` → 合并 → `_check_permission` |

**权限是加性的（additive）**：

- 租户级权限**仍然有效**——租户 `member` 在自己不是成员的项目上依然可以 `read`（v0.6.0 及更早的行为不变，`tests/security/test_v020_cross_tenant.py` 的「member 可读项目 200」口径保持）。
- 项目级角色权限**只在该项目内生效**——同一用户在项目 B 没有 `project_manager` 成员身份时，`wbs.manage` 等仍被 403 拒绝。
- 移除项目成员（`status='removed'` 或 `deleted_at` 非空）后，项目权限**即时失效**（下一次请求即 403）。
- 跨租户与不存在统一返回 **404**，不泄露资源存在性。

**刻意未改造的端点**（保持 `tenant_access`，见 GAP-070-001/005）：`documents`（`FileObject.project_id` 可为 NULL）、`audit`、`gc`、`organization`、`tenancy`、`identity`、`workbench` 汇总类——这些本就是租户级主数据或管理员操作。

### 1.2 设备型号主数据（GAP-060-002 关闭）

**核心区分：型号是「定义」，设备是「现场实例」。**

| 概念 | 表 | 作用域 | 关键约束 |
| --- | --- | --- | --- |
| 设备型号（定义） | `equipment_models` | **项目级** | `UNIQUE (tenant_id, project_id, code)`；`status ∈ {active, archived}`；软删除 `deleted_at` |
| 设备实例（现场） | `equipment` | 项目级 | 既有 `UNIQUE (tenant_id, project_id, code)`；新增可空 `model_id` |

- `equipment.model_id` → **复合外键** `(model_id, tenant_id) → equipment_models(id, tenant_id)`，跨项目引用被 DB 直接拒绝。
- 既有自由文本列 `Equipment.model` / `brand` / `spec` **保留不删**：存量数据、CSV 导入路径与既有测试都不受影响；`model_id` 是可选增强，不是强制迁移。
- 型号字段：`code`、`name`、`manufacturer`（厂商）、`model_code`（厂商型号）、`category`、`spec`、`interfaces`（主要接口）、`capabilities`（能力）、`spec_version`（规格版本）、`status`、`remark`、`creator_user_id`。
- `code` 一经创建不可变（`EquipmentModelUpdate` 无 `code` 字段）；`status` 可在 `active ↔ archived` 间切换（归档后仍可被既有设备引用，只是不再出现在默认可选列表）。
- 删除保护：被任何设备引用时 `DELETE` → **409 `equipment_model_in_use`**（`details.equipment_count`）；否则软删除，`GET` 随即 404。

### 1.3 位置层级（GAP-060-003 关闭）

**核心区分：位置是「物理空间」，WBS 是「施工组织分解」——两棵树正交，互不引用。**

| 概念 | 表 | 作用域 | 关键约束 |
| --- | --- | --- | --- |
| 位置节点 | `locations` | **项目级** | `UNIQUE (tenant_id, project_id, code)`、`UNIQUE (tenant_id, project_id, path)` |
| 点位（工程对象） | `location_points` | 项目级 | 既有 `UNIQUE (tenant_id, project_id, code)`；新增可空 `location_id` |

- 树形：`parent_id` + **物化路径 `path`**（形如 `BLD-01/FLR-003/RM-017`），项目内唯一。
- `location_type ∈ {building, floor, area, room, equipment_room, outdoor, other}`，默认 `room`。
- **复合父外键** `(parent_id, project_id, tenant_id) → locations(id, project_id, tenant_id) ON DELETE RESTRICT`：跨项目父子在 DB 层即被拒绝（比 `engineering_systems` 的 `(parent_id, tenant_id)` 更强，因为它同时锁定了项目）。
- `CHECK (parent_id IS NULL OR parent_id <> id)` 禁止自环；应用层再禁止「挂到自己后代」。
- `location_points.location_id` → 复合外键 `(location_id, project_id, tenant_id) → locations(...)`。
- 既有自由文本列 `LocationPoint.floor/area/room/location` **保留不删**。
- 删除三重保护：有子节点 → **409 `location_has_children`**；被点位引用 → **409 `location_in_use`**；否则软删除。
- 移动节点（`PATCH` 改 `parent_id`）会在**同一事务**内重算自身与全部后代的 `path`；移动到自己后代 → **422 `location_parent_invalid`**。

## 2. 实体关系图

```mermaid
erDiagram
    PROJECTS ||--o{ EQUIPMENT_MODELS : "owns (project level)"
    PROJECTS ||--o{ LOCATIONS : "owns (project level)"
    PROJECTS ||--o{ EQUIPMENT : "owns"
    PROJECTS ||--o{ LOCATION_POINTS : "owns"

    EQUIPMENT_MODELS ||--o{ EQUIPMENT : "model_id (optional, composite FK)"
    LOCATIONS ||--o{ LOCATIONS : "parent_id (composite FK, ON DELETE RESTRICT)"
    LOCATIONS ||--o{ LOCATION_POINTS : "location_id (optional, composite FK)"

    TENANTS ||--o{ PROJECTS : "tenant_id (RLS)"
```

## 3. 状态机

### 3.1 设备型号

```mermaid
stateDiagram-v2
    [*] --> active : POST /equipment-models
    active --> archived : PATCH status=archived
    archived --> active : PATCH status=active
    active --> [*] : DELETE（无引用时软删除）
    archived --> [*] : DELETE（无引用时软删除）
    note right of archived
      被设备引用时 DELETE → 409
      equipment_model_in_use
    end note
```

### 3.2 位置节点

```mermaid
stateDiagram-v2
    [*] --> active : POST /locations
    active --> archived : PATCH status=archived
    archived --> active : PATCH status=active
    active --> active : PATCH parent_id（子树 path 重算）
    active --> [*] : DELETE（无子且未被引用，软删除）
    note right of active
      有子 → 409 location_has_children
      被点位引用 → 409 location_in_use
      挂到自己后代 → 422 location_parent_invalid
    end note
```

## 4. 不变量（服务端 + 数据库双重强制）

| # | 不变量 | 强制位置 |
| --- | --- | --- |
| I1 | 型号 `code` 在项目内唯一、创建后不可变 | DB `UNIQUE` + Schema 无 `code` 更新字段 |
| I2 | 型号/位置只属于一个项目，跨项目引用被拒 | DB 复合外键 + 服务端 `ensure_model_in_project` / `ensure_location_in_project`（422） |
| I3 | `equipment.model_id`、`location_points.location_id` 可为空（存量兼容） | DB 列 `NULL` |
| I4 | 位置树无环、无自环 | DB CHECK + 服务端后代检测 |
| I5 | 位置 `path` 与 `parent_id` 始终一致 | 同一事务内子树重算 |
| I6 | 被引用的型号/位置不可硬删 | DB `NO ACTION` + 服务端 409 预检 |
| I7 | 项目成员身份被移除后项目权限立即失效 | `project_access*` 每请求重新查询 `status='active' AND deleted_at IS NULL` |
| I8 | 跨租户资源统一 404，不泄露存在性 | `row_project_id` 按 `(id, tenant_id)` 查询 |
| I9 | 新表强制 RLS 且 `tenant_id` 不可被应用改写 | `ENABLE/FORCE ROW LEVEL SECURITY` + `p_*_tenant_isolation` + `trg_*_tenant_immutable` |
| I10 | 型号/位置的每次变更都留审计 | `record_audit`（`equipment.model.create/update/delete`、`location.create/update/delete`），update 记录 `changed_fields`/`before`/`after` |

## 5. 与既有模型的复用关系（不建平行模型）

| 既有对象 | 本版处置 |
| --- | --- |
| `Equipment` | **复用**，仅新增可空 `model_id` 列 |
| `LocationPoint` | **复用**，仅新增可空 `location_id` 列 |
| `EngineeringSystem`（树） | 不动；与 `locations` 是两个正交维度（专业分类 vs 物理空间） |
| `WbsNode`（树） | 不动；与 `locations` 正交（施工组织 vs 物理空间） |
| `ProjectMembership` / `MembershipRole` / `Role` | **复用**，未新增表；只新增了权限解析路径 |
| `permissions` / `role_permissions` | 复用，新增 4 个权限码（64 → 68） |
| issues / commissioning / acceptance（v0.6.0） | 完全不动 |

**本版没有新建任何模块**——两张新表都归属既有 `equipment` 模块。

## 6. 权限矩阵增量（64 → 68）

| 权限码 | 作用域 | 授予的内建角色 |
| --- | --- | --- |
| `equipment.model.read` | project | tenant_owner、tenant_admin、project_manager |
| `equipment.model.manage` | project | tenant_owner、tenant_admin、project_manager |
| `location.read` | project | tenant_owner、tenant_admin、project_manager |
| `location.manage` | project | tenant_owner、tenant_admin、project_manager |

`quality_inspector`、`member`、`viewer` **不授予**——与它们本就不含 `equipment.*` 的既有口径一致（`viewer` 的只读范围是项目执行与质量，不含设备主数据）。

> 注意：GAP-060-001 关闭后，`project_manager` 作为 **project-scope** 角色，其权限只在自己是成员的项目内生效；租户 owner/admin 仍走租户级全权。

## 7. 指标口径

本版**未新增业务指标**。`GET /projects/{id}/compliance` 的字段与口径与 v0.6.0 完全一致（任务完成率 / 调试通过率 / 问题关闭率 / 验收通过率 / 施工记录确认数 / 点位与设备测试率），各指标独立计算、不相加不平均。查询数由 32 增至 34（新增型号/位置连接），见 [PERFORMANCE_REPORT.md §4.3](./PERFORMANCE_REPORT.md)。
