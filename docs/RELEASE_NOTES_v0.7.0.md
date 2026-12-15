# Xiangmu v0.7.0 Release Notes

**Theme:** 项目级角色权限真正生效 + 设备型号主数据 / 位置层级树

**Baseline:** `22fe1ff` (v0.6.0) → `b7a8a4b` (v0.7.0 merge, PR #22)

## What's New

### 项目级角色权限生效（关闭 GAP-060-001 / P1）
- 新增 `project_access(permission)`（路径含 `{project_id}` 的路由）与
  `project_access_by_row(...)`（资源 id 型路由，按 `(id, tenant_id)` 解析行的项目）两个依赖，
  在每个请求上把该用户在该项目上 active 的 project-scope 角色权限**合并**进 principal。
- 权限**加性**：租户级权限仍然有效；移除项目成员后项目权限**即时失效**；
  跨租户/不存在统一 **404**，不泄露存在性。
- 修正 `load_permissions` 原有 project 分支 SQL bug（`membership_id` 与
  `project_membership_id` 同时 AND，永远查空）。
- 路由改造：所有 `/projects/{project_id}` 路由（约 45 条）+ 8 个 router 共 **68** 处资源 id 路由。
- 未改造（刻意）：`documents`（`FileObject.project_id` 可为空）、`audit`、`gc`、`organization`、
  `tenancy`、`identity`、`workbench` 汇总类——本就是租户级主数据/管理操作。

### 设备型号主数据（关闭 GAP-060-002 / P2；ADR-022）
- 新表 **`equipment_models`**（项目级主数据）：厂商 / 厂商型号 / 规格 / 接口 / 能力 / 规格版本 /
  状态（`active`/`archived`）/ 软删除。**唯一 `(tenant_id, project_id, code)`**。
- `equipment.model_id` 可空列 + **复合外键** `(model_id, tenant_id)`；既有自由文本列
  `model/brand/spec` 保留不删。
- 5 个端点：`GET/POST /projects/{id}/equipment-models`、`GET/PATCH/DELETE /equipment-models/{model_id}`。
- 被设备引用时删除 → **409 `equipment_model_in_use`**；未引用软删。
- `PATCH` 可改 `status`（归档/恢复），`code` 不可变。

### 位置层级（关闭 GAP-060-003 / P2；ADR-023）
- 新表 **`locations`**：单表树 + 物化路径 `path`（形如 `B1/F1/R101`，项目内唯一），
  `location_type ∈ {building, floor, area, room, equipment_room, outdoor, other}`。
- **复合父外键** `(parent_id, project_id, tenant_id) → locations(...) ON DELETE RESTRICT`
  （比 `engineering_systems` 更强：同时锁定项目）。
- `location_points.location_id` 可空列 + 复合外键；既有 `floor/area/room/location` 列保留。
- 移动节点在同一事务内重算自身与全部后代 `path`；自为父/挂到后代 → 422 `location_parent_invalid`；
  有子 → 409 `location_has_children`；被点位引用 → 409 `location_in_use`。
- 5 个端点：`GET/POST /projects/{id}/locations`、`GET/PATCH/DELETE /locations/{location_id}`。

### 权限目录 64 → 68
新增 `equipment.model.read`、`equipment.model.manage`、`location.read`、`location.manage`，
**只授予** `tenant_owner` / `tenant_admin` / `project_manager`（内建）。

### 前端
- 新增 `frontend/src/api/masterdata.ts`（10 个函数）；`api/types.ts` 补类型。
- `ProjectEngineeringTab.tsx` 新增「设备型号」「位置层级」区块（含编辑/删除二次确认），
  设备表单增加型号下拉、点位表单增加位置下拉，表格增加型号编码/所属位置列。
- 新增 10 个前端测试（`src/test/engineering-masterdata.test.tsx`）。

## Database Migration

- **0015_v070_master_data**（down `0014_v060_commissioning`）：
  2 新表 + ENABLE/FORCE RLS + 租户隔离策略 + tenant_id 不可变触发器 +
  `equipment.model_id` / `location_points.location_id` 两可空列与复合外键 +
  权限种子 64→68 + 对称 downgrade（保留既有业务行）。
- 向前兼容：v0.6.0 数据完整保留，新列为 NULL。

## Testing

| Suite | Result |
| --- | --- |
| Backend (real PG17) | **313 passed** (baseline 297 + new 16) |
| Frontend (vitest) | **54 passed** (baseline 44 + new 10) |
| E2E (real stack) | **17 passed** (baseline 16 + new 1) |
| Ruff + mypy strict | **All checks passed** / 106 files no issues |
| Version consistency | **PASS (0.7.0)** |
| Performance (13 endpoints × 30) | **0 errors**; models p50 11.67ms, locations p50 12.19ms (11 queries) |
| semgrep (p/python ERROR) | **0 findings (106 files)** |
| npm audit --omit=dev | **0 vulnerabilities** |
| CI (PR #22) | **All jobs pass** |

## Known Limitations

- **GAP-070-001 (P2, controlled)**: `documents` endpoints still check tenant-level permissions only
  (intra-tenant cross-project visibility, never cross-tenant) because `FileObject.project_id` may be NULL.
  Target v0.8.0.
- **GAP-070-002 / 003 / 004 / 005 (P3)**: no tenant-wide shared model catalogue; no model↔system
  association table; location tree and WBS coexisting (documented as orthogonal); invite endpoint
  still requires the two-step grant for project-scope roles.
- Local scans not run: gitleaks / filesystem-scan / sbom / semgrep auto (covered by CI).

## Upgrade

```bash
# From v0.6.0
git checkout v0.7.0
cd backend && alembic upgrade head
```

## Breaking Changes

None. All v0.6.0 capabilities preserved; the only behavioural change is that project-scope
role permissions now take effect on their project's routes (the intended fix).

---

**Full evidence:** `docs/releases/v0.7.0/` (BASELINE_REPORT, DOMAIN_GAP_ANALYSIS, DOMAIN_DESIGN,
ARCHITECTURE_DECISIONS, SECURITY_REPORT, PERFORMANCE_REPORT, TEST_REPORT, perf_raw.json)
