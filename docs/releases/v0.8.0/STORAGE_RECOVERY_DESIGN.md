# 存储异常恢复与对账设计（STORAGE_RECOVERY_DESIGN）

## 1. 已实现 / 已定义 / 未实现

| 项 | 状态 |
| --- | --- |
| `LocalStorage`（本地文件系统，临时文件 + `fsync` + 原子 `os.replace`） | **IMPLEMENTED** |
| `StorageBackend` Protocol（`put/get/delete/exists`） | **已定义**（接口，供未来适配） |
| S3 / MinIO 适配器 | **未实现**（本版不引入） |
| 病毒扫描 / ClamAV 扩展点 | **未实现** |
| 完整文件版本管理 | **未实现**（沿用现状：无版本表） |
| 上传内容 Magic 校验 / MIME-扩展名一致性 | **IMPLEMENTED**（`documents/content_check.py`） |
| SHA-256 内容完整性标识 | **IMPLEMENTED**（上传计算、下载响应头 `X-Content-SHA256`、对账复核） |
| 数据库↔物理存储对账扫描与修复 | **IMPLEMENTED**（`documents/reconcile.py` + `POST /gc/reconcile`） |
| 上传失败清理 / 孤儿临时文件清理 | **IMPLEMENTED**（commit 失败删除已写对象 + `.tmp` 扫描清理） |

## 2. 上传可靠性流程

```
客户端 → POST /documents
  1. 服务端权限校验（项目/公共）
  2. SpooledTemporaryFile 流式读取（上限 UPLOAD_MAX_BYTES，超限 413，空文件 422）
  3. 计算 SHA-256 + 收集文件头 64KB 前缀
  4. validate_upload：MIME ∈ 白名单 ∧ 扩展名与 MIME 一致 ∧ Magic/内容特征一致（OOXML 检查 zip 入口与宏）
  5. 服务端生成存储键 {tenant_id}/{YYYY}/{MM}/{uuid4hex}{ext}（文件名不参与路径）
  6. LocalStorage.put：写入 .tmp/<uuid>.part → fsync → os.replace 到正式键（同文件系统原子切换）
  7. 写入 FileObject(status='active') + 审计 document.upload → commit
  8. commit 失败：rollback + storage.delete(key)（失败留待对账），返回 500
```

- 文件名仅作 `original_name` 显示元数据；`normalize_filename` 去除路径段与控制字符。
- 上传中断/进程崩溃在步骤 6–7 之间：物理对象存在、DB 无行 → 对账识别为 `db_missing_physical_orphan`；默认只报告，修复模式且 `allow_orphan_delete=true` 时删除租户前缀内的孤立对象。
- 上传完成后可回读校验：下载响应带 SHA-256；对账计算物理大小/SHA-256 与元数据比对（`sha256_mismatch` → 标记 `failed`，禁止下载）。

## 3. 物理对象对账（`reconcile_storage` / `POST /gc/reconcile`）

| 发现代码 | 严重度 | 含义 | 默认（只读） | 修复模式 |
| --- | --- | --- | --- | --- |
| `file_active_missing_bytes` | high | DB active 文件物理缺失 | 报告 | 标记 `status='failed'` |
| `sha256_mismatch` | high | 物理内容大小/哈希与元数据不符 | 报告 | 标记 `status='failed'` |
| `file_deleted_bytes_present` | info | 逻辑已删但物理仍在 | 报告 | 不改（交 GC） |
| `db_missing_physical_orphan` | high | 物理键无 DB 行（仅当前租户前缀） | 报告 | 仅 `allow_orphan_delete=true` 删除 |
| `attachment_on_deleted_file` | high | 活动附件指向已删文件 | 报告 | 不改（人工处理） |
| `file_pending_uncommitted` | info | 状态 pending（异常遗留） | 报告 | 不改 |
| `stale_tmp_part` | info | `.tmp` 残留分片 | 报告 | 清理超期分片 |
| `storage_backend_unsupported` | info | 非 local 后端行 | 报告 | 不改 |

- 分批：`batch_size`（1..1000，默认 200）按 `FileObject.id` 分页扫描；存储侧遍历只处理当前租户键前缀，**不触碰其他租户物理对象**。
- 幂等：重复运行结果一致；修复后再扫描仅剩无害项。
- 每次运行写 `storage.reconcile` 审计（scanned/ counts / repaired_count / duration_ms，不含文件内容或令牌）。
- 默认只读；`repair=false`。路由要求 `gc.admin`。

## 4. GC 与物理删除一致性（配合 FILE_LIFECYCLE_DESIGN）

- GC 仅处理 `deleted_at IS NOT NULL AND deleted_at <= cutoff` 的对象，且 `_active_link_exists` 必须为假；有引用则**不删除**并将 job 置为 `protected`（带 `protected_at/protected_reason`）。
- `execute` 逐 job 独立事务：`FileGcJob FOR UPDATE` → `FileObject FOR UPDATE` → 重新检查引用/状态 → 物理删除 → 提交。中断时未提交 job 的 lease 过期可被重新认领。
- 幂等：物理对象已缺失视为成功（结果 `detail='missing'`，计入 `missing`）。
- 重试：`OSError` 等瞬时错误退避（指数 + jitter）至 `MAX_ATTEMPTS`（5）后 `failed_terminal`；权限/路径错误终态。
- 并发：`claim` 使用 `FOR UPDATE SKIP LOCKED`；多个 worker 不会重复处理同一 job（测试覆盖）。
- 可观测性：`execute` 返回统计并在 `GET /gc/runs` 查询最近运行记录（扫描/认领/删除/保护/缺失/重试/耗时/worker）。

## 5. 恢复场景与测试映射

| 场景 | 处理 | 测试 |
| --- | --- | --- |
| 物理写入成功、DB 提交失败 | 删除已写对象；失败由对账识别 | `test_reconcile_detects_orphan_missing_and_sha_mismatch`（orphan 路径）、`test_file_access` |
| 物理文件丢失 | 下载 404；对账 `file_active_missing_bytes`；修复置 failed | `test_reconcile_detects...` |
| 物理文件损坏 | 对账 `sha256_mismatch`；修复置 failed；下载拒绝 | 同上 |
| 物理删除失败（I/O） | GC 重试，成功后删除 | `test_gc_failure_retry_on_permission_error_then_terminal` |
| 物理对象已缺失时 GC 再处理 | 幂等成功 | `test_gc_idempotent_when_physical_object_missing` |
| GC 并发 / 崩溃恢复 | lease 过期回收 + SKIP LOCKED | `test_gc_concurrent_workers_do_not_double_process`、既有 `test_gc_lease_expiry_recovery...` |
| 对账中断后再次执行 | 幂等只读/修复 | `test_reconcile...`（重复扫描） |

## 6. 部署配置

- `STORAGE_DIR`：本地存储根目录，必须与 API 进程同主机/同文件系统（保证 `.tmp` → 正式键的原子 rename），独立磁盘挂载并纳入备份；对 API 运行账号可读写、`.tmp` 可写。
- `UPLOAD_MAX_BYTES`：应用层单文件上限（默认 10MB），Nginx `client_max_body_size` 应 ≥ 该值并一致。
- 生产部署需对 `STORAGE_DIR` 做快照/异地备份；恢复时先恢复物理对象再校验（运行 `POST /gc/reconcile` 只读模式确认）。
- 未来接入 S3/MinIO：实现 `StorageBackend` Protocol 并新增 `storage_backend` 值；本版不做。
