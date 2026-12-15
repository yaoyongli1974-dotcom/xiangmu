# v0.4.1 审查发现与闭环矩阵（REVIEW_FINDINGS）

- 起始基线：`main` @ `1551861`（v0.4.0 Release 提交 `8b6c51f`）
- 专项分支：`fix/v0.4.1-integrity-state-machine`
- 数据库基线：`0011_v040_construction_quality`
- 目标版本：`0.4.1`
- 验证环境：真实 PostgreSQL 17（`xiangmu_test`，迁移至 head）+ Redis；非 SQLite。

## 0. 结论总览

| 统计项 | 数量 |
|---|---|
| 审查项 | 11 |
| TRUE_POSITIVE | 7（P1-01、P1-02、P1-03、P1-04、P1-05、P2-02、P2-04） |
| PARTIAL | 4（P2-01、P2-03、P2-05、P2-06） |
| FALSE_POSITIVE | 0 |
| 已修复 | 11（其中 4 项为纵深防御/文档化治理，见各项说明） |
| 明确延期 | 1 个子项：P2-03 物理存储 GC（v0.5.0，见风险登记） |

## 1. 验证矩阵

| ID | 结论 | 级别 | 修复方式 | 复现/回归测试 | 最终状态 |
|---|---|---|---|---|---|
| P1-01 | TRUE_POSITIVE | P1 | 领域服务统一完成校验 | `test_v041_integrity.py::test_p1_01_*`（2） | FIXED |
| P1-02 | TRUE_POSITIVE | P1 | 质量类专用状态机 | `test_v041_integrity.py::test_p1_02_*`（2） | FIXED |
| P1-03 | TRUE_POSITIVE | P1 | 租户成员资格校验 | `test_v041_integrity.py::test_p1_03_assignee_must_be_tenant_member` | FIXED |
| P1-04 | TRUE_POSITIVE | P1 | ORM 元数据对齐数据库 | `tests/db/*`（约束/迁移/演练 29 项） | FIXED |
| P1-05 | TRUE_POSITIVE | P1 | 迁移 0012 组合外键 | `test_v041_integrity.py::test_p1_05_*`、`test_v041_upgrade_drill.py` | FIXED |
| P2-01 | PARTIAL | P2 | 事务级 advisory lock（纵深防御） | `test_v041_invariants.py::test_p2_01_*`（2） | FIXED（防御） |
| P2-02 | TRUE_POSITIVE | P2 | 部分唯一索引 + 409 语义 | `test_v041_integrity.py::test_p2_02_*` | FIXED |
| P2-03 | PARTIAL | P2 | 生命周期文档 + 只读巡检工具 | `test_v041_invariants.py::test_p2_03_*` | ACCEPTED（GC 延期 v0.5） |
| P2-04 | TRUE_POSITIVE | P2 | 当前轮次时间语义 | `test_v041_invariants.py::test_p2_04_*`（2） | FIXED |
| P2-05 | PARTIAL | P2 | 关闭绑定当前复检轮次 | `test_v041_invariants.py::test_p2_05_*` | FIXED（纵深防御） |
| P2-06 | PARTIAL | P2 | 不变量文档 + 关键 CHECK | `test_v041_invariants.py::test_p2_06_*`（2） | FIXED |

## 2. 逐项说明

### P1-01 施工任务进度更新绕过完成校验（TRUE_POSITIVE / P1 / FIXED）

- 位置：`backend/app/modules/tasks/service.py` `update_task()` → `_apply_progress()`。
- 复现：任务 `in_progress`，未提交任何施工记录（或前置依赖未完成），`PATCH /tasks/{id}` 传 `progress=100`，修复前返回 200 且 `status=completed`。
- 原因：`_apply_progress` 在 `progress==100` 时直接写 `completed` + 历史，未执行 `_enforce_dependencies_done` 与 `_has_confirmed_evidence`；而 `transition_task` / `review_approve_task` 均有校验，形成入口不一致。
- 修复：`_apply_progress` 复用同一完成校验（依赖全部完成 + 至少一条 `confirmed` 施工记录；仅持 `construction.task.review` 权限者可豁免证据）。不满足即 422 `task_completion_evidence_required`，不产生 `completed`、不写完成历史。PATCH 与状态机入口行为一致。
- 回归：证据缺失 422、依赖未完成 422、补齐证据后 200 `completed`；原有 223 项无回归。

