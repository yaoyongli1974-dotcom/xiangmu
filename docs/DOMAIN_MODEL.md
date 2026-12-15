# 领域模型（DOMAIN_MODEL v0.2.0）

> 本文档是 v0.2.0 领域模型的权威来源，与真实代码、迁移与 API 完全一致。
> 早期 `docs/architecture/DOMAIN_MODEL.md` 仍保留 v0.1.0 视角；以本文档为准。

## 1. 领域总览

多租户 SaaS 建筑项目管理平台，租户（Tenant）为数据隔离根。所有业务实体携带 `tenant_id` 并受 PostgreSQL RLS 强制隔离。

```
Tenant
 ├── identity 域：User, TenantMembership, UserSession
 ├── tenancy 域：Role, Permission, RolePermission, MembershipRole
 ├── organization 域：Organization, OrganizationPosition, OrganizationMembership
 ├── project 域：Project, ProjectParticipant, ProjectMilestone, ProjectStatusHistory
 ├── tasks 域：ProjectTask, TaskAssignment, TaskDependency, TaskStatusHistory
 ├── issues 域：ProjectIssue, IssueComment, IssueStatusHistory
 ├── workbench 域：业务驾驶舱（只读聚合）
 ├── audit 域：AuditEvent（append-only）
 └── documents 域：FileObject
```

## 2. 聚合根与关键实体

### 2.1 企业组织域（organization）

| 实体 | 说明 | 关键约束 |
| ---- | ---- | ---- |
| Organization | 组织/部门树 | `uq_organizations_tenant_code`、`uq_organizations_tenant_path`、自引用 parent |
| OrganizationPosition | 组织岗位 | `uq_org_positions_tenant_org_code`（tenant+org_id+code 唯一） |
| OrganizationMembership | 企业成员 | `uq_organization_members_tenant_user`（tenant+user_id 唯一）；status in active/disabled/left |

企业成员离职/停用即时撤销工作权限，写入审计（`org.member.update`）。

### 2.2 工程项目域（project）

| 实体 | 说明 | 关键约束 |
| ---- | ---- | ---- |
| Project | 工程项目 | `uq_projects_tenant_code`、`uq_projects_tenant_project_no`；contract_amount NUMERIC(18,2) |
| ProjectParticipant | 项目参与人 | `uq_project_participants_project_user`（project+user_id 唯一）；role 8 类 |
| ProjectMilestone | 项目里程碑 | `uq_project_milestones_proj_code`（tenant+project+code 唯一） |
| ProjectStatusHistory | 状态历史（append-only） | 记录 from/to_status、reason、actor |

项目负责人（participant role=manager）变更必须留痕（`project.manager.change`）。

### 2.3 任务与进度域（tasks）

| 实体 | 说明 | 关键约束 |
| ---- | ---- | ---- |
| ProjectTask | 项目任务 | `ck_task_progress_range`（progress 0–100）；`ck_task_completed_progress`（completed⇒progress=100）；parent_task_id 自引用；`uq_project_tasks_proj_code` |
| TaskAssignment | 任务分配 | `uq_task_assignments_task_user`；role、assigned_by |
| TaskDependency | 任务依赖 | `uq_task_dependencies_task_dep`；`ck_task_dependency_not_self`（task≠dep）；领域服务防止循环依赖 |
| TaskStatusHistory | 任务状态历史 | append-only |

### 2.4 问题与风险域（issues）

| 实体 | 说明 | 关键约束 |
| ---- | ---- | ---- |
| ProjectIssue | 项目问题/风险 | kind in issue/risk；severity in critical/high/medium/low；`uq_project_issues_proj_code` |
| IssueComment | 问题评论 | issue_id + user_id + content |
| IssueStatusHistory | 问题状态历史 | append-only |

### 2.5 身份与租户域（identity/tenancy）

沿用 v0.1.0：User、TenantMembership、UserSession、Role、Permission、RolePermission、MembershipRole。v0.2.0 新增 12 个权限码（见 RBAC_MATRIX），总权限码 34 个。

## 3. 状态机

所有状态流转由领域服务强制，禁止 API 直接改状态字段。

### 3.1 项目生命周期（7 状态）

```
draft ──► planned ──► active ──► suspended
  │         │          │  ▲         │
  │         │          ▼  └─────────┘
  │         │        completed
  │         │          │
  │         ▼          ▼
  └──► cancelled    archived（终态）
```

- 合法转移表（由 `can_transition()` 校验）：
  - draft → planned, cancelled
  - planned → active, cancelled
  - active → suspended, completed
  - suspended → active, cancelled
  - completed → archived
  - archived → ∅（终态，不得直接恢复 active）
  - cancelled → ∅（终态）
