# 项目全生命周期（PROJECT_LIFECYCLE v0.2.0）

> 本文档是 v0.2.0 工程项目 7 状态生命周期模型的权威来源，与领域服务 `PROJECT_TRANSITIONS` 和真实迁移完全一致。
> 早期 `docs/architecture/PROJECT_LIFECYCLE.md` 描述的 11 阶段业务蓝图仅作过程参考，不作为 v0.2.0 开发依据。

## 1. 状态定义

| 状态 | 语义 | 说明 |
| ---- | ---- | ---- |
| `draft` | 草稿 | 新建项目默认状态，尚未纳入计划 |
| `planned` | 已计划 | 已完善基础信息、指定负责人、规划里程碑 |
| `active` | 进行中 | 已启动，进入任务与进度管理 |
| `suspended` | 已暂停 | 暂停推进，可恢复为 active |
| `completed` | 已完成 | 达成完成条件 |
| `archived` | 已归档 | 终态，存档备查 |
| `cancelled` | 已取消 | 终态，中途放弃 |

## 2. 合法状态转移

状态流转**仅能通过统一领域服务**（`POST /api/v1/projects/{id}/transition`）执行，禁止 API 直接修改 `status` 字段。

```
draft ──► planned ──► active ──► suspended
  │         │          │  ▲         │
  │         │          ▼  └─────────┘
  │         │        completed
  │         │          │
  │         ▼          ▼
  └──► cancelled    archived（终态）
```

| 从状态 | 允许的 to_status |
| ---- | ---- |
| draft | planned, cancelled |
| planned | active, cancelled |
| active | suspended, completed |
| suspended | active, cancelled |
| completed | archived |
| archived | （无，终态） |
| cancelled | （无，终态） |

## 3. 转移条件与副作用

- **`active` 进入**：自动写入 `actual_start_date = 今天`。
- **`completed` 进入**：自动写入 `actual_end_date = 今天`。
- **`archived` 进入**（归档）：
  - 校验：存在**未完成任务**或**未关闭问题**时，默认拒绝归档；允许通过**管理员例外流程**（提供 `reason`）归档，但必须记录原因与责任人。
  - 归档后**不得直接恢复为 active**（archived 为终态）。
- 同一状态转移（noop）或非法转移返回 422（`validation_error`）。

## 4. 并发与一致性

- 每个合法转移在 `project_status_history` 追加一条记录（from_status/to_status/reason/actor/created_at）。
- 并发状态更新：基于当前实际状态校验目标状态合法性，非法并发转移返回 422，状态保持正确终态。
- 状态变更与审计写入同一事务，失败整体回滚（无半提交）。

## 5. 归档完整性

归档是受控业务流程，需检查：

- 是否仍存在未完成关键任务；
- 是否存在未关闭重大问题/风险；
- 是否满足项目完成条件（需先经过 completed）；
- 当前操作人是否具备 `project.lifecycle.manage` 权限。

## 6. 审计

- 通用转移记录 `project.status.change`。
- 归档（to_status=archived）记录 `project.archive`。
- 项目负责人（manager participant）变更记录 `project.manager.change`。

> 状态机代码见 `backend/app/modules/project/schemas.py` 的 `PROJECT_TRANSITIONS` 与 `can_transition()`。
