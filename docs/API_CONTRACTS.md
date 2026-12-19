# API 契约 (API Contracts) — v0.11.0（正文第 1–13 节为历史章节，v0.11.0 增补见第 14 节）

> 当前接口以 `backend/app/modules/**/router.py` OpenAPI 为准；v0.11.0 新增接口见第 14 节。源码：`backend/app/modules/{organization,project,tasks,issues,workbench,tenancy,audit}/router.py`。
> 版本前缀统一为 `/api/v1`。所有业务端点继承 v0.1.0 的 API_CONVENTIONS（`docs/API_CONVENTIONS.md`）：
> 统一错误体 `{code, message, details, trace_id}`、分页 `{items, page, page_size, total, total_pages}`、资源命名复数、
> snake_case 查询参数、`403/404` 策略。

认证：所有端点均需 `Authorization: Bearer <access_token>`，来自登录后的 JWT。授权基于 RBAC 权限码，由
`app/core/tenant_dependencies.py` 的 `tenant_access(permission)` 依赖在服务端强制，绝不依赖前端隐藏。

---

## 一、约定

- **错误映射**：`ValidationError` → `422`；`NotFoundError` → `404`；`ForbiddenError` → `403`；`ConflictError` → `409`；
  `UnauthorizedError` → `401`。RLS 隔离下跨租户访问通常表现为 `404`（行不可见，避免信息泄露）。
- **金额**：`contract_amount` 使用 `NUMERIC(18,2)`，Pydantic 侧为 `Decimal`，JSON 序列化为数字或字符串，禁用浮点金额。
- **列表返回**：项目/成员等资源分页；任务、问题、参与人、里程碑、历史记录返回**纯数组**（见具体端点）。

---

## 二、企业组织域

路由：`app/modules/organization/router.py`

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/organizations` | `org.read` | 组织树（含子节点） |
| GET | `/organizations/{id}` | `org.read` | 组织详情 |
| POST | `/organizations` | `org.manage` | 创建组织 |
| PATCH | `/organizations/{id}` | `org.manage` | 修改组织 |
| DELETE | `/organizations/{id}` | `org.manage` | 软删除组织（有子节点 409） |
| GET | `/organizations/departments/positions` | `org.read` | 岗位列表 |
| POST | `/organizations/departments/positions` | `organization.position.manage` | 新建岗位 |
| PATCH | `/organizations/departments/positions/{id}` | `organization.position.manage` | 修改岗位 |
| GET | `/organizations/members` | `organization.member.read` | 企业成员列表 |
| POST | `/organizations/members` | `organization.member.manage` | 添加企业成员 |
| PATCH | `/organizations/members/{id}` | `organization.member.manage` | 更新成员（部门/岗位/状态/离职） |

### 岗位 (OrganizationPosition)

请求 `POST /organizations/departments/positions`：
```json
{ "code": "POS-SAFETY", "name": "安全员", "org_id": "<uuid>", "description": "...", "sort_no": 0 }
```
响应字段：`id, tenant_id, org_id, code, name, description, sort_no, status, created_at`。

### 企业成员 (OrganizationMembership)

请求 `POST /organizations/members`：
```json
{ "user_id": "<uuid>", "org_id": "<uuid>", "position_id": "<uuid>", "employee_no": "E001", "title": "弱电工程师", "joined_at": "2026-01-01" }
```
校验：成员必须属于当前租户（存在 active 的 TenantMembership）；同租户 `user_id` 唯一。

响应 `MemberOut`：`id, tenant_id, org_id, org_name, position_id, position_name, user_id, email, full_name,
employee_no, title, status(active/disabled/left), joined_at, left_at, created_at`。

更新 `PATCH /organizations/members/{id}`：
```json
{ "org_id": "<uuid>", "position_id": "<uuid>", "title": "高级工程师", "status": "left", "left_at": "2026-12-01" }
```
`status=left` 自动写入 `left_at`；`status=active` 清空 `left_at`。审计动作：`org.member.add` / `org.member.update`。

---

## 三、项目域（生命周期 + 参与人 + 里程碑）

路由：`app/modules/project/router.py`

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/projects` | `project.read` | 项目列表（分页，`status`/`q` 筛选） |
| POST | `/projects` | `project.create` | 创建项目（默认状态 `draft`） |
| GET | `/projects/{id}` | `project.read` | 项目详情 |
| PATCH | `/projects/{id}` | `project.update` | 编辑项目（**不含 status**，状态只能经 transition） |
| POST | `/projects/{id}/transition` | `project.lifecycle.manage` | 状态迁移（领域服务强制） |
| GET | `/projects/{id}/history` | `project.read` | 状态历史（append-only） |
| GET | `/projects/{id}/participants` | `project.participant.read` | 参与人列表 |
| POST | `/projects/{id}/participants` | `project.participant.manage` | 添加参与人 |
| DELETE | `/projects/{id}/participants/{participant_id}` | `project.participant.manage` | 移除参与人 |
| GET | `/projects/{id}/milestones` | `project.read` | 里程碑列表 |
| POST | `/projects/{id}/milestones` | `project.milestone.manage` | 创建里程碑 |
| PATCH | `/projects/{id}/milestones/{mid}` | `project.milestone.manage` | 更新里程碑 |
| DELETE | `/projects/{id}` | `project.delete` | 软删除项目 |
| GET/POST | `/projects/{id}/members` | `project.member.read/manage` | 旧成员接口（保留） |

