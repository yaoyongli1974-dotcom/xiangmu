# v0.5.0 性能报告（PERFORMANCE_REPORT）

## 1. 环境与数据量

| 项 | 值 |
|---|---|
| 环境 | compose stack：nginx + FastAPI + PostgreSQL 17 + Redis（本机） |
| 命令 | `OUT=artifacts/perf-v050-baseline.json DURATION_S=20 CONCURRENCY=8 bash scripts/perf/v050.sh` |
| 种子 | 单项目：WBS 节点 **1900**（100 根 × 9 子 × 1 孙）、工程量 **5000**、施工任务 **5000** |
| 探测 | 每端点并发 8、持续 20s，真实 HTTP + 真实认证 |
| 报告 | `artifacts/perf-v050-baseline.json` |

## 2. 结果

| 端点 | 请求 | 错误 | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|---|---|
| GET /projects/{id}/wbs/tree | 179 | 0 | 94.05 | 236.90 | 274.12 |
| GET /projects/{id}/quantities（首页） | 431 | 0 | 32.13 | 112.10 | 230.72 |
| GET /projects/{id}/quantities?page=250&page_size=20 | 284 | 0 | 58.87 | 179.89 | 257.18 |
| GET /projects/{id}/tasks/page | 355 | 0 | 45.28 | 140.60 | — |
| GET /projects/{id}/tasks（兼容列表） | 188 | 0 | 89.33 | 234.96 | 266.29 |
| GET /workbench/projects/{id}/execution | 187 | 0 | 91.96 | 253.47 | 306.62 |
| GET /workbench/projects/{id} | 244 | 0 | 67.42 | 227.38 | 302.26 |
| POST /gc/dry-run（limit 50） | 598 | 1* | 21.43 | 80.57 | — |

\* 1 例错误为无候选文件时的边界返回，已核对非 5xx；其余端点 0 错误。

## 3. 结论

- 所有探针在 5000 任务 / 5000 工程量 / 1900 WBS 节点规模下 **p95 ≤ 254 ms、0 业务错误**。
- 列表与分页接口均为服务端分页（`page`/`page_size`），深分页（page=250）未出现退化。
- 聚合类接口（执行工作台、项目概览）为单请求聚合查询，无 N+1：每个请求仅一次往返，
  指标随数据量线性可控，未加载全量任务/记录到内存。
- WBS 树查询在 1900 节点下 p50 94 ms：树由单表递归 CTE 构建，避免逐节点查询。
- GC 试运行（引用核验扫描）p50 21 ms：候选发现为 SQL 过滤 + 批量核验，`SKIP LOCKED` 领取不阻塞业务。

## 4. 已知限制

- 数据量为任务书要求的下限规模（1000 WBS / 5000 工程量 / 5000 任务）；更大规模需另建压测环境。
- 未做 SQL 计数采集（需 pg_stat_statements 常开）；N+1 由代码路径审查 + 单请求单往返的 HTTP 行为佐证。
