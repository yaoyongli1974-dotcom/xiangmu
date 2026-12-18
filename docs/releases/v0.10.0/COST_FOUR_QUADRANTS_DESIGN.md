# v0.10.0 成本四区设计（目标 / 承诺 / 实际 / 已支付）

本设计是 v0.10.0 的核心口径文档。所有业务模块、汇总接口、工作台与对账必须遵循同一口径，禁止各模块自行计算或混用。

---

## 1. 四区定义与事实来源

| 区域 | 业务含义 | 唯一事实来源（真源） | 计入时点 | 明确不计入 |
| --- | --- | --- | --- | --- |
| 目标成本 Budget | 项目计划投入的成本额度 | `project_budget_versions`（仅 `approved` 生效版本）及 `project_budget_items` | 预算版本审批通过成为生效版本 | 草稿/提交/驳回/被替代版本；收入合同金额 |
| 合同承诺成本 Commitment | 已批准合同/订单形成的对外成本承诺及已履约消耗 | `cost_commitments`（由采购订单、分包合同、劳务合同审批/变更在事务内写入，来源单据为权威真源） | 单据 `approved` 生效；变更按差额调整；验收/确认/结算消耗或关闭释放 | 草稿；`submitted` 未批准（单列为待审批承诺）；已取消未履行部分；业主合同收入 |
| 实际发生成本 Actual | 已真实发生并按规定确认流程确认的项目成本 | `cost_entries`（业务驱动：材料领用/退库、分包结算确认、劳务结算确认等）+ 旧 `project_cost_records` 中 `confirmed` 的手工成本 | 业务确认时点（见 §3） | 采购订单金额；采购验收入库金额（除非直接消耗且按口径明确确认）；付款金额；草稿/提交未确认成本 |
| 已支付成本 Paid | 企业已经实际支付出去的项目资金（净额） | `supplier_payments` − `payment_reversals`（有效支付） | 支付登记成功（`supplier_payments` 过账） | 付款申请；已批准未支付；付款计划；合同收款（业主现金流入） |

> `contracts` 与 `payment_receipts` 属于**收入侧**（业主合同额、合同收款），不进入上述任何成本区。

---

## 2. 口径规则

### 2.1 目标成本（Budget）

- 每项目同一时刻最多一个生效预算版本（数据库部分唯一索引保障）；
- 生效预算金额 = `SUM(project_budget_items.amount)`，金额为 `NUMERIC(18,2)`；
- 支持按成本科目、WBS 维度汇总；
- 预算金额含税标志 `tax_included` 随版本/明细记录，展示时标注口径；币种项目内统一（默认 CNY）。

### 2.2 合同承诺成本（Commitment）

**有效承诺** = 采购订单 / 分包合同 / 劳务合同在 `approved`（或生效变更后）的当前总金额，按已履行部分扣除释放：

```text
有效承诺成本 = Σ 生效来源单据当前承诺净额（未取消、未关闭、已扣减终止/取消释放额）
未履约承诺（Open Commitment） = 有效承诺成本 − 已履约消耗额
已履约消耗额 = 业务确认的验收金额 / 已确认计量/结算金额（按来源类型定义）
```

- **草稿（draft）**：不计入任何承诺展示；
- **已提交未批准（submitted）**：仅计入 `pending_approval_commitment_amount`（待审批承诺），不计入 `commitment_amount`；
- **已批准生效（approved）**：计入 `commitment_amount`；
- **变更**：审批通过按差额调整有效承诺，保留历史版本/差额，不允许直接改历史；
- **取消/终止**：释放未履行部分；已验收/已入库/已确认工程量/已结算/已付款事实保留，对应的已发生成本/应付/支付不因取消而消失；原承诺历史保留；
- **已履行部分不得因取消订单而消失**：取消后 `有效承诺` 减少的是未履行余额，或整单转入“已关闭/已取消”但仍保留已履约消耗的展示与追溯（设计以 `cost_commitments` 记录 `commitment_amount`、`fulfilled_amount`、`status`，取消时 `commitment_amount` 调整为已履约部分或设置 `cancelled_amount`，历史快照保留；报告中明确 `commitment_amount` 仅统计 `status='active'`，已取消单据的已履约部分由 actual/应付体现，且对账可追溯）；
- 同一业务单据/行只允许一个 `cost_commitments` 归集记录（`UNIQUE (tenant_id, source_domain, source_id, source_line_id)`），禁止多来源重复归集；
- 承诺分类：采购订单、分包合同、劳务合同、其他经批准外部服务合同。

### 2.3 实际成本（Actual）

