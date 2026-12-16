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
| 文件必须同租户；所属项目一致或为空 | 数据库复合外键 `fk_entity_attachments_file_tenant` + 服务 |
| 作为项目证据的文件必须是项目文件（`project_id == project_id`，公共文件不可挂接） | 服务（`file_project_mismatch` 422） |
| 业务对象必须存在且同项目（9 类 entity_type 覆盖 project/task/record/issue/rectification/reinspection/commissioning_task/commissioning_item/acceptance） | 服务（`entity_not_found` 422） |
| 附件新增与文件删除串行化（统一锁序 FileObject → EntityAttachment） | 服务 `SELECT ... FOR UPDATE` |
| 同一文件对同一实体的 active 关联唯一 | 数据库部分唯一索引 `uq_entity_attachments_active` + 409 |
| 关闭的质量问题不可新增证据 | 服务 409 |
| 删除关联为软删除、写审计；不级联删除文件对象 | 服务 |

## 6. 文件对象生命周期（file_objects）

1. 上传：服务端生成存储键、校验类型/大小/SHA256。
2. 引用：`entity_attachments` 为多对多引用；**同一文件可被多个实体引用**。
3. 解除引用：仅软删除关联（`deleted_at`），不删除物理文件。
4. 物理回收：必须经引用扫描确认无有效引用后，由独立运维流程执行（v0.5.0 实现队列化 GC），禁止在业务请求中直接删除。
5. 巡检：`backend/scripts/scan_evidence_lifecycle.py` 检测孤儿文件、悬空关联、重复 active 链接；`--fail-on-issues` 可用于定时任务告警。v0.8.0 新增 `backend/scripts/scan_document_integrity.py` 覆盖物理缺失/损坏/孤儿/SHA256/状态异常。
6. 所有解除引用与清理操作必须审计，且限定租户范围。
7. **v0.8.0 生命周期状态**：`status ∈ {active,pending,deleting,deleted,failed,orphaned}`（默认 active；迁移 0016 回填）；`deleted_at` 仍是业务可见删除标记。
8. **引用保护**：存在有效 `entity_attachments` 引用时 `DELETE /documents/{id}` 返回 409 `file_in_use`（`FileObject FOR UPDATE` 下复查）；解除引用必须走附件解除接口。
9. **列表/下载一致**：`get_download` 仅允许 `deleted_at IS NULL AND status='active'`；`list_attachments` 显式返回 `file_accessible/file_status`，异常不伪装正常。
10. **文档项目级授权**：公共文件按租户权限、项目文件按 active 项目成员 + 合并权限；跨租户/无权统一 404。

## 7. 分层理由

- 合法中间态（如 100% 进度但仍在审核）不应被数据库 CHECK 误伤，故完成不变量放在服务层统一入口。
- 结构性、跨行/跨表一致性（同项目、唯一 active 关联）优先用数据库约束。
- 时间语义、权限、轮次绑定属于业务流程，由领域服务在单事务内保证并写审计。

---

## 8. WBS 工程分解（wbs_nodes / wbs_node_history）

| 不变量 | 强制层 |
|---|---|
| 同项目 `code` 唯一 | 数据库 `uq_wbs_nodes_proj_code` |
| 父节点必须同租户同项目 | 数据库复合外键 `(parent_id, project_id, tenant_id)` + 服务（`wbs_parent_project_mismatch`） |
| 不得成环（不能移动到自身或自身后代） | 领域服务在项目级 `pg_advisory_xact_lock` 内校验 |
| 树深度 ≤ 50 | 领域服务 `MAX_DEPTH`（读取树时环路/孤儿防护） |
| 被任务或工程量引用的节点不得归档/删除 | 领域服务（`wbs_node_in_use`） |
| 有活动子节点的节点不得归档 | 领域服务 |
| 移动/修改走 `version` 乐观锁 | 服务（`wbs_version_conflict` 409） |
| 每次创建/修改/移动/归档写 append-only 历史（before/after + reason + actor）与审计 | 领域服务同事务 |
| 并发创建/移动在同一项目串行化 | `pg_advisory_xact_lock(hashtext('wbs:{tenant}:{project}'))` |

## 9. 工程量（quantity_items / quantity_revisions / quantity_progress_entries / task_quantity_links）

