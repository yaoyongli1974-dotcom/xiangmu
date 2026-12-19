# 数据库架构 (DATABASE_SCHEMA) — v0.11.1（含 v0.2.0 历史章节）

> 第 1–11 节为 v0.2.0 历史架构说明，保留作历史记录；**当前实际迁移 HEAD 为 `0025_v0111_alert_sched_sec`**，
> 新增表/字段与迁移链以第 12 节（v0.10.0/v0.11.0 增补）及 `backend/alembic/versions/` 为准。
> 本文档与 PostgreSQL 实际结构、Alembic 迁移一致。
> 数据库：PostgreSQL 17，多租户 SaaS，RLS 强制行级隔离。

---

## 一、连接与角色

| 角色 | 用途 |
|------|------|
| `postgres` | 超级用户/owner，`migration_owner` 表属主，运行迁移 |
| `migration_owner` | 迁移执行角色 |
| `app_runtime` | 应用运行角色（非 owner，受 RLS 约束），仅持有 SELECT/INSERT/UPDATE/DELETE |
| `backup_operator` / `restore_operator` | 备份/恢复 |

所有 `app_runtime` 的连接在归还连接池时执行 `RESET ALL`（`app/core/db.py`），避免租户上下文泄漏。

---

## 二、迁移历史

| Revision | 名称 |
|----------|------|
| 0001 | extensions_and_roles |
| 0002 | core_tables |
| 0003 | rls |
| 0004 | audit_append_only |
| 0005 | indexes |
| 0006 | seed_permissions_roles |
| 0007 | session_rotation |
| **0008** | **v020_core_business（HEAD，本版本新增）** |

`0008` 创建全部新业务表 + 扩展 `projects` + RLS 策略 + 授权 + 新增权限种子。

---

## 三、公共 Mixin（`app/db/base.py`）

- `UUIDPrimaryKeyMixin`：`id UUID PRIMARY KEY DEFAULT gen_random_uuid()`（PG `uuid`）。
- `TimestampMixin`：`created_at`/`updated_at` `TIMESTAMPTZ`。
- `SoftDeleteMixin`：`deleted_at TIMESTAMPTZ NULL`。
- 命名约定 `NAMING_CONVENTION`：`ix_/uq_/ck_/fk_/pk_` 前缀。
- 租户复合唯一：`UniqueConstraint(id, tenant_id)` 支持复合外键跨租户安全。

---

## 四、租户与安全基础设施

### 4.1 所有业务表均带 `tenant_id`

每个新业务实体显式声明 `tenant_id FK tenants.id`，并满足租户隔离策略。

### 4.2 RLS 机制（迁移 0003 + 0008 扩展）

- 函数 `app_current_tenant()`：`nullif(current_setting('app.tenant_id'))::uuid`。
- 函数 `app_user_tenant_ids(p_user)`：返回用户可见租户集。
- `forbid_tenant_id_change()` 触发器：禁止已有行 `tenant_id` 被改写。
- 每张租户表强制执行：`ALTER TABLE ... FORCE ROW LEVEL SECURITY` +
  策略 `p_{table}_tenant_isolation USING/WITH CHECK (tenant_id = app_current_tenant())` +
  触发器 `trg_{table}_tenant_immutable`（tenant_id 不可变）。

**受保护的租户表（v0.2.0 共 19 张）：**
`tenant_memberships, sessions, organizations, projects, project_memberships, roles, audit_events,
file_objects, organization_positions, organization_memberships, project_status_history,
project_participants, project_milestones, project_tasks, task_assignments, task_dependencies,
task_status_history, project_issues, issue_comments, issue_status_history`。

### 4.3 审计表不可变

`audit_events` 在 `0008` 中重新撤销 `app_runtime` 的 `UPDATE/DELETE/TRUNCATE`（append-only），
只保留 `SELECT/INSERT`。`GRANT ALL TABLES` 之后必须重新收权（安全回归防护）。

---

## 五、业务表结构

### 5.1 organizations（扩展现有）

| 列 | 类型 | 说明 |
|----|------|------|
| id / tenant_id / parent_id / code / name / path / node_type / sort_no | 现有 | 组织树，`node_type` 默认 `department` |
| 唯一约束 | | `uq_organizations_tenant_code`、`uq_organizations_tenant_path`、复合自引用 FK |

### organization_positions（新）

| 列 | 类型 |
|----|------|
| id, tenant_id | UUID |
| org_id | UUID FK(organizations) |
| code | VARCHAR(64) |
| name | VARCHAR(200) |
| description | VARCHAR(500) NULL |
| sort_no | INT |
| status | VARCHAR(32) 默认 active |
| created_at / updated_at | TIMESTAMPTZ |
| 唯一 | `uq_organization_positions_tenant_org_code (tenant_id, org_id, code)` |

### organization_memberships（新）

| 列 | 类型 |
|----|------|
| id, tenant_id | UUID |
| org_id | UUID FK(organizations) |
| position_id | UUID FK(organization_positions) NULL |
| user_id | UUID FK(users) |
| employee_no | VARCHAR(64) NULL |
| title | VARCHAR(200) NULL |
| status | VARCHAR(32) 默认 active（active/disabled/left） |
| joined_at / left_at | DATE NULL |
| created_at / updated_at | TIMESTAMPTZ |
| 唯一 | `uq_organization_memberships_tenant_user (tenant_id, user_id)` |

### 5.2 projects（v0.2.0 扩展）

