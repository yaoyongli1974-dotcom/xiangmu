# v0.8.0 基线核实报告（BASELINE_AUDIT）

- 核实日期：2026-12-16
- 仓库：https://github.com/yaoyongli1974-dotcom/xiangmu
- 工作分支：`feature/v0.8.0-document-security-lifecycle`（从 `origin/main` 创建）

## 1. 仓库基线

| 项目 | 实测值 |
| ---- | ---- |
| `origin/main` / 本地 `main` HEAD | `04cd7b0aae19dd68a0ffb1dc468cb0797230b6f9` |
| `v0.7.0` tag 指向 | `5d4157cc8c7644b6cb335cc8d7b6d3ca087b2170`（`docs(v0.7.0): release report with full evidence` 之后的发布提交） |
| 工作树 | 起始 clean |
| Alembic head | `0015_v070_master_data`（唯一 head） |
| 版本源 | `VERSION`=0.7.0、`backend/pyproject.toml`=0.7.0、`frontend/package.json`=0.7.0、`app/main.py` FastAPI version=0.7.0 |
| 基线测试环境 | PostgreSQL 17 容器 `xm-pg`（:55432，postgres/xmdevpw）+ Redis 容器 `xm-redis-test`（:56379） |

## 2. 相关模块现状（真实代码）

### 2.1 documents（`backend/app/modules/documents/`）

- `models.py`
  - `FileObject`：`id, tenant_id, project_id(NULL 可空), uploaded_by, original_name, stored_key(unique), content_type, size_bytes, sha256, storage_backend(默认 local), created_at, deleted_at(SoftDeleteMixin)`；`UNIQUE(id, tenant_id)`。**没有**显式生命周期状态列（只有 `deleted_at`），**没有** `updated_at`。
  - `EntityAttachment`：`tenant_id, project_id(NOT NULL), entity_type, entity_id, file_id, evidence_kind, note, uploaded_by_user_id, created_at, deleted_at`；复合 FK `(file_id, tenant_id)→file_objects(id, tenant_id)`、`(project_id, tenant_id)→projects(id, tenant_id)`；部分唯一索引 `uq_entity_attachments_active (tenant_id, entity_type, entity_id, file_id) WHERE deleted_at IS NULL`。
  - **模型与数据库漂移**：ORM `CheckConstraint(entity_attachments_entity_type_valid)` 只列了 5 个类型，迁移 0014 已将数据库 CHECK 放宽到 8 个（`+commissioning_task, commissioning_item, acceptance`）；`attachments/schemas.py` 的 `EntityType` Literal 与 `attachments/service.py` 的 `_ENTITY_MODELS` 也仍只支持 5 个。`commissioning_service` 中无 `entity_type` 使用，因此调试/验收证据类型目前实际无法 attach。
- `repository.py`：`get_file(session, tenant_id, file_id)` 只过滤 `tenant_id + id + deleted_at IS NULL`；`list_files` 只按 `tenant_id + deleted_at IS NULL (+project_id)` 过滤，**无任何项目授权条件**。
- `router.py`：4 个端点（`POST /documents`、`GET /documents`、`GET /documents/{id}/download`、`DELETE /documents/{id}`）**全部使用 `tenant_access(permission)`**，只校验租户级权限，**不做项目级授权**。
- `service.py`：
  - 上传：客户端 `Content-Type` 白名单（`ALLOWED_MIME_TYPES`，12 个 MIME）——**仅信任客户端声明，不做内容/Magic 探测，不做扩展名-MIME 一致性校验**；大小上限 `settings.upload_max_bytes`；空文件 422；`SpooledTemporaryFile(2MB)`；`storage.put` 后 `session.commit()`，commit 失败时 `storage.delete(key)`；**无扩展名一致性、无 SHA256 回读校验**。
  - `get_download`：**先 `storage.exists` + `storage.get` 打开文件流，再写审计、commit，再返回**；无项目授权、无删除/状态检查之外的状态校验（`get_file` 过滤 deleted_at）。
  - `list_documents`：**直接透传 `project_id`，不做项目归属/成员校验**。
  - `delete_document`：**只设置 `deleted_at` 并 commit，完全不检查有效 `EntityAttachment` 引用**（上一轮"引用保护"风险的根因确认成立）。