- active 进入时自动写 `actual_start_date`；completed 进入时自动写 `actual_end_date`。
- 归档前校验：存在未完成任务或未关闭问题且未提供例外 reason 时拒绝归档（需管理员例外流程）。
- 归档必须记录 reason 与责任人（审计 `project.archive`）。
- 并发更新保护：同一项目并发转移由状态历史唯一性 + 服务内状态校验保证，非法转移返回 422。

### 3.2 任务状态机（5 状态）

```
todo ──► in_progress ──► blocked
  │         │  ▲   │        │
  │         │  │   └──► cancelled
  │         ▼  └──────────► completed ◄── (仅 completed→todo 可回退)
  └──► cancelled
```

- 合法转移：todo→{in_progress,cancelled,completed}、in_progress→{blocked,completed,cancelled,todo}、blocked→{in_progress,cancelled}、completed→{todo}、cancelled→{todo}。
- completed 任务必须 progress=100（数据库约束），回退到 todo 时 progress 归 0。
- 前置任务未完成时不能完成当前任务（`_has_cycle` + 依赖未闭环校验）。
- 依赖必须无循环（BFS 检测），自依赖由数据库约束禁止。

### 3.3 问题状态机（4 状态）

```
open ──► in_progress ──► resolved
  ▲         │  ▲            │
  │         ▼  └────────────┤
  └──────── closed ◄────────┘
```

- 合法转移：open→{in_progress,resolved,closed}、in_progress→{resolved,closed,open}、resolved→{closed,open}、closed→{open}。
- resolved 进入时记录 solution 与 resolved_date；closed 进入时记录 closed_date。

## 4. 领域服务与职责边界

- **不可由 API 直接改的状态字段**：Project.status、ProjectTask.status/progress、ProjectIssue.status。
- 变更统一经 `transition` 端点（领域服务校验 + 历史 + 审计 + 并发保护）。
- 金额一律 Decimal/NUMERIC，禁止浮点。
- 业务唯一性均落在数据库约束，非仅应用校验。

## 5. 关系与数据所有权

- 关系实体均带 `tenant_id`，跨租户外键被 RLS 拒绝。
- 软删除与唯一索引协调：业务唯一约束在未删除记录上生效，删除走软删除（deleted_at）。
- 删除企业成员后，历史责任记录（participant、task assignee、issue assignee）保留但访问被回收。

> 详细实体关系见 `docs/DATABASE_SCHEMA.md`；各模块代码见 `backend/app/modules/*/models.py`。

## 6. 调试验收域（v0.6.0 已实现）

> 增量登记：以 `backend/app/modules/commissioning/models.py` 与迁移 `0014_v060_commissioning` 为准。

| 实体 | 说明 | 关键约束 / 关系 |
| ---- | ---- | ---- |
| CommissioningTask | 调试任务（`commissioning_tasks`） | `uq_commissioning_tasks_proj_code`（tenant+project+task_code）；status ∈ planned/executed/passed/failed/blocked/cancelled；result ∈ pass/fail/blocked；status/result 一致性 CHECK；**FAIL 必须 `issue_id` 非空（DB CHECK）**；对象 `system_id`/`point_id`/`equipment_id` 至少一个，全部同 project+tenant 复合外键 |
| CommissioningItem | 检查项（`commissioning_items`） | `uq_commissioning_items_task_seq`；result ∈ pass/fail/blocked/not_applicable；`required` 必检项 |
| CommissioningHistory | 执行历史（`commissioning_history`） | **append-only**（运行时角色仅 INSERT/SELECT）；from/to 状态 CHECK；与任务状态变更同事务 |
| Acceptance | 分项验收（`acceptances`） | `uq_acceptances_proj_code`；status ∈ draft/submitted/accepted/rejected；**恰好一个对象**（system/point/equipment 三选一 CHECK）；submitted/accepted/rejected 与时间戳/签署人/驳回原因组合 CHECK；`version` 乐观锁 |

- **与既有对象的关系**：任务/验收引用 engineering（系统）、equipment（点位、设备）、wbs、施工任务的既有行，
  不新建平行模型；失败问题经 `issues` 模块同事务登记，`project_issues` 新增
  `system_id`/`point_id`/`equipment_id` 三列（复合外键同 project+tenant）。
- **复测**：`POST /commissioning/tasks/{id}/retest` 新建任务行并复制检查项，原任务行结论不改写。
- **状态机**：调试任务 `planned→passed/failed/blocked/cancelled`；验收 `draft→submitted→accepted/rejected`
  （前置条件 submit/decide 各校验一次，提交人不能自签，422 `acceptance_self_review_forbidden`）。
- **权限**：新增 5 个权限码（`commissioning.read/manage/execute`、`acceptance.read/manage`），总数 59 → 64。
- **已知限制**：project-scope 内建角色权限不进入权限判定（GAP-060-001，受控绕过，目标 v0.7.0）。
