# 文件生命周期设计（FILE_LIFECYCLE_DESIGN）

## 1. 状态模型（沿用既有字段，增量补充）

`FileObject` 在 v0.8.0 新增 `status`（迁移 `0016_v080_document_lifecycle`），
`deleted_at` 仍是业务可见的删除标记（所有既有查询语义不变）。

| 状态 | 含义 | deleted_at | 可下载 | GC 可处理 |
| --- | --- | --- | --- | --- |
| `pending` | 预留：字节已落盘、元数据未提交（对账识别） | NULL | 否 | 否 |
| `active` | 正常提交，业务可用 | NULL | 是 | 否 |
| `deleting` | GC 已认领，正在物理回收 | 非 NULL | 否 | 进行中 |
| `deleted` | 用户软删除（或 GC 已回收） | 非 NULL | 否 | 是（参考见 §3） |
| `failed` | 对账发现损坏/物理缺失，禁止静默返回 | 不变 | 否 | 否（保留待人工） |
| `orphaned` | 保留枚举：DB 无归属的疑似孤儿对象标记位 | — | — | — |

合法迁移：

```
active ──(delete_document, 无有效引用)──▶ deleted ──(GC claim)──▶ deleting ──(物理删除成功)──▶ deleted
active ──(reconcile repair)──▶ failed
deleted ──(discover_candidates 有引用)──▶ protected(GC job 状态)
```

> 不新增"版本管理/完整性校验框架"；`status` 仅表达生命周期与异常。

## 2. 删除保护（`delete_document`）

事务步骤（锁顺序：`FileObject FOR UPDATE` → 统计 `EntityAttachment`）：

1. `SELECT ... FROM file_objects WHERE id=? AND tenant_id=? FOR UPDATE`（已删则 404）。
2. `require_document_access(..., "document.delete")`：公共文件需租户权限；项目文件需 active 项目成员 + 合并权限（失败 404，写 `security.denied`）。
3. `SELECT count(*) FROM entity_attachments WHERE tenant_id=? AND file_id=? AND deleted_at IS NULL`。
4. `count > 0` → 写 `document.delete` 审计（result=denied，含 reference_count）并返回 **409 `file_in_use`**（仅暴露引用数量，不暴露业务对象信息）。
5. 否则设置 `deleted_at`、`deleted_by`、`deleted_reason='user_delete'`、`status='deleted'`，写成功审计并 commit。**不删除物理对象**（由 GC 回收）。

解除引用必须经 `DELETE /attachments/{attachment_id}`（`project_access_by_row("evidence.manage")`，审计 `evidence.detach`）。

## 3. 并发安全

- 锁顺序统一为 **FileObject 行锁 → EntityAttachment 行/唯一索引**（`create_attachment`、`delete_document`、`gc.execute` 三处一致，避免死锁）。
- `create_attachment`：`SELECT ... FROM file_objects ... FOR UPDATE`，要求 `deleted_at IS NULL` 且 `project_id == project_id`（项目文件；公共文件不可作为项目证据），再校验重复与插入。
- `delete_document`：同样先锁 FileObject 再统计引用。
- 竞态结果：串行化后要么 attach 先成功 → delete 返回 409；要么 delete 先成功 → attach 返回 422 `file_not_found`。**不会出现活动附件指向已删文件**（测试 `test_concurrent_delete_and_attach_never_leaves_dangling_link`）。
- 事务隔离级别：PostgreSQL 默认 `READ COMMITTED` + `SELECT ... FOR UPDATE` 即可保证上述串行化；不使用可重复读以避免序列化冲突/重试复杂度。

## 4. 附件列表与下载一致性

- `list_attachments` 以 `(file_id, tenant_id)` 复合 join `FileObject`，返回 `file_status`、`file_accessible`：
  - `file_accessible = deleted_at IS NULL AND status == 'active'`。
  - 历史异常（活动附件 + 已删/异常文件）不会静默显示为正常附件：列表显式返回 `file_accessible=false` 与 `file_status`，前端展示"文件异常"标签并禁用下载。
- `get_download` 要求 `deleted_at IS NULL AND status == 'active'`（否则 404），与列表判定一致。
- 历史与审计不丢失：附件行保留（仅 `file_accessible=false`），`evidence.attach`/`document.delete` 审计保留。

## 5. 业务对象覆盖（`entity_type`）

数据库 CHECK、ORM、Pydantic `EntityType`、`attachments/service._ENTITY_MODELS` 一致支持 9 类：
`project, construction_task, construction_record, quality_issue, issue_rectification, issue_reinspection, commissioning_task, commissioning_item, acceptance`。

> v0.8.0 修复了遗留缺陷：迁移 0011 用 naming convention 生成的旧约束
> `ck_entity_attachments_entity_attachments_entity_type_valid`（仅 5 类）在 0014 未删除，
> 导致调试/验收证据此前实际无法挂接；0016 删除该旧约束并重建为 9 类。

`project` 类型经 `Project.id == project_id` 校验（项目级基础资料）；不存在、跨项目、跨租户一律 422 `entity_not_found` / `file_project_mismatch`。

## 6. 追溯

- 业务对象 → 附件：`GET /projects/{project_id}/attachments?entity_type=...&entity_id=...`。
- 文件 → 业务对象：`GET /projects/{project_id}/attachments` 按 `file_id` 过滤；`GET /documents` 返回每个文件的 `reference_count`。
- 异常检测：`backend/scripts/scan_document_integrity.py`（只读，JSON/结构化输出）。
