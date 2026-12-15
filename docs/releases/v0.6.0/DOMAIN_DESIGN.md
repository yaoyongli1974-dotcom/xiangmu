# v0.6.0 领域设计（DOMAIN_DESIGN）

> 状态：本版本交付设计 | 日期：2026-12-15
> 依据：真实代码 `backend/app/modules/{commissioning,issues,equipment,engineering,tasks,quantity,wbs}/`、迁移 `backend/alembic/versions/0014_v060_commissioning.py`
> 配套：差距分析 `DOMAIN_GAP_ANALYSIS.md`、基线 `BASELINE_REPORT.md`

## 1. 设计原则

1. **复用优先**：设备、点位、绑定、施工记录、整改、复测、WBS、工程量全部复用 v0.5.0 已有模型；本版只新增"调试测试 + 验收"两个缺口对象与必要的对象关联列。
2. **正交不混同**：工程系统（专业分类）≠ WBS（施工组织分解）≠ 设备/点位（施工对象）≠ 工程量（计量履约）≠ 任务（工作安排）。
3. **一次事务一个业务动作**：状态变更 + 历史 + 审计同事务提交；失败整体回滚。
4. **历史不可改写**：复测新建行，原结论与历史表 append-only。
5. **指标独立**：五类完成率分别计算，不合并、不平均。

## 2. 对象与关系

```mermaid
erDiagram
    PROJECT ||--o{ ENGINEERING_SYSTEM : "专业分类"
    PROJECT ||--o{ EQUIPMENT : "现场设备"
    PROJECT ||--o{ LOCATION_POINT : "点位"
    PROJECT ||--o{ PROJECT_TASK : "施工任务"
    PROJECT ||--o{ WBS_NODE : "施工分解"
    PROJECT ||--o{ QUANTITY_ITEM : "工程量"
    PROJECT ||--o{ CONSTRUCTION_RECORD : "施工记录"
    PROJECT ||--o{ COMMISSIONING_TASK : "调试任务"
    PROJECT ||--o{ ACCEPTANCE : "验收"

    ENGINEERING_SYSTEM ||--o{ EQUIPMENT : "所属系统"
    ENGINEERING_SYSTEM ||--o{ LOCATION_POINT : "所属系统"
    EQUIPMENT ||--o{ EQUIPMENT_POINT_BINDING : "绑定"
    LOCATION_POINT ||--o{ EQUIPMENT_POINT_BINDING : "绑定"
    WBS_NODE ||--o{ PROJECT_TASK : "任务挂接"
    ENGINEERING_SYSTEM ||--o{ PROJECT_TASK : "系统维度"
    LOCATION_POINT ||--o{ PROJECT_TASK : "对象维度"

    COMMISSIONING_TASK ||--o{ COMMISSIONING_ITEM : "检查项"
    COMMISSIONING_TASK ||--o{ COMMISSIONING_HISTORY : "状态历史(append-only)"
    COMMISSIONING_TASK }o--|| PROJECT_ISSUE : "FAIL 必关联"
    PROJECT_ISSUE ||--o{ ISSUE_RECTIFICATION : "整改"
    PROJECT_ISSUE ||--o{ ISSUE_REINSPECTION : "复测"
    PROJECT_ISSUE ||--o{ ISSUE_STATUS_HISTORY : "问题历史"

    ACCEPTANCE }o--|| ENGINEERING_SYSTEM : "对象(三选一)"
    ACCEPTANCE }o--|| LOCATION_POINT : "对象(三选一)"
    ACCEPTANCE }o--|| EQUIPMENT : "对象(三选一)"
```

### 2.1 复用清单（不新建平行模型）

