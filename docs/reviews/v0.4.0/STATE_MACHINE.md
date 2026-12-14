# v0.4.0 状态机规范

本文定义 v0.4.0 施工任务、施工记录、质量问题三个业务对象的状态机。所有状态变更必须
经后端状态机校验、事务化写入历史与审计，冲突返回统一 409。**禁止通过普通 PATCH 修改
受状态机控制的状态字段。**

实现落点：

- 施工任务：`backend/app/modules/tasks/schemas.py`（`TASK_TRANSITIONS`）与 `service.py`。
- 施工记录：`backend/app/modules/equipment/schemas.py`（`CONSTRUCTION_RECORD_TRANSITIONS`）与 `service.py`。
- 质量问题：`backend/app/modules/issues/schemas.py` / 质量闭环扩展（`QUALITY_TRANSITIONS`）。

## 0. 兼容原则

现有测试与 API 已依赖以下状态与转换表（基线 196 测试全绿）：

```text
TASK_TRANSITIONS       = todo→{in_progress,cancelled,completed}
                         in_progress→{blocked,completed,cancelled,todo}
                         blocked→{in_progress,cancelled}
                         completed→{todo}
                         cancelled→{todo}
ISSUE_TRANSITIONS      = open→{in_progress,closed,resolved}
                         in_progress→{resolved,closed,open}
                         resolved→{closed,open}
                         closed→{open}
CONSTRUCTION_RECORD_TRANSITIONS
                       = recorded→{in_progress,completed,cancelled}
                         in_progress→{completed,cancelled}
                         completed→set()   cancelled→set()
```

v0.4.0 采取**增量扩展**：保留上述状态与转换作为合法子集，新增任务书业务语义状态。
任何新增状态都无法通过旧转换表进入，避免破坏既有语义；旧状态仍可继续流转。新增转换
仅在具备相应权限时可达（见 §4）。

> 任务书建议的中性状态（draft/planned/…）与现有 `todo/in_progress/blocked/…` 语义重叠。
> 为避免大规模重命名破坏 API/前端/测试，**保留现有一等状态名**，将任务书状态映射如下，
> 并在前端标签层呈现业务中文文案。

## 1. 施工任务 ConstructionTask

### 1.1 状态映射

| 任务书建议状态 | 系统实际状态 | 说明 |
| --- | --- | --- |
| draft | `todo`（progress=0，尚未启动） | 草稿态复用 todo 起点 |
| planned | `todo`（已分配负责人/日期） | 计划态同样是 todo，用计划字段区分 |
| in_progress | `in_progress` | 执行中 |
| submitted | `in_progress` + `submitted_for_review` 标志列 | 提交完成待审核（新增标志，不改主状态破坏旧转换） |
| completed | `completed` | 已审核完成 |
| cancelled | `cancelled` | 已取消（需 reason） |
| —（阻断） | `blocked` | 既有阻断态，保留 |

> 提交审核采用**新增布尔/时间标志 + 状态历史**而非新增主状态值，是为了不破坏既有
> `completed` 依赖/进度 CHECK 与前端到 `completed` 的转换语义。若实现期评估认为需要独立
> 主状态，必须在 IMPLEMENTATION_PLAN 中记录并补充迁移，不得静默改变旧转换。

### 1.2 转换表（含新增审核闭环）

| 从 | 到 | 触发动作 | 前置条件 | 权限 |
| --- | --- | --- | --- | --- |
| todo | in_progress | start | 已分配负责人 | project.task.manage |
| todo | cancelled | cancel | 提供 reason | project.task.manage |
| todo | completed | complete(快速) | 依赖完成 | project.task.manage |
| in_progress | blocked | block | 提供 blocked_reason | project.task.manage |
| blocked | in_progress | unblock | — | project.task.manage |
| in_progress | cancelled | cancel | 提供 reason | project.task.manage |
| in_progress | completed | complete | 依赖完成；**新增：需至少 1 条已确认施工记录 或 显式验收依据** | project.task.manage |
| in_progress | submitted（标志） | submit | 同上完成依据 | project.task.manage |
| submitted（标志） | completed | review_approve | 审核人 ≠ 提交人（策略） | construction.task.review |
| submitted（标志） | in_progress | review_return | 提供退回原因 | construction.task.review |
| completed | todo | reopen | 授权 + reason + 审计 | construction.task.review |
| cancelled | todo | reopen | 授权 + reason + 审计 | construction.task.manage |

规则：

- 非法转换 → 422（`illegal_transition`）；重复转换（同状态）→ 409（`task_status_noop`）。
- 并发状态变更 `SELECT ... FOR UPDATE` 行锁 + 乐观锁 `version`；冲突 → 409。
- 状态变更 + 历史 + 审计同一事务。
- completed 重开必须 `construction.task.review` 权限 + reason，并写审计。

