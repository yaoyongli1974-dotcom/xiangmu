# v0.7.0 架构决策记录（ARCHITECTURE_DECISIONS）

- 版本：v0.7.0
- 分支：`feature/v0.7.0-permissions-and-masterdata`
- 日期：2026-12-16
- 编号连续性：v0.6.0 使用 ADR-001..009（见 [`docs/releases/v0.6.0/ARCHITECTURE_DECISIONS.md`](../v0.6.0/ARCHITECTURE_DECISIONS.md)），本版使用 **ADR-010..015**；仓库主 ADR 台账 [`docs/adr/ADR_LOG.md`](../../adr/ADR_LOG.md) 中对应条目为 **ADR-022 / ADR-023**（项目级权限修复沿用 GAP 条目记录，未新增台账编号）。

---

## ADR-010 项目级角色权限采用「按请求合并」而非「登录时合并」

**状态**：已采纳

**背景**：`Principal` 在登录/刷新时生成（`identity/service.py`），若在登录时把用户**所有**项目成员的权限都合并进去，项目权限会泄漏到租户级端点（例如一个只在项目 A 当项目经理的用户，会在 `/audit`、`/roles` 等租户级端点上拿到 `wbs.manage` 之外的项目权限集合），并且无法随成员移除即时失效。

**决策**：登录时的 `load_permissions` 保持**只查租户级** membership；项目权限在**每个请求**上按「本请求指向哪个项目」精确合并：

- `project_access(permission)`：路由自带 `{project_id}`。
- `project_access_by_row(...)`：资源 id 型路由，先按 `(id, tenant_id)` 查出行的 `project_id`，查不到即 404。

合并用 `dataclasses.replace` 生成新的 `Principal`（`Principal` 是 frozen dataclass），`permissions` 取并集，`roles` 取并集后排序。

**选择依据**：
1. 精确到项目，权限随成员移除**即时**失效（每次请求重新查 `status='active' AND deleted_at IS NULL`）。
2. 加性合并，不回退既有租户级行为——v0.6.0 及更早的「tenant member 可读项目」断言继续成立。
3. 不需要改 token 结构、不需要新表、不需要缓存失效机制。

**替代方案及否决理由**：
- *登录时合并所有项目权限* —— 权限泄漏到租户级端点 + 移除成员后需等 token 过期才失效。否决。
- *给 token 加 `project_claims`* —— 需要改 token 签发/刷新/校验全链路，且与多项目 membership 的组合爆炸冲突。否决。
- *在 service 层逐个函数里手写项目权限检查* —— 163 处 `tenant_access` 调用点，遗漏即越权，且无法统一审计。否决。

**风险与缓解**：每个请求多一次权限合并查询（走 `ix_project_memberships_tenant_user` 索引）。已在性能基线中实测，p50 无数量级变化（见 PERFORMANCE_REPORT §4.4）。

**影响模块**：`app/core/tenant_dependencies.py`、8 个 router、全部带 `/projects/{project_id}` 的路由。

---

## ADR-011 资源 id 路由用「行解析」依赖，查不到一律 404

**状态**：已采纳

**背景**：约 67 条路由是 `/equipment/{equipment_id}`、`/issues/{issue_id}` 形态，路径里没有 `project_id`，依赖层拿不到项目上下文。

**决策**：新增 `row_project_id(model)` 解析工厂 + `project_access_by_row(path_param=, resource_type=, label=, permission=, resolve=)` 依赖。依赖从 `Request.path_params` 取 id，调 `resolve` 得到 `project_id`；为 `None`（行不存在**或**属于别的租户）时抛 `NotFoundError(f"{label} not found")` → **404**。

**选择依据**：
1. **跨租户与不存在不可区分**——这是仓库既有安全口径（`tests/security/test_authz_idor.py` 依赖 404 而非 403）。
2. 解析发生在权限检查**之前**，因此拒绝审计里记录的是 `resource_type:id`，能定位到具体对象。
3. 用 `Request.path_params` 而不是依赖签名里的 `Path(...)`，避免 FastAPI 在不同路由上因路径参数缺失而 422。

**替代方案及否决理由**：
- *在每个 service 函数里先取行再检查权限* —— 67 个入口，遗漏即越权。否决。
- *用 403 表示「存在但无权」* —— 会向低权限用户泄露资源存在性，与既有口径不一致。否决。
- *给 `tenant_access` 加可选 `project_id` 参数* —— FastAPI 依赖里可选 Path 参数在无该参数的路由上会 422/不匹配。否决。