| 业务概念 | 采用的真实模型 | 位置 |
| --- | --- | --- |
| 工程系统 | `EngineeringSystem`（树，`path` 编码，软删除） | `app/modules/engineering/models.py` |
| 设备（现场实例） | `Equipment`（`code` 项目内唯一、`model/brand/spec` 文本、状态机 planned→ordered→delivered→installed→accepted） | `app/modules/equipment/models.py` |
| 点位 | `LocationPoint`（`code` 项目内唯一，open→in_progress→installed→tested） | 同上 |
| 点位-设备绑定 | `EquipmentPointBinding`（`uq_ep_bindings_equip_point` 防重复绑定） | 同上 |
| 施工记录 | `ConstructionRecord`（draft→submitted→confirmed/rejected） | 同上 |
| 施工任务 | `ProjectTask`（含 `wbs_node_id`/`system_id`/`point_id`） | `app/modules/tasks/models.py` |
| WBS | `WbsNode` | `app/modules/wbs/models.py` |
| 工程量 | `QuantityItem`（计划/批准/完成 + 申报确认） | `app/modules/quantity/models.py` |
| 问题整改与复测 | `ProjectIssue` + `IssueRectification` + `IssueReinspection` + `IssueStatusHistory` | `app/modules/issues/models.py` |
| 证据附件 | `entity_attachments`（本版扩展 entity_type 允许 `commissioning_task`/`commissioning_item`/`acceptance`） | 迁移 0014 |

### 2.2 本版新增

| 对象 | 表 | 关键约束 |
| --- | --- | --- |
| `CommissioningTask` | `commissioning_tasks` | `task_code` 项目内唯一；复合 FK `(system_id/point_id/equipment_id, project_id, tenant_id)`；`version` 乐观锁；CHECK `commissioning_tasks_status_result_consistent`（`CASE ... END IS TRUE`）；CHECK `commissioning_tasks_failure_requires_issue` |
| `CommissioningItem` | `commissioning_items` | `(task_id, seq)` 唯一；`required`；结果词表 CHECK |
| `CommissioningHistory` | `commissioning_history` | **append-only**（app_runtime 仅 INSERT/SELECT） |
| `Acceptance` | `acceptances` | `acceptance_code` 项目内唯一；CHECK `acceptances_exactly_one_object`（恰好一个对象）；CHECK `acceptances_status_timestamps`；`version` 乐观锁 |
| `ProjectIssue` 扩展 | `project_issues` 新增 `system_id`/`point_id`/`equipment_id` | 复合 FK 同 project+tenant，索引 |

**没有新建**：设备型号表、位置层级表、施工记录表、整改/复测表、WBS、工程量（见 `DOMAIN_GAP_ANALYSIS.md` GAP-060-002/003）。

## 3. 状态机

### 3.1 调试任务（服务端唯一入口：execute / cancel / retest）

```mermaid
stateDiagram-v2
    [*] --> planned : create_task
    planned --> passed : execute(result=pass)
    planned --> failed : execute(result=fail) + 同事务登记 issue
    planned --> blocked : execute(result=blocked)
    planned --> cancelled : cancel
    blocked --> cancelled : cancel
    passed --> [*]
    failed --> planned : retest(新建任务行, 继承 issue_id)
    cancelled --> [*]
```

规则：

- 只有 `planned` 可执行；重复执行 → 409 `commissioning_invalid_transition`。
- 检查项结果词表 `pass|fail|blocked|not_applicable`；任务级结果由检查项推导（fail > blocked > pass），全为 `not_applicable` → 422 `commissioning_no_applicable_item`；与显式 result 矛盾 → 422 `commissioning_result_mismatch`。
- 必填检查项无结果 → 422 `commissioning_required_item_missing`；重复/异任务检查项 → 422 `commissioning_duplicate_item` / `commissioning_item_mismatch`。
- `result='fail'` 必须有 `issue_id`（DB CHECK + 422）。
- **复测 = 新建任务行**（复制检查项、继承 `issue_id`），原任务与历史不改写。

### 3.2 质量问题（复用 v0.4.0 状态机，未改动）

```mermaid
stateDiagram-v2
    [*] --> open : 登记(可由调试FAIL同事务创建)
    open --> assigned : assign
    assigned --> rectifying : rectify/start
    rectifying --> submitted_for_reinspection : 提交整改
    submitted_for_reinspection --> accepted : 复测通过(复测人≠整改人)
    submitted_for_reinspection --> rejected : 复测不通过
    rejected --> rectifying : 重新整改
    accepted --> closed : 验收关闭(accept)
    closed --> [*]
```

- 复测人 = 整改人且无 `quality.issue.accept` 权限 → 422 `reinspection_self_forbidden`（既有策略：有 accept 权限者可自审，v0.6.0 未改）。
- 关闭后不可再被新的 FAIL 引用（`issue_closed_immutable`）。

### 3.3 验收（分项/批次）