**核心原则：实际成本必须由业务事实驱动，不能由采购订单金额或付款金额推算。**

确认节点（v0.10.0 固定，项目/租户不可随意混用）：

| 来源 | 计入实际成本节点 | 归集金额 | 成本科目映射 | 冲减方式 |
| --- | --- | --- | --- | --- |
| 材料采购验收/入库 | **不计入项目实际成本**（形成库存资产） | — | — | — |
| 材料项目领用 | 领用过账 | 领用数量 × 移动加权平均单价 | 材料类（按材料分类映射） | 退库生成反向成本记录，冲减领用实际成本 |
| 分包工程量/结算 | **分包结算确认**（`confirmed`） | 本次结算确认金额 | 分包类 | 结算冲销/调整反向记录 |
| 劳务工作量/结算 | **劳务结算确认**（`confirmed`） | 本次结算确认金额 | 劳务类 | 结算冲销/调整反向记录 |
| 手工成本（旧模块） | `project_cost_records.status='confirmed'` | 记录金额 | 记录所选科目 | `reversed` 保留原记录并停止计入 |
| 其他经批准现场费用 | 经确认的费用单据 | 确认金额 | 对应科目 | 反向记录 |

说明：
- 分包/劳务的计量确认用于“已确认工程量/工作量”与结算依据，不重复计入实际成本；实际成本只在结算确认时写一次 `cost_entries`，避免“计量+结算”双计；如来源业务需要预提，必须单独定义并去重（v0.10.0 不做预提）。
- 采购验收金额 60,000 进入库存价值与承诺履约，领用 30,000 进入项目实际成本；库存剩余 30,000 不进入项目实际成本。
- 反向流水/冲销使用 `cost_entries.entry_type='reversal'` 关联 `reverses_entry_id`，不删除原记录；有效实际成本 = 正向合计 − 反向合计。
- 禁止同一业务事实被两个来源重复归集：`cost_entries` 以 `(tenant_id, source_domain, source_id, source_line_id, entry_type)` 唯一约束保证；来源单据调用 `cost.post_actual` 时若已存在相同来源键，校验金额一致后返回既有记录。

### 2.4 已支付成本（Paid）

- 仅 `supplier_payments` 成功登记后进入 Paid；
- 有效已支付 = `SUM(supplier_payments.amount) - SUM(payment_reversals.amount)`（按项目/科目/往来方/日期汇总时以支付明细归集到项目与成本科目；`supplier_payments` 行通过 `payable_items` → 应付款 → 来源（采购/分包/劳务）映射项目与成本科目）；
- **付款申请金额**、**已批准付款金额**、**实际支付金额**必须分开展示：
  - `applied_amount`：付款申请已提交/审批中的占用金额（是否含已批准未付按字段分开）；
  - `approved_amount`：审批通过的付款额度（未付部分仍不是 Paid）；
  - `paid_amount`：有效实际支付；
- 支付冲销保留原支付记录并写 `payment_reversals`，重新计算有效已支付；不物理删除。

---

## 3. 四区汇总公式与输出

### 3.1 基础维度

四区数据必须支持以下维度（同一接口可按维度过滤/分组）：

- 租户 (`tenant_id`)
- 项目 (`project_id`)
- 成本科目 (`cost_category_id`)
- WBS (`wbs_node_id`，手工/无 WBS 归入未分配)
- 时间区间（预算按生效日期/版本；承诺按审批生效或发生日期；实际按 `occurred_at`；支付按 `paid_at`）

### 3.2 指标公式

```text
生效预算          budget_amount              = Σ 生效预算版本经维度筛选的明细金额（按科目/WBS）
待审批承诺        pending_commitment_amount  = Σ submitted 状态采购订单/合同的未批准金额（单独展示）
有效承诺          commitment_amount          = Σ 有效（approved/active）来源承诺净额
已履约承诺        fulfilled_commitment_amount= Σ 已验收/已确认/已结算消耗额
未履约承诺        open_commitment_amount     = commitment_amount - fulfilled_commitment_amount

实际发生成本      actual_amount              = Σ cost_entries 有效（正向−反向）+ Σ 旧手工成本 confirmed（口径见下）
预算余额          budget_remaining           = budget_amount - actual_amount
承诺超预算        commitment_over_budget     = commitment_amount > budget_amount
实际超预算        actual_over_budget         = actual_amount > budget_amount

已申请付款        applied_payment_amount     = Σ 有效付款申请金额（不含已取消/驳回）
已批准付款        approved_payment_amount    = Σ 审批通过但尚未支付/已支付的批准金额（或仅未支付？明确拆字段）
实际已支付        paid_amount                = Σ 有效 supplier_payments（扣除冲销）
未支付金额        unpaid_amount              = Σ 有效应付款（open/partially_paid/paid 的应付总额 − 已取消） - paid_amount
应付未支付        payable_unpaid_amount      = Σ payable_items.amount - paid_amount（按未取消应付）
资金计划缺口      funding_gap                = 未来到期应付未支付（按 due_date 窗口） - 可用资金计划（如未定义资金计划则输出应付到期缺口，不编造银行余额）
```