### P1-02 质量问题经通用转换接口绕过整改复检（TRUE_POSITIVE / P1 / FIXED）

- 位置：`backend/app/modules/issues/service.py` `transition_issue()`。
- 复现：`kind='issue'`（质量）调用 `POST /issues/{id}/transition {"to_status":"closed"}`，修复前 200 且写入 `closed_date`，完全跳过指派、整改、复检、验收。
- 原因：通用接口对所有 `kind` 使用 legacy `ISSUE_TRANSITIONS`；质量专用端点才有 `_require_quality_issue` 保护。
- 修复：质量类 issue 走通用接口一律 422 `quality_transition_forbidden`，必须使用专用端点（assign/rectifications/reinspections/accept/reopen）；`kind='risk'` 保留 legacy 流程以维持兼容（e2e 风险登记流程仍通过）。
- 回归：质量直接关闭失败、风险合法转换成功、合法质量闭环仍成功。

### P1-03 任务负责人/复核人租户边界（TRUE_POSITIVE / P1 / FIXED）

- 位置：`tasks/service.py` `_verify_assignee()` / `_reassign()` / `add_assignment()`。
- 复现：向项目任务分配**其他租户**用户，修复前 201。
- 原因：仅 `session.get(User, id)` 判断存在；`users` 为全局表（邮箱唯一），不表达租户成员资格。
- 修复：校验用户存在、`is_active`、且存在有效 `tenant_memberships(tenant_id, user_id, status='active')`；否则 422 `assignee_inactive` / `assignee_not_in_tenant`。创建（负责人+复核人）、更新复核人、重新分配、任务指派统一生效；重新分配写审计。
- 说明：本系统采用租户级 RBAC + 项目参与人，未强制要求 `project_memberships`（架构适配，不新增冗余成员表）。

### P1-04 Equipment ORM 与数据库约束漂移（TRUE_POSITIVE / P1 / FIXED）

- 位置：`equipment/models.py`、`engineering/models.py`、`tasks/models.py`、`issues/models.py`。
- 事实：数据库（0010）已使用项目级组合外键与 `uq_*_id_project_tenant`；ORM 仍声明 tenant-only 外键（且名称不同），`issues` 仍声明 0011 已删除的 `fk_project_issues_task_tenant`。
- 修复：ORM 对齐数据库——equipment/location_points 的 `system_id`、construction_records 的 `point_id/equipment_id/task_id` 改为 `(…, project_id, tenant_id)` 组合外键并使用真实约束名；补齐缺失的 `uq_*_id_project_tenant`；移除 `fk_project_issues_task_tenant`。数据库本身未变更（避免重复添加约束）。
- 证据：`tests/db` 29 项通过；`test_v041_upgrade_drill` 校验真实 catalog。

### P1-05 设备-点位绑定项目级完整性（TRUE_POSITIVE / P1 / FIXED）

- 位置：`equipment_point_bindings`、`equipment/service.py add_binding()`、迁移 0012。
- 事实：该表**根本没有 `project_id` 列**，仅有 `(equipment_id, tenant_id)`、`(point_id, tenant_id)` 外键；同租户跨项目绑定在数据库层可被插入，仅靠服务层 `point.project_id == equipment.project_id` 校验。
- 修复（0012）：新增 `project_id`（从 equipment 回填，迁移前预检不一致行并中止）；改为 `(equipment_id, project_id, tenant_id)` / `(point_id, project_id, tenant_id)` 组合外键；新增 `(project_id, tenant_id)` 项目外键与索引。服务层校验保留。
- 复现/回归：直接 SQL 插入同租户跨项目绑定现在抛 `IntegrityError`；合法同项目绑定成功；v0.4.0→v0.4.1 带数据升级演练通过。

### P2-01 任务依赖图并发写入（PARTIAL / P2 / FIXED 防御）

- 位置：`tasks/service.py` `_has_cycle()`、`create_task()`。
- 分析：依赖关系仅在创建任务时写入，无独立增删依赖 API，互成环的并发写入在现有 API 下不可达；但检查-写入仍非原子。
- 修复：创建带依赖的任务时先取 `pg_advisory_xact_lock(hashtext('task-deps:{tenant}:{project}'))`，事务内完成图检查与写入；按项目隔离，不阻塞其他项目。
- 测试：自依赖/未知依赖 422；4 个并发带依赖创建请求全部 201 且图合法。
- 结论：风险降级为纵深防御，记录为 PARTIAL（非真实可利用缺陷）。