- `storage.py`：`StorageBackend` Protocol（put/get/delete/exists）；`LocalStorage`：key 校验（拒绝 `..`/绝对路径/反斜杠/NUL）、`put` 写 `.tmp/<uuid>.part` 后 `os.replace` 原子替换到 `root/key`；`get` 返回文件句柄；`delete` 拒绝 symlink 并 `unlink(missing_ok=True)`；**无 temp 残留清理、无 reconcile**。全局单例 `_storage`。

### 2.2 attachments（`backend/app/modules/attachments/`）

- `router.py`：`POST/GET /projects/{project_id}/attachments` 走 `project_access("evidence.manage"/"evidence.read")`；`DELETE /attachments/{attachment_id}` 走 `project_access_by_row`。**项目隔离已具备**。
- `service.py::create_attachment`：校验项目/业务对象/开放状态/文件存在（`deleted_at IS NULL`）/同项目/重复；之后插入并审计。**没有对 FileObject 行加锁，也没有在文件删除侧配合——检查与插入之间对 `delete_document` 存在读写竞态**（`delete_document` 不加锁、不查引用，所以会直接竞态产生"附件有效但文件已删除"）。
- `service.py::list_attachments`：inner join `FileObject`（不按 `deleted_at` 过滤），，所以 **文件被软删除后附件列表仍然返回并可显示为正常附件，而下载 404** —— 不一致问题确认成立。
- `schemas.py::EntityType` 只支持 5 种实体类型。

### 2.3 gc（`backend/app/modules/gc/`）

- `models.py::FileGcJob`：状态机 `candidate|pending|leased|deleting|deleted|failed_retryable|failed_terminal|cancelled|protected`，`attempt_count`，`lease_owner/lease_expires_at`，`next_retry_at`，`last_error_code/summary`，精确唯一 `(tenant_id, file_object_id)`。
- `service.py`：
  - `discover_candidates`：扫 `deleted_at IS NOT NULL AND deleted_at <= cutoff`，跳过有有效引用的，缺 job 则新建 `candidate`。
  - `enqueue`：`candidate → pending`（`FOR UPDATE SKIP LOCKED`）。
  - `claim`：回收过期 lease（→ `failed_retryable`），取 `pending/failed_retryable` 到期任务 → `leased`（`FOR UPDATE SKIP LOCKED`），**commit 后才执行**。
  - `execute`：对每个 job `session.get(FileObject)`、`_recheck_eligible`（必须软删、key 属当前租户、仅 local、**无有效引用**），再 `storage.delete`，写审计，**整批一个 commit**。
  - 已具备：过期 lease 回收、`SKIP LOCKED`、引用复检、`FileNotFoundError` 幂等视作 deleted、I/O 错误退避重试、`MAX_ATTEMPTS`。
  - 缺陷/缺口：① 仅按 `deleted_at` 判定候选，无"待回收状态 + 等待期"显式字段（等待期由 `grace_days` 参数实现，但 job 无 `eligible_at < now` 复检；`discover` 直接用 `file_object.deleted_at` 作 `eligible_at`，无受保护状态位）；② `execute` 中**没有对 FileObject 行加锁**，而 `create_attachment` 也只读不锁 → "GC 复检到删除之间新增附件"的竞态实为**不可能（若文件软删，create_attachment 会拒绝）**；但若附件在 discover 之后、execute 之前附着，recheck 会拒绝（`gc_not_eligible`）且被分类为 **failed_terminal**，不是 `protected`，也不会重新可扫；③ `execute` **整批一个事务、一个 commit** 且持有全部 job 行锁直到批次结束 → 长事务/持锁过长；④ 无运行统计（scan/skipped/missing/failed/duration）持久化与查询接口，`report` 只有按状态计数；⑤ 物理文件删除成功但 commit 失败的窗口（DB 仍 `deleting/leased`，下次 `gc_object_missing` 会幂等收敛，可接受但需测试）。⑥ `FileGcJob.status` 允许 `protected` 但代码 never 使用。