### 项目状态机

`draft → planned → active ⇄ suspended`, `planned/cancelled`, `active → completed → archived`,
`archived → ∅`（终态，不得直接恢复为 active），`cancelled → ∅`（终态）。

- `POST /projects/{id}/transition` body：`{ "to_status": "planned", "reason": "..." }`
- 非法迁移或终态迁移 → `422`。进入 `active` 写入 `actual_start_date`（今日）；进入 `completed` 写入 `actual_end_date`。
- **归档保护**：`completed → archived` 时若存在未完成任务或未关闭问题，除非提供 `reason`（管理员例外流程）否则 `422`。
- 审计动作：`project.status.change`（通用）、`project.archive`（仅 `to_status==archived`）。

### 项目字段（ProjectCreate）

```json
{
  "code": "PRJ-001", "name": "滨江综合体弱电工程", "project_no": "XE-2026-001",
  "project_type": "弱电工程", "engineering_category": "建筑智能化",
  "construction_unit": "XX建设集团", "design_unit": "...", "supervision_unit": "...", "general_contractor": "...",
  "project_manager_id": "<uuid>", "address": "...", "contract_amount": 1280000.00,
  "planned_start_date": "2026-03-01", "planned_end_date": "2026-09-30",
  "start_date": null, "end_date": null, "description": "..."
}
```
日期一致性校验：`planned_start <= planned_end`、`actual_start <= actual_end`。`project_no` 租户内唯一（DB 约束）。

### 参与人 (ProjectParticipant)

`POST /projects/{id}/participants` body 二选一：
- 租户成员：`{ "user_id": "<uuid>", "role": "manager" }`
- 外部协作：`{ "role": "viewer", "external_company": "第三方公司", "external_contact": "联系人" }`

`role` 枚举：`manager/tech/construction/safety/quality/document/member/viewer`
（项目负责人/技术/施工/安全/质量/资料负责人/普通/只读）。

添加租户成员为参与人时自动创建对应的 `ProjectMembership`（即时授予项目访问，移除即时回收）。审计：
`project.participant.add/remove`、`project.manager.change`（项目负责人变更时）。

### 里程碑 (ProjectMilestone)

`POST /projects/{id}/milestones`：`{ "code":"MS-001","name":"主体结构封顶","description":"...","target_date":"2026-06-30","sort_no":1 }`
更新：`{ "name","description","target_date","actual_date","progress"(0-100),"sort_no" }`。
审计：`project.milestone.create/update`。

---

## 四、任务域

路由：`app/modules/tasks/router.py`。**列表/详情/历史返回纯数组或单对象**（非分页）。

| 方法 | 路径 | 权限 |
|------|------|------|
| GET | `/projects/{project_id}/tasks` | `project.task.read` |
| POST | `/projects/{project_id}/tasks` | `project.task.manage` |
| GET | `/tasks/{task_id}` | `project.task.read` |
| PATCH | `/tasks/{task_id}` | `project.task.manage` |
| POST | `/tasks/{task_id}/transition` | `project.task.manage` |
| POST | `/tasks/{task_id}/assignments` | `project.task.manage` |
| GET | `/tasks/{task_id}/history` | `project.task.read` |

### 任务状态机

`todo → in_progress/cancelled/completed`，`in_progress → blocked/completed/cancelled/todo`，
`blocked → in_progress/cancelled`，`completed → todo`（重开），`cancelled → todo`。

- `POST /tasks/{id}/transition`：`{ "to_status":"completed", "reason":"..." }`
- `progress` 约束 `0-100`；`completed` 时 `progress` 必须为 `100`（DB CheckConstraint 强制）；
  完成自动写 `completed_date`；重开/取消清零。
- **依赖**：`TaskCreate.dependencies: [<uuid>...]`。服务端 BFS 环检测防循环依赖；
  前置任务未完成时，后置任务不可 `completed`。
- `PATCH /tasks/{id}` 支持 `progress` 字段（`0-100`）。`progress==100` 自动完成并记历史。
- `POST /tasks/{id}/assignments`：`{ "user_id":"<uuid>", "role":"assignee" }`（同任务同用户唯一）。
- 审计：`task.create`、`task.status.change`、`task.assign`、`task.update`。

`TaskOut` 包含 `dependencies: [uuid]`、`status`、`priority(high/medium/low)`、`progress`、
`completed_date`、`blocked_reason`、`parent_task_id`、`creator_user_id` 等。

---

## 五、问题域

路由：`app/modules/issues/router.py`。