| 列 | 类型 |
|----|------|
| id, tenant_id, code, name | 现有 |
| **status** | VARCHAR(32)，默认 `draft`，7 态 |
| project_no | VARCHAR(64) NULL，租户内唯一 |
| project_type / engineering_category | VARCHAR(100) NULL |
| construction_unit / design_unit / supervision_unit / general_contractor | VARCHAR(200) NULL |
| project_manager_id | UUID FK(users) NULL |
| address | VARCHAR(500) NULL |
| **contract_amount** | **NUMERIC(18,2)** NULL |
| planned_start_date / planned_end_date / actual_start_date / actual_end_date | DATE NULL |
| start_date / end_date | DATE NULL（兼容保留） |
| description | VARCHAR(2000) NULL |
| creator_user_id | UUID FK(users) NULL |
| created_at / updated_at / deleted_at | TIMESTAMPTZ |
| 唯一 | `uq_projects_tenant_code`、`uq_projects_tenant_project_no` |

### project_status_history（新，append-only）

| 列 | 类型 |
|----|------|
| id, tenant_id, project_id | UUID |
| from_status / to_status | VARCHAR(32) |
| reason | VARCHAR(1000) NULL |
| actor_user_id / actor_membership_id | UUID NULL |
| created_at | TIMESTAMPTZ |

### project_participants（新）

| 列 | 类型 |
|----|------|
| id, tenant_id, project_id | UUID |
| user_id | UUID FK(users) NULL（外部协作可空） |
| role | VARCHAR(32)：manager/tech/construction/safety/quality/document/member/viewer |
| external_company / external_contact | VARCHAR(200) NULL |
| status | VARCHAR(32) 默认 active |
| joined_at / left_at | DATE NULL |
| 唯一 | `uq_project_participants_project_user (project_id, user_id)`（user_id 非空时） |

### project_milestones（新）

| 列 | 类型 |
|----|------|
| id, tenant_id, project_id, code, name | UUID/VARCHAR |
| description | VARCHAR(1000) NULL |
| target_date / actual_date | DATE NULL |
| progress | INT 默认 0（Check 0-100） |
| status | VARCHAR(32) |
| sort_no | INT |
| creator_user_id | UUID NULL |
| 唯一 | `uq_project_milestones_proj_code (project_id, code)` |

### 5.3 project_tasks（新）

| 列 | 类型 |
|----|------|
| id, tenant_id, project_id, code, name | UUID/VARCHAR |
| description | VARCHAR(2000) NULL |
| assignee_user_id | UUID FK(users) NULL |
| priority | VARCHAR(16)：high/medium/low |
| status | VARCHAR(32)：todo/in_progress/blocked/completed/cancelled |
| progress | INT（Check 0-100） |
| start_date / due_date / completed_date | DATE NULL |
| blocked_reason | VARCHAR(1000) NULL |
| parent_task_id | UUID FK(project_tasks) NULL（自引用子任务） |
| creator_user_id | UUID NULL |
| Check | `ck_..._progress_range (progress 0-100)`、`ck_..._completed_progress (status='completed' AND progress=100 OR status<>'completed')` |
| 唯一 | `uq_project_tasks_proj_code (project_id, code)` |

### task_assignments（新）

| 列 | 类型 |
|----|------|
| id, tenant_id, task_id, user_id | UUID |
| role | VARCHAR(32) |
| assigned_by | UUID NULL |
| assigned_at | TIMESTAMPTZ |
| status | VARCHAR(32) |
| 唯一 | `uq_task_assignments_task_user (task_id, user_id)` |

### task_dependencies（新）

| 列 | 类型 |
|----|------|
| id, tenant_id, task_id, depends_on_task_id | UUID |
| kind | VARCHAR(32) |
| Check | `task_id <> depends_on_task_id`（禁自环） |
| 唯一 | `uq_task_dependencies_task_dep (task_id, depends_on_task_id)` |

### task_status_history（新，append-only）

`id, tenant_id, task_id, from_status, to_status, reason, actor_user_id, actor_membership_id, created_at`。

### 5.4 project_issues（新）

| 列 | 类型 |
|----|------|
| id, tenant_id, project_id, code | UUID/VARCHAR |
| title | VARCHAR(200) |
| description | VARCHAR(2000) NULL |
| kind | VARCHAR(16)：issue/risk |
| category | VARCHAR(64) NULL |
| severity | VARCHAR(16)：critical/high/medium/low |
| status | VARCHAR(32)：open/in_progress/resolved/closed |
| assignee_user_id | UUID NULL |
| task_id | UUID FK(project_tasks) NULL（关联任务） |
| due_date / resolved_date / closed_date | DATE NULL |
| solution | VARCHAR(2000) NULL |
| creator_user_id | UUID NULL |
| 唯一 | `uq_project_issues_proj_code (project_id, code)` |

### issue_comments（新）

`id, tenant_id, issue_id, user_id, content VARCHAR(2000), created_at`。

### issue_status_history（新，append-only）

`id, tenant_id, issue_id, from_status, to_status, reason, solution, actor_user_id, actor_membership_id, created_at`。

### 5.5 保留的基础表（v0.1.0）

`tenants, users, tenant_memberships, sessions, roles, permissions, role_permissions, membership_roles,
audit_events, file_objects`（结构未变）。

---

## 六、索引策略

- 所有 `tenant_id` 外键索引、所有 `project_id`/`task_id`/`issue_id` 外键索引。
- 任务列表按 `(project_id, status)`、`(project_id, due_date)` 常用筛选建立复合索引。
- 问题列表按 `(project_id, status)`、`(project_id, assignee_user_id)` 索引。
- 工作台聚合：`projects(status)`、`project_tasks(assignee_user_id, status)`、`project_issues(status)`、
  `project_milestones(target_date)` 等索引支撑驾驶舱统计，避免全表扫描（N+1 已消除，聚合单次查询）。

---

## 七、数据一致性保证

- 金额一律 `NUMERIC(18,2)`（禁止 float）。
- 任务完成度与状态一致由 **DB CheckConstraint** + 应用校验双重保证。
- 历史表（status_history）append-only，软删除不可用，防覆盖。
- 业务写 + 审计写在同一事务提交（单 commit，审计计数=1，见 `test_v020_constraints`）。
- 状态迁移并发保护：领域服务在事务内读-判-写，非法并发迁移返回 `422`，终态不产生残留历史。

