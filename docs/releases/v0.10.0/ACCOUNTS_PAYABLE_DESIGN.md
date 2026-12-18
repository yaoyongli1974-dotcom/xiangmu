# v0.10.0 统一应付款与支付设计

范围：应付款、应付款明细、付款申请、付款审批、支付登记、支付冲销、应付账龄与往来汇总。采购、分包、劳务、其他批准费用**不得**各自建设支付模块，统一由 `payables` 领域负责。合同收款 `payment_receipts` 与供应商付款**完全独立**。

表结构见 `DOMAIN_MODEL_DESIGN.md` §8；状态定义见 `WORKFLOW_STATE_MACHINE.md`；API 见 `API_DESIGN.md`。

---

## 1. 业务对象与金额口径

必须严格区分：

```text
应付金额 total_amount           应付款明细金额（来源确认的业务金额）
付款申请金额 applied_amount     有效付款申请占用的金额（draft 不计占用，提交后占用）
已批准付款金额 approved_amount  审批通过的付款额度（未付 != 已付）
实际支付金额 paid_amount        有效支付登记金额（供应商支付 − 冲销）
未支付金额 unpaid_amount        = 应付金额 − 实际支付金额
已批准未支付 outstanding_approved = approved_amount − 已支付分配到该申请的金额
```

- 应付金额来源：
  - 采购：采购验收实际数量 × 订单单价/条款（`source_domain='purchase_receipt'`）；
  - 分包：分包结算确认金额（`source_domain='subcontract_settlement'`）；
  - 劳务：劳务结算确认金额（`source_domain='labor_settlement'`）；
  - 其他经批准费用（如有，走审批来源）。
- 应付不得直接等于采购订单金额；不得使用合同收款表；不得将付款申请或审批当作实际支付。
- 所有新增应付必须有来源类型、来源单据、来源明细（行）、项目、往来方、币种、到期日、金额。

---

## 2. 端到端流程

```text
来源确认（采购验收 / 分包结算 / 劳务结算 / 其他批准费用）
    ↓ 同事务生成
应付款 accounts_payable(open) + payable_items
    ↓
付款申请 payment_applications(draft) → 提交(submitted)
    ↓ 审查合同/条款/预算（服务校验）
审批(approved / rejected)  [审批 ≠ 支付]
    ↓
支付登记 supplier_payments(posted)  [校验申请已批准、批准金额、未支付余额]
    ↓
更新应付已支付/状态（partially_paid / paid）
    ↓
支付冲销 payment_reversals（保留原支付 + 反向记录）
```

---

## 3. 核心规则

### 3.1 应付款

| 编号 | 规则 |
| --- | --- |
| AP-01 | 应付必须由已确认的来源业务生成/关联；来源键（`source_domain/source_id/source_line_id`）唯一防重复生成；同来源重复调用返回既有应付（校验金额一致） |
| AP-02 | 应付头/行必须带 `tenant_id`、`project_id`、`counterparty_id`（partners 启用）、`currency`；跨租户/跨项目来源拒绝 |
| AP-03 | `payable_items.amount > 0`；`paid_amount` 由支付/冲销事务维护，CHECK `0 <= paid_amount <= amount` |
| AP-04 | 应付状态：`open / partially_paid / paid / cancelled`；状态由支付净额推导/服务维护，禁止前端直接改 |
| AP-05 | 应付生成后金额原则上不可修改；来源调整/退货通过应付调整/红字应付（关联原应付，保留历史），不删除原记录；已有支付时调整不能导致已付 > 应付 |
| AP-06 | 应付具有到期日；账龄按到期日与当前日期计算 |
| AP-07 | 缺少来源的业务不得手工创建无来源应付（除经批准的 `other_approved` 来源并必须有审批记录） |

### 3.2 付款申请

