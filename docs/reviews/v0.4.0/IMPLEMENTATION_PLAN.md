# v0.4.0 Implementation Plan

分支：`feature/v0.4.0-construction-quality-loop`（基于 main @ a112e7d）。
每阶段独立提交、独立测试。发布（PR/Tag/Release）在 Phase 5 完成后由用户确认再执行。

## 阶段总览

| Phase | 内容 | 主要产物 | 提交 |
| --- | --- | --- | --- |
| 0 | 基线与映射 | BASELINE_REVIEW / DOMAIN_MAPPING / IMPLEMENTATION_PLAN / STATE_MACHINE | `docs(v0.4.0): baseline review and domain mapping` |
| 1 | 领域模型与迁移 | 模型列、0011 迁移、约束/索引/RLS、迁移测试 | `feat(v0.4.0): domain model and migration` |
| 2 | 后端业务闭环 | 状态机、service、API、事务并发、审计、后端测试 | `feat(v0.4.0): backend construction & quality loop` |
| 3 | 前端闭环 | 工作台/任务/施工记录/质量问题 tabs + API client + 测试 | `feat(v0.4.0): frontend construction & quality loop` |
| 4 | 系统验证 | 隔离/并发/迁移/性能/安全测试 | `test(v0.4.0): system verification suite` |
| 5 | 发布准备 | 版本一致性、文档、CHANGELOG、验收报告 | `docs(v0.4.0): release preparation` |

## Phase 1 细节（数据库）

新增迁移 `backend/alembic/versions/0011_v040_construction_quality.py`，
`down_revision="0010_v031_integrity_hardening"`。

1. `_assert_no_incompatible()` 迁移前只读扫描（无破坏性前置检查项，主要为空）。
2. `project_tasks` 新增列：system_id, point_id, task_type, reviewer_user_id, updated_by_user_id,
   planned_start_at, planned_end_at, actual_start_at, actual_end_at, version。
   - 复合外键 (system_id,project_id,tenant_id)->engineering_systems(id,project_id,tenant_id)；
   - (point_id,project_id,tenant_id)->location_points(...)；
   - 索引 (project_id,status),(assignee_user_id,status),(project_id,due_date)。
3. `construction_records` 新增列：record_code, record_date, construction_location, work_quantity,
   quantity_unit, personnel_summary, equipment_summary, weather, notes, submitted_by_user_id,
   submitted_at。回填 record_code 后建 UNIQUE(tenant_id,project_id,record_code)。
   放宽 status CHECK 加入 draft/submitted/confirmed。
4. `project_issues` 新增列：issue_type, location, discovered_at, reported_by_user_id,
   rectification_deadline, acceptance_result, construction_record_id, current_rectification_id,
   current_reinspection_id。task_id 升级为 project 复合外键。
5. 新表 `issue_rectifications`、`issue_reinspections`、`entity_attachments`：
   复合唯一键 + 复合外键 + RLS(ENABLE/FORCE + policy + trigger) + grant app_runtime。
6. 状态 CHECK 扩展（construction_records, project_issues）。
7. 新增权限/角色 seed（幂等），与 catalog.py 同步。
8. downgrade 对称还原（删列/删表/还原旧 CHECK），不删除历史业务表。

模型同步：`backend/app/modules/{tasks,issues,equipment}/models.py`，
新增 `backend/app/modules/quality/models.py` 或并入 issues；
新增 `backend/app/modules/attachments/models.py`（或 documents 内）。

测试：`tests/db/test_v040_constraints.py`、`tests/db/test_migration_v040_upgrade.py`。

## Phase 2 细节（后端）

- 状态机：`tasks/schemas.py` 扩展、`issues/quality` 新增 `quality_state_machine.py`、
  `equipment/schemas.py` 施工记录状态集。
- 服务：
  - tasks: 新增/review/return/cancel/start/submit 端点 + 分页筛选 + 乐观锁 version + 逾期。
  - construction records: draft 编辑→submit→confirm/reject，编码唯一，任务/项目校验，证据关联。
  - quality: assign→rectifying→submit_for_reinspection→reinspect(passed/rejected)→accept→close→reopen，
    追加整改/复检记录，事务化。
  - attachments: 上传关联与受控读取。
  - workbench: `GET /projects/{pid}/construction-summary`。
- 权限：`tenant_access("<perm>")`，拒绝越权。
- 并发：`FOR UPDATE` + 409 conflict。
- 测试：`tests/integration/test_v040_{task,record,quality,workbench}.py`、
  `tests/unit/test_v040_state_machines.py`。

## Phase 3 细节（前端）

- API client 模块：`frontend/src/api/{construction-records,quality,attachments}.ts`。
- 新组件页：workbench tab、construction records tab、quality tab（含整改/复检时间线）。
- 状态操作使用真实服务端响应 + react-query invalidate；禁用 Mock。
- 测试：`frontend/src/test/*.test.tsx`（渲染、API client、表单、权限、状态按钮、重复提交、统计一致）。

## Phase 4 细节（验证）

- 多租户/跨项目隔离测试：`tests/security/test_v040_isolation.py`。
- 并发测试：`tests/integration/test_v040_concurrency.py`。
- 迁移从 v0.3.1 升级：`tests/db/test_migration_v040_from_v031.py`。
- 性能基线：`scripts/perf/v040.py` + 文档记录 EXPLAIN 与结果。
- 安全：gitleaks/trivy 无新增高危。

## Phase 5 细节（发布准备）

- 版本：VERSION、pyproject、main.py、frontend package.json、AppShell 页脚 = 0.4.0。
- 文档：README、CHANGELOG、docs/{DATABASE_SCHEMA,DOMAIN_MODEL,API_CONTRACTS,RBAC_MATRIX}.md 更新；
  STATE_MACHINE.md；发布验收报告 `docs/reviews/v0.4.0/ACCEPTANCE_REPORT.md`。
- 全量 CI、升级演练、备份恢复。PR/Tag/Release 由用户确认后执行。

## 验收门槛（硬性）

- P0=0，阻断 P1=0；全量回归通过；迁移测试通过；RLS/隔离/并发通过；CI 最终提交全绿；
  无残留旧版本字符串；工作树干净。
