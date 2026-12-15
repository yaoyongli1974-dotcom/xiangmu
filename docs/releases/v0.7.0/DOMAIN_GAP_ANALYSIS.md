# v0.7.0 领域差距与风险矩阵（DOMAIN_GAP_ANALYSIS）

- 版本：v0.7.0
- 分支：`feature/v0.7.0-permissions-and-masterdata`
- 起点基线：`22fe1ffc4ad0e67660f88eb16b3b976562823d6a`（= v0.6.0 发布后的 main）
- 依据：对 `backend/app`、`backend/alembic`、`frontend/src`、`docs/**` 的真实代码审查（路径与行号均实查，非推测）
- 日期：2026-12-16

## 0. 承接自 v0.6.0 的差距项

| 编号 | v0.6.0 结论 | v0.7.0 处置 |
| --- | --- | --- |
| GAP-060-001 | P1 受控：project-scope 内建角色权限不进入 principal | **已关闭**（见 GAP-070-001） |
| GAP-060-002 | P2：设备型号主数据缺失（`Equipment.model/brand/spec` 为自由文本） | **已关闭**（见 GAP-070-002） |
| GAP-060-003 | P2：位置模型扁平（`LocationPoint` 只有 floor/area/room/location 字符串） | **已关闭**（见 GAP-070-003） |
| GAP-060-004 | P2：`docs/architecture/COMMISSIONING_AND_ACCEPTANCE.md` 草稿大于实际交付 | 已在 v0.6.0 文档中插入「实际交付范围」对照，维持 |
| GAP-060-005..010 | 已关闭 | 维持 |

## 1. 本版本新发现的差距

### GAP-070-001：行级项目权限未覆盖 documents 等租户级端点

| 项 | 内容 |
| --- | --- |
| 涉及领域 | 权限 / 文档 |
| 真实代码路径 | `backend/app/modules/documents/router.py`（`POST /documents`、`GET /documents`、`GET /documents/{file_id}/download`、`DELETE /documents/{file_id}`）；`backend/app/core/tenant_dependencies.py`（`project_access_by_row`） |
| 现状证据 | v0.7.0 把 8 个 router 的 68 处资源 id 路由改成了 `project_access_by_row`，但 documents **未改**：`FileObject.project_id` 可为 `NULL`（租户级文件），按行解析项目会把租户级文件误判为 404。因此文档端点仍走 `tenant_access`，只校验租户级权限。 |
| 业务影响 | 持有租户级 `document.download` / `document.delete` 的用户可以访问**任意项目**的文档，即使他不是该项目成员。 |
| 数据一致性影响 | 无：文档归属与 GC 逻辑未变。 |
| 安全与权限影响 | 中等：属于「租户内跨项目可见」，**不跨租户**（RLS 仍强制 `tenant_id` 隔离），故不构成租户逃逸。 |
| 严重等级 | **P2** |
| 修复方案 | 为 documents 引入「行 project_id 为 NULL 时按租户级放行、非 NULL 时按项目级合并」的解析器（`resolve` 返回 `None` 与「行不存在」需区分），或为租户级文件单独建作用域标记。 |
| 是否纳入 v0.7.0 | **否**（受控延后） |
| 延后原因及目标版本 | 需要先区分「行不存在」与「行存在但 project_id 为 NULL」两种 None 语义，属依赖签名变更，影响面大于本版范围。目标 **v0.8.0**。 |

### GAP-070-002：租户级共享设备型号目录缺失

| 项 | 内容 |
| --- | --- |
| 涉及领域 | 设备型号主数据 |
| 真实代码路径 | `backend/alembic/versions/0015_v070_master_data.py`（`equipment_models` 带 `project_id`）；`docs/adr/ADR_LOG.md` ADR-022 决策 4 |
| 现状证据 | 型号表是**项目级**主数据（`UNIQUE (tenant_id, project_id, code)`），同一厂商型号在多个项目中需要重复录入。 |
| 业务影响 | 多项目施工企业在每个新项目里都要重新录入常用摄像头/门禁型号，存在重复劳动与编码不一致风险。 |
| 数据一致性影响 | 低：不同项目各自维护，不会互相污染；但也无法保证跨项目型号编码一致。 |
| 安全与权限影响 | 低：项目级反而更收敛（project-scope 角色可管理本项目目录）。 |
| 严重等级 | **P3** |
| 修复方案 | 新增租户级 `equipment_model_catalog` 主数据 + 项目「从目录导入」动作；或把 `equipment_models` 提升为租户级并加项目引用表。 |
| 是否纳入 v0.7.0 | **否**（刻意决策，见 ADR-022） |
| 延后原因及目标版本 | 涉及作用域升级与既有数据迁移，且需先验证项目级目录的真实使用反馈。目标 **v0.8.0+**，重新评估。 |

### GAP-070-003：型号未建立「适用工程系统」关联