| 编号 | 规则 |
| --- | --- |
| PA-01 | 付款申请属于**同一租户、同一项目、同一往来方、同一币种**；v0.10.0 **不支持跨项目合并申请** |
| PA-02 | 申请明细只能引用同一项目、同一往来方、同一币种的应付明细（`payable_item_id`），服务端同时校验冗余字段与关联表 |
| PA-03 | 同一应付明细被有效申请（submitted/approved，未驳回/未取消）占用的申请金额合计 ≤ 应付明细金额 − 已支付金额（即申请余额 = 应付未付 − 已占用）；草稿不占用额度但提交时校验；同一草稿内多行重复引用同一应付明细也需合并校验 |
| PA-04 | 申请金额由服务端按明细合计，不允许前端传入总额覆盖；每次申请行金额 > 0 |
| PA-05 | 状态：draft/submitted/approved/rejected/cancelled；仅 draft 可编辑/删除草稿行；提交后金额不可直接修改，需驳回或新建申请 |
| PA-06 | 审批人可以批准整单（v0.10.0 简化：行级审批字段保留，但默认逐行全额批准；若实现部分批准，必须记录每行批准额并保证合计=头批准额） |
| PA-07 | 审批通过不写入已支付；仅增加 `approved_amount` 展示口径 |
| PA-08 | 创建/提交支持幂等键；重复提交同 key 返回首次结果；同 key 不同载荷 409 |
| PA-09 | 默认禁止自审：业务创建者/提交者不得审批自己提交的付款申请（`actor_user_id != submitted_by`），需租户显式配置例外并写审计；默认拒绝 |

### 3.3 支付登记

| 编号 | 规则 |
| --- | --- |
| SP-01 | 支付必须关联 `approved` 付款申请；申请状态非 approved 拒绝 |
| SP-02 | 支付金额由支付明细汇总，必须 ≤ 申请批准未支付余额（按行校验 `amount <= approved_amount - 已支付/占用`）；禁止超付 |
| SP-03 | 支付登记必须使用事务 + 行锁：锁申请/应付明细（按全局锁顺序：应付款按 id 升序 → 付款申请 → 支付记录） |
| SP-04 | 支付成功后写 `supplier_payments`/items、更新应付明细/头 `paid_amount` 与状态、记录审计 `payment.paid`、保存 `voucher_document_id` 凭证附件（如上传） |
| SP-05 | 同 `Idempotency-Key` 重复提交：相同载荷返回已创建支付（不再扣款/不再增加已付）；不同载荷 409；并发同 key 由唯一约束保证一笔 |
| SP-06 | 支付记录不可物理删除/不可改金额；状态标记 posted，反向由冲销处理 |
| SP-07 | 支付币种必须与申请/应付一致（v0.10.0 支持 CNY，其他币种按字段保留但同单据必须一致） |
| SP-08 | 已批准申请多次部分支付：累计支付 ≤ 批准金额；付清后申请可派生状态 `paid`（或保留 approved + outstanding=0，字段口径明确）；应付明细/头相应更新 |
| SP-09 | 支付凭证附件访问必须走文档权限，不允许仅凭 URL 越权下载 |
| SP-10 | 支付操作权限 `payables.pay` 与 `payables.manage` 分离，且仅授权人员可执行 |

### 3.4 支付冲销

| 编号 | 规则 |
| --- | --- |
| PR-01 | 冲销必须关联原支付记录 `payment_id`，保留原 `supplier_payments` 与原始行，不物理删除；写 `payment_reversals`/items |
| PR-02 | 冲销金额 ≤ 原支付未冲销金额；行级冲销分配到原支付行 `payable_item_id`，累计冲销不超过原支付行金额 |
| PR-03 | 冲销后有效已支付 = 支付 − 冲销；应付 `paid_amount` 相应减少，状态可回到 open/partially_paid；申请已支付口径同步更新 |
| PR-04 | 冲销必须填写原因并审计 `payment.reversed`；同 key 幂等 |
| PR-05 | 冲销与新支付并发：统一锁顺序使串行；最终应付已付 ≤ 应付金额、申请支付 ≤ 批准金额 |
| PR-06 | 冲销不自动恢复被取消的申请；若原申请仍有效且尚在批准额度内，可在批准余额内重新登记支付（依据冲销后申请已付下降），否则需重新申请 |

---

## 4. 关键事务

### 4.1 付款申请提交

1. 锁涉及 `payable_items`（按 id 升序）；
2. 重新校验申请状态 draft、项目/往来方/币种一致、每行应付明细未取消且 `已申请占用(其他 active 申请) + 本次申请 <= 应付金额 - 已支付`；
3. 更新申请状态 submitted，记录提交人/时间；
4. 审计 `payable.submitted`（事件名遵循状态机文档）；
5. 提交。

### 4.2 付款审批

1. 锁 `payment_applications` 行；校验状态 submitted、权限 `payables.review`、非本人提交（默认）；
2. 重新校验明细金额与占用（批准不改变占用，仅确认额度）；
3. 写 `status=approved`、审批人/时间/意见；
4. 审计 `payable.approved`（或 payment 对应事件名见状态机）；
5. 提交。驳回类似写 rejected 并释放占用。

### 4.3 支付登记

