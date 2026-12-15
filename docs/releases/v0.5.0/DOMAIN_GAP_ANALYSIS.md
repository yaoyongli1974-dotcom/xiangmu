# v0.5.0 领域差距分析 (DOMAIN_GAP_ANALYSIS)

> 基线：main `c25497c`，v0.4.1 tag `8208882`，迁移 head `0012_v041_integrity_hardening`，VERSION `0.4.1`。
> 本文档基于对真实代码（`backend/app/modules/*`、`backend/alembic/versions/*`、`frontend/src/*`、`backend/tests/*`）与
> PostgreSQL 实际 catalog（测试库 `xiangmu_test` @ 0012）的审查，而非仅凭目录名推断。路径规范：v0.4.0/v0.4.1 的评审与发布
> 文档分别位于 `docs/reviews/v0.4.0/` 与 `docs/releases/v0.4.1/`；v0.5.0 统一采用任务书指定的 `docs/releases/v0.5.0/`。

---

## 一、已有业务能力（真实实现，已核对代码与测试）

| 领域 | 模块/表 | 能力 |
| --- | --- | --- |
| 租户与认证 | `identity` / `tenancy`（tenants, users, tenant_memberships, roles, permissions, membership_roles） | JWT 访问/刷新、多租户切换、内置角色、权限目录（53 个权限码、6 个内置角色）、`ensure_permissions` / `create_builtin_roles` |
| 组织 | `organization`（organizations, organization_positions, organization_memberships） | 组织树、岗位、企业成员 |
| 项目 | `project`（projects, project_status_history, project_memberships, project_participants, project_milestones） | 项目主数据、生命周期状态机、参与人（manager/tech/construction/safety/quality/document/member/viewer）、里程碑 |
| 工程系统 | `engineering`（engineering_systems） | 项目内系统树（子系统/设备组/自定义），含父路径、软删除、审计 |
| 设备与点位 | `equipment`（equipment, location_points, equipment_point_bindings, construction_records, engineering_status_history） | 设备台账、点位、绑定（v0.4.1 起带 `project_id` 复合外键）、施工记录及状态机 |
| 施工任务 | `tasks`（project_tasks, task_assignments, task_dependencies, task_status_history） | 任务编码、负责人/复核人（须同租户活跃成员，v0.4.1）、计划/实际时间、依赖（含项目级 advisory 锁防环）、提交审核/审核通过/退回、乐观锁 `version` |
| 质量问题 | `issues`（project_issues, issue_rectifications, issue_reinspections, issue_status_history, issue_comments） | 质量闭环状态机（open→assigned→rectifying→submitted_for_reinspection→accepted/rejected→closed，授权重开）、append-only 整改/复检历史、风险类沿用旧通用状态机 |
| 文件 | `documents`（file_objects） | 上传（MIME 白名单、大小限制、sha256、服务端生成存储 key）、列表分页、下载审计、软删除 |
| 附件证据 | `attachments`（entity_attachments） | 将 `file_objects` 绑定到任务/施工记录/质量问题和整改/复检记录，活动关联部分唯一索引（v0.4.1） |
| 审计 | `audit`（audit_events） | 与业务同事务写入，含 request_id/前后 diff（脱敏）、append-only |
| 工作台 | `workbench` | `GET /workbench/summary`（租户级统计）、`GET /workbench/projects/{project_id}`（项目任务/问题/记录统计 + 最近记录/问题） |
| RLS | 全部租户业务表 | ENABLE + FORCE ROW LEVEL SECURITY + `p_<table>_tenant_isolation` 策略 + `tenant_id` 不可变触发器 |
| 前端 | `frontend/src` | 项目详情（概览/团队/里程碑/任务/问题风险/施工执行/质量闭环/历史）、证据上传组件、工作台 |

---

## 二、可复用领域模型（禁止重复建设）

- `Project` / `ProjectParticipant` / `ProjectMembership` / `ProjectMilestone`：项目主聚合与成员授权。
- `ProjectTask` + 历史/分配/依赖表：执行层。
- `ConstructionRecord`：现场施工记录与证据载体。
- `ProjectIssue` + `IssueRectification` + `IssueReinspection`：质量整改闭环。
- `Equipment` / `LocationPoint` / `EquipmentPointBinding`：设备点位。
- `FileObject` / `EntityAttachment`：文件资产与业务关联。
- `audit_events` / `record_audit` / `build_diff`、`tenant_access` / `path_tenant_access`、`PageParams`/`build_page`、`current_audit_context`。
- 迁移中的 RLS/GRANT/tenant-immutable 循环模板（0010/0011/0012 已固化）与 0010 式只读预检查模式。

> 注：`EngineeringSystem` 是「工程系统分类树」（如视频监控/门禁子系统），不是 WBS。两者语义不同，不得合并或复用表结构。
> 本版本新增 WBS 为独立领域模块，保持工程系统树既有 API 与数据兼容（见 ADR-001）。

---

## 三、缺失能力（v0.5.0 范围）