| 方法 | 路径 | 权限 |
|------|------|------|
| GET | `/projects/{project_id}/issues` | `project.issue.read`（`status`/`assignee`/`kind`/`severity` 筛选） |
| POST | `/projects/{project_id}/issues` | `project.issue.manage` |
| GET | `/issues/{issue_id}` | `project.issue.read` |
| PATCH | `/issues/{issue_id}` | `project.issue.manage` |
| POST | `/issues/{issue_id}/transition` | `project.issue.manage` |
| POST | `/issues/{issue_id}/comments` | `project.issue.manage` |
| GET | `/issues/{issue_id}/history` | `project.issue.read` |

### 问题状态机

`open → in_progress/resolved/closed`，`in_progress → resolved/closed/open`，`resolved → closed/open`，`closed → open`（重开）。

- `kind`: `issue`/`risk`；`severity`: `critical/high/medium/low`。
- `POST /issues/{id}/transition`：`{ "to_status":"resolved","reason":"...","solution":"..." }` —
  进入 `resolved` 写入 `resolved_date` 并可携带 `solution`；进入 `closed` 写 `closed_date`。
- 支持关联任务 `task_id`（问题与任务独立实体，仅关联不混同）。
- `POST /issues/{id}/comments`：`{ "content":"..." }`。
- 审计：`issue.create`、`issue.status.change`、`issue.comment`、`issue.update`。

---

## 六、工作台 / 驾驶舱

| 方法 | 路径 | 权限 |
|------|------|------|
| GET | `/workbench/summary` | `workbench.read` |

返回（全部来自真实数据聚合）：
```json
{
  "total_projects": 12, "active_projects": 3, "completed_projects": 5,
  "planned_projects": 2, "draft_projects": 2,
  "overdue_tasks": 1, "my_open_tasks": 2,
  "pending_issues": 2, "my_open_issues": 1, "overdue_issues": 0,
  "upcoming_milestones": 3,
  "upcoming_milestone_list": [{ "id":"...", "name":"主体结构封顶", "project_id":"...", "project_name":"...", "target_date":"2026-06-30" }],
  "recent_projects": [{ "id":"...", "code":"PRJ-001", "name":"...", "status":"active", "updated_at":"..." }]
}
```

---

## 七、审计与权限（沿用）

- `GET /api/v1/audit/events`（`audit.read`）：append-only 审计查询，支持 action/resource_type 筛选。
- 权限码全集与角色矩阵见 `docs/RBAC_MATRIX.md`（共 53 权限、6 内置角色）。

---

## 八、OpenAPI

完整机器可读契约由 FastAPI 自动生成于 `GET /openapi.json`（50+ 路径）。所有请求/响应模型与本文档一一对应。


---

## 八、v0.4.0 施工执行与质量闭环接口

统一约定：鉴权 Bearer；租户取自令牌；错误结构 `{code,message,request_id,details?}`；
非法状态/证据缺失 422（如 `illegal_transition`、`task_completion_evidence_required`、`record_incomplete`）、
状态竞争与重复提交 409（如 `issue_status_conflict`、`task_already_submitted`、`*_version_conflict`）、
越权/跨租户 404/403。写接口支持 `version` 乐观锁字段，冲突返回 `*_version_conflict`。

### 施工任务（v0.4 新增部分）
| 方法/路径 | 权限 | 说明 |
| ---- | ---- | ---- |
| GET /projects/{id}/tasks/page | project.task.read | 分页+status/assignee/overdue 筛选 |
| POST /tasks/{id}/submit | project.task.manage | 提交审核（须有已确认记录） |
| POST /tasks/{id}/review/approve | construction.task.review | 审核通过→completed（自审拦截） |
| POST /tasks/{id}/review/return | construction.task.review | 审核退回（reason 必填） |

### 施工记录（v0.4 工作流）
| 方法/路径 | 权限 | 说明 |
| ---- | ---- | ---- |
| POST /projects/{id}/construction-records?as_draft= | construction.record.manage | 创建（草稿/直接记录） |
| POST /construction-records/{id}/submit | construction.record.manage | 草稿/退回→待确认（完整性校验） |
| POST /construction-records/{id}/confirm | construction.record.confirm | 确认（提交人不能自确认） |
| POST /construction-records/{id}/reject | construction.record.confirm | 退回（reason 必填） |

### 质量问题闭环
| 方法/路径 | 权限 | 说明 |
| ---- | ---- | ---- |
| GET /projects/{id}/issues/page | project.issue.read | 分页+status/kind 筛选 |
| POST /issues/{id}/assign | quality.issue.assign | 指派整改责任人（可带期限） |
| POST /issues/{id}/rectify/start | quality.issue.rectify | assigned→rectifying |
| POST /issues/{id}/rectifications | quality.issue.rectify | 提交整改（append-only 历史） |
| GET /issues/{id}/rectifications | project.issue.read | 整改历史 |
| POST /issues/{id}/reinspections | quality.issue.reinspect | 复检 passed/rejected（退回须原因；整改人不能自检） |
| GET /issues/{id}/reinspections | project.issue.read | 复检历史 |
| POST /issues/{id}/accept | quality.issue.accept | 验收关闭（须复检通过+验收结果） |
| POST /issues/{id}/reopen | quality.issue.reopen | 授权重新打开（reason 必填） |

