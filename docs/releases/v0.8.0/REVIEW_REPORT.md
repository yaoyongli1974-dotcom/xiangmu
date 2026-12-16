# v0.8.0 最终审查报告（REVIEW_REPORT）

- 版本：v0.8.0
- 分支：`feature/v0.8.0-document-security-lifecycle`
- 基线 main SHA：`04cd7b0aae19dd68a0ffb1dc468cb0797230b6f9`
- 合并前分支最终提交：`50e27fad`（`docs(v0.8): release checklist`）
- PR：#29（代码，合并 SHA `40385be090f94c7b84f28da9f75c0512f9da1fe3`）；PR：#30（本报告，合并 SHA `cf254b48f719b5de2f4a76f1f381e597b184998d`）
- Tag：`v0.8.0` annotated tag 对象 `4d4fb3a5f715b24f2c89a3d4dd5478c2b26419c6` → 实际指向提交 `edd4610b4a6cf4a971c88b827a87fb2ac10bb6ca`（main 最终提交；已通过 `git ls-remote` / `git rev-parse v0.8.0^{}` 核验；GitHub Release：https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.8.0）
  - 历史修订说明（2026-12-16，v0.8.1 门禁）：本文原记录 Tag 指向 `cf254b48…`，与 Git 实际不符；实际 Tag 在发布文档合并后指向基线 main `edd4610`，以本节为准。
- 分支最终代码提交：`50e27fa`（`docs(v0.8): release checklist`）
- 审查日期：2026-12-16

## 1. 实际修改/新增的文件

后端：
- 修改：`backend/app/modules/documents/{models,repository,router,schemas,service,storage}.py`、`backend/app/modules/attachments/{schemas,service}.py`、`backend/app/modules/gc/{models,router,schemas,service}.py`、`backend/app/main.py`（version 0.8.0）、`backend/pyproject.toml`
- 新增：`backend/app/modules/documents/{access,content_check,reconcile}.py`、`backend/alembic/versions/0016_v080_document_lifecycle.py`、`backend/scripts/{scan_document_integrity,perf_v080}.py`
- 测试：新增 `tests/integration/test_v080_{document_permissions,document_lifecycle,gc_storage,content_security,evidence_chain}.py`、`tests/db/test_v080_document_lifecycle_db.py`；调整 `test_v040_attachments.py`（JPEG 夹具真实 Magic）、迁移/升级演练 HEAD 常量、`test_tenant_switch.py`（版本断言 0.8.0）

前端 / E2E：
- 新增 `frontend/src/pages/DocumentCenterPage.tsx`、`frontend/src/test/document-center.test.tsx`、`e2e/v080-document-lifecycle.spec.ts`
- 修改 `frontend/src/api/{documents,types}.ts`、`frontend/src/components/{AppShell,EvidencePanel}.tsx`、`frontend/src/router.tsx`、`frontend/package.json`、`frontend/package-lock.json`

文档：
- `docs/releases/v0.8.0/{BASELINE_AUDIT,DOCUMENT_PERMISSION_DESIGN,FILE_LIFECYCLE_DESIGN,STORAGE_RECOVERY_DESIGN,DATA_INTEGRITY_AUDIT,API_CHANGELOG,TEST_REPORT,SECURITY_REPORT,PERFORMANCE_REPORT,RELEASE_CHECKLIST,REVIEW_REPORT}.md`、`perf_raw.json`、`data_integrity_scan.json`
- `docs/adr/ADR_LOG.md`（ADR-024）、`docs/RBAC_MATRIX.md`、`docs/architecture/{FILE_STORAGE,DOMAIN_INVARIANTS}.md`、`docs/DATABASE_SCHEMA.md`、`docs/roadmap/VERSION_PLAN.md`、`CHANGELOG.md`、`VERSION`

## 2. 关键问题 → 代码修复

