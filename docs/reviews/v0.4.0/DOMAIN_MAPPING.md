# v0.4.0 Domain Mapping

将任务书领域模型映射到真实代码与数据库。原则：**先复用增量扩展，禁止第二套并行实现**。
用户已确认两项决策：

- `ProjectIssue` 扩展为质量闭环 + 新增 `issue_rectifications` / `issue_reinspections` 追加表。
- 现有 `construction_records` **原地扩展**（nullable 列 + 新状态值），不建第二套记录。

## 1. 施工任务 ConstructionTask → `project_tasks`（既有 ProjectTask）

| 任务书字段 | 现有列 | 处置 |
| --- | --- | --- |
| id | id (uuid) | 复用 |
| tenant_id | tenant_id | 复用 |
| project_id | project_id | 复用 |
| system_id / point_id | — | **新增** `system_id`/`point_id`（nullable，复合外键到 engineering_systems / location_points） |
| task_code | code | 复用（已有 tenant+project+code 唯一） |
| title | name | 复用（对外仍叫 name/code，不重命名列） |
| description | description | 复用 |
| task_type | — | **新增** `task_type`（default `general`，枚举 general/install/commissioning/quality/other） |
| priority | priority | 复用 |
| planned_start_at / planned_end_at | start_date / due_date (date) | 复用日期列；**新增** `planned_start_at`/`planned_end_at` (timestamptz, nullable) 用于精确时刻 |
| actual_start_at / actual_end_at | — (+ completed_date) | **新增** `actual_start_at`/`actual_end_at` (timestamptz, nullable)；completed_date 保留 |
| assignee_id | assignee_user_id | 复用 |
| reviewer_id | — | **新增** `reviewer_user_id` (nullable FK users) |
| status | status | 复用，扩展状态机（见 STATE_MACHINE.md） |
| completion_percent | progress | 复用 |
| created_by / updated_by | creator_user_id / — | creator 复用；**新增** `updated_by_user_id` |
| created_at / updated_at | 复用 | — |
| version | — | **新增** `version` int（乐观锁） |

约束延续：tenant+project 复合外键、`UNIQUE(id,tenant_id)`、`UNIQUE(id,project_id,tenant_id)`、
progress 0-100 CHECK、completed=>progress=100 CHECK。新增：`system_id/point_id` 复合外键到
各自 `(id, project_id, tenant_id)` 唯一键（同项目保障）。新增索引：`(project_id,status)`、
`(assignee_user_id,status)`、`(project_id,due_date)`。

## 2. 施工记录 ConstructionRecord → `construction_records`（既有，原地扩展）

| 任务书字段 | 现有列 | 处置 |
| --- | --- | --- |
| id/tenant_id/project_id/task_id | 复用 | — |
| record_code | — | **新增** `record_code`(64, nullable；迁移后回填 `CR-<id前缀>`，再建 tenant+project+record_code 唯一) |
| record_date | — | **新增** `record_date`(date, nullable) |
| construction_location | point_id + location 文本 | **新增** `construction_location`(200, nullable) 文本 |
| work_content | content | 复用 content（≤2000） |
| work_quantity / quantity_unit | — | **新增** `work_quantity`(Numeric(18,3), nullable) / `quantity_unit`(32) |
| personnel_summary | — | **新增** `personnel_summary`(500) |
| equipment_summary | — | **新增** `equipment_summary`(500) |
| weather | — | **新增** `weather`(64) |
| notes | — | **新增** `notes`(2000) |
| status | status | 复用，**放宽** CHECK 增加 `draft`,`submitted`,`confirmed`（旧 recorded/in_progress/completed/cancelled 仍合法） |
| submitted_by / submitted_at | — | **新增** `submitted_by_user_id` / `submitted_at` |
| created_at/updated_at | 复用 | — |

状态机：为兼容，既有 install-log 记录继续走 recorded→…；新「施工记录」工作流使用
draft → submitted → confirmed/rejected。详见 STATE_MACHINE.md。task_id 已有 project 复合外键
（0010），保证任务必须同项目同租户。

## 3. 质量问题 QualityIssue → `project_issues`（既有 ProjectIssue，增量扩展）

保留 kind(issue|risk)、code、severity 等。新增质量闭环列：

