# v0.11.0 性能验收报告 (PERFORMANCE_REPORT)

> 本轮本地实际执行，真实 PostgreSQL 17（`xm-pg-v011` 127.0.0.1:55432），运行角色 `app_runtime`（受 RLS 约束），数据通过真实表结构写入（不是空库/内存 mock）。
> 执行命令：`cd backend && source .venv/bin/activate && TEST_PG_PORT=55432 TEST_PG_ADMIN_PASSWORD=xmdevpw TEST_REDIS_URL=redis://localhost:56379/15 pytest -q -s tests/perf/test_v011_performance.py`
> 结果：`6 passed in 15.82s`（全量 pytest 中亦随 `tests/perf` 一起运行，426 passed）。

## 1. 数据规模（`tests/perf/test_v011_performance.py::perf_data`）

| 实体 | 规模 |
|------|------|
| 租户 A | 100 个项目（各含生效预算版本与 1 条预算明细） |
| 租户 B | 500 个项目（同上） |
| 重型项目（租户 A 第 1 个） | 10,000 条 `cost_entries`（跨 90 天，分布于 300 个 WBS 叶节点）；1,000 条 `cost_commitments`（active，各 100 承诺/50 已履约）；500 条 `accounts_payable` + 500 条 `payable_items`（到期日 -30~+89 天）；WBS 3 层 300 节点（10 根 × 10 子 × 2 叶 + 100 子叶） |

种子在模块 fixture 中一次写入；测试通过运行时连接绑定 `app.tenant_id` 后调用 `workbench/metrics.py` 服务（与 HTTP 路由同一代码路径）。每项 3 次预热 + 15 次（企业汇总 8 次）采样，报告 median 与 P95。

## 2. 结果（本轮实际）

| 场景 | 目标 | 实测 median | 实测 P95 | 结论 |
|------|------|-------------|----------|------|
| 项目经营指标 `get_project_business_metrics`（1 万成本明细 + 1 千承诺 + 500 应付） | ≤500ms | 135.2ms | **255.0ms** | 通过 |
| 企业汇总 `get_enterprise_business_metrics`（100 项目） | ≤1000ms | 30.6ms | **34.4ms** | 通过 |
| 企业汇总 `get_enterprise_business_metrics`（500 项目） | ≤1000ms | 60.0ms | **175.7ms** | 通过 |
| 项目成本偏差 `cost-variance`（category，1 万明细） | ≤500ms | 129.9ms | **253.6ms** | 通过 |
| 项目成本趋势 `cost-trend`（月度，1 万明细） | ≤500ms | 8.4ms | **11.4ms** | 通过 |
| 90 天资金预测 `get_project_cash_forecast`（500 应付 + 1 千承诺） | ≤1000ms | 13.0ms | **15.3ms** | 通过 |
| WBS 成本汇总 `get_project_wbs_costs`（300 节点 + 1 万明细） | 无 N+1、合理时限（测试阈值 ≤2000ms） | 139.6ms | **254.7ms** | 通过 |
| 预警批量评估（重型项目两次评估） | 无重复实例、合理时限 | 两次合计 901.8ms（首次触发 2 条：EAC_OVER_BUDGET、OVERDUE_PAYABLE；第二次 triggered=0，活跃指纹重复数=0） | — | 通过 |

> 说明：项目指标中位数 135ms/偏差 253ms 主要来自单项目 1 万行 `cost_entries` 的 Python 侧聚合（`cost/quadrants.py` 现有实现按行加载后在 Python 汇总，复用 v0.10 逻辑）。仍在目标内；若未来单项目明细继续增长，可将 `quadrants._actual_by_dimension` 改为 SQL GROUP BY（记录于下方优化建议）。

## 3. 架构与性能要点

- 企业级汇总 `metrics.py` 使用批量 SQL `GROUP BY project_id`（预算/承诺/实际/待审批/应付/合同），**不逐项目调用完整四区**，无 N+1；500 项目 P95 175.7ms。
- 企业项目范围只做一次 `accessible_project_ids` 查询 + 项目列表查询。
- WBS 成本汇总：一次 `four_quadrants(group_by='wbs')` + 一次 WBSNode/Quantity 批量查询 + 内存树聚合（3 层 300 节点 P95 254.7ms，无逐节点查询）。
- 成本趋势：单条 SQL 按 `to_char(occurred_at, 'YYYY-MM'/'IYYY-"W"IW')` 分组。
- 资金预测：应付项一次查询、已批准按 payable_item_id 聚合一次、承诺按 source_domain 聚合一次；无循环查询。
- 预警评估：`resolve_rules` 1 次、指标复用 1 次、信号计算若干聚合、插入使用 `ON CONFLICT DO NOTHING`（依赖部分唯一索引），重复评估仅 UPDATE 计数。
- 索引：`cost_entries(tenant_id, project_id, cost_category_id, occurred_at)` 已有；`business_alert_instances(tenant_id, project_id, status)`、`(project_id, rule_code)`、活跃指纹部分唯一索引；`accounts_payable(tenant_id, project_id, due_date, status)` 已有。
- 无新增缓存层（无跨租户缓存风险）；所有查询在请求事务内，读一致性由单事务保证。

## 4. 优化建议（非阻断）

1. `cost/quadrants.py::_actual_by_dimension` / `_commitment_totals` 仍为按行加载（v0.10 既有实现，1 万行约 130ms）；可改为 SQL GROUP BY 降低内存与耗时。
2. 企业 500 项目以上的 `cost-ranking`/`risk-ranking` 复用 `get_enterprise_business_metrics`（当前 P95 176ms），项目数上万时可考虑数据库侧排序分页。
3. 预警评估目前逐项目调用；`evaluate_tenant_projects` 可在后台批量，性能测试显示单项目 <1s（首次含 6 条规则计算）。

## 5. 未执行项

- 未在 GitHub Actions 环境运行性能测试（属本地验收，数据依赖测试容器）。
- 未做并发压测（多线程 HTTP 压测由 `scripts/perf/v0*.sh` 针对 compose 栈；本轮未新增 v0.11 压测脚本，E2E 验证了真实栈功能）。