| 问题 | 修复 |
| --- | --- |
| documents 端点仅 `tenant_access`、列表按租户返回全量项目文件、下载/删除不校验项目 | `documents/access.py` + `document_access` 端点门 + repository 授权 WHERE + 行级 `require_document_access`；跨租户/无权 404 + `security.denied` |
| 租户普通成员因加性权限可访问任意项目文件 | 项目文件必须 active 项目成员 + 合并权限；移除成员后立即 404 |
| `delete_document` 不检查有效附件引用 | `FileObject FOR UPDATE` + `active_attachment_count`；>0 → 409 `file_in_use`（仅返回数量） |
| 删除与附件新增竞态 | `create_attachment` 也 `FileObject FOR UPDATE`，统一锁序；并发测试验证无悬空附件 |
| 附件列表与下载在文件软删后不一致 | 列表返回 `file_status/file_accessible`；下载要求 `status='active'` |
| GC 可能误删/无保护状态/长事务/无统计 | 有引用标记 `protected`；逐 job 独立事务 + 行锁；`gc.run` 统计 + `GET /gc/runs`；scan 返回 `protected` |
| 上传仅信任客户端 MIME | `content_check.py` Magic/内容特征 + MIME + 扩展名一致性，OOXML zip/宏校验，拒绝 SVG/HTML/脚本/可执行/宏 |
| 无 DB↔物理存储对账/恢复 | `reconcile.py` + `POST /gc/reconcile`（默认只读，安全修复，孤儿删除需显式且限本租户）；`LocalStorage.hash_file/list_keys/cleanup_tmp` + fsync |
| 证据类型实际无法覆盖调试/验收（0014 旧约束残留） | 迁移 0016 删除旧 5 类 CHECK，重建 9 类；ORM/schema/service 同步；`project` 类型支持 |
| 无文档中心前端 | `DocumentCenterPage` + 导航/路由 + 错误提示；`EvidencePanel` 异常状态展示与禁用下载 |

## 3. 数据库结构变化（迁移 `0016_v080_document_lifecycle`）

- `file_objects`：新增 `status`(CHECK 6 值，默认 active，回填既有行)、`deleted_by`(FK users)、`deleted_reason`；复合外键 `fk_file_objects_project_tenant (project_id, tenant_id)→projects(id, tenant_id)`；索引 `ix_file_objects_tenant_status`。
- `entity_attachments`：删除旧残留约束 `ck_entity_attachments_entity_attachments_entity_type_valid`；重建 `entity_attachments_entity_type_valid` 为 9 类；新增部分索引 `ix_entity_attachments_file_active`。
- `file_gc_jobs`：新增 `protected_at`、`protected_reason`。
- 权限码：无变化（68）。RLS/FORCE RLS：无变化，沿用既有。
- 可降级（drop 新增列/索引/外键并还原 8 类 CHECK），行数据保留。

## 4. 历史数据迁移风险

- 低：新增列均有默认/可空；状态按 `deleted_at` 回填。复合外键要求既有 `project_id` 指向同租户项目（应用写入已满足；若历史存在跨租户脏数据将迁移失败，需先运行只读扫描）。
- 索引为普通 `CREATE INDEX`（当前规模小；大表生产升级需评估 CONCURRENTLY）。
- 测试 env 扫描 `total=0`；生产需在备份副本上运行 `scan_document_integrity.py`。

## 5. 关键问答

1. 跨项目文件访问是否已修复：**是**（列表/下载/删除/上传均需 active 项目成员 + 权限；跨项目 404）。
2. 文件删除与附件引用不一致是否修复：**是**（409 `file_in_use`、锁序串行化、列表/下载一致）。
3. GC 并发与误删除风险是否修复：**是**（`protected`、逐 job 事务、行锁、SKIP LOCKED、重试/幂等、并发测试）。
4. 上传内容真实性校验是否建立：**是**（Magic/内容/MIME/扩展名一致；宏/HTML/SVG/脚本拒绝）。
5. DB 与物理存储对账及恢复机制是否建立：**是**（reconcile 只读/修复端点 + 只读扫描脚本）。
6. 工程证据是否能从业务对象完整追溯：**是**（9 类 entity_type 链路测试通过）。
7. PostgreSQL/前端/E2E 测试是否真实通过：后端 335 passed（真实 PG17）、前端 59 passed、E2E 19 passed。
8. 安全扫描与 CI 是否全部通过：CI（PR #29）全绿；本地 ruff/mypy/semgrep 0 / npm audit 0。
9. 是否仍有遗留：P0=0，P1=0；P2=列表搜索/分页服务端化、`file_objects` 无 updated_at、大表索引 CONCURRENTLY 评估；P3=FILE_STORAGE 旧规划章节待全面重写。
10. 是否满足正式发布条件：**满足**。
11. 不能发布的阻断原因：无。

## 6. 最终验收结论

**PASS**（P0=0，P1=0；P2 均受控且已记录）。