### 2.4 授权基础设施（`backend/app/core/tenant_dependencies.py`）

- `load_permissions(membership_id, project_membership_id=None)`、`tenant_access(permission)`、`project_access(permission)`、`project_access_by_row(...)`、`row_project_id(model)`、`ensure_project_in_tenant(...)`。
- 项目权限加性合并：`principal.permissions | project_roles_permissions(...)`（`project_roles_permissions` 只取 active 且未软删的 `ProjectMembership` + `scope='project'` 角色）。
- `row_project_id` 对 `FileObject.project_id IS NULL` 返回 `None` → 被 `project_access_by_row` 当作 404，**这就是 v0.7.0 未把 documents 迁到行级项目授权的原因（GAP-070-001，上一轮标记为 P2 受控）**。
- 内建角色（迁移 0006 定义，v0.6/v0.7 只增权限码）：`tenant_owner`/`tenant_admin` 全部权限；`project_manager`(project) 含 document.read/upload/download/delete；`quality_inspector`(project) 只读 + evidence.read + ...；`member`(tenant) 含 document.read/upload/download（**不含 delete**）；`viewer`(project) 含 document.read/download。**`member`/`viewer` 等持有 document.* 的租户级权限用户在加性模型下目前可读写任意项目文件** —— V080-01 风险确认成立。

### 2.5 前端（`frontend/src/`）

- 无独立文档中心页面；仅有 `components/EvidencePanel.tsx`（业务对象证据列表/上传/下载/移除，按 `evidence.manage` 控制）与 `api/documents.ts`（只有 `uploadDocument`/`downloadDocument`/`isUnsupportedFileError`；**无 list/delete 封装**）。`api/attachments.ts` 有 list/create/delete。
- 路由 `router.tsx` 无 `/documents`；`AppShell` 无「文档/资料」导航项。无项目资料视图。
- 因此 V080-07 需要新增：文档 API 封装（列表含 project_id，删除，错误分类）、文档中心页（租户公共视图 + 项目视图 + 搜索/筛选/上传/下载/删除与 409 引用保护提示 + 403/404 提示）并在导航与路由注册；既有 `EvidencePanel` 扩展异常状态提示。

### 2.6 数据库约束与迁移

- 迁移 `0002` 创建 `file_objects`；`0005` 建 `ix_file_objects_tenant_project` 部分索引；`0011` 加 `uq_file_objects_id_tenant` + `entity_attachments`；`0012` 加 `uq_entity_attachments_active`；`0013` 建 `file_gc_jobs`；`0014` 放宽 `entity_attachments` 类型 CHECK；`0015` 为 v0.7.0 主数据。
- DB 层能保证：附件→文件/项目同租户（复合 FK）、附件唯一；**不能保证**：文件项目=业务对象项目（由服务层 `_ensure_entity` + `file_object.project_id` 校验）、"被引用文件不能进入删除状态"（无 DB 约束，需事务 + 行锁 + 服务层）、文件行与租户一致（已有 FK）。

### 2.7 已有测试覆盖情况