```mermaid
stateDiagram-v2
    [*] --> draft : create(恰好一个对象)
    draft --> submitted : submit(校验前置条件)
    submitted --> accepted : decide(conclusion) 提交人≠签署人
    submitted --> rejected : decide(reject_reason)
    rejected --> draft : update(重新编辑)
    accepted --> [*]
    submitted --> submitted : 重复submit → 409
    accepted --> accepted : 重复decide/patch → 409
```

- **前置条件在 submit 与 decide 各校验一次**（`_blockers`）：点位/设备/系统范围内必须 `tested` 或 `installed/accepted`、无未关闭 issue、无未通过的调试任务（`failed` 任务在其 issue 关闭后不再阻断）。
- 任务完成、工程量已审核**不参与**验收放行。
- 提交人不能签署自己的验收 → 422 `acceptance_self_review_forbidden`；并发签署单一赢家（409 `acceptance_version_conflict`）。

## 4. 指标口径（`GET /projects/{id}/compliance`）

| 指标字段 | 分子 | 分母 | 不代表 |
| --- | --- | --- | --- |
| `task_completion_rate` | 状态=completed 的施工任务 | 全部未取消任务 | 不代表验收率 |
| `commissioning_test_pass_rate` | status=passed 的调试任务 | 全部调试任务 | 不代表项目验收率 |
| `issue_closure_rate` | status=closed 的问题 | 全部问题 | 不代表调试通过率 |
| `acceptance_pass_rate` | status=accepted 的验收 | 全部验收 | 不代表整体竣工 |
| `construction_records_confirmed` | 状态=confirmed 的施工记录 | 计数（无比率） | 不等于工程量完成 |

- 五类指标**独立字段输出**，无任何"总完成率"。
- 分母为 0 时前端显示 `—`（不显示 0% 或 100%）。
- 与 v0.5.0 `workbench.project_summary` 的关系：工作台统计面向项目总体（任务/问题/里程碑计数），本接口面向专业履约闭环；两者不得相加或平均（GAP-060-006）。

## 5. 与草稿规划文档的对照

| `docs/architecture/COMMISSIONING_AND_ACCEPTANCE.md`（草稿） | v0.6.0 实际交付 | 说明 |
| --- | --- | --- |
| `CommissioningPlan` 调试计划 | 未实现 | 由"调试任务"直接承载小规模计划；P2 延后 |
| `TestScheme`/`TestCase` 测试方案与用例 | `CommissioningItem`（任务内检查项） | 用例模板化延后 |
| `TestExecution`/`TestResult` | `execute` 动作 + `CommissioningItem.result` + 任务级 `result` | 一次执行一条任务结论；历史在 `commissioning_history` |
| `Rectification`/`Retest` | 复用 `issues` 模块 | 不重复建设 |
| `CommissioningAcceptance` | `Acceptance` | 分项/批次验收 |
| `CommissioningReport`/`HandoverList`/`Warranty` | 未实现 | 不在 v0.6.0 范围 |
| `workflow` 服务端状态机、Outbox + Celery | 模块内 service 状态机，同步事务 | 任务书禁止不必要工作流引擎/中间件 |

## 6. 数据安全与一致性（本版实现）

- **RLS**：4 张新表 `ENABLE + FORCE`，策略与既有表一致（`tenant_id = app_current_tenant()`），tenant-immutable 触发器阻止改 `tenant_id`。
- **复合外键**：所有跨对象引用带 `(x_id, project_id, tenant_id)`，数据库层拒绝跨项目/跨租户引用（不依赖 API 过滤）。
- **事务边界**：`execute_task` 中 结果写入 + 历史 + 审计 +（FAIL 时）问题登记 在同一事务；`insert_issue_row` 不自行 commit。
- **乐观锁**：`CommissioningTask.version`、`Acceptance.version`，冲突 409。
- **幂等/防重**：状态机拒绝重复动作（409），并发签署单一赢家（integrity 测试断言 `[200,409,409,409]`）。
- **历史**：`commissioning_history`、`IssueStatusHistory` append-only；普通业务删除不触碰历史。
- **审计**：`commissioning.task.create/execute/cancel/retest`、`acceptance.create/submit/decide`、`issue.create` 均 `record_audit` 同事务写入，不含密码/token。
- **迁移与回滚**：0014 仅新增/放宽（不收窄 CHECK、不删数据），downgrade 对称删除新增对象并恢复 CHECK 与权限（`tests/db/test_v060_upgrade_drill.py` 验证）。