1. **WBS 工程分解**：无 `wbs_nodes` 表、无树 API、无变更历史。`project_tasks` 无 `wbs_node_id`。
2. **工程量管理**：无 `quantity_items`、无版本/变更记录、无完成量申报与确认实体。
3. **关联**：任务无法关联 WBS 节点，也无法关联工程量条目；无「完成量申报→确认」业务闭环。
4. **进度与偏差**：`workbench` 仅有任务/问题/记录计数，无 WBS/工程量维度、无计划与实际日期偏差、无关键工程量完成情况、无风险聚合清单。
5. **项目执行工作台**：前端无独立执行视图（WBS 树/工程量列表/待办/风险提示）；现有项目详情缺少 WBS、工程量、完成量确认入口。
6. **附件生命周期与 GC**：无 `file_gc_*` 表、无 GC 状态机、无受控 CLI、无租约/重试/审计；且 `documents.delete_document` 当前**软删除后立即物理删除存储对象**，与「业务删除≠物理删除」原则冲突（见 ADR-004）。
7. **存储安全**：`LocalStorage` 删除未校验 symlink/对象身份；无 S3 兼容适配器（仅 local）。任务书允许 local 为当前实现、S3 为契约测试要求的适配器契约；本版本实现 local 真实删除的安全边界 + 定义 `StorageBackend` 契约测试。
8. **权限**：无 WBS/工程量/GC 相关权限码。

---

## 四、重复模型风险与处理

| 风险 | 处理 |
| --- | --- |
| 用 `engineering_systems` 充当 WBS | 拒绝；新建 `wbs` 模块，ADR-001 |
| 复用 `project_tasks.progress` 作工程量完成率 | 拒绝；工程量独立 `quantity_items` + `quantity_progress_entries`，ADR-002 |
| 在 Task 表复制工程量字段 | 拒绝；通过 `wbs_node_id`（任务→一个 WBS）与 `task_quantity_links`（任务↔工程量多条）关联，ADR-002 |
| 在 `project_issues` 上再加整改字段 | 不适用；质量闭环已具备独立整改/复检表，本版本不扩展 issue 模型（仅读取统计） |
| 另建一套附件/文件表 | 拒绝；GC 仅引用既有 `file_objects`，新增 gc 表以外键关联，ADR-004 |

---

## 五、数据关系（v0.5.0 新增与扩展）

```
projects 1─* wbs_nodes (parent_id 自关联, 同 project/tenant)
projects 1─* quantity_items  (wbs_node_id → wbs_nodes, 可空)
project_tasks *─1 wbs_nodes  (wbs_node_id 可空, 同项目复合外键)
project_tasks *─* quantity_items  (task_quantity_links, 同项目)
quantity_items 1─* quantity_revisions (append-only 变更历史)
quantity_items 1─* quantity_progress_entries (append-only 完成量申报/确认/退回/撤销历史)
wbs_nodes 1─* wbs_node_history (append-only 变更历史)
file_objects 1─* file_gc_jobs (candidate/状态机, tenant 作用域)
```

---

## 六、API 缺口

- WBS：树查询、节点 CRUD、移动、归档、变更历史 —— 缺失。
- 工程量：条目 CRUD、审核（计划→批准）、变更历史、完成量申报/确认/退回/撤销、列表分页筛选 —— 缺失。
- 任务：`wbs_node_id` 创建/更新/输出字段；任务↔工程量关联；按 WBS 筛选 —— 缺失。
- 进度与工作台：`GET /workbench/projects/{id}` 扩展（或新增 `/projects/{id}/execution`）返回 WBS/工程量/偏差/风险/待办；风险聚合接口 —— 缺失。
- GC：scan/dry-run/enqueue/execute/retry/cancel/inspect（CLI 为主，可选只读 API），并修正 `DELETE /documents/{id}` 不再直接物理删除 —— 缺失。
- 错误码：`wbs_node_cycle`、`wbs_parent_project_mismatch`、`wbs_node_in_use`、`quantity_overrun`、`quantity_version_conflict`、`gc_lease_lost`、`gc_not_eligible`、`gc_invalid_path` 等。

---

## 七、数据迁移风险

- 既有 `project_tasks` / `construction_records` / `project_issues` 数据需保持兼容：新增列全部可空或带默认值（`tasks.wbs_node_id` 可空）。
- 新增表全部遵循既有 RLS/FORCE RLS/tenant-immutable 模板 + `app_runtime` 授权；历史表 append-only 授权（仅 SELECT,INSERT）。
- 已有 `file_objects` 不做破坏性修改；`file_gc_jobs` 不预置候选，不自动进入删除状态（任务书要求）。
- `documents.delete_document` 行为变更需说明：由「删除关联+立即物理删除」改为「软删除 FileObject，待 GC 核验后回收」，属行为兼容性调整，须在 API 契约与 CHANGELOG 明确，并保留现有测试语义（删除后列表不可见、下载 404）。
- 迁移需提供只读预检查（跨项目 WBS 父节点等，虽为新表无历史脏数据）；提供 downgrade 或说明不可逆原因。

---

## 八、本版本明确不建设

- 财务会计、工资与劳务结算、复杂供应链采购；
- 完整 BIM 模型引擎、大规模 AI 施工计划；
- BuildOrder 内部模块重构或代码合并（仅保留 API/事件集成边界）；
- 无业务基础的服务拆分、复杂多级企业预算；
- WBS/工程量版本化（revision 多版本并行）—— 仅实现当前值 + append-only 变更历史（P1 范围内「变更记录」已覆盖；不建设历史版本回放）。

---

## 九、测试基线（验证）

- 后端：239 passed（`cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 .venv/bin/python -m pytest -q tests`）；
- 前端：32 passed；ruff/mypy --strict 清洁；e2e 14/14；
- 数据库测试库 `xiangmu_test` 迁移 head = `0012_v041_integrity_hardening`。