### 施工证据
| 方法/路径 | 权限 | 说明 |
| ---- | ---- | ---- |
| POST /projects/{id}/attachments | evidence.manage | file_id+entity_type+entity_id 挂接证据 |
| GET /projects/{id}/attachments | evidence.read | 按 entity 过滤列出 |
| DELETE /attachments/{id} | evidence.manage | 软删除+审计 evidence.detach |

### 项目执行统计
- `GET /workbench/projects/{project_id}`（workbench.read）：tasks/issues/records 真实计数 + 最近记录与问题。

OpenAPI：`GET /openapi.json` 与以上一致（FastAPI 自动生成）。

---

## 九、v0.4.1 语义与错误码澄清（兼容性说明）

### 9.1 `submitted_at` 语义

- 任务：`submitted_at` 表示**当前审核轮次**的提交时间，仅在 `status='in_progress'` 待审核期间非空；退回、通过或任何状态转换后清空。历史提交事件由 `task_status_history` 保留。
- 施工记录：`submitted_at` 表示当前轮次提交时间；`rejected` 退回时清空；`confirmed` 记录保留提交与复核时间。
- 客户端判断状态应以 `status` 为准，`submitted_at` 仅用于展示当前轮次提交时间。

### 9.2 v0.4.1 新增/明确的业务错误码

| HTTP | code | 场景 |
|---|---|---|
| 422 | `task_completion_evidence_required` | 任务完成缺少确认施工记录或前置依赖未完成 |
| 422 | `quality_transition_forbidden` | 质量类问题尝试使用通用状态转换接口 |
| 422 | `assignee_not_in_tenant` | 负责人/复核人不是当前租户成员 |
| 422 | `assignee_inactive` | 负责人/复核人账号已停用 |
| 422 | `acceptance_evidence_required` | 关闭时当前复检轮次未通过或验收结果缺失 |
| 409 | `attachment_exists` / `attachment_conflict` | 重复/并发挂接同一证据（部分唯一索引兜底） |

### 9.3 数据库不变量（v0.4.1）

- `equipment_point_bindings.project_id` 非空，设备与点位必须同租户同项目（组合外键）。
- `entity_attachments` 同一 `(tenant, entity_type, entity_id, file_id)` 仅允许一条 active 记录。
- 施工记录 `submitted/confirmed/draft` 与提交、复核时间组合由 CHECK 强制。
- 任务 `submitted_at` 非空仅允许 `status='in_progress'`。

---

## 十、v0.5.0 WBS / 工程量 / 项目执行 / GC 接口

> 权限码新增 6 项（共 59）：`wbs.read`、`wbs.manage`、`quantity.read`、`quantity.manage`、`quantity.approve`、`gc.admin`。

### 10.1 WBS 工程分解

| 端点 | 方法 | 权限 |
|---|---|---|
| `/projects/{project_id}/wbs/tree` | GET | `wbs.read` |
| `/projects/{project_id}/wbs/nodes` | POST | `wbs.manage` |
| `/wbs/nodes/{id}` | GET / PATCH | `wbs.read` / `wbs.manage` |
| `/wbs/nodes/{id}/subtree`、`/path` | GET | `wbs.read` |
| `/wbs/nodes/{id}/move` | POST | `wbs.manage`（advisory 锁；拒绝自环/后代/跨项目） |
| `/wbs/nodes/{id}/archive` | POST | `wbs.manage`（有活动子节点或被任务/工程量引用 → 422 `wbs_node_in_use`） |
| `/wbs/nodes/{id}/history` | GET | `wbs.read` |

要点：同项目 `code` 唯一（409 `wbs_code_exists`）；移动需 `version`（409 `wbs_version_conflict`）；深度上限 50；孤儿节点自动呈现为根。

### 10.2 工程量

| 端点 | 方法 | 权限 |
|---|---|---|
| `/projects/{project_id}/quantities` | GET(分页)/POST | `quantity.read` / `quantity.manage` |
| `/quantities/{id}` | GET / PATCH | `quantity.read` / `quantity.manage` |
| `/quantities/{id}/approve` | POST `{approved_quantity, version, reason}` | `quantity.approve`（仅 planned；批准量 < 已确认完成量 → 409 `quantity_overrun`） |
| `/quantities/{id}/revisions` | GET | `quantity.read` |
| `/quantities/{id}/progress` | POST `{quantity, task_id?, evidence_note?}` | `quantity.manage`（仅 approved；422 `quantity_not_approved`；任务跨项目 422 `task_project_mismatch`） |
| `/quantity-progress/{id}/confirm` | POST `{version, note?}` | `quantity.manage`（提交人自审 422 `quantity_self_review_forbidden`；并发超量 409 `quantity_overrun`） |
| `/quantity-progress/{id}/reject` / `/cancel` | POST `{reason/version}` | `quantity.manage`（cancel 仅提交人） |
| `/quantity-progress/{id}/history` | GET | `quantity.read` |
| `/quantities/{qid}/tasks` | GET / POST / DELETE | `quantity.manage`（重复 409 `task_quantity_exists`） |