## 2. 施工记录 ConstructionRecord

### 2.1 状态集

既有 install-log 状态保留：`recorded,in_progress,completed,cancelled`。
新增「施工记录」工作流状态：`draft,submitted,confirmed,rejected`。

### 2.2 转换表

| 从 | 到 | 动作 | 前置条件 | 权限 |
| --- | --- | --- | --- | --- |
| draft | submitted | submit | record_code/record_date/work_content 齐全；task 同项目 | construction.record.manage |
| draft | (编辑) | update | 仅 draft 可编辑内容 | construction.record.manage |
| submitted | confirmed | confirm | 审核人 ≠ 提交人（策略） | construction.record.confirm |
| submitted | rejected | reject | 提供退回原因 | construction.record.confirm |
| rejected | draft | revise | — | construction.record.manage |
| rejected | submitted | resubmit | 修正后重新提交 | construction.record.manage |
| confirmed | (终态) | — | 修改须授权 + 审计 | — |
| recorded | in_progress | （旧） | 兼容 | construction.record.manage |
| in_progress | completed | （旧） | 兼容 | construction.record.manage |
| *（旧） | cancelled | （旧） | 兼容 | construction.record.manage |

规则：
- draft 之后内容编辑受限；submitted/confirmed 修改须权限并留审计与历史快照。
- 确认/退回由人执行，不允许自动。
- 不可删除已 submitted/confirmed 的记录（soft-delete 受生命周期约束）。

## 3. 质量问题 QualityIssue

### 3.1 状态集（兼容旧值 + 新增质量闭环）

兼容旧值：`open,in_progress,resolved,closed`。
新增闭环值：`assigned,rectifying,submitted_for_reinspection,rejected,accepted`。

`open` 为登记入口；质量闭环主路径建议使用新状态集。

### 3.2 转换表（质量闭环）

| 从 | 到 | 动作 | 前置条件 | 权限 |
| --- | --- | --- | --- | --- |
| open | assigned | assign | 设整改责任人 assigned_to | quality.issue.assign / project.issue.manage |
| assigned | rectifying | start_rectify | 责任人已设 | quality.issue.rectify |
| rectifying | submitted_for_reinspection | submit_rectification | 整改说明非空；生成 issue_rectifications 记录 | quality.issue.rectify |
| submitted_for_reinspection | accepted | reinspect_pass | 复检人具备权限；生成 issue_reinspections(passed) | quality.issue.reinspect |
| submitted_for_reinspection | rejected | reinspect_reject | 必须记录 reject_reason；生成 reinspection(rejected) | quality.issue.reinspect |
| rejected | rectifying | resume_rectify | 责任人已设 | quality.issue.rectify |
| accepted | closed | accept_close | 有验收依据（accepted 结果） | quality.issue.accept |
| closed | rectifying | reopen（禁止直接） | **禁止**，须走 reopen 授权流程回 open/assigned | — |
| closed | open | reopen（授权） | 授权 + reason + 审计 | quality.issue.reopen |

规则（对齐任务书 §6.2）：

1. 整改必须有责任人。
2. 提交整改必须有整改说明（description 非空），追加 `issue_rectifications` 行。
3. 复检必须由具备 `quality.issue.reinspect` 权限人员执行；复检人不应为整改责任人（策略，除非显式豁免且有审计）。
4. 仅复检通过（accepted）允许验收关闭。
5. 复检不通过必须记录原因，问题回到 rectifying。
6. 关闭必须有验收依据（acceptance_result）。
7. 已关闭问题不得直接改为 rectifying；只能经 reopen 授权回 open。
8. 重新打开须授权 + 审计。
9. 状态转换 + 历史 + 整改/复检行 + 审计同一事务。

### 3.3 旧状态兼容

旧 `open→in_progress/resolved/closed` 等转换保留可用（用于非质量类 issue/risk），但质量闭环
新路径必须使用新状态集。`kind=risk` 仍走旧语义。UI 仅对 `kind=issue` 展示质量闭环操作。

## 4. 权限与并发总则

- 每个转换端点 `Depends(tenant_access("<perm>"))`；越权 403（`permission_denied`，已审计）。
- 状态写入：`SELECT ... FOR UPDATE` → 校验转换 → 写历史 → 写审计 → 单次 commit。
- 两个并发合法转换：仅一个成功，另一个 409（`status_conflict`/`status_noop`）。
- 审计失败即整体回滚，不出现「业务成功、审计缺失」。
- 版本号（任务）用于乐观锁：提交时携带 version，不匹配 → 409。