**已知边界**：`documents` 的 `FileObject.project_id` 可为 `NULL`（租户级文件），按行解析会把它们误判为 404，因此 documents **未改造**，登记为 GAP-070-001（P2，v0.8.0）。

**影响模块**：`tenant_dependencies.py` + equipment / commissioning / engineering / issues / quantity / tasks / wbs / attachments 共 8 个 router、68 处路由。

---

## ADR-012 型号是「定义」、设备是「实例」，且型号表做成项目级

**状态**：已采纳

**背景**：v0.6.0 遗留 GAP-060-002——`Equipment.model/brand/spec` 是自由文本，同一型号在不同设备上可能拼写不一致，无法维护厂商、规格版本、接口能力。

**决策**：
1. 新增 `equipment_models` 表承载**定义**（厂商 / 厂商型号 / 规格 / 接口 / 能力 / 规格版本），`equipment` 行承载**现场实例**，通过可空 `model_id` 引用。
2. `equipment_models` 是**项目级**主数据（带 `project_id`，`UNIQUE (tenant_id, project_id, code)`），不是租户级。
3. 既有自由文本列**保留**，`model_id` 可选，不做存量回填强迁。
4. 不建「型号 ↔ 工程系统」关联表。

**选择依据（项目级而非租户级）**：
1. 仓库**所有**业务表都是 tenant+project 作用域；租户级主数据需要租户级路由，而租户级路由只合并租户权限——project-scope 角色（如 `project_manager`）读不到租户主数据，会造成「能选不能建」。
2. 项目级可直接复用本版的 `project_access` / `project_access_by_row`，不引入第三种权限路径。
3. 项目级作用域天然获得跨项目隔离（复合外键），与既有 RLS 模型一致。
4. 施工企业的型号目录常带项目特殊要求（指定品牌、指定规格版本），项目级更贴近真实业务。
5. 升级到租户级是**可逆的**（加表 + 迁数据），反向则要拆散已建立的项目内引用。

**替代方案及否决理由**：
- *租户级共享型号目录* —— 权限路径不一致（见决策 2），且本版没有跨项目查询型号的真实诉求。**延后**至 v0.8.0+（GAP-070-002）。
- *只加 `model_id` 不建型号表* —— 无法承载厂商/规格版本/接口能力，仍是自由文本。否决。
- *删除自由文本列、强制走型号表* —— 破坏存量数据与 CSV 导入路径，违反「不得以重构为名破坏已有业务能力」。否决。
- *建「型号 ↔ 适用系统」关联表* —— 当前没有按系统过滤型号的查询路径，YAGNI。否决（GAP-070-003）。

**风险与缓解**：项目级导致跨项目重复录入 → 登记为 GAP-070-002（P3），靠「从目录导入」在后续版本解决。

**影响模块**：`equipment` 模块（models/schemas/repository/service/router）、`tenancy/catalog.py`、迁移 `0015`。

---

## ADR-013 位置用「物化路径单表树」，并用复合父外键锁项目

**状态**：已采纳

**背景**：v0.6.0 遗留 GAP-060-003——`LocationPoint` 只有 `floor/area/room/location` 四个自由文本列，无法表达楼栋 → 楼层 → 房间 → 机房的层级，也无法按层级聚合。

**决策**：
1. 单表 `locations` 承载**所有**层级（`location_type` 区分 building/floor/area/room/equipment_room/outdoor/other），不为每层建独立表。
2. 用 `parent_id` + **物化路径 `path`**（`BLD-01/FLR-003/RM-017`）双写；`path` 项目内唯一，排序与前缀查询直接走唯一索引。
3. `parent_id` 用**复合外键** `(parent_id, project_id, tenant_id) → locations(id, project_id, tenant_id) ON DELETE RESTRICT`。
4. 移动节点时在**同一事务**内重算自身与全部后代的 `path`。
5. `location_points.location_id` 可空引用，既有四个自由文本列保留。

**选择依据**：
1. 单表 + `location_type` 避免了「每种位置层级一张表」的重复模型，也避免了宽表里堆 nullable 列。
2. 物化路径让「列出某楼栋下所有房间」变成 `path LIKE 'BLD-01/%'` 的索引扫描，无需递归 CTE。
3. 复合父外键比 `engineering_systems` 的 `(parent_id, tenant_id)` **更强**：它同时锁定了项目，跨项目父子在 DB 层直接 `IntegrityError`，不依赖应用层校验。
4. `ON DELETE RESTRICT` + 服务端「有子 409」预检，给删除加了双重保护。

