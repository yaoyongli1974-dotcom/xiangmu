# v0.10.0 最终验收报告

- 版本：v0.10.0（未打 Tag、未发布 Release；等待 CI/浏览器 E2E 与发布确认）
- 基线：`main @ b833dff`（v0.9.1）
- 分支：`feature/v0.10.0-enterprise-cost`
- 验收日期：2026-12-18

## 1. P0 检查（任务书 §24）

| P0 项 | 结论 | 证据 |
| --- | --- | --- |
| 租户隔离无漏洞 | 通过 | 56 张新表 RLS+FORCE+租户不可变触发器；`test_v010_rls_runtime_evidence.py`（app_runtime 无上下文 0 行、跨租户写拒、连接池复位）；`test_v010_flows.py` 跨租户 404 |
| 项目级财务权限无越权 | 通过 | `test_v010_rbac.py`（跨项目 403/404、pay/manage 分离、自审 409）；`test_v091_rbac_matrix.py` 回归 |
| 预算版本数据可靠 | 通过 | 预算部分唯一索引单一生效版本；调整生成新版本并 supersede；版本对比；`test_budget_lifecycle_and_single_effective_version` |
| 采购订单与验收一致 | 通过 | 订单行锁+剩余量校验+`received+cancelled<=quantity`；流程与并发验收测试 |
| 材料库存流水与余额一致 | 通过 | 流水为真源、余额同事务更新、移动加权；`test_concurrent_stock_issue_cannot_overdraw`；对账 `STOCK_LEDGER` |
| 库存未经授权不得为负 | 通过 | CHECK `quantity_on_hand >= 0` + 行锁；并发 5×30 对 100 仅 3 成功余额 10 |
| 分包工程量/结算不能重复 | 通过 | 确认数量/结算数量校验 + `UNIQUE(tenant,measurement_item_id)`；流程测试重复结算 409 |
| 劳务工作量/结算不能重复 | 通过 | 确认数量/结算来源唯一约束 `UNIQUE(tenant,source_kind,source_id)`；流程测试 409 |
| 应付款与支付一致 | 通过 | 支付/冲销事务维护应付明细/头已付；对账 `PAYABLE_PAYMENT`；并发支付测试 |
| 重复支付不重复扣款 | 通过 | 批准额/未付校验 + 行锁 + 幂等键唯一；并发支付 2/4 成功、幂等同单 |
| 四区口径无混用 | 通过 | `quadrants.py` 独立口径；场景 A 数值断言（预算/承诺/履约/实际/已付/未付）；入库不计实际、领用计实际 |
| 同一业务事实不重复归集 | 通过 | `cost_commitments`/`cost_entries`/`material_stock_transactions` 来源唯一键；同金额幂等返回、异金额 409 |
| RLS 运行时验证 | 通过 | `RLS_RUNTIME_EVIDENCE.md`（4 项测试通过，真实 SQL 输出） |
| 审计和历史完整 | 通过 | 全部写操作同事务 `record_audit`；追加历史表仅 SELECT/INSERT；`cost_commitment_history`、变更快照、对账 run/issues |
| 数据库迁移可安全执行 | 通过 | 空库/旧版演练测试；0019/0020 纯新增；head 0020 |
| 备份恢复验证 | 通过 | `pg_dump -F c` 735KB → `pg_restore` → 113 表/111 权限/head 0020 |
| 关键业务 E2E | 通过 | Compose 真实栈 `bash scripts/e2e/run.sh` → 24 passed（含 `v010-cost-loops.spec.ts` 2 passed + `v010-pages.spec.ts`） |
| 无已确认 P0 | 通过 | 本轮最终验收 P0 全部 PASS，见 `RELEASE_CANDIDATE_EVIDENCE.md` |

## 2. P1 检查
| P1 项 | 结论 |
| --- | --- |
| 核心并发流程死锁 | 已修复 v0.9.1 合同锁顺序（阶段 0）+ 新域锁顺序；`test_v010_lock_order.py`、并发测试无死锁 |
| 关键状态机可绕过 | 服务端动作端点校验，无状态 PATCH；非法转换 409 |
| 金额精度错误 | Decimal `NUMERIC(18,2/4/6)` 服务端量化与重算；前端字符串展示 |
| 预算与实际成本无法对账 | 对账 10 项；场景对账 `issue_count=0` |
| 采购/分包/劳务/付款无法追溯 | 来源域/来源 ID/来源行/版本强类型字段 + 详情/对账定位 |
| 统计与明细不一致 | 四区分组聚合与明细分页同源；场景断言一致 |
| 关键 API 缺乏权限校验 | 全部新路由依赖 `project_data_access`/`operation_access`/`project_access_by_row` + 服务层权限 |
| 页面使用 Mock 数据 | 新页面均调用真实 API 客户端（`api/v010.ts`）；单测 mock 仅用于组件测试 |
| 迁移损坏历史数据 | 纯新增，不修改旧表；旧数据演练测试通过 |
| 严重性能退化 | 四区 P95 117ms、明细 P50 6ms（基准规模） |
| 关键操作无审计 | 全部写操作审计 |

P1 未关闭项：无（E2E compose 执行与 CI 为发布流程门禁，而非代码缺陷）。

## 3. P2（后续版本规划）
- 复杂供应商评分/招投标/电子询价；
- 多仓库复杂调拨、完整盘点审批（当前为最小库存调整）；
- 批次/序列号、辅助单位换算；
- 工资/薪酬/个税/社保/代发；
- 银行直连、会计凭证/总账、税务发票核验；
- 跨项目合并付款申请/资金池；
- 批次/序列号、复杂经营预测、BI、完整 ERP 集成；
- `payables.summary.applied_amount` 命名统一、部分批准付款申请行级审批；
- 材料退货/分包与劳务变更/材料调整/劳务计量单的独立前端页面完善。

## 4. 本轮发布前最终验收更新（提交 92f1bc8）
- 远程 CI：run #50205306669，13/13 jobs success（https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/50205306669）。
- Compose 真实栈：`bash scripts/e2e/run.sh` → 24 passed；4 容器 healthy；迁移 head 0020；容器重启数据保持。
- 独立 SQL 对账（直接 PostgreSQL）：`scripts/v010_reconciliation_check.py` → 场景 A 项目 budget=120000/commitment=100000/actual=25000/paid=20000/unpaid=50000/stock=45000/open_commitment=30000/anomalies=0。
- 发布基线 SHA = `2b163034ba21151dce70d96efb487b5a0f08bc67`；CI #50210769389 success（https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/50210769389）；`origin/main` = `b833dff` 未变；工作区干净；未创建 Tag/Release。

## 5. 判定
**PASS**：P0 全部通过、无 P1 遗留；具备合并 main、创建 v0.10.0 Tag 与 GitHub Release 的条件（等待项目负责人最终确认，本轮不自动执行合并/Tag/Release）。