1. 幂等检查：同租户 `idempotency_key` 已存在则校验 `request_fingerprint`，一致返回原支付，不一致抛 409；
2. 根据 `application_id` 无锁读取涉及应付明细 ID，按 id 升序锁定 `payable_items`（→ `accounts_payable` 如需要，按同顺序先锁应付头再明细? 设计锁顺序：accounts_payable 头（按 id）→ payable_items（按 id）→ payment_applications → supplier_payments；实现时先无锁取 application/project 信息，再按此顺序锁定）；
3. 锁定付款申请行，校验 `status=approved`、项目权限、往来方；
4. 校验每行 `payment_amount <= approved_amount_line - paid_applied_to_line`（已支付分配额）；计算头金额=行合计；
5. 写 `supplier_payments` 头/行（status posted）；同 key 唯一约束兜底；
6. 更新 `payable_items.paid_amount`、应付头 `paid_amount` 与状态；更新申请派生状态（如全部付清记录 `paid_at` 可选字段，不改变 approved 业务状态或使用独立字段；接口响应返回 outstanding 与 status）；
7. 审计 `payment.paid`（含金额、来源应付、凭证、前后快照）；
8. 提交。任一步失败回滚，不留孤立支付。

### 4.4 支付冲销

1. 幂等键检查；
2. 根据 payment_id 无锁读取项目/应付明细，按锁顺序锁定 `accounts_payable` → `payable_items` → `payment_applications` → `supplier_payments`；
3. 校验可冲销余额（原支付金额 − 已冲销金额）；
4. 写 `payment_reversals`/items；
5. 减少应付明细/头 `paid_amount`，更新状态；
6. 审计 `payment.reversed`；
7. 提交。

---

## 5. 应付账龄与往来汇总

- 账龄区间：未到期、逾期 1–30、31–60、61–90、>90；按 `payable_items.due_date` 与未付金额计算（应付明细或头级 due_date；行优先）；
- 按供应商/分包商/劳务方（`counterparty_id`）汇总应付、已申请、已批准、已支付、未支付；可按项目/日期筛选；
- 应付款与支付流水对账（`PAYABLE_PAYMENT`）：
  - 每应付明细有效已付 = Σ有效支付行（支付−冲销）；
  - 应付头 `paid_amount` = Σ明细已付；
  - 应付明细状态与金额一致；
  - 有效申请占用 ≤ 应付未付；
  - 任何差异生成对账问题记录，不自动修正。

---

## 6. 权限与审计

- 权限（详细定义见 `RBAC_DESIGN.md`）：
  - `payables.read`：查看应付款、付款申请、支付、账龄；
  - `payables.manage`：创建/编辑/提交应付、付款申请；
  - `payables.submit`（可合并到 manage，但按任务书建议单列）；
  - `payables.review`：审批/驳回付款申请；
  - `payables.pay`：登记支付（**不自动包含 manage**）；
  - `payables.reverse`：冲销支付（单独权限，建议不与 pay 自动合并）；
  - 财务明细查看与汇总查看分离；普通项目成员不能因项目可见就查看应付/支付明细；
- 审计事件：
  - `payable.created`、`payable.submitted`、`payable.approved`、`payment.paid`、`payment.reversed`（前后金额差异、来源、凭证、原因）；
- 附件：付款凭证使用 `documents` 元数据与权限，下载必须校验项目/财务权限。

---

## 7. 测试要求

- 单元：金额精度（Decimal 字符串）、状态机、申请占用计算、部分支付累计、冲销后余额、自审拒绝、跨项目合并拒绝、跨项目往来方校验；
- PostgreSQL 集成/并发：
  1. 同一应付款并发申请付款：占用不超过应付未付；
  2. 同一付款申请并发支付：累计支付不超过批准/应付，最终数据库事实正确；
  3. 同一支付请求重复提交（同/不同幂等键）：不重复付款，幂等返回/冲突；
  4. 支付冲销与新支付并发：结果一致、无负余额、无超付；
  5. 多应付明细并发支付按固定顺序锁不产生死锁；
  6. 跨租户/跨项目引用应付明细被拒绝（含 API 与 RLS）；
- E2E 场景覆盖：采购/分包/劳务生成应付 → 申请 → 审批 → 支付 → 冲销 → 四区展示。

---

## 8. 明确不做

- 银行直连、网银支付、批量代发；
- 完整会计凭证、总账、税务发票核验；
- 跨项目合并付款申请/资金池（v0.10.0 禁止，后续单独设计）；
- 多币种汇率折算与跨币种付款。