---

## 八、迁移策略

- 新增迁移必须：明确 `revision`/`down_revision`、提供 `downgrade`、`upgrade` 后可重复执行、不丢 v0.1.0 数据。
- `0008` 实测 `upgrade`/`downgrade` 往返成功（`test_migration_upgrade` / `test_migration_fresh_install`）。
- 生产迁移须经授权执行，禁止手工改库。
- 详见 `docs/MIGRATION_PLAN.md`。

---

## 九、v0.3.1 完整性加固（迁移 `0010_v031_integrity_hardening`）

- 复合外键升级：为 `engineering_systems`、`equipment`、`location_points`、`construction_records`、`project_tasks`
  新增 `UNIQUE(id, project_id, tenant_id)`；将 `equipment.system_id`、`location_points.system_id`、
  `construction_records.point_id/equipment_id/task_id` 的外键由 `(fk_id, tenant_id)` 升级为
  `(fk_id, project_id, tenant_id)`，`ON DELETE RESTRICT`。数据库层与服务层共同保证**同租户同项目**归属。
- 状态约束：`equipment.status`、`location_points.status`、`construction_records.status` 增加 `CHECK`，
  限定合法状态枚举。
- 新表 `engineering_status_history`（append-only，多态）：`id, tenant_id, project_id, object_type,
  object_id, from_status, to_status, reason, actor_user_id, request_id, created_at`。FORCE RLS + 租户隔离策略 +
  `tenant_id` 不可变触发器；`BEFORE INSERT/UPDATE` 触发器 `check_engineering_status_history_parent()` 校验目标对象
  同租户同项目存在（多态外键替代）。`app_runtime` 仅 `SELECT,INSERT`，REVOKE UPDATE/DELETE/TRUNCATE。
- 迁移前只读扫描跨项目历史关联，发现即**中止迁移并打印清单**，不自动改写历史数据。


---

## 十、v0.4.0 施工执行与质量闭环（迁移 `0011_v040_construction_quality`）

### 新表（全部 FORCE RLS + 租户隔离策略 + tenant_id 不可变触发器）

- **issue_rectifications**（整改历史，append-only）：id, tenant_id, project_id, issue_id, seq,
  description(2000), evidence_note, rectifier_user_id→users, submitted_at, created_by_user_id, created_at。
  唯一：`UNIQUE(id,tenant_id)`、`UNIQUE(id,project_id,tenant_id)`、`UNIQUE(tenant_id,issue_id,seq)`；
  复合外键 `(issue_id,project_id,tenant_id)→project_issues`。app_runtime 仅 SELECT/INSERT。
- **issue_reinspections**（复检历史，append-only）：id, tenant_id, project_id, issue_id,
  rectification_id, result(passed|rejected), opinion(2000), reject_reason(1000), inspector_user_id→users,
  inspected_at, created_at。唯一/复合外键同上（rectification_id 复合外键→issue_rectifications）。
- **entity_attachments**（施工证据）：id, tenant_id, project_id, entity_type
  (construction_task|construction_record|quality_issue|issue_rectification|issue_reinspection),
  entity_id, file_id→file_objects, evidence_kind(site_photo|before_photo|after_photo|reinspection_photo|
  acceptance_doc|other), note, uploaded_by_user_id, created_at, deleted_at（软删除）。
  复合外键 `(file_id,tenant_id)→file_objects`、`(project_id,tenant_id)→projects`；
  索引 `ix_entity_attachments_entity(entity_type,entity_id)`。

### 既有表扩展

- **project_tasks**：+task_type(CHECK general|install|commissioning|quality|other)、system_id、point_id
  （复合外键 `(ref,project_id,tenant_id)`→engineering_systems/location_points）、reviewer_user_id、
  planned_start_at/planned_end_at、actual_start_at/actual_end_at、submitted_at、updated_by_user_id、
  version(默认1, 乐观锁)。索引：project+status、assignee+status、project+due_date。
- **construction_records**：+record_code（回填 `CR-<id前12位>`，`UNIQUE(tenant_id,project_id,record_code)`）、
  record_date、construction_location、work_quantity NUMERIC(18,3)、quantity_unit、personnel_summary、
  equipment_summary、weather、notes、submitted_by_user_id/submitted_at、reviewed_by_user_id/reviewed_at、
  version。status CHECK 扩展为 recorded|in_progress|completed|cancelled|draft|submitted|confirmed|rejected。
  索引：project+status、task+status、record_date。
- **project_issues**：+issue_type(CHECK construction|installation|equipment|document|other)、location、
  reported_by_user_id、construction_record_id（复合外键→construction_records）、discovered_at、
  rectification_deadline、acceptance_result、current_rectification_id/current_reinspection_id
  （复合外键→整改/复检历史）。task_id 外键升级为 `(task_id,project_id,tenant_id)`；
  新增 `UNIQUE(id,project_id,tenant_id)`。索引：project+status、assignee+status、deadline+status。
- **file_objects**：+`UNIQUE(id,tenant_id)`（作为附件复合外键目标）。

### 权限种子（迁移内幂等）

- 新增 9 权限码（construction.task.review、construction.record.confirm、quality.issue.assign/rectify/
  reinspect/accept/reopen、evidence.read/manage），授予 tenant_owner/tenant_admin/project_manager；
- 为既有租户创建内置角色 `quality_inspector` 并授予复检/验收/证据查看组合权限（共 53 权限、6 内置角色）。

### 迁移安全

- 迁移前对 `construction_records.record_code` 只读回填检查，不破坏既有数据；无 DROP TABLE/COLUMN；
  提供 downgrade（还原 CHECK、删除新列/索引/表/权限授予）。