**替代方案及否决理由**：
- *递归 CTE（只存 `parent_id`，不存 `path`）* —— 每次子树查询都要递归，点位列表按位置聚合会变慢。否决。
- *闭包表 / ltree 扩展* —— 引入新表或新类型，超出「最小必要改造」，且当前层级深度 ≤4。否决。
- *沿用 `engineering_systems` 的 `(parent_id, tenant_id)` 父外键* —— 少了 `project_id` 维度，跨项目父子不会被 DB 拒绝。否决（本版做得更强）。
- *给 `location_points` 直接加 `building/floor_id` 多列* —— 层级硬编码，加不了「机房/室外」，且无法表达任意深度。否决。
- *把位置树建在 WBS 上* —— 位置是物理空间、WBS 是施工组织，语义不同，强行合并会破坏两者的正交性。否决。

**风险与缓解**：双写（`parent_id` + `path`）可能不一致 → 由同一事务内的子树重算保证，并由 `tests/db/test_v070_constraints.py` 的路径前缀唯一与 `tests/integration/test_v070_master_data.py` 的移动重算断言覆盖。

**影响模块**：`equipment` 模块（`locations` 归属其中）、迁移 `0015`。

---

## ADR-014 归档（软状态）而非删除，主数据删除必须「无引用」

**状态**：已采纳

**背景**：型号与位置都是会被其他行引用的主数据，删除语义需要明确。

**决策**：
- `status ∈ {active, archived}`，归档通过 `PATCH {"status": "archived"}` 完成，可逆。
- `DELETE` 只在**无引用**时成功，且是**软删除**（置 `deleted_at`）：
  - 型号被设备引用 → 409 `equipment_model_in_use`（`details.equipment_count`）
  - 位置有子节点 → 409 `location_has_children`
  - 位置被点位引用 → 409 `location_in_use`
- 软删除后 `GET`/`PATCH`/`DELETE` 一律 404（`row_project_id` 与 service 查询都过滤 `deleted_at IS NULL`）。

**选择依据**：
1. 与 `EngineeringSystem`、`Equipment` 等既有主数据的软删除口径一致。
2. 已被引用的主数据硬删会破坏历史引用（`equipment.model_id` 是审计与追溯的一部分），必须拒绝。
3. 归档给了「不再用于新建、但保留历史」的中间态，避免用户为了下架而硬删。

**替代方案及否决理由**：
- *硬删除* —— 破坏既有引用与历史追溯。否决。
- *级联把引用置 NULL* —— 静默丢失历史关联，违反「不得无痕覆盖」。否决。
- *只软删、不校验引用* —— 会让用户误以为删除了就不存在，实际设备仍指向它。否决。

**影响模块**：`equipment/service.py` 的 `delete_equipment_model` / `delete_location`。

---

## ADR-015 不引入「工作流/规则引擎」，权限与主数据校验保持依赖层 + 服务层两段式

**状态**：已采纳

**背景**：本版同时改了权限解析和新增主数据，存在把校验「框架化」的诱惑。

**决策**：
- 权限校验仍在 **FastAPI 依赖层**（`project_access` / `project_access_by_row`），业务归属校验仍在**服务层**（`ensure_model_in_project` / `ensure_location_in_project` / `_ensure_project`），两段式不变。
- 不引入策略引擎、Casbin、OPA、消息队列、后台任务或工作流引擎。
- 审计仍用既有 `record_audit`，与业务写入同事务。

**选择依据**：
1. 与任务书硬约束一致（不引入微服务/消息队列/工作流引擎）。
2. 依赖层负责「能不能进这个端点」，服务层负责「这个对象是不是属于这个项目」——职责清晰，且两层都有测试。
3. 既有 297 个测试全部沿用同一模式，不需要重写。

**替代方案及否决理由**：
- *Casbin/OPA 等策略引擎* —— 引入新依赖与新心智模型，68 个权限码用目录 + 两行查询已足够。否决。
- *把项目权限检查下沉到 Repository 层统一拦截* —— 会改变所有既有查询签名，属大规模无差别重构。否决。

**影响模块**：无新增依赖。

---

## 决策汇总

| ADR | 主题 | 关闭的 GAP |
| --- | --- | --- |
| ADR-010 | 按请求合并项目权限（不登录时合并） | GAP-060-001 |
| ADR-011 | 资源 id 行解析依赖，查不到 404 | GAP-060-001 |
| ADR-012 | 型号=定义/设备=实例，型号表项目级 | GAP-060-002 |
| ADR-013 | 位置物化路径单表树 + 复合父外键 | GAP-060-003 |
| ADR-014 | 归档软状态 + 无引用才可删 | — |
| ADR-015 | 不引入策略/工作流引擎 | — |
