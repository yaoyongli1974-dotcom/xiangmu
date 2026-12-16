# 历史数据检查报告（DATA_INTEGRITY_AUDIT）

## 1. 工具

只读扫描脚本：`backend/scripts/scan_document_integrity.py`（仅执行 SELECT；以迁移/管理角色连接，避免 RLS 隐藏跨租户行；支持 `--json` / `--output`，退出码 0=干净，1=有发现）。

检测项：

| 代码 | 说明 | 级别 |
| --- | --- | --- |
| `attachment_file_missing` | 附件指向的 file_objects 行不存在 | high |
| `attachment_file_deleted` | 活动附件指向已软删除文件（证据不可下载） | high |
| `attachment_cross_tenant` | 附件与文件 tenant_id 不一致 | critical |
| `attachment_cross_project` | 活动附件与文件 project_id 不一致（文件为项目文件） | high |
| `attachment_entity_missing` | 附件指向的业务对象不存在（按 9 类 entity_type 逐表检查） | high |
| `file_status_invalid` | status 非法或 deleted_at/status 矛盾 | high |
| `gc_job_referenced_not_protected` | GC job 处于可执行状态但文件仍有活动引用 | high |
| `physical_file_missing` | active 文件物理对象缺失 | critical |
| `deleted_file_bytes_present` | 已删文件物理对象仍在（待 GC） | info |
| `sha256_mismatch` | 物理内容大小/SHA-256 与元数据不符 | critical |
| `physical_orphan_object` | 物理对象无 DB 行 | high |

## 2. 本轮执行结果（测试库 `xiangmu_test`，migrated to `0016_v080_document_lifecycle`）

命令：

```bash
cd backend
MIGRATION_DATABASE_URL=postgresql+psycopg://postgres:xmdevpw@localhost:55432/xiangmu_test \
STORAGE_DIR=/tmp/opencode/xiangmu-test-storage \
.venv/bin/python scripts/scan_document_integrity.py --json \
  --output ../docs/releases/v0.8.0/data_integrity_scan.json
```

结果：`findings=[]`, `total=0`, exit 0（原始 JSON 见 `data_integrity_scan.json`）。

> 本环境为开发/测试环境，不存在生产数据库；发布前应在目标环境的备份副本上直接运行同一脚本并留存 JSON 报告。脚本只读，不修改任何数据。

## 3. 历史数据兼容性评估（迁移 0016）

| 变化 | 对历史数据影响 | 处理 |
| --- | --- | --- |
| `file_objects.status` 新增（默认 `active`） | 既有行回填：`deleted_at IS NOT NULL → 'deleted'`，其余 `'active'` | 迁移内 `UPDATE`，不删除、不改其他列 |
| `file_objects.deleted_by/deleted_reason` 可空 | 无影响 | 历史行 NULL |
| 复合外键 `fk_file_objects_project_tenant` | 既有 `project_id` 必须指向同租户项目（既有数据由应用写入，已满足；若存在异常将导致迁移失败，需先运行扫描） | 迁移前用 `scan_document_integrity.py` 与既有 `scan_data_integrity.py` 检查 |
| `entity_attachments` CHECK 放宽至 9 类 + 删除旧 5 类约束 | 既有 5 类附件行不受影响；此前因旧约束无法写入调试/验收类型 | 0016 删除残留旧约束 `ck_entity_attachments_entity_attachments_entity_type_valid` |
| `file_gc_jobs.protected_at/protected_reason` 可空 | 无影响 | 历史行 NULL |
| 索引 `ix_entity_attachments_file_active`、`ix_file_objects_tenant_status` | 无数据变化（CREATE INDEX，非 CONCURRENTLY：当前表规模小；大表部署前请评估锁表风险并改为 CONCURRENTLY） | 文档记录 |

**未清理任何未知历史数据**。扫描发现的历史异常数据给出处置建议而非自动修改：
`attachment_file_deleted` → 人工确认后通过附件解除接口处理；`attachment_cross_project`/`cross_tenant` → 需人工审计并修复数据。

## 4. 遗留观察

- 迁移 0014 的旧约束残留说明历史发布未在真实 DB 上验证"约束仅放宽不收紧"；本版已通过升级演练测试（`tests/db/test_v080_document_lifecycle_db.py`）验证 0015→0016 升级与降级。
- `file_objects` 无 `updated_at`，对账/GC 的修改时间依赖审计记录；未擅自新增列。
