# API 变更说明（API_CHANGELOG v0.8.0）

路径保持不变，无破坏性删除；行为收紧与新增字段/端点如下。

## 1. 行为变更（安全收紧）

### `POST /api/v1/documents`（上传）
- `project_id` 为空 → 租户公共文件（需租户级 `document.upload`，不要求项目成员）。
- `project_id` 给定 → 需项目属于当前租户且调用者具有 active 项目成员资格与合并后的 `document.upload`；否则 **404**。
- 服务端校验内容与声明类型一致性（Magic Number + 扩展名 + MIME）：不一致或不允许类型（SVG/HTML/可执行/脚本/宏文档等）→ **415 `unsupported_media_type`**。
- 大小上限 413 `file_too_large`；空文件 422 `empty_file`。
- 存储键由服务端生成，文件名不参与路径。

### `GET /api/v1/documents`（列表）
- 不带 `project_id`：仅返回「调用者有 document.read 权限的租户公共文件」∪「调用者 active 所在项目的文件」；`total` 与列表同口径。
- 带 `project_id`：项目不存在/跨租户/无项目文档访问权 → **404**。
- 响应 `FileObject` 新增字段：`status`（生命周期状态）、`reference_count`（有效附件引用数）。

### `GET /api/v1/documents/{file_id}/download`
- 先校验元数据与项目/租户权限，再打开存储流。
- 跨租户/跨项目/无项目成员/文件非 active 或已删 → **404**。
- 公共文件缺少租户级 `document.download` → 403 `permission_denied`。
- 文件物理缺失 → 404 `file_content_missing`。

### `DELETE /api/v1/documents/{file_id}`
- 先行锁 `FileObject`，校验权限与有效附件引用。
- 存在有效 `EntityAttachment` 引用 → **409 `file_in_use`**，`details.reference_count` 仅返回数量。
- 成功 → 204，软删除（`status='deleted'`、`deleted_at/deleted_by/deleted_reason`），物理文件由 GC 回收。

### 附件（`/projects/{project_id}/attachments`）
- `entity_type` 扩展为 9 类：`project, construction_task, construction_record, quality_issue, issue_rectification, issue_reinspection, commissioning_task, commissioning_item, acceptance`。
- 仅允许项目文件（`FileObject.project_id == project_id`）；租户公共文件不可作为项目证据（422 `file_project_mismatch`）。
- 附件输出新增 `file_status`、`file_accessible`：文件异常/已删时 `file_accessible=false`（不再静默表现为正常可下载附件）。
- `create_attachment` 对文件行加 `FOR UPDATE` 锁，与文件删除串行化。

## 2. 新增端点（均需 `gc.admin`）

| 方法/路径 | 说明 |
| --- | --- |
| `POST /api/v1/gc/reconcile` | 存储对账。请求体 `{repair?: bool=false, allow_orphan_delete?: bool=false, stale_tmp_seconds?: number=3600}`；默认只读，返回 `{tenant_id, dry_run, scanned_db, scanned_storage, counts, issues, repaired, started_at, duration_ms}` |
| `GET /api/v1/gc/runs?limit=20` | 最近 GC 运行统计（来自 `gc.run` 审计事件）：claimed/deleted/failed/protected/missing/retried/duration_ms/worker |

### `POST /api/v1/gc/execute`（行为增强）
- 返回统计新增 `protected`、`missing`、`retried`、`duration_ms`、`worker`。
- 有引用的文件不再静默跳过：job 标记 `protected`（`protected_at/protected_reason`），永不删除。
- 逐 job 独立事务并提交，持有行锁时间缩短；崩溃后未提交 job 的 lease 过期可重认领。

### `POST /api/v1/gc/scan`（行为增强）
- 返回新增 `protected`（本次标记为受保护的 job 数）；`created` 只计新建 candidate。

## 3. 错误码汇总（沿用既有错误体系）

| HTTP | 代码 |
| --- | --- |
| 415 | `unsupported_media_type` |
| 413 | `file_too_large` |
| 422 | `empty_file`、`invalid_filename`、`file_not_found`、`file_project_mismatch`、`entity_not_found`、`invalid_file_content`、`archive_too_large` |
| 409 | `file_in_use`、`attachment_exists`、`attachment_conflict` |
| 404 | `not_found`、`file_content_missing` |
| 403 | `permission_denied` |

## 4. 兼容性说明

- 既有测试中 `test_filename_traversal_is_neutralized` 上传无扩展名 `text/plain` 仍被接受（内容仍做文本校验）。
- 既有 `test_v040_attachments` 的 JPEG 夹具补齐真实 JPEG Magic（原先为纯文本伪装的 `image/jpeg`，现在会被拒绝——这是预期的安全收紧）。
- 无数据库列删除；`file_objects.status` 默认 `active`，旧客户端不受影响。