- 升级演练 `tests/db/test_v040_upgrade_drill.py`：先建 v0.3.1 形态数据 → 升级 → 断言数据保留、
  默认回填、新表 RLS/FORCE RLS、权限 44→53。

---

## 十一、v0.5.0 工程分解 / 工程量 / 执行工作台 / 附件 GC（迁移 `0013_v050_project_execution`）

### 新增表

| 表 | 用途 | 关键约束 / 索引 |
|----|------|----------------|
| `wbs_nodes` | 工程分解树节点 | `(project_id, tenant_id)` 复合外键；`(tenant_id, project_id, code)` 唯一；parent 同项目复合外键；CHECK `node_type ∈ {phase,building,floor,area,work_package,other}`、`status ∈ {active,archived}`、`version ≥ 1`、`parent_id <> id`、`sort_order ≥ 0` |
| `wbs_node_history` | 节点变更历史（append-only） | before/after JSONB；仅 SELECT/INSERT 授权；node 复合外键 |
| `quantity_items` | 工程量项 | `Numeric(18,4)` 计划/批准/完成量；CHECK 三者非负且 `completed ≤ approved`、`version ≥ 1`；`wbs_node_id` 可空复合外键；`(tenant_id, project_id, code)` 唯一 |
| `quantity_revisions` | 工程量变更版本（append-only） | `seq ≥ 1`、change_kind 集合；quantity 复合外键 |
| `quantity_progress_entries` | 完成量申报 | `quantity > 0`；`entry_no` 租户内唯一；CHECK `status ∈ {declared,confirmed,rejected,cancelled}`；确认字段组合 CHECK；task 可空复合外键 |
| `quantity_progress_history` | 申报状态历史（append-only） | entry 复合外键 |
| `task_quantity_links` | 任务↔工程量关联 | `(tenant_id, task_id, quantity_id)` 唯一；两端复合外键 |
| `file_gc_jobs` | 附件回收状态机 | `(tenant_id, file_object_id)` 唯一；CHECK `status ∈ {candidate,pending,leased,deleting,deleted,failed_retryable,failed_terminal,cancelled,protected}`、`attempt_count ≥ 0`；`next_retry_at`、`lease_owner`、`lease_expires_at`、`last_error_code/summary` 索引查询 |

### 扩展列

- `project_tasks.wbs_node_id`：可空，复合外键 `(wbs_node_id, project_id, tenant_id)` → `wbs_nodes`，带索引；
  既有任务保持 NULL（兼容升级，无回填）。

### RLS

8 张新表全部 `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` + `p_<t>_tenant_isolation`
策略（`tenant_id = app_current_tenant()` 双向）+ `tenant_id` 不可变触发器；
append-only 历史表额外 `REVOKE UPDATE, DELETE, TRUNCATE`（app_runtime / restore_operator）。

### 权限种子

6 个新权限码（`wbs.read/manage`、`quantity.read/manage/approve`、`gc.admin`），总数 53 → **59**；
`gc.admin` 仅授予 `tenant_owner` / `tenant_admin`（物理回收为运维操作）。

### 升级 / 回滚

- 升级：`alembic upgrade head`，空库直迁与 v0.4.1 数据升级演练均通过；无 DROP TABLE/COLUMN。
- GC 初始为空，迁移不产生任何待删除任务。
- 回滚：`alembic downgrade 0012_v041_integrity_hardening`（删新表与 `wbs_node_id`、撤销权限码），
  既有数据不受影响。

---

## 十二、v0.6.0 调试验收闭环（迁移 `0014_v060_commissioning`）

> 事实来源：`backend/app/modules/commissioning/models.py` 与
> `backend/alembic/versions/0014_v060_commissioning.py`（revision `0014_v060_commissioning`，
> down_revision `0013_v050_project_execution`，downgrade 对称）。前向仅增量：新列可空、新表起始为空、
> 不改写既有行。

### 12.1 新增表（全部 ENABLE + FORCE RLS + `p_<t>_tenant_isolation` + tenant_id 不可变触发器）

#### commissioning_tasks（调试任务）

| 列 | 类型 | 约束/说明 |
|----|------|------|
| id | UUID | PK，默认 `gen_random_uuid()` |
| tenant_id | UUID | FK tenants.id，非空，索引 |
| project_id | UUID | 非空 |
| system_id / point_id / equipment_id / wbs_node_id / construction_task_id / issue_id | UUID NULL | 各自复合外键 `(fk, project_id, tenant_id)` → engineering_systems / location_points / equipment / wbs_nodes（RESTRICT）/ project_tasks / project_issues |
| task_code | VARCHAR(64) | 非空 |
| name | VARCHAR(200) | 非空 |
| description | VARCHAR(2000) | NULL |
| planned_date | DATE | NULL |
| executed_by_user_id | UUID FK(users) | NULL |
| executed_at | TIMESTAMPTZ | NULL |
| status | VARCHAR(32) | 默认 `planned` |
| result | VARCHAR(32) | NULL：`pass/fail/blocked` |
| issue_id | （见上） | FAIL 时必须非空 |
| result_note | VARCHAR(2000) | NULL |
| version | INT | 默认 1，`version ≥ 1` CHECK |
| created_by_user_id / updated_by_user_id | UUID FK(users) | NULL |
| created_at / updated_at | TIMESTAMPTZ | 非空，默认 now() |

- 唯一：`uq_commissioning_tasks_proj_code (tenant_id, project_id, task_code)`、
  `uq_commissioning_tasks_id_tenant`、`uq_commissioning_tasks_id_project_tenant`。
