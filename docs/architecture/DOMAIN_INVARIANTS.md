# 领域不变量（DOMAIN_INVARIANTS）

适用范围：任务、施工记录、质量问题（整改/复检）、设备-点位绑定、施工证据附件。
原则：**数据库能合理强制的优先下沉；其余由领域服务在同一事务内保证；前端仅做提示，不作为防线。**

## 1. 施工任务（project_tasks）

| 不变量 | 适用状态 | 强制层 | 历史兼容 |
|---|---|---|---|
| `progress` ∈ [0,100] | 全部 | 数据库 CHECK `project_tasks_progress_range` + 服务 | 是 |
| `status='completed'` ⇒ `progress=100` | completed | 数据库 CHECK `project_tasks_completed_progress` + 服务 | 是 |
| 完成必须：前置依赖全部 `completed` | → completed | 领域服务（`transition_task` / `review_approve_task` / `_apply_progress` 共用） | — |
| 完成必须：至少一条 `confirmed` 施工记录（持 `construction.task.review` 者可豁免） | → completed | 领域服务 | — |
| 任何入口不得绕过完成校验（PATCH 进度、状态转换、审核通过一致） | 全部 | 领域服务 | — |
| `submitted_at IS NOT NULL` ⇒ `status='in_progress'` | 全部 | 数据库 CHECK `project_tasks_submitted_at_status` | 迁移前预检 |
| `submitted_at` 语义：当前审核轮次提交时间；退回/通过/转换即清空 | in_progress | 领域服务 | 历史在 `task_status_history` |
| 完成/取消必须有原因（取消强制，完成留审计） | completed/cancelled | 领域服务 + 审计 | — |
| 负责人/复核人必须为本租户有效成员 | 全部 | 领域服务（active `tenant_memberships`）+ 用户 `is_active` | — |
| 并发更新以 `version` 乐观锁 + 行锁 | 全部 | 服务（`SELECT … FOR UPDATE` + version） | — |

## 2. 施工记录（construction_records）

| 不变量 | 适用状态 | 强制层 |
|---|---|---|
| `record_code` 在 `(tenant_id, project_id)` 内唯一 | 全部 | 数据库 `uq_construction_records_proj_record_code` |
| 关联点位/设备/任务必须同租户同项目 | 全部 | 数据库组合外键 + 服务 |
| `submitted` ⇒ `submitted_at IS NOT NULL` | submitted | 数据库 CHECK `construction_records_status_timestamp` |
| `confirmed` ⇒ `reviewed_by_user_id`、`reviewed_at` 非空 | confirmed | 同上 |
| `draft` ⇒ `submitted_at IS NULL` | draft | 同上 |
| 仅 `draft/recorded/rejected/in_progress` 可编辑 | — | 领域服务 `record_not_editable` |
| 提交需 `record_code/record_date/content` 完整 | draft/rejected → submitted | 领域服务 `record_incomplete` |
| 确认人 ≠ 提交人（持 `construction.task.review` 者可自审并审计） | submitted → confirmed | 领域服务 |
| `submitted_at` 为当前轮次时间；退回清空 | — | 领域服务（`reject_record`） |

## 3. 质量问题（project_issues）

| 不变量 | 强制层 |
|---|---|
| 质量类（`kind='issue'`）只能走专用状态机，通用转换接口拒绝 | 领域服务（422 `quality_transition_forbidden`） |
| 合法流转：open→assigned→rectifying→submitted_for_reinspection→accepted/rejected；rejected→rectifying；accepted→closed；closed→open（授权） | 领域服务 `QUALITY_TRANSITIONS` |
| 整改必须有责任人 + 整改说明 | 领域服务 |
| 复检人 ≠ 整改人（持 `quality.issue.accept` 者可自检并审计） | 领域服务 |
| 复检不通过必须记录原因 | 领域服务 |
| 关闭必须：`accepted` + 当前复检指针 `passed` + 属于当前整改轮次 + 有验收结果 | 领域服务（P2-05） |
| 已关闭问题不可编辑/不可新增证据 | 领域服务 409 `issue_closed_immutable` |
| 重新打开需专用权限 + 原因 + 审计；历史通过记录不可复用 | 领域服务 |
| 整改/复检历史 append-only | 数据库授权（仅 SELECT/INSERT） |

## 4. 设备-点位绑定（equipment_point_bindings）

| 不变量 | 强制层 |
|---|---|
| 绑定必须同租户、同项目 | 数据库组合外键（0012）+ 服务 |
| `project_id` 非空，来自设备所属项目 | 数据库 NOT NULL + 迁移回填 |
| 同一设备-点位不重复绑定 | 数据库 `uq_ep_bindings_equip_point` + 服务 409 |
| 数量非负 | 数据库 CHECK + 服务 |

## 5. 施工证据附件（entity_attachments）

| 不变量 | 强制层 |
|---|---|
| 文件必须同租户；所属项目一致或为空 | 数据库外键 + 服务 |
| 业务对象必须存在且同项目 | 服务 |
| 同一文件对同一实体的 active 关联唯一 | 数据库部分唯一索引 `uq_entity_attachments_active` + 409 |
| 关闭的质量问题不可新增证据 | 服务 409 |
| 删除关联为软删除、写审计；不级联删除文件对象 | 服务 |

## 6. 文件对象生命周期（file_objects）

1. 上传：服务端生成存储键、校验类型/大小/SHA256。
2. 引用：`entity_attachments` 为多对多引用；**同一文件可被多个实体引用**。
3. 解除引用：仅软删除关联（`deleted_at`），不删除物理文件。
4. 物理回收：必须经引用扫描确认无有效引用后，由独立运维流程执行（v0.5.0 实现队列化 GC），禁止在业务请求中直接删除。
5. 巡检：`backend/scripts/scan_evidence_lifecycle.py` 检测孤儿文件、悬空关联、重复 active 链接；`--fail-on-issues` 可用于定时任务告警。
6. 所有解除引用与清理操作必须审计，且限定租户范围。

## 7. 分层理由

- 合法中间态（如 100% 进度但仍在审核）不应被数据库 CHECK 误伤，故完成不变量放在服务层统一入口。
- 结构性、跨行/跨表一致性（同项目、唯一 active 关联）优先用数据库约束。
- 时间语义、权限、轮次绑定属于业务流程，由领域服务在单事务内保证并写审计。