要点：数量 Numeric(18,4) 禁负（422）；`approved_quantity` 基线锁定（409 `quantity_baseline_locked`，调整走 revision）；`completed_quantity` 仅由已确认 entry 汇总，CHECK 兜底。

### 10.3 项目执行工作台

| 端点 | 方法 | 权限 |
|---|---|---|
| `/workbench/projects/{project_id}/execution` | GET | `workbench.read` |

返回 project(含 delay_days 自然日)、wbs、tasks(完成率)、quantities(完成率，Decimal)、records、issues、my_todos、risks 全部真实聚合；跨租户 404。

### 10.4 附件生命周期 GC（管理面）

| 端点 | 方法 | 权限 |
|---|---|---|
| `/gc/scan` | POST `{grace_days?, project_id?}` | `gc.admin` |
| `/gc/dry-run` / `/gc/enqueue` / `/gc/execute` | POST `{limit?}` | `gc.admin` |
| `/gc/report` | GET | `gc.admin` |
| `/gc/jobs/{job_id}/cancel` | POST `{reason}` | `gc.admin` |

要点：无 `gc.admin`（403 `permission_denied`）；匿名 401；`execute` 为唯一物理删除入口（dry-run 永不删除）；业务 `DELETE /documents/{id}` 只软删除元数据（physical_reclaim=deferred_to_gc）。CLI：`backend/scripts/gc_admin.py`（scan|dry-run|report|enqueue|execute|cancel|inspect，execute 需 `--confirm`）。

### 10.5 v0.5.0 业务错误码

| HTTP | code | 场景 |
|---|---|---|
| 409 | `wbs_code_exists` / `wbs_version_conflict` | WBS 重复编码 / 并发版本冲突 |
| 422 | `wbs_node_in_use` / `wbs_cycle` / `wbs_self_move` | 归档被引用 / 循环 / 移到自身 |
| 409 | `quantity_baseline_locked` / `quantity_overrun` | 基线锁定 / 超量（批准或确认） |
| 422 | `quantity_not_approved` / `quantity_self_review_forbidden` / `task_project_mismatch` | 未批准申报 / 自审 / 跨项目绑定 |
| 409 | `task_quantity_exists` | 重复任务-工程量关联 |
| 403 | `permission_denied` | GC 等管理操作无 `gc.admin` |

---

## 十一、v0.6.0 调试验收闭环接口

> 路由：`backend/app/modules/commissioning/router.py`，前缀 `/api/v1`。
> 权限码新增 5 项（共 64）：`commissioning.read`、`commissioning.manage`、`commissioning.execute`、
> `acceptance.read`、`acceptance.manage`（分配见 `docs/RBAC_MATRIX.md`）。
> 统一约定沿用前文：错误体 `{code,message,request_id,details?}`；写接口带 `version` 乐观锁；
> 越权/跨租户 404/403；非法状态 422、并发/状态竞争 409。

### 11.1 调试任务与执行

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | `/projects/{project_id}/commissioning/tasks` | `commissioning.read` | 任务列表（项目内筛选） |
| POST | `/projects/{project_id}/commissioning/tasks` | `commissioning.manage` | 新建任务（对象 system/point/equipment 至少一个） |
| GET | `/commissioning/tasks/{task_id}` | `commissioning.read` | 任务详情 |
| PATCH | `/commissioning/tasks/{task_id}` | `commissioning.manage` | 更新任务（`version` 乐观锁） |
| POST | `/commissioning/tasks/{task_id}/execute` | `commissioning.execute` | 执行并写入结果（必检项须齐；FAIL 须同事务关联问题） |
| POST | `/commissioning/tasks/{task_id}/cancel` | `commissioning.execute` | 取消任务（须原因） |
| POST | `/commissioning/tasks/{task_id}/retest` | `commissioning.execute` | 复测：新建任务行并复制检查项，原行不改写 |
| GET | `/commissioning/tasks/{task_id}/history` | `commissioning.read` | 执行/状态历史（append-only） |

- 状态机：`planned → executed → passed/failed/blocked/cancelled`；非法流转 409 `commissioning_invalid_transition`。

### 11.2 履约汇总

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | `/projects/{project_id}/compliance` | `commissioning.read` | 五类履约指标独立输出（分项比率 + 各自计数），**无总分**；与 `/workbench/projects/{id}/execution` 口径分离 |

### 11.3 分项验收

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | `/projects/{project_id}/acceptances` | `acceptance.read` | 验收列表 |
| POST | `/projects/{project_id}/acceptances` | `acceptance.manage` | 新建验收草稿（**恰好一个**对象 system/point/equipment） |
| GET | `/acceptances/{acceptance_id}` | `acceptance.read` | 验收详情 |
| PATCH | `/acceptances/{acceptance_id}` | `acceptance.manage` | 更新（仅 `draft`；`version` 乐观锁） |
| POST | `/acceptances/{acceptance_id}/submit` | `acceptance.manage` | 提交（服务端校验验收前置条件） |
| POST | `/acceptances/{acceptance_id}/decide` | `acceptance.manage` | 签署 accepted/rejected（**再次**校验前置条件；提交人不能自签） |