- CHECK：`commissioning_tasks_status_valid`（planned/executed/passed/failed/blocked/cancelled）、
  `commissioning_tasks_result_valid`、`commissioning_tasks_status_result_consistent`
  （状态与结果一一对应）、**`commissioning_tasks_failure_requires_issue`
  （`result='fail'` ⇒ `issue_id` 非空）**、`commissioning_tasks_version_positive`。
- 索引：`(project_id, status)`、`(project_id, system_id)`、`(issue_id)`、`(construction_task_id)`、`tenant_id`。

#### commissioning_items（检查项）

| 列 | 类型 | 约束/说明 |
|----|------|------|
| id | UUID | PK |
| tenant_id | UUID | FK tenants.id，索引 |
| project_id / task_id | UUID | 非空；`(task_id, project_id, tenant_id)` → commissioning_tasks（RESTRICT） |
| seq | INT | 非空，`seq ≥ 1` |
| name | VARCHAR(200) | 非空 |
| required | BOOLEAN | 默认 false（必检项） |
| result | VARCHAR(32) | NULL：`pass/fail/blocked/not_applicable` CHECK |
| executed_at | TIMESTAMPTZ | NULL |
| note | VARCHAR(1000) | NULL |
| created_at / updated_at | TIMESTAMPTZ | 非空 |

- 唯一：`uq_commissioning_items_id_tenant`、`uq_commissioning_items_task_seq (task_id, seq)`。

#### commissioning_history（执行/状态历史，append-only）

| 列 | 类型 | 约束/说明 |
|----|------|------|
| id | UUID | PK（无 updated_at：仅创建时刻） |
| tenant_id | UUID | FK tenants.id，索引 |
| project_id / task_id | UUID | 非空；`(task_id, project_id, tenant_id)` → commissioning_tasks（RESTRICT） |
| from_status | VARCHAR(32) | NULL，状态枚举 CHECK |
| to_status | VARCHAR(32) | 非空，状态枚举 CHECK |
| from_result / to_result | VARCHAR(32) | NULL |
| reason | VARCHAR(1000) | NULL |
| actor_user_id | UUID FK(users) | NULL |
| request_id | VARCHAR(64) | NULL |
| created_at | TIMESTAMPTZ | 非空，默认 now() |

- **append-only**：迁移对 `app_runtime` 仅 `GRANT SELECT, INSERT`，`REVOKE UPDATE, DELETE, TRUNCATE`
  （`restore_operator` 同样收权）；`backup_operator` 保留 SELECT。
- 索引：`ix_commissioning_history_task (task_id, created_at)`。

#### acceptances（分项/批次验收）

| 列 | 类型 | 约束/说明 |
|----|------|------|
| id | UUID | PK |
| tenant_id | UUID | FK tenants.id，索引 |
| project_id | UUID | 非空 |
| acceptance_code | VARCHAR(64) | 非空 |
| name | VARCHAR(200) | 非空 |
| system_id / point_id / equipment_id / wbs_node_id | UUID NULL | 复合外键 `(fk, project_id, tenant_id)` → engineering_systems / location_points / equipment / wbs_nodes（RESTRICT） |
| scope_note | VARCHAR(2000) | NULL |
| status | VARCHAR(32) | 默认 `draft` |
| conclusion | VARCHAR(2000) | NULL |
| reject_reason | VARCHAR(1000) | NULL |
| acceptance_date | DATE | NULL |
| submitted_by_user_id / submitted_at | UUID FK(users) / TIMESTAMPTZ | NULL |
| decided_by_user_id / decided_at | UUID FK(users) / TIMESTAMPTZ | NULL |
| version | INT | 默认 1，`version ≥ 1` CHECK |
| created_by_user_id / updated_by_user_id | UUID FK(users) | NULL |
| created_at / updated_at | TIMESTAMPTZ | 非空 |

- 唯一：`uq_acceptances_proj_code (tenant_id, project_id, acceptance_code)`、
  `uq_acceptances_id_tenant`、`uq_acceptances_id_project_tenant`。
- CHECK：`acceptances_status_valid`（draft/submitted/accepted/rejected）、`acceptances_status_timestamps`
  （submitted ⇒ submitted_at；accepted ⇒ 签署人+时间；rejected ⇒ reject_reason）、
  **`acceptances_exactly_one_object`（system/point/equipment 恰好一个非空）**、
  `acceptances_version_positive`。
- 索引：`(project_id, status)`、`(project_id, system_id)`、`tenant_id`。

### 12.2 既有表扩展

- **project_issues** 新增 3 个可空对象关联列：
  `system_id` → FK `(system_id, project_id, tenant_id)` → `engineering_systems`、
  `point_id` → FK `(point_id, project_id, tenant_id)` → `location_points`、
  `equipment_id` → FK `(equipment_id, project_id, tenant_id)` → `equipment`；
  各带单列索引 `ix_project_issues_<column>`（迁移以 `ADD COLUMN IF NOT EXISTS` + 约束存在性检查幂等执行）。
- **entity_attachments** 的 `entity_attachments_entity_type_valid` CHECK **只放宽不收紧**：
  新增 `commissioning_task`、`commissioning_item`、`acceptance` 三种实体类型（downgrade 还原为 v0.5.0 词表）。

### 12.3 权限种子与回滚

- 新增 5 权限码：`commissioning.read`、`commissioning.manage`、`commissioning.execute`、
  `acceptance.read`、`acceptance.manage`，总数 59 → **64**；
  tenant_owner/tenant_admin/project_manager 授全部 5 个，quality_inspector 授
  commissioning.read+execute+acceptance.read+manage，member/viewer 授两项 read。
- downgrade：撤销 5 个权限码及授予 → 还原 entity_attachments CHECK → 删 `project_issues` 三列及索引/外键
  → 逆序 drop 4 张新表；既有数据不受影响。


---

## 十三、v0.7.0 主数据：设备型号与位置层级（迁移 `0015_v070_master_data`）