| 项 | 内容 |
| --- | --- |
| 涉及领域 | 设备型号主数据 |
| 真实代码路径 | `backend/app/modules/equipment/models.py`（`EquipmentModel` 无 system 关联表）；`docs/adr/ADR_LOG.md` ADR-022 决策 3 |
| 现状证据 | `EquipmentModel` 只有自由文本 `category`，没有与 `engineering_systems` 的多对多关联；`Equipment.system_id` 才是真正的系统归属。 |
| 业务影响 | 无法在建点位/设备时按工程系统过滤可选型号。 |
| 数据一致性影响 | 无。 |
| 安全与权限影响 | 无。 |
| 严重等级 | **P3** |
| 修复方案 | 新增 `equipment_model_systems` 关联表（`model_id` + `system_id`，均为项目内复合外键）。 |
| 是否纳入 v0.7.0 | **否**（YAGNI，见 ADR-022 决策 3） |
| 延后原因及目标版本 | 当前没有「按系统过滤型号」的真实查询路径；等有明确业务诉求再建，避免过早引入关联表。目标 **v0.8.0+**。 |

### GAP-070-004：位置树与 WBS 双树并存，语义边界靠文档约束

| 项 | 内容 |
| --- | --- |
| 涉及领域 | 位置模型 / WBS |
| 真实代码路径 | `backend/alembic/versions/0015_v070_master_data.py`（`locations` 树）；`backend/app/modules/wbs/*`（`WbsNode` 树） |
| 现状证据 | 平台现在有**两棵独立的树**：`locations`（物理空间：楼栋/楼层/房间）与 `wbs_nodes`（施工分解：工作包/工序）。两者无外键关联，也没有服务端校验阻止用户把同一层级重复维护两遍。 |
| 业务影响 | 用户可能把「3 号楼 2 层」同时建成 WBS 节点和 location 节点，造成理解成本。 |
| 数据一致性影响 | 无直接一致性风险（两树正交，互不引用）。 |
| 安全与权限影响 | 无。 |
| 严重等级 | **P3** |
| 修复方案 | 文档 + UI 明确「位置 = 物理空间归属，WBS = 施工组织分解」；可考虑在 WBS 节点上增加可选 `location_id` 引用（仅作展示，不做约束）。 |
| 是否纳入 v0.7.0 | **否**（本版已通过 ADR-023 与领域文档写明正交关系） |
| 延后原因及目标版本 | 需先收集真实使用反馈确认是否需要 WBS↔位置 引用。目标 **v0.8.0+**。 |

### GAP-070-005：project-scope 角色无法通过邀请端点直接授予

| 项 | 内容 |
| --- | --- |
| 涉及领域 | 权限 / 组织 |
| 真实代码路径 | `backend/app/modules/identity/service.py`（`invite_member` 用 `get_roles_by_codes(..., scope="tenant")`）；`backend/app/modules/project/service.py`（`add_member` 用 `scope="project"`） |
| 现状证据 | `POST /tenants/{id}/memberships` 只接受 tenant-scope 角色，会以 422 `Roles must have scope tenant` 拒绝 `project_manager`/`quality_inspector`/`viewer`；必须先邀请 tenant 角色再 `POST /projects/{id}/members`。 |
| 业务影响 | 两步操作，属可用性问题而非缺陷；现有路径完全可用。 |
| 数据一致性影响 | 无。 |
| 安全与权限影响 | 无（现有约束反而防止了「邀请即获得项目权限」的越权路径）。 |
| 严重等级 | **P3** |
| 修复方案 | 保持现状，或扩展 `InviteMemberRequest` 支持 `project_id` + project-scope 角色（需配套审计与项目成员校验）。 |
| 是否纳入 v0.7.0 | **否**（现有两步路径已通过测试验证） |
| 延后原因及目标版本 | 属产品交互决策，非技术阻碍。目标 **v0.8.0+** 重新评估。 |

## 2. 汇总

| 严重等级 | 数量 | 编号 |
| --- | --- | --- |
| P0 | **0** | — |
| P1 | **0** | — |
| P2 | 1 | GAP-070-001 |
| P3 | 4 | GAP-070-002 / 003 / 004 / 005 |

**结论：P0 = 0，P1 = 0。** 唯一的 P2（GAP-070-001，documents 行级项目权限）不跨租户、不破坏数据一致性，属受控延后并已明确目标版本，不构成发布阻断。

## 3. 未发现的问题（明确说明）

以下方面经真实代码审查**未发现**新差距，如实记录以免被误读为「未审查」：

- 租户隔离：新增两张表均有 `tenant_id` + `ENABLE/FORCE ROW LEVEL SECURITY` + `p_*_tenant_isolation` 策略 + `forbid_tenant_id_change()` 触发器，由 `tests/db/test_v070_constraints.py` 与 `test_v070_upgrade_drill.py` 验证。
- 跨项目引用：`equipment.model_id`、`location_points.location_id`、`locations.parent_id` 三处均为**复合外键**，DB 层拒绝跨项目引用（测试断言 `IntegrityError`）。
- 状态机：型号/位置只有 `active|archived` 的归档语义，没有非法状态跳转面；`code` 不可变，位置 `code` 变更会破坏物化路径，故 `LocationUpdate` 故意不含 `code`。
- 指标口径：本版未新增业务指标，`GET /projects/{id}/compliance` 的口径与 v0.6.0 保持一致（见 PERFORMANCE_REPORT §4.3）。