| 字段 | 处置 |
| --- | --- |
| issue_type | **新增** `issue_type`(32, default `construction`；construction/installation/equipment/document/other) |
| location | **新增** `location`(200) |
| discovered_at | **新增** `discovered_at`(timestamptz) |
| reported_by | 复用 creator_user_id 语义 + **新增** `reported_by_user_id`（显式） |
| assigned_to | 复用 assignee_user_id（整改责任人） |
| rectification_deadline | **新增** `rectification_deadline`(date) |
| acceptance_result | **新增** `acceptance_result`(32, nullable：accepted/rejected) |
| status | 复用，扩展 quality 生命周期状态集（见下） |
| task_id | 复用（升级为 project 复合外键，同项目） |
| construction_record_id | **新增** `construction_record_id`(nullable，项目复合外键到 construction_records) |
| closed_at | 复用 closed_date |

状态集（兼容旧值）：保留 `open,in_progress,resolved,closed`；新增
`assigned,rectifying,submitted_for_reinspection,rejected,accepted`。旧转换表作为兼容保留，
质量闭环新转换在 STATE_MACHINE.md 定义；`open` 为入口。

## 4. 整改与复检 IssueRectification / IssueReinspection（新增）

不覆盖单一 rectification_text。采用两张追加表（append-only 历史）：

### issue_rectifications
id, tenant_id, project_id, issue_id, seq(int), description(2000), rectifier_user_id,
submitted_at, evidence_note, created_by_user_id, created_at。
复合外键 `(issue_id, project_id, tenant_id) -> project_issues(id, project_id, tenant_id)`。
`UNIQUE(tenant_id, issue_id, seq)`。

### issue_reinspections
id, tenant_id, project_id, issue_id, rectification_id, result(32: passed/rejected),
opinion(2000), reject_reason(1000), inspector_user_id, inspected_at, created_at。
复合外键到 project_issues 与 issue_rectifications（均含 project+tenant）。

问题当前活跃整改/复检指针：`ProjectIssue.current_rectification_id`、`current_reinspection_id`
（nullable）便于状态校验，历史仍取自追加表。

## 5. 业务附件/施工证据 EntityAttachment（新增）

通用业务对象附件关联，复用 `file_objects`：

entity_attachments: id, tenant_id, project_id, entity_type(32：construction_task|
construction_record|quality_issue|issue_rectification|issue_reinspection),
entity_id(uuid), file_id(fk file_objects), evidence_kind(32：site_photo|
before_photo|after_photo|reinspection_photo|acceptance_doc|other), note,
uploaded_by_user_id, created_at, deleted_at。
复合外键 `(file_id, tenant_id)->file_objects(id,tenant_id)`；`(project_id,tenant_id)->projects`。
不含二进制；读取经 document 权限 + 项目/租户校验。`entity_type` CHECK 限定。

## 6. 业务历史

- 任务：`task_status_history`（复用）。
- 施工记录：`engineering_status_history` object_type 增加 `construction_record` 已支持；新增 record_code 流转仍写该表。
- 质量问题：`issue_status_history`（复用）记录每次状态变更；整改/复检明细存于追加表。
- 全部状态变更与审计在**同一事务**写（复用 `_apply_transition` + `record_audit`）。

## 7. 权限映射（追加，catalog.py + 迁移）

| 权限码 | 说明 |
| --- | --- |
| construction.task.review | 审核/退回施工任务与记录 |
| quality.issue.reinspect | 执行质量问题复检 |
| quality.issue.accept | 验收/关闭质量问题 |
| quality.issue.rectify | 提交整改 |
| quality.issue.reopen | 授权重新打开问题 |
| construction.record.confirm | 确认施工记录 |
| evidence.read / evidence.manage | 证据附件读取/管理 |

内置角色映射：project_manager 获得全部新增；新增 project `quality_inspector` 角色含
quality.issue.reinspect/accept 与 evidence.*。既有 `project.issue.manage` 保留基础登记能力。

## 8. 前端映射

- `frontend/src/pages/` 新增：`ProjectWorkbenchTab`（施工工作台，项目级统计）、
  `ProjectConstructionRecordsTab`（施工记录）、`ProjectQualityTab`（质量问题闭环 + 时间线）。
- 在 `ProjectDetailPage` 增加 tabs 并在 `AppShell` 更新版本号。
- 复用 `frontend/src/api/client.ts`（含 400/401/403/404/409/422/500 处理）、types.ts、format.ts。
- 具体拆分在 Phase 3 详细规划，避免一次性改写 1108 行 page。

## 9. 边界确认（不纳入）

合同、采购、财务、BIM、AI 资料、计划网络/CPM、BuildOrder 代码合并——均不实现。
BuildOrder 仅定义稳定业务标识与 API 契约边界（文档层），不共享数据库。