### P2-02 附件关联重复创建竞态（TRUE_POSITIVE / P2 / FIXED）

- 位置：`entity_attachments`、`attachments/service.py create_attachment()`。
- 复现：并发（或快速重复）attach 同一文件到同一实体，修复前可产生两条 active 记录（全量并发测试复现）。
- 修复（0012）：部分唯一索引 `uq_entity_attachments_active (tenant_id, entity_type, entity_id, file_id) WHERE deleted_at IS NULL`；服务层将唯一冲突映射为稳定 409（`attachment_exists` / `attachment_conflict`），不泄露数据库异常；软删除后可重新关联。
- 回归：并发 attach 结果 ⊆ {200/201,409} 且 active 链接 ≤1；重复 attach 幂等安全。

### P2-03 附件软删除与物理存储生命周期（PARTIAL / P2 / ACCEPTED）

- 事实：`file_objects` 可被多个业务对象引用；`entity_attachments` 只是引用关系；删除关联仅软删除，不动物理文件，避免破坏其他引用。
- 本轮交付：生命周期定义（见 `DOMAIN_INVARIANTS.md` §6）、只读巡检工具 `backend/scripts/scan_evidence_lifecycle.py`（orphan_files / dangling_attachments / duplicate_active_links，支持 `--json`、`--fail-on-issues`）；测试证明删除单个关联不影响文件对象与其他有效引用。
- 延期：物理 GC/异步清理队列（v0.5.0）。理由：需先确认共享引用与保留策略，贸然物理删除有不可恢复风险。

### P2-04 submitted_at 与状态语义（TRUE_POSITIVE / P2 / FIXED）

- 事实：任务 `submitted_at` 表示“当前轮次待审核”，提交设置、退回/通过/转换清除；施工记录 `submitted_at` 在提交时设置，但**退回时未清除**，导致 `rejected` 记录仍带提交时间，语义不一致。
- 修复：`reject_record` 清除 `submitted_at`；统一语义为“当前轮次提交时间，非历史”；历史由状态历史表保留。API 文档同步。
- 回归：任务退回后 `submitted_at` 为空；记录退回后为空；迁移兼容历史数据（CHECK 仅约束新组合，预检旧数据）。

### P2-05 质量整改/复检轮次绑定（PARTIAL / P2 / FIXED 纵深防御）

- 事实：`accept_and_close` 原先校验“存在任意 passed 复检”，未绑定 `current_reinspection_id`；但状态门（必须 `accepted`）与重开清空指针使实际绕过不可达，故定为 PARTIAL。
- 修复：关闭必须满足当前复检指针存在、属于本问题、`result='passed'`、且 `rectification_id == current_rectification_id`，并且 `acceptance_result` 非空；同一事务内校验并审计。
- 回归：重开后历史 passed 不能用于关闭（422）；当前轮次失败不能关闭；当前轮次通过可关闭；重复关闭明确拒绝。

### P2-06 状态组合不变量（PARTIAL / P2 / FIXED）

- 交付：`docs/architecture/DOMAIN_INVARIANTS.md` 统一登记领域不变量、强制层与历史兼容策略。
- 数据库新增（0012）：`construction_records_status_timestamp`——`submitted` ⇒ `submitted_at NOT NULL`；`confirmed` ⇒ `reviewed_by_user_id/reviewed_at NOT NULL`；`draft` ⇒ `submitted_at IS NULL`。`project_tasks_submitted_at_status`——`submitted_at IS NOT NULL` ⇒ `status='in_progress'`。迁移前预检存量数据。
- 说明：其余组合（如 progress=100 与完成态）由领域服务统一保证，未全部下沉数据库，避免对合法中间态（100% 进行中待审核）误伤；分层理由已文档化。

## 3. 误报与降级说明

| ID | 说明 |
|---|---|
| P2-01 | 现有 API 无依赖增删入口，互环并发不可达；保留 advisory lock 作为纵深防御。 |
| P2-05 | 状态门已阻断实际绕过；本轮补齐轮次绑定以消除“历史通过”歧义。 |
| P2-06 | 部分组合属合法中间态，不能机械加 CHECK；改为文档 + 服务层 + 关键 CHECK。 |
