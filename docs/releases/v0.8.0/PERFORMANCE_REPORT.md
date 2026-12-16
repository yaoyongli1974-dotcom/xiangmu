# v0.8.0 性能回归报告（PERFORMANCE_REPORT）

- 脚本：`backend/scripts/perf_v080.py`（真实 PostgreSQL + FastAPI `TestClient`，含中间件/权限依赖/RLS 会话）
- 数据规模：2,000 个文件（1/4 为公共文件）+ 1,000 条施工任务证据附件（同一任务）
- 方法：每个端点 3 次预热 + 20 次采样；SQLAlchemy `before_cursor_execute` 统计 SQL 数；原始数据见 `perf_raw.json`

## 结果

| 路径 | p50 ms | p95 ms | p99 ms | SQL 数（min/max） |
| --- | --- | --- | --- | --- |
| `GET /documents`（无 project_id，范围过滤 + reference_count 批量聚合） | 33.08 | 37.17 | 38.76 | 10 / 10 |
| `GET /documents?project_id=...` | 41.50 | 47.45 | 47.68 | 11 / 11 |
| `GET /projects/{id}/attachments`（1000 条） | 45.62 | 257.24 | 334.04 | 10 / 10 |
| `GET /gc/report` | 20.73 | 26.68 | 27.64 | 8 / 8 |
| `reconcile_storage(repair=False)` 全量扫描（2000 文件 + 物理 SHA-256 流式校验） | 249.1 ms（单次） | — | — | — |

## 说明

- 文档列表无 N+1：引用计数用一次 `GROUP BY` 批量查询；授权范围用单条 SQL 条件（`accessible_project_ids`）并入 WHERE，与 `total` 同口径。
- 附件列表为复合 join + `file_status/file_accessible` 计算，不做逐行查询。
- 对账按 `batch_size`（默认 200）分页扫描；SHA-256 流式分块读取，不整文件进内存。
- GC 逐 job 独立事务持有行锁，批次内不再长事务持锁。
- 未做并发压测与生产百万级数据基准（与 v0.7.0 口径一致）。