- 状态机：`draft → submitted → accepted/rejected`；已签署不可再提交/签署/编辑（409 `acceptance_status_conflict`）。

### 11.4 v0.6.0 业务错误码

| HTTP | code | 场景 |
| --- | --- | --- |
| 409 | `commissioning_invalid_transition` | 调试任务非法状态流转 |
| 422 | `commissioning_failure_requires_issue` | 任务级 FAIL 未在同事务关联质量问题 |
| 422 | `commissioning_required_item_missing` | 执行时必检项缺少结果 |
| 422 | `commissioning_duplicate_item` | 检查项序号重复 |
| 422 | `commissioning_item_mismatch` | 检查项不属于该任务/项目 |
| 422 | `commissioning_object_mismatch` | 关联对象跨项目或与任务对象不符 |
| 422 | `acceptance_preconditions_unmet` | 验收前置条件不满足（submit 与 decide 各校验一次） |
| 422 | `acceptance_self_review_forbidden` | 提交人签署自己的验收 |
| 409 | `acceptance_status_conflict` | 验收状态竞争/已签署不可再操作 |
| 409 | `acceptance_version_conflict` | 验收 `version` 乐观锁冲突 |

> 事实来源：`backend/app/modules/commissioning/{router,service,models}.py`、迁移 `0014_v060_commissioning`。
> 已知限制（GAP-060-001）：project-scope 内建角色权限当前不进入权限判定，本版受控绕过
> （使用 tenant-scope 自定义角色），目标 v0.7.0。—— 该限制已于 v0.7.0 修复，见第十二节。

---

## 十二、v0.7.0 主数据接口（设备型号 / 位置层级 + 项目级角色权限）

> 路由：`backend/app/modules/equipment/router.py`，前缀 `/api/v1`；权限判定：
> `backend/app/core/tenant_dependencies.py`（`project_access` / `project_access_by_row`）。
> 权限码新增 4 项（共 **68**）：`equipment.model.read`、`equipment.model.manage`、`location.read`、
> `location.manage`（分配见 `docs/RBAC_MATRIX.md` 第 2.7 节）。统一约定沿用前文。

### 12.1 端点（10 个）

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | `/projects/{project_id}/equipment-models` | `equipment.model.read` | 型号列表（分页，`status`/`q` 筛选） |
| POST | `/projects/{project_id}/equipment-models` | `equipment.model.manage` | 新建型号（`code` 项目内唯一 → 409） |
| GET | `/equipment-models/{model_id}` | `equipment.model.read` | 型号详情（按行解析项目权限） |
| PATCH | `/equipment-models/{model_id}` | `equipment.model.manage` | 更新；可改 `status`（archive/restore），`code` 不可变 |
| DELETE | `/equipment-models/{model_id}` | `equipment.model.manage` | 软删除；被 equipment 引用 → 409 |
| GET | `/projects/{project_id}/locations` | `location.read` | 位置列表（分页，`status` 筛选） |
| POST | `/projects/{project_id}/locations` | `location.manage` | 新建位置节点（`code` 项目内唯一 → 409） |
| GET | `/locations/{location_id}` | `location.read` | 位置详情（按行解析项目权限） |
| PATCH | `/locations/{location_id}` | `location.manage` | 更新/移动（改 `parent_id` 同步重算自身与后代 `path`） |
| DELETE | `/locations/{location_id}` | `location.manage` | 软删除；有子节点或被点位引用 → 409 |

### 12.2 项目级角色权限的两层机制（GAP-060-001，已修复）

- **第一层 `project_access(permission)`**：路径含 `{project_id}` 的路由用。先 `ensure_project_in_tenant`
  （项目不存在或跨租户 → **404**），再把该用户在该项目上 active 的 project-scope 角色权限**合并**进
  principal（`project_roles_permissions`），最后 `_check_permission`；拒绝审计 resource 为
  `project:{project_id}`。
- **第二层 `project_access_by_row(path_param=…, resource_type=…, label=…, permission=…, resolve=…)`**：
  资源 id 型路由（无 project_id 路径参数，如 `/equipment-models/{model_id}`、`/locations/{location_id}`
  以及 v0.3–v0.6 的 68 处资源 id 路由）用。从 `Request.path_params` 取 id → 按 `(id, tenant_id)` 查行的
  project_id → **查不到 = 404 `{label} not found`（跨租户与不存在统一 404，不泄露存在性）** →
  合并项目权限 → `_check_permission`。
- **加性合并**：项目角色权限叠加在租户级权限之上，租户级权限仍然有效（tenant `member` 在非自己项目上
  仍可 read，但不能 execute/manage）；**移除项目成员（status=removed / deleted_at）后项目权限即时失效**。
- 已改造范围：8 个 router 共 68 处资源 id 路由（equipment 14、commissioning 10、engineering 2、
  issues 13、quantity 13、tasks 8、wbs 7、attachments 1）+ 所有带 `/projects/{project_id}` 的路由。