- `tests/integration/test_file_access.py`：上传/下载/删除往返、文件名穿越中和、不支持 MIME+空文件、大小上限。（**无跨项目、无公共文件、无引用保护**）
- `tests/integration/test_v040_attachments.py`：附件生命周期、重复 409、跨项目 file_project_mismatch 422、未知实体 422、跨租户 404、解除关联。
- `tests/integration/test_v050_gc_admin.py`：GC 权限门 + scan/dry-run/enqueue/execute/report 全链路。
- `tests/integration/test_v070_project_roles.py`：project-scope 内建角色在 `/projects/{id}` 路由与资源行路由上的生效范围与撤销。
- `tests/integration/test_v050_races.py`/`test_v040_concurrency.py`：既有并发测试（需确认与新锁顺序一致）。
- 文档/存储/GC 相关**无**：跨项目文档访问、公共文件授权、删除引用保护 409、GC 引用保护、GC 并发/幂等/缺失对象、上传内容伪造/扩展名不一致、存储对账、异常恢复测试。

## 3. 上一轮审查发现复核结论

| 编号 | 上一轮结论 | 当前代码事实 | 结论 |
| ---- | ---- | ---- | ---- |
| A1 | documents 接口仅依赖 `tenant_access` | 4 个端点全部 `tenant_access` | **仍存在**（P1） |
| A2 | 列表仅按 tenant_id 过滤 | `repo.list_files` 无授权条件 | **仍存在**（P1） |
| A3 | 不传 project_id 返回全租户项目文件 | 成立 | **仍存在**（P1） |
| A4 | 下载/删除不检查归属项目权限 | 成立（且 `project_id` 参数不校验归属） | **仍存在**（P1） |
| A5 | 租户级 vs 项目级文件授权未区分 | 成立，且无统一 `document_access` | **仍存在**（P1） |
| B1 | `delete_document` 不检查有效附件引用 | 成立 | **仍存在**（P1；GAP-070-001 延伸） |
| B2 | 附件列表与下载在文件删除后不一致 | 成立（列表 inner join 不过滤 deleted_at） | **仍存在**（P1） |
| B3 | 删除/附件并发竞态 | `delete_document` 无锁；`create_attachment` 无锁；`gc.execute` 无锁 | **仍存在**（P1） |
| C1 | GC 是否仅按 deleted_at / 是否复检引用 | 已复检引用、有 lease/SKIP LOCKED/幂等/重试；缺显式状态/等待期字段、缺统计、`execute` 长事务无行锁 | **部分存在**（P1 并发/可观测性） |
| D1 | 上传只信任客户端 Content-Type | 成立 | **仍存在**（P1/P2） |
| E1 | DB 与物理对象一致性/对账/恢复 | 仅有 upload commit 失败删除 + GC 缺失幂等；无对账、无扫描器、无恢复 | **仍存在**（P1） |
| F1 | 工程证据覆盖 13 类对象 | DB CHECK 8 类，ORM/schema/service 仅 5 类，`commissioning_task/item/acceptance` 实际不可 attach | **部分存在**（P1，与 V080-06 相关） |
| G1 | 前端文档中心 | 不存在 | **仍存在**（P2） |

## 4. 问题清单（P0/P1/P2/P3）

- P0：无已确认（基线 313 passed；但 A1/B1 若被利用可导致跨项目读取与证据丢失，修复前视为安全风险，不作为"当前可利用 P0"记录，修复后需回归）。
- P1：A1–A5（文档项目级授权）、B1–B3（引用保护 + 并发 + 列表/下载一致性）、C1（GC 并发安全与可观测性）、D1（上传内容真实性校验）、E1（存储对账与异常恢复）、F1（调试/验收证据类型接入）。
- P2：G1（前端文档中心/项目资料视图）。
- P3：文档治理（FILE_STORAGE 等文档与实现对齐、API changelog）。

## 5. 实施顺序

1. 阶段 1：先写回归测试（跨项目文档、公共文件、引用保护 409、并发、GC 保护）复现缺陷。
2. 阶段 2：权限 + 生命周期一致性 + GC 并发安全 + 证据类型接入。
3. 阶段 3：上传内容校验 + 存储对账/恢复 + 迁移 0016 + 历史数据审计脚本。
4. 阶段 4：前端文档中心 + 文档治理。
5. 阶段 5：全量回归（后端/前端/E2E/安全/性能）。
