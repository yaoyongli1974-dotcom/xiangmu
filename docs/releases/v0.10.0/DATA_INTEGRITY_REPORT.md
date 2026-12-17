# v0.10.0 数据完整性报告

## 1. 租户/项目隔离
- 全部新表带 `tenant_id`、RLS `FORCE`、租户不可变触发器；项目级表复合外键 `(project_id, tenant_id)`；服务层 `ensure_project` 同租户校验 + `project_data_access`/`operate_access` 项目授权。
- 测试：`test_v010_flows.py::test_cross_tenant_and_permission_isolation`（租户 B 读租户 A 项目预算 404、往来方列表为空）；`test_v010_rls_runtime_evidence.py`（55 张表无上下文 0 行、跨租户写拒绝）；`test_v010_rbac.py`（项目 A 财务角色无法读项目 B 数据）。

## 2. 金额/数量精度
- 金额 `NUMERIC(18,2)`、数量 `NUMERIC(18,4)`、单价 `NUMERIC(18,4)`、平均成本 `NUMERIC(18,6)`；服务端统一 `Decimal` + `ROUND_HALF_UP` 量化（`q2/q4/q6`）；API 返回字符串（Pydantic Decimal 序列化为字符串）；前端不做浮点运算（四区页面直接展示字符串）。
- 行金额由服务端按 `qty * price` 计算；总计服务端汇总，不信任前端合计。

## 3. 防重复与幂等
| 场景 | 机制 | 测试 |
| --- | --- | --- |
| 重复采购验收（超剩余量） | 订单行锁 + `received + cancelled <= quantity` CHECK + 剩余量校验 | `test_purchase_material_cost_closed_loop`（409）、`test_concurrent_receipts_cannot_over_receive`（3 并发仅 1 成功） |
| 重复验收幂等键 | `purchase_receipts UNIQUE(tenant,idempotency_key)` + 指纹 | 流程测试同 key 返回同一验收单 |
| 重复入库 | `material_receipts UNIQUE(tenant,purchase_receipt_item_id)` | 采购验收同事务唯一入库 |
| 重复成本归集 | `cost_entries UNIQUE(tenant,source_domain,source_id,source_line_id,entry_type)`，同金额幂等返回、异金额 409 | `ledger.post_actual` 实现 |
| 重复承诺 | `cost_commitments` 来源唯一键 | 审批重复执行幂等 |
| 重复分包结算 | `subcontract_settlement_items UNIQUE(tenant,measurement_item_id)` + 合同行锁 + 服务校验 | 流程测试重复结算 409 |
| 重复劳务结算 | `labor_settlement_items UNIQUE(tenant,source_kind,source_id)` | 流程测试重复结算 409 |
| 超申请占用 | 服务层占用汇总 + 应付明细行锁 | 流程测试竞争申请 409 |
| 并发支付超付 | 应付→应付明细→申请→支付行锁 + 批准额/未付校验 | `test_concurrent_payment_and_duplicate_idempotency`（4 并发 2 成功，已付 4000） |
| 重复支付幂等键 | `supplier_payments UNIQUE(tenant,idempotency_key)` + 指纹 | 同 key 两次 201 且同 ID |
| 库存超发/负库存 | 余额行锁 + CHECK `quantity_on_hand >= 0` | `test_concurrent_stock_issue_cannot_overdraw`（5 并发 3 成功，余额 10，价值 100，成本 900） |
| 冲销保留原记录 | `payment_reversals`/`payment_reversal_items` 追加反向行，原支付 `amount` 不变，`reversed_amount` 累加 | 流程测试冲销后原支付金额 30000、净支付 20000 |
| 冲销超限 | `reversed_amount <= amount` CHECK + 服务累计校验 | over_reversal 409 |

## 4. 实际成本口径完整性
- 采购验收入库→库存余额/流水（`purchase_receipt`），不写 `cost_entries`；
- 项目领用→`cost_entries`（`material_issue`）；退库→`reverse_actual`（反向 `cost_entries`），原领用成本记录保留；
- 分包/劳务结算确认→`cost_entries`（`subcontract_settlement`/`labor_settlement`），计量确认不写实际成本；
- 旧手工 `project_cost_records` 仅 `confirmed` 计入，v0.10 写路径不触碰旧表；
- 验证：流程测试 `actual_amount = 30000 - 5000 = 25000`；分包 30000 + 劳务 8000 = 38000；对账 `ISSUE_COST`/`LEGACY_COST_OVERLAP` 无差异。

## 5. 迁移与历史
- 旧迁移未改；历史迁移演练测试全通过；`project_cost_records`、`contracts`、`payment_receipts` 未被修改或回填。
- 追加历史表/流水表权限仅 `SELECT, INSERT`（DB 层拒绝 UPDATE/DELETE/TRUNCATE 由 `test_v010_rls_runtime_evidence.py` 验证）。