> 对应 ADR-022（型号定义与实例分离）、ADR-023（位置物化路径树），关闭 GAP-060-002 / GAP-060-003。
> 两张新表均为**项目级**主数据（与 `engineering_systems`、`wbs_nodes` 同级），带完整租户隔离。

### 13.1 `equipment_models`（设备型号 / 产品定义）

| 列 | 类型 | 约束 | 说明 |
| ---- | ---- | ---- | ---- |
| id | uuid | PK，默认 `gen_random_uuid()` | |
| tenant_id | uuid | NOT NULL，FK tenants.id，索引 | RLS 键 |
| project_id | uuid | NOT NULL，索引 | |
| code | varchar(64) | NOT NULL | 项目内型号编码 |
| name | varchar(200) | NOT NULL | 显示名 |
| manufacturer | varchar(200) | 可空 | 厂商 |
| model_code | varchar(100) | 可空 | 型号（厂商侧料号） |
| category | varchar(32) | NOT NULL，默认 `equipment` | 复用设备类别词表 |
| spec | varchar(1000) | 可空 | 技术规格 |
| interfaces | varchar(1000) | 可空 | 主要接口 |
| capabilities | varchar(1000) | 可空 | 主要能力 |
| spec_version | varchar(32) | 可空 | 规格版本 |
| status | varchar(32) | NOT NULL，默认 `active` | CHECK `equipment_models_status_valid`：`active/archived` |
| remark | varchar(1000) | 可空 | |
| creator_user_id | uuid | 可空，FK users.id | |
| created_at / updated_at | timestamptz | NOT NULL，默认 now() | |
| deleted_at | timestamptz | 可空 | 软删除 |

- 复合外键 `fk_equipment_models_project_tenant (project_id, tenant_id) → projects(id, tenant_id)`。
- 唯一：`uq_equipment_models_proj_code (tenant_id, project_id, code)`、`uq_equipment_models_id_tenant`、
  `uq_equipment_models_id_project_tenant`（后者是 `equipment.model_id` 复合外键的被引用键）。
- RLS：`ENABLE` + `FORCE`，策略 `p_equipment_models_tenant_isolation`，触发器
  `trg_equipment_models_tenant_immutable`，app_runtime `SELECT/INSERT/UPDATE/DELETE`，backup_operator `SELECT`。

### 13.2 `locations`（项目位置层级树）

| 列 | 类型 | 约束 | 说明 |
| ---- | ---- | ---- | ---- |
| id | uuid | PK，默认 `gen_random_uuid()` | |
| tenant_id / project_id | uuid | NOT NULL，索引 | RLS 键 / 项目归属 |
| parent_id | uuid | 可空 | 父节点 |
| code | varchar(64) | NOT NULL | 项目内唯一 |
| name | varchar(200) | NOT NULL | |
| location_type | varchar(32) | NOT NULL，默认 `room` | CHECK `locations_location_type_valid`：`building/floor/area/room/equipment_room/outdoor/other` |
| path | varchar(1000) | NOT NULL | 物化路径：根=`code`，子=`父path/code` |
| sort_no | integer | NOT NULL，默认 0 | CHECK `>= 0` |
| status | varchar(32) | NOT NULL，默认 `active` | CHECK `locations_status_valid` |
| remark | varchar(1000) | 可空 | |
| created_at / updated_at / deleted_at | timestamptz | | 同上（软删除） |

- 复合外键：`fk_locations_project_tenant (project_id, tenant_id) → projects`；
  **`fk_locations_parent_project_tenant (parent_id, project_id, tenant_id) → locations(id, project_id, tenant_id)`**
  （带 `ON DELETE RESTRICT`，比 `engineering_systems` 的 `(parent_id, tenant_id)` 更强：同租户跨项目挂父也被拒绝）。
- CHECK `locations_no_self_parent`：`parent_id IS NULL OR parent_id <> id`（禁自环）。
- 唯一：`uq_locations_proj_code`、`uq_locations_proj_path`（同项目同路径即同编码，移动子树时由服务层保证）、
  `uq_locations_id_tenant`、`uq_locations_id_project_tenant`。
- 索引：`ix_locations_project_parent (project_id, parent_id)`、`ix_locations_project_type (project_id, location_type)`。
- RLS / 触发器 / 授权同 13.1。

### 13.3 既有表扩展（均为可空列，不回填、不改既有行）

- **equipment** 新增 `model_id uuid NULL` + 索引 `ix_equipment_model_id`，
  复合外键 `fk_equipment_model_project_tenant (model_id, project_id, tenant_id) → equipment_models(id, project_id, tenant_id)`。
  既有自由文本列 `model`/`brand`/`spec` **保留不动**（导入、审计 diff 与前端表单兼容）。
- **location_points** 新增 `location_id uuid NULL` + 索引 `ix_location_points_location_id`，
  复合外键 `fk_location_points_location_project_tenant (location_id, project_id, tenant_id) → locations(id, project_id, tenant_id)`。
  既有 `floor`/`area`/`room`/`location` 文本列**保留不动**。

### 13.4 权限种子与回滚

- 新增 4 权限码：`equipment.model.read`、`equipment.model.manage`、`location.read`、`location.manage`，
  总数 64 → **68**；授予 `tenant_owner` / `tenant_admin` / `project_manager`
  （`quality_inspector`、`member`、`viewer` 不授予，与它们不含 `equipment.*` 的口径一致）。
- downgrade（回到 `0014_v060_commissioning`）：撤销 4 个权限码及授予 → 删两条复合外键与索引 →
  删 `equipment.model_id`、`location_points.location_id` → 逆序 drop `locations`、`equipment_models`；
  **既有设备/点位/项目数据不受影响**（由 `tests/db/test_v070_upgrade_drill.py` 断言）。

## 十四、v0.8.0 文档生命周期与存储一致性（迁移 `0016_v080_document_lifecycle`）