口径澄清（必须分别展示，不得合并成一个余额）：

- **预算余额**按任务书公式 = 生效预算 − 实际发生成本；
- **承诺余额（未履约承诺）** = 有效承诺成本 − 已结算/已验收履约确认金额；备注说明为“未履约承诺”，不是“未结算承诺”；
- **未支付金额** = 有效应付款 − 有效支付金额（仅应付口径，不含未验收订单）；
- **已发生未结算** = 已履约消耗（如验收/计量）尚未形成应付/结算的部分（按来源可计算：验收已入库未领用等不属实际成本，不混淆）；
- **已结算未支付** = 已确认结算生成应付但尚未支付金额；
- 禁止用 `预算 - 承诺 - 实际 - 已支付` 直接相减得出单一余额。四区是不同业务阶段，不能线性相减。

### 3.3 汇总 JSON 结构（示意，实际字段服从项目规范）

```json
{
  "project_id": "...",
  "currency": "CNY",
  "budget_amount": "0.00",
  "pending_commitment_amount": "0.00",
  "commitment_amount": "0.00",
  "fulfilled_commitment_amount": "0.00",
  "open_commitment_amount": "0.00",
  "actual_amount": "0.00",
  "paid_amount": "0.00",
  "budget_remaining": "0.00",
  "commitment_over_budget": false,
  "actual_over_budget": false,
  "unpaid_amount": "0.00",
  "applied_payment_amount": "0.00",
  "approved_payment_amount": "0.00",
  "payable_unpaid_amount": "0.00",
  "by_category": [],
  "by_wbs": [],
  "generated_at": "..."
}
```

所有金额为规范化十进制字符串（两位小数），前端不得使用 JS 浮点数运算。

---

## 4. 示例推演（任务书场景）

采购订单 100,000；材料验收入库 60,000；项目领用 30,000；后续确认应付 60,000、付款申请 40,000、批准 40,000、支付 30,000：

| 指标 | 值 | 说明 |
| --- | --- | --- |
| 目标成本（假设预算 120,000） | 120,000.00 | 生效预算 |
| 有效承诺 | 100,000.00 | 订单批准额 |
| 已履约承诺（验收） | 60,000.00 | 验收金额 |
| 未履约承诺 | 40,000.00 | 待验收部分 |
| 库存价值 | 60,000.00 | 入库形成资产（不在项目实际成本） |
| 实际发生成本 | 30,000.00 | 领用 30,000 |
| 预算余额 | 90,000.00 | 120,000 − 30,000 |
| 应付金额 | 60,000.00 | 按验收确认 |
| 已申请付款 | 40,000.00 | 申请占用 |
| 已批准付款 | 40,000.00 | 审批通过（未付不等于已付） |
| 实际已支付 | 30,000.00 | 仅支付登记部分 |
| 未支付金额 | 30,000.00 | 60,000 − 30,000 |
| 已批准未支付 | 10,000.00 | 40,000 − 30,000（单独展示） |
| 库存剩余 | 30,000.00 | 60,000 − 30,000 |

若随后支付冲销 10,000：有效已支付变为 20,000，未支付 40,000，原支付与冲销记录都保留。

---

## 5. 实际成本合计与旧手工成本兼容

```text
actual_amount = business_driven_actual_amount
              + legacy_manual_confirmed_amount
```

- `business_driven_actual_amount = Σ cost_entries (正向 − 反向)`
- `legacy_manual_confirmed_amount = Σ project_cost_records.amount WHERE status='confirmed'`
- 兼容保障：
  - v0.10.0 新领域不写 `project_cost_records`；
  - 旧 `project_cost_records.source_type/source_id` 自由文本不参与新归集判定；`legacy_manual_confirmed_amount` 取所有 `status='confirmed'` 记录（无论其历史 `source_type` 值，因基线数据均来源于手工/旧接口），并在四区报表 `actual_breakdown` 中单列；对账检查确保与 `cost_entries` 无来源重叠（新来源域不在旧表出现）；
  - 未来如需将旧手工记录迁入新表，必须单独评估并保留原记录审计，不在 v0.10.0 自动改写历史数据。

