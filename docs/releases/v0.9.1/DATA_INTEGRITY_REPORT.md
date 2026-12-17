# v0.9.1 数据完整性报告（DATA INTEGRITY REPORT）

- 基线：v0.9.0（`02ae532`），迁移 `0017_v090_business`
- 本版迁移：`0018_v091_receipt_fingerprint`
- 目标：确认合同金额、付款计划、有效收款、确认成本与工作台汇总之间的口径一致，并给出可复现证据。

## 1. 权威口径

| 指标 | 口径 | 实现 |
| --- | --- | --- |
| 合同原始金额 | `contracts.original_amount`，仅 draft 可修改 | `update_contract` 状态校验 |
| 当前合同金额 | `contracts.current_amount = original_amount + Σ(已审批变更 amount_delta)` | 变更审批同事务更新 + `ContractVersion` 快照 |
| 合同变更累计 | `current_amount - original_amount` | 工作台派生 |
| 付款计划合计 | Σ 非 cancelled 计划的 `planned_amount` ≤ `current_amount` | 创建/修改/变更审批三处校验 |
| 累计有效收款 | Σ `payment_receipts.status='active'` 的 `received_amount` | `_active_receipt_total`，冲销行不计入 |
| 待收款 | `current_amount - 累计有效收款` | 合同/收款汇总与工作台 |
| 已冲销金额 | Σ `status='reversed'` 的 `received_amount` | 独立保留，不进入有效口径 |
| 累计确认成本 | Σ `project_cost_records.status='confirmed'` 的 `amount` | 项目成本汇总与企业工作台 |
| 未确认成本 | Σ `status IN ('draft','submitted')` | 与确认成本分列 |
| 已冲销成本 | Σ `status='reversed'` | 独立列示 |
| 登记口径毛利 | `current_amount - 累计确认成本` | 明确标注不等同财务会计利润 |

业务语义边界（未变）：

- 收款是现金流入，不是收入确认；成本登记不等于已付款；付款计划不是已支付金额；
- 被冲销记录不计入任何有效金额，但保留原始行、操作人、时间与原因；
- 多币种字段已存在，本版全部金额按单据币种（默认 CNY）存储与展示，不做跨币种折算。

## 2. 状态机与不可变性

```text
合同:      draft → submitted → active → (expired | cancelled)
                 └→ rejected
变更:      draft → submitted → approved | rejected
                 └→ cancelled
付款计划:  pending / partially_received / received / overdue  （按剩余金额与计划日期派生）
           cancelled（仅无有效收款时允许）
收款:      active → reversed   （不物理删除）
成本:      draft → submitted → confirmed → reversed
                         └→ draft 可通过 draft 编辑，submitted/confirmed 不可编辑
```

- 已确认成本修改必须走冲销（生成 `cost_record_history` 追加快照与审计），不得覆盖原金额。
- 合同生效、变更审批、成本确认/冲销均写 `audit_events`，且与业务状态更新同一事务。
- `contract_versions`、`cost_record_history` 为 append-only：运行时角色仅有 `SELECT/INSERT`，已验证 UPDATE/DELETE/TRUNCATE 被拒绝。

## 3. 本版加固点与证据

| 加固点 | 之前行为 | 现在行为 | 测试 |
| --- | --- | --- | --- |
| 变更提交阶段负向金额 | 仅创建/编辑校验，提交信任草稿值 | 提交时锁合同并重算 `current + delta`，<0 返回 422 `negative_proposed_amount` | `test_submit_change_recomputes_proposed_and_rejects_negative` |
| 变更审批与有效收款 | 仅校验计划合计 ≤ 新金额 | 追加“有效收款 ≤ 新金额”校验，409 `change_below_received` | `test_approve_change_below_received_receipts_is_rejected` |
| 变更更新/提交并发 | 读取合同未加锁 | `with_for_update()`，与审批/收款共用合同行串行化 | 同上 + `test_approve_change_reducing_below_planned_total_still_rejected` |
| 收款冲销后待收 | 逻辑正确但无回归断言 | 冲销后 `received=0`、`outstanding=current`、计划剩余恢复，原记录保留 | `test_receipt_reversal_restores_outstanding_and_plan_remaining` |
| 收款幂等不同请求 | 同 Key 直接返回旧记录（金额可能不同） | 指纹不一致返回 409，不改变任何金额 | `test_v091_idempotency.py::test_same_key_different_amount_conflicts` 等 |

## 4. 并发与事务证据（真实 PostgreSQL）

| 场景 | 机制 | 结果 |
| --- | --- | --- |
| 同一变更并发审批 | 合同行锁 + 状态机 | 仅一个 200，另一个 409；版本仅追加一次 |
| 并发收款不超过合同金额 | 合同行锁 + 累计校验 | 合计不超过合同金额，超额请求 409 |
| 同 Key 并发相同请求 | 唯一约束 `uq_payment_receipts_idem` + 冲突后重读 | 三个并发请求返回同一 id，仅 1 行 |
| 同 Key 并发不同请求 | 同上 + 指纹比较 | 一个 201，其余 409 `idempotency_key_conflict` |
| 事务中途失败 | 单事务 + rollback | 不产生收款行，也不产生 `payment_receipt.recorded` 审计 |
| 计划/合同超额 | 行锁 + 上限校验 | 409 `plan_over_received` / `over_receipt` / `plan_exceeds_contract` |

## 5. 跨模块一致性检查（测试断言数据库最终状态）

1. 合同 100000 → 变更 +10000 审批 → `current_amount=110000`、版本 2 条；
2. 变更 -10000 审批 → 100000；陈旧草稿 -110000 提交 → 422，数据库不变；
3. 计划 40000 + 收款 40000 → 待收 60000；审批降到 30000 → 409，`current_amount` 不变、变更仍为 submitted；
4. 收款 30000 冲销 → 待收恢复 100000，计划剩余 40000，流水保留 reversed；
5. 成本 30000 确认 → 工作台确认成本 30000、未确认 0；冲销后确认成本 0、冲销成本 30000；
6. 跨项目合同关联成本 → 422；跨租户引用 → 422/404。

## 6. 结论

- 未发现未解决 P0/P1 数据一致性问题；
- 所有金额计算使用 `Decimal`/`NUMERIC(18,2)`，无浮点；
- 冲销/变更/审批路径不删除历史记录，审计与业务状态同事务；
- **PASS（数据完整性口径）**。剩余 P2/P3 见 `FINAL_ACCEPTANCE_REPORT.md`。
