# v0.10.0 性能基准报告

基准环境：本地 PostgreSQL 17 容器（`xm-pg-v091` :55440），`app_runtime` 连接，单进程脚本 `/tmp/perf_v010.py`（不入库）。
数据集：1 租户；20 个项目；**100,000 条 `cost_entries`**；**10,000 条 `account_payable`/`payable_item`**；**10,000 条 `material_stock_transactions`**；20 个项目预算（各 1 版本 1 行）；索引/约束按迁移 `0019/0020`。

## 1. 四区汇总（`four_quadrants` 项目 0，50 次）
| 指标 | 值 |
| --- | --- |
| P50 | 58.4 ms |
| P95 | 117.4 ms |
| P99 | 123.5 ms |
| Max | 216.0 ms |
| 单次查询数（`group_by=category`） | 17 条 SQL（无 N+1：每域 1 次聚合，科目/WBS 名称映射 2 次） |
| 数据库死锁计数（pg_stat_database） | 0 |

## 2. 明细分页（`quadrant=actual` 项目 0，20 次，page_size 20）
| 指标 | 值 |
| --- | --- |
| P50 | 5.6 ms |
| P95 | 6.3 ms |
| 总数 | 5,000 行（项目 0） |

## 3. 索引与扫描
- `cost_entries` 复合索引 `ix_cost_entries_project_category (tenant_id, project_id, cost_category_id, occurred_at)`，以及项目/租户/来源唯一索引；四区实际成本按 `(tenant_id, project_id)` 过滤聚合 5,000 行/项目（10 万/20 项目）。
- `accounts_payable` 索引 `ix_accounts_payable_aging (tenant_id, project_id, due_date, status)`。
- `material_stock_transactions` 项目/来源唯一约束及余额唯一 `(tenant_id, warehouse_id, material_id)`。
- 汇总查询无无界明细全表扫描（所有按 tenant+project 约束）；列表全部 offset/limit 分页。

## 4. 结论
在任务书基准规模下，四区汇总 P95 < 120 ms、明细 P50 < 6 ms、单请求 17 条 SQL、并发测试无死锁；未为通过测试降低任何一致性约束（唯一/CHECK/RLS/行锁全部生效）。未引入物化缓存/投影表；如后续数据量扩大，可基于 `cost_entries` 增加可重建投影（`MIGRATION_PLAN` 已预留）。