- **`file_objects` 扩展列**
  - `status varchar(32) NOT NULL DEFAULT 'active'`，CHECK `status IN ('active','pending','deleting','deleted','failed','orphaned')`；迁移将 `deleted_at IS NOT NULL` 的既有行回填为 `deleted`，其余 `active`。
  - `deleted_by uuid NULL → users(id)`，`deleted_reason varchar(64) NULL`。
  - 复合外键 `fk_file_objects_project_tenant (project_id, tenant_id) → projects(id, tenant_id)`（`project_id IS NULL` 表示租户公共文件，MATCH SIMPLE 允许）。
  - 索引 `ix_file_objects_tenant_status (tenant_id, status)`。
- **`entity_attachments`**
  - 删除 0011 遗留的旧 5 类 CHECK `ck_entity_attachments_entity_attachments_entity_type_valid`；重建 `entity_attachments_entity_type_valid` 为 9 类：`project, construction_task, construction_record, quality_issue, issue_rectification, issue_reinspection, commissioning_task, commissioning_item, acceptance`。
  - 部分索引 `ix_entity_attachments_file_active (tenant_id, file_id) WHERE deleted_at IS NULL`（加速引用计数/GC 复检）。
- **`file_gc_jobs` 扩展列**：`protected_at timestamptz NULL`、`protected_reason varchar(500) NULL`。
- **权限**：无新增权限码（仍 68）。
- **降级**：删除新增列/索引/外键并还原 8 类 CHECK（保留数据行）。
- **RLS**：`file_objects`、`entity_attachments`、`file_gc_jobs` 沿用既有 ENABLE+FORCE RLS 政策，无变化。

## 十五、v0.9.0 合同/收款/成本业务基础（迁移 `0017_v090_business`）

新增 8 张租户隔离表（均 ENABLE+FORCE RLS、`p_<table>_tenant_isolation`、`tenant_id` 不可变触发器、复合外键、CHECK、索引）：
`contracts`、`contract_versions`（append-only SELECT/INSERT）、`contract_changes`、`payment_plans`、`payment_receipts`、
`cost_categories`、`project_cost_records`、`cost_record_history`（append-only SELECT/INSERT）。
权限目录由 68 增至 77；降级逆序删表并清理新增权限。详细字段/约束见 `docs/releases/v0.9.0/DATABASE_DESIGN.md`。


---

## 十二、v0.10.0 / v0.11.0 增补（当前 HEAD：`0023_v011_change_effective_at`）

### 12.1 迁移链（0001–0023，线性，单一 head）

| Revision | 说明 |
|----------|------|
| 0001–0018 | v0.1.0–v0.9.1 历史迁移（未改动） |
| 0019_v010_budget_partners | v0.10.0 预算/预算调整/往来方（12 表） |
| 0020_v010_business_tables | v0.10.0 采购/分包/材料/劳务/应付/成本（44 表） |
| 0021_v011_alert_tables | v0.11.0 预警三表 + 11 条全局规则种子 |
| 0022_v011_permissions | v0.11.0 3 项新权限（111 → 114）与角色映射 |
| **0023_v011_change_effective_at** | **v0.11.0 采购/分包/劳务变更 `effective_at` + 回填（HEAD）** |

> 已发布历史迁移 0001–0020 未修改。全部新增表均 ENABLE + FORCE RLS、租户不可变触发器
> `trg_<table>_tenant_immutable`、最小授权（`app_runtime` 仅 SELECT/INSERT/UPDATE；append-only 表仅 SELECT/INSERT）。

### 12.2 v0.11.0 新增表（迁移 `0021_v011_alert_tables`）

| 表 | 所有权 | 关键列 | 约束/索引/安全 |
|----|--------|--------|----------------|
| `business_alert_rules` | workbench/alerts | id, tenant_id(NULL=全局规则，无 FK 以免 TRUNCATE 级联删除), code, name, scope_type, condition_expr JSONB, severity, enabled, version, created_at, updated_at | UNIQUE(tenant_id, code)；部分唯一索引 `uq_business_alert_rules_global_code(code) WHERE tenant_id IS NULL`；RLS 租户隔离策略 + `p_business_alert_rules_global_read FOR SELECT USING (tenant_id IS NULL)`；`app_runtime` 无 DELETE/TRUNCATE |
| `business_alert_instances` | workbench/alerts | id, tenant_id, project_id, rule_code, scope_type, scope_id, fingerprint, severity, status, trigger_count, first_triggered_at, last_evaluated_at, last_value, threshold, started_at, last_triggered_at, assignee_user_id, resolved_by, resolved_at, resolve_note, closed_at, escalation_level, created_at, updated_at | 复合外键 (project_id, tenant_id) → projects；CHECK status ∈ OPEN/ASSIGNED/ESCALATED/RESOLVED/RECOVERED/CLOSED；部分唯一索引 `uq_business_alert_instances_active_fingerprint(fingerprint) WHERE status IN ('OPEN','ASSIGNED','ESCALATED')`；索引 (tenant_id, project_id, status)、(project_id, rule_code) |
| `business_alert_events` | workbench/alerts | id, tenant_id, project_id, instance_id, event_type, from_status, to_status, actor_user_id, note, snapshot JSONB, created_at | 复合外键 (instance_id, tenant_id, project_id) → instances；**append-only**（`app_runtime` 仅 SELECT/INSERT，REVOKE UPDATE/DELETE/TRUNCATE）；索引 (instance_id, created_at)、(tenant_id, project_id) |