- **已知限制**：`documents`（`FileObject.project_id` 可为空，按行判项目会把租户级文件误判 404）、
  `audit`、`gc`、`organization`、`tenancy`、`identity`、`workbench` 汇总类端点保持 `tenant_access`
  （租户级主数据/管理操作），未做行级项目权限。

### 12.3 v0.7.0 业务错误码

| HTTP | code | 场景 |
| --- | --- | --- |
| 409 | `equipment_model_code_exists` | 项目内型号 `code` 重复（含软删除行占用） |
| 409 | `equipment_model_in_use` | 型号被 equipment 引用时拒绝删除（details 含 `equipment_count`） |
| 422 | `model_not_found` | 引用的 `model_id` 在本租户不存在或已软删除（`ensure_model_in_project`，`model_id` 可空） |
| 422 | `model_project_mismatch` | `model_id` 属于同租户的其他项目（跨项目引用被拒） |
| 409 | `location_code_exists` | 项目内位置 `code` 或 `path` 重复 |
| 422 | `location_parent_invalid` | 移动到自身或自身后代（自环由 CHECK 兜底） |
| 409 | `location_has_children` | 有子节点时拒绝删除 |
| 409 | `location_in_use` | 被点位引用时拒绝删除 |
| 422 | `location_not_found` | 引用的 `location_id` 在本租户不存在或已软删除（`ensure_location_in_project`，可空） |
| 422 | `location_project_mismatch` | `location_id` 属于同租户的其他项目（跨项目挂接被拒） |

> 事实来源：`backend/app/modules/equipment/{router,service,models,integrity}.py`、
> `backend/app/core/tenant_dependencies.py`、迁移 `0015_v070_master_data`、
> 测试 `tests/integration/test_v070_project_roles.py`（4）、`tests/integration/test_v070_master_data.py`（3）、
> `tests/db/test_v070_constraints.py`（8）、`tests/db/test_v070_upgrade_drill.py`（1）。

## 十三、v0.9.0 合同、收款、成本与企业经营接口

详细请求/响应与错误码见 `docs/releases/v0.9.0/API_DESIGN.md`：
- 合同：`/api/v1/projects/{project_id}/contracts`、`/api/v1/contracts`、`/contracts/{id}`（submit/review/versions/changes/payment-plans/receipts/payment-summary）、`/contract-changes`、`/payment-plans/{id}`、`/payment-receipts/{id}/reverse`。
- 成本：`/api/v1/cost-categories`、`/projects/{project_id}/cost-records`、`/projects/{project_id}/cost-summary`、`/cost-records/{id}`（submit/confirm/reverse/history）。
- 经营工作台：`GET /api/v1/workbench/enterprise`、`GET /api/v1/workbench/projects/{project_id}/business`。
- 关键错误码：`invalid_state_transition`(409)、`change_conflicts_with_payment_plans`(409)、`plan_exceeds_contract`(409)、`plan_over_received`(409)、`over_receipt`(409)、`not_found`(404)。
- 收款登记支持 `Idempotency-Key` 请求头；金额 JSON 字符串 Decimal，默认 CNY。


---

## 十四、v0.11.0 经营分析接口（`workbench/business_router.py`、`workbench/router.py`）

统一前缀 `/api/v1`。旧接口 `GET /workbench/enterprise`、`GET /workbench/projects/{id}/business`、`GET /projects/{id}/business-summary` 保留兼容（deprecated，内部已切换统一指标服务）。

### 14.1 企业经营驾驶舱（`business.read`，企业级仅统计 `accessible_project_ids(..., "business.read")` 可见项目）

| 方法 | 路径 | 权限 | 参数 | 说明 |
|------|------|------|------|------|
| GET | `/workbench/enterprise/overview` | business.read | project_id?, date_from?, date_to? | 项目总数/在建/完工/暂停、合同原始/变更/当前、预算/承诺/实际/已支付/应付未付、EAC、预计毛利、成本风险项目数、高风险项目数、scope、as_of |
| GET | `/workbench/enterprise/projects` | business.read | page, page_size, status?, project_id?, date_from?, date_to? | 项目经营列表（分页） |
| GET | `/workbench/enterprise/cost-ranking` | business.read | metric=variance\|actual_over_budget\|commitment_over_budget\|eac_over_budget, limit, date_from?, date_to? | 成本偏差排行（非法 metric → 422） |
| GET | `/workbench/enterprise/risk-ranking` | business.read + (dimension=cash_pressure 时 business.cashflow.read) | dimension=risk\|cash_pressure, limit, as_of? | 风险排行 / 资金压力排行（无银行余额，不算资金缺口） |