| 不变量 | 强制层 |
|---|---|
| 数量使用 `Numeric(18,4)`，不使用浮点 | 数据库列类型 |
| 计划/批准/完成数量非负 | 数据库 CHECK + schema `ge=0` |
| `completed_quantity <= approved_quantity`（无批准依据时） | 数据库 CHECK `ck_quantity_items_quantity_items_completed_within_approved` + 服务（`quantity_overrun` 409） |
| 单位必须在规范化单位字典中，不做隐式换算 | schema `UNIT_CODES` 校验 422 |
| 已批准基线（planned/approved_quantity）不得静默覆盖 | 领域服务 `quantity_baseline_locked` 409，修改走 `quantity_revisions` 变更历史 |
| 完成量只能针对已批准工程量申报 | 领域服务 `quantity_not_approved` |
| 完成量确认必须关联同项目任务（若指定） | 服务（`task_project_mismatch`）+ 任务复合外键 |
| 完成量确认不得自审（持 `quantity.approve` 者可审） | 领域服务 `quantity_self_review_forbidden` |
| 确认时按“已确认合计 + 本次申报 ≤ 批准量”计算，并加行锁防并发超量 | 服务（`FOR UPDATE` + `version`） |
| 同一申报只能被确认/退回一次；撤销仅限申报人且状态 `declared` | 领域服务（`quantity_status_conflict`） |
| 仅 `declared` 计入待确认量；`confirmed` 计入完成量；`rejected/cancelled` 不重复计算 | 领域服务 + 汇总查询按状态过滤 |
| 任务 `progress` 与工程量完成率相互独立，不互相推导 | 统计查询分别计算 |
| 工程量变更/完成量流转全部写 append-only 历史与审计 | 领域服务同事务 |

## 10. 项目执行统计与工作台（读模型）

| 不变量 | 强制层 |
|---|---|
| 所有聚合按 `tenant_id` + `project_id` 过滤（RLS + 查询条件） | 数据库 RLS + 服务 |
| 任务完成率与工程量完成率分别计算、分别展示 | 服务（`GET /workbench/projects/{id}/execution`） |
| 完成率必须有真实分子/分母；无批准量时返回 0 而非伪造 | 服务 |
| 延期按自然日计算（计划结束 vs 今天，已完成项目按实际结束） | 服务 `_delay_days` |
| 工作台仅为读模型，不写入业务事实 | 模块边界（ADR） |

## 11. 文件回收 GC（file_gc_jobs / file_objects / entity_attachments）

| 不变量 | 强制层 |
|---|---|
| 业务关联删除（`entity_attachments.deleted_at`）≠ 物理文件删除 | 服务（`delete_attachment` 仅软删；`documents.delete` 不再立即删物理对象） |
| 仅软删除且超过宽限期、无活动关联的 `file_objects` 可成为候选 | 服务 `discover_candidates`（数据库事实） |
| 同一 `(tenant_id, file_object_id)` 仅一个 GC 任务 | 数据库 `uq_file_gc_jobs_tenant_file` |
| 状态机：`candidate → pending → leased → deleting → deleted`，异常 `failed_retryable / failed_terminal / cancelled / protected` | 数据库 CHECK + 服务 |
| 同一任务仅一个 worker 持有租约；并发领取使用 `FOR UPDATE SKIP LOCKED` | 服务 `claim`（数据库行锁） |
| 租约过期可由其他 worker 回收并重试 | 服务 `claim`（`lease_expired` → `failed_retryable`） |
| 删除前重新校验：对象仍软删、存储键前缀与租户一致、无活动关联、存储后端受支持 | 服务 `_recheck_eligible` |
| 本地存储拒绝路径穿越与符号链接 | `LocalStorage.delete`（`ValidationError`） |
| 对象不存在视为幂等成功（无活动关联时转 `deleted`） | 服务 `execute`（`gc_object_missing`） |
| 重试有上限（5 次）并采用指数退避 + 抖动；永久错误不无限重试 | 服务（`MAX_ATTEMPTS`、`next_retry_at`） |
| 每次扫描/入队/执行/取消写审计（`gc.scan / gc.enqueue / gc.execute / gc.cancel`）；每次运行写 `gc.run` 统计，`GET /gc/runs` 可查 | 服务同事务 |
| 有活动引用时 GC 只标记 `protected`（`protected_at/reason`），永不删除 | 服务 `discover_candidates` + `_execute_one` |
| 执行逐 job 独立事务提交，并对 FileObject 行加 `FOR UPDATE` | 服务 `_execute_one` |
| 存储对账 `POST /gc/reconcile` 默认只读；仅 `allow_orphan_delete=true` 时删除本租户前缀孤立对象；`active` 缺失/损坏标记 `failed` | `documents/reconcile.py` + 权限 `gc.admin` |
| 迁移不自动创建删除任务；HTTP/CLI 默认 dry-run，执行需显式授权（`gc.admin` / `--confirm`） | 迁移 + 服务 + 权限 |