内置规则种子（全局 `tenant_id IS NULL`）：`COMMITMENT_OVER_BUDGET`、`ACTUAL_OVER_BUDGET`、`COST_BURN_EXCEEDS_PROGRESS`（enabled=false，ADR-004）、
`CATEGORY_PERSISTENT_OVERSPEND`、`OPEN_COMMITMENT_GROWTH`（enabled=false，无历史快照）、`MATERIAL_ISSUE_GROWTH`、`SUBCONTRACT_LABOR_OVER_BUDGET`、
`BUDGET_ADJUST_FREQUENCY`、`EAC_OVER_BUDGET`、`OVERDUE_PAYABLE`、`PAYMENT_APPLICATION_STALE`。

### 12.3 v0.11.0 变更字段（迁移 `0023_v011_change_effective_at`）

- `purchase_order_changes.effective_at TIMESTAMPTZ NULL`
- `subcontract_changes.effective_at TIMESTAMPTZ NULL`
- `labor_contract_changes.effective_at TIMESTAMPTZ NULL`
- 回填：`UPDATE ... SET effective_at = reviewed_at WHERE status = 'approved' AND effective_at IS NULL`；审批通过时服务层写入 `effective_at = reviewed_at`；未审批变更不视为生效。
- 降级：删除三列（先于 0022/0021 降级）。

### 12.4 权限种子（迁移 `0022_v011_permissions`）

- 新增权限：`business.alert.read`、`business.alert.manage`、`business.cashflow.read`。
- 内置角色授予：`tenant_owner` / `tenant_admin`（全部）、`project_manager`（新增 3 项）；不授予 `viewer` / `member` / `quality_inspector`。

---

## 十三、v0.11.1 可靠性专项增补（当前 HEAD：`0025_v0111_alert_sched_sec`）

### 13.1 迁移链（0024 → 0025，线性，单一 head）

| Revision | 说明 |
|----------|------|
| 0021_v011_alert_tables | v0.11.0 预警三表 + 11 条全局规则种子 |
| 0022_v011_permissions | v0.11.0 3 项新权限（111 → 114）与角色映射 |
| 0023_v011_change_effective_at | v0.11.0 采购/分包/劳务变更 `effective_at` + 回填 |
| 0024_v0111_alert_scheduler | v0.11.1 预警自动调度受控租户列表入口 |
| **0025_v0111_alert_sched_sec** | **v0.11.1 SECURITY DEFINER 函数安全加固（HEAD）** |

> 历史迁移 0001–0024 未修改；未新增业务表，未改变任何既有表/列/约束。回滚 0025（到 0024）恢复 0024 函数定义并保留最小权限；回滚 0024（到 0023）删除调度函数与策略。

### 13.2 R-01 调度最小权限入口（迁移 `0024_v0111_alert_scheduler`）

- 新增函数 `app_list_active_tenants() RETURNS TABLE(tenant_id uuid, tenant_code text)`：
  - `SECURITY DEFINER`、`STABLE`、`SET search_path = pg_catalog`（0025 加固，`public.tenants` 显式限定）、owner 显式 `migration_owner`；
  - 仅返回 `tenants` 中 `deleted_at IS NULL AND status = 'active'` 的 `id, code`（不含名称/敏感业务数据）；
  - `REVOKE ALL ... FROM PUBLIC`，仅 `GRANT EXECUTE ... TO app_runtime`。
- 新增 `tenants` 表 SELECT 策略 `p_tenants_scheduler_lookup`：`FOR SELECT USING (current_user = 'migration_owner')`，仅允许函数所有者（迁移角色）读取租户元数据，使 SECURITY DEFINER 函数无需 BYPASSRLS 角色即可安全列出活跃租户；`app_runtime` 直接查询 `tenants` 仍受既有 `p_tenants_tenant_isolation` 约束。
- 业务表 RLS 未放宽；调度 CLI 使用 `app_runtime` 连接，每租户独立事务 `bind_tenant_tx`（`SET LOCAL app.tenant_id`），事务结束 rollback + `RESET ALL` 清理。
- 调度并发互斥使用 PostgreSQL 会话级咨询锁（非数据库对象）；无新增表/列/索引。
- 备份/恢复：函数与策略随 schema dump/restore 保留；`restore_operator` 无需额外对象权限（重放 DDL 由迁移角色/恢复流程处理）。

### 13.3 SECURITY DEFINER 加固（迁移 `0025_v0111_alert_sched_sec`）

- 仅 `CREATE OR REPLACE FUNCTION public.app_list_active_tenants()` 与权限重述，不改变函数签名/返回字段/过滤条件，不新增表/列/策略，不修改任何业务表 RLS。
- `SET search_path = pg_catalog`，函数体使用 `FROM public.tenants t` 全限定引用；`ALTER FUNCTION ... OWNER TO migration_owner`（与 `p_tenants_scheduler_lookup` 的 `current_user = 'migration_owner'` 策略匹配），并显式 `GRANT SELECT ON public.tenants TO migration_owner`（确保 restore/测试等由其它 bootstrap 角色建表的场景下定义者权限契约仍成立；生产库中 `migration_owner` 本即表 owner）。
- 保持 `REVOKE ALL ... FROM PUBLIC`、仅 `GRANT EXECUTE ... TO app_runtime`；`app_runtime` 无 `public` schema CREATE 权限、无函数所有权、非 superuser/无 BYPASSRLS，不能替换函数或在 `public` 建对象。
- 真实 PostgreSQL（迁移角色 `migration_owner` 建库升级到 0025）核验：owner=`migration_owner`、`prosecdef=t`、`proconfig={search_path=pg_catalog}`、`prosrc` 含 `public.tenants`、PUBLIC 无 EXECUTE、`app_runtime` 可 EXECUTE、`app_runtime` 直接查 `tenants`（无租户上下文）为 0 行、函数仅返回 active 且未删除租户 id/code。
- downgrade 0025→0024 恢复 0024 函数定义（仍维持 owner `migration_owner`、PUBLIC 无 EXECUTE、仅 `app_runtime` EXECUTE，无权限残留）。