### 14.2 项目经营（`project_data_access("business.read")`）

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/projects/{project_id}/business/overview` | 统一指标总览：合同额、预算、承诺、实际、已支付、应付未付、未履约承诺、预算剩余、EAC、预计毛利/率、`basis=commitment`、`data_completeness`、`metric_note` |
| GET | `/projects/{project_id}/business/profit-forecast` | EAC 承诺法预测：`eac = max(actual + open_commitment, actual)`；`forecast_gross_margin = current_contract_amount - eac`；返回 `assumptions`、`data_completeness`、`basis=commitment` |
| GET | `/projects/{project_id}/business/cost-trend` | granularity=month\|week（其他 422），date_from/date_to；按 `cost_entries.occurred_at`（legacy 按 `project_cost_records.occurred_at`） |
| GET | `/projects/{project_id}/business/cost-variance` | dimension=project\|category\|wbs\|source（其他 422）；`summary` + `rows`（budget/commitment/actual、差值、比率分母 0 时 null） |
| GET | `/projects/{project_id}/business/wbs-costs` | 参数 page, page_size, include_archived, date_from?, date_to?；返回 `nodes`（树汇总）、`unallocated`、`legacy_manual`、`total`；进度字段 null（ADR-004） |
| GET | `/projects/{project_id}/business/wbs-costs/{wbs_id}` | WBS 成本明细：`summary`、`quantities`、`budget_items`、`commitments`、`cost_entries`、`children`；未知 wbs → 404 |
| GET | `/projects/{project_id}/business/change-impacts` | domain?, status?, date_from?, date_to?, page, page_size；四域聚合（contract / purchase_order / subcontract / labor_contract） |
| GET | `/projects/{project_id}/business/change-impacts/{domain}/{change_id}` | 详情：`before_snapshot`、`after_snapshot`、`commitment_history`、`cost_entries`、合同/收款计划；非法 domain → 422，未知 → 404 |

### 14.3 成本预警

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/projects/{project_id}/business/alerts` | business.alert.read | 参数 status?, severity?, rule_code?, page, page_size；非法 status → 422 |
| GET | `/projects/{project_id}/business/alerts/{alert_id}` | business.alert.read | 详情 + `events` 时间线 |
| POST | `/projects/{project_id}/business/alerts/{alert_id}/assign` | business.alert.manage | body `{assignee_user_id, note?}` → ASSIGNED，写事件与审计 |
| POST | `/projects/{project_id}/business/alerts/{alert_id}/resolve` | business.alert.manage | body `{action: resolve\|close\|escalate\|reopen, note?}`；非法流转 409 `invalid_state` |
| POST | `/projects/{project_id}/business/alerts/evaluate` | business.alert.manage | 手动触发规则评估 → `{triggered, refreshed, recovered}` |

状态机：`OPEN → ASSIGNED/ESCALATED/RESOLVED/RECOVERED/CLOSED`、`ASSIGNED → ESCALATED/RESOLVED/RECOVERED/CLOSED`、`ESCALATED → ASSIGNED/RESOLVED/RECOVERED/CLOSED`、`RESOLVED → CLOSED/RECOVERED`、`RECOVERED → CLOSED/OPEN`、`CLOSED → ∅`。
去重指纹：`sha256(rule_code + tenant_id + project_id + scope_type + scope_id)`，活跃状态（OPEN/ASSIGNED/ESCALATED）部分唯一索引。

### 14.4 资金计划（`project_data_access("business.cashflow.read")`，与付款权限分离）

| 方法 | 路径 | 参数 | 说明 |
|------|------|------|------|
| GET | `/projects/{project_id}/cash-planning/overview` | as_of? | 实际应付未付、已批准未付、申请中、逾期应付、未履约承诺、已支付、账龄桶、30/60/90 汇总、假设与完整度 |
| GET | `/projects/{project_id}/cash-planning/aging` | as_of?, group_by=none\|partner\|cost_type\|source_domain, page, page_size | 五档账龄（未到期/逾期1-30天/逾期31-60天/逾期61-90天/逾期90天以上），`items` 可追溯 `payable_item_id`/来源单据；非法 group_by → 422 |
| GET | `/projects/{project_id}/cash-planning/forecast` | as_of? | horizons 30/60/90：`due_now`、`approved_unpaid`、`forecast`、`total`；`basis`、`assumption`、`data_completeness`；同一应付只计一次（已批准仅决定时间分布） |

### 14.5 变更前端复用接口（v0.10 已有，v0.11 增补 `effective_at` 字段）

- 采购订单变更：`GET/POST /projects/{project_id}/procurement/orders/{order_id}/changes`、`POST .../{change_id}/submit`、`POST .../{change_id}/review`。
- 分包合同变更：`GET/POST /projects/{project_id}/subcontracts/{sub_id}/changes`、`POST .../{change_id}/submit`、`POST .../{change_id}/review`。
- 劳务合同变更：`GET/POST /projects/{project_id}/labor/contracts/{contract_id}/changes`、`POST .../{change_id}/submit`、`POST .../{change_id}/review`。
- 响应新增可选字段：`submitted_at`、`reviewed_at`、`review_comment`、`effective_at`（审批通过时 = `reviewed_at`）。

### 14.6 错误码

| HTTP | code | 场景 |
|------|------|------|
| 409 | `invalid_state` | 预警非法状态流转 / 预警已关闭不可重复操作 |
| 422 | `invalid_group_by` | 资金账龄非法 group_by |
| 422 | `invalid_metric` / `invalid_dimension` / `invalid_granularity` | 排行/偏差/趋势参数非法 |
| 404 | `not_found` | 项目/WBS/变更/预警不在当前租户或项目范围 |