---

## 6. 对账设计

### 6.1 对账项（至少）

| 检查码 | 内容 | 数据来源 |
| --- | --- | --- |
| `PO_RECEIPT` | 采购订单行已验收数量/金额与验收单汇总一致 | `purchase_order_items` vs `purchase_receipt_items` |
| `RECEIPT_STOCK` | 采购验收数量与材料入库数量（扣退货）一致 | `purchase_receipt_items` vs `material_receipts`/`material_stock_transactions` |
| `STOCK_LEDGER` | 库存余额 = 流水累计（数量/价值）、无负库存 | `material_stock_balances` vs `material_stock_transactions` |
| `ISSUE_COST` | 材料领用数量/金额与 `cost_entries` 材料实际成本一致（含退库冲减） | `material_issues` vs `cost_entries` |
| `SUBCONTRACT_SETTLE` | 已确认计量未结算数量与结算行一致，无重复结算；合同已结算数量=结算汇总 | `subcontract_measurement_items` vs `subcontract_settlement_items` |
| `LABOR_SETTLE` | 已确认工作量/计量与劳务结算一致，无重复结算 | `labor_work_records`/`labor_measurements` vs `labor_settlements` |
| `SETTLE_PAYABLE` | 分包/劳务/采购验收确认金额与应付生成金额一致 | 来源单据 vs `accounts_payable`/`payable_items` |
| `PAYABLE_PAYMENT` | 应付明细已付 = 支付行 − 冲销行；状态与金额一致；无超付 | `payable_items` vs `supplier_payments`/`payment_reversals` |
| `QUADRANT_SOURCE` | 四区汇总金额与来源单据/归集台账一致；实际成本来源无重复 | `cost_commitments`、`cost_entries`、业务来源表 |
| `LEGACY_COST_OVERLAP` | 旧手工成本与业务驱动成本无来源重复 | `project_cost_records` vs `cost_entries` |

### 6.2 对账执行与差异处理

- 对账为只读计算 + 持久化 `cost_reconciliation_runs` / `cost_reconciliation_issues`；
- 每个差异必须定位到具体业务单据 ID 与明细行，输出期望值、实际值、差额、严重级别；
- 发现差异**不得自动静默修正**，生成可追踪差异记录/人工处理任务；
- 处理动作（`resolved` / `ignored`）必须经授权、填写原因并写审计；
- 已存在的业务一致性缺陷用反向记录修复，不覆盖历史。

---

## 7. 四区与业务模块接口

提供统一服务函数（伪签名，阶段 2 实现）：

```python
cost.post_commitment(session, *, tenant_id, project_id, source_domain, source_id,
                     source_line_id, source_version, cost_category_id, wbs_node_id,
                     amount, currency, actor_id) -> CostCommitment
cost.adjust_commitment(session, *, commitment_id, new_amount, reason, actor_id, ...)
cost.fulfil_commitment(session, *, source_domain, source_id, source_line_id, delta_amount, ...)
cost.close_commitment(session, *, ..., released_amount, reason, ...)
cost.post_actual(session, *, tenant_id, project_id, source_domain, source_id,
                 source_line_id, source_version, cost_category_id, wbs_node_id,
                 amount, occurred_at, idempotency_key, actor_id) -> CostEntry
cost.reverse_actual(session, *, original_entry_id, amount, reason, actor_id, idempotency_key)
```

- 所有函数在同一事务中被调用方调用；函数内部只读写成本域表，不修改业务来源表；
- 唯一键幂等；金额不一致时抛 `ConflictError`；
- 不反向锁业务表（锁顺序见架构文档）。

---

## 8. 权限与审计要求（摘要）

- 查看四区汇总需要 `cost.read` 或对应项目授权 + `business.read`（经营分析）；普通项目成员仅有 `project.read` 不得查看成本/付款明细；
- 汇总与明细同样做项目级权限过滤；
- 审计事件至少：`cost.posted`、`cost.reconciled`、`cost.reversed`，以及各来源审批/确认事件；
- 报表/汇总全部金额来自服务端 Decimal 计算，拒绝前端传金额参与记账。

---

## 9. 验收口径（P0）

- 采购订单金额不等于实际成本；
- 入库与领用不同时计入实际成本；
- 付款申请/审批不等于已支付；
- 收款表与付款表完全独立；
- 四区汇总能够回溯到具体业务单据和明细；
- 预算、承诺、实际、支付各自与来源对账一致；
- 任何重复验收/重复结算/重复支付/重复归集均被唯一约束或事务锁阻止。
