# 资金计划与应付账龄设计（CASH_PLANNING_DESIGN）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 范围：P1-C（应付账龄、已批准未支付、到期应付、30/60/90 天资金预测、项目资金压力分析）。
> **边界：只做资金计划辅助，不做银行直连、不做资金池、不做跨项目合并付款。**

---

## 1. 现有可复用能力（审查结论）

| 现有 | 位置 | 可用性 |
|---|---|---|
| 应付款（`accounts_payable`/`payable_items`，含 `due_date`/`paid_amount`/`status`） | `payables/models.py` | ✅ |
| 付款申请（`payment_applications(_items)`：`status`、`total_applied_amount`、`total_approved_amount`、行 `approved_amount`、`paid_amount`） | 同上 | ✅ |
| 支付登记（`supplier_payments`：`amount`、`reversed_amount`、`paid_at`、`status`） | 同上 | ✅ |
| 支付冲销（`payment_reversals(_items)`） | 同上 | ✅ |
| 应付汇总 `summary`（`total_payable/paid_amount/unpaid_amount/applied_amount/approved_unpaid_amount`） | `payables/service.py:676` | ✅（`applied_amount` 命名 P2） |
| 应付账龄 `aging`（5 桶，按 `due_date` vs `as_of`） | `payables/service.py:709` | ⚠️ 仅项目级、单一维度 |
| 合同收款计划 `payment_plans`（**应收侧**） | `contracts/models.py:165` | ✅ 但属于**收入侧**，不是应付付款计划 |
| 分包/劳务结算 → 应付 | `subcontract/service.py`、`labor/service.py` | ✅ 结算确认生成 `accounts_payable` |
| 采购 → 应付款？ | 采购未直接生成应付；应付可由结算/手工创建（`payables.service.create_payable`）来源字段 | 需核实来源域与 `source_domain` |

> ⚠️ **关键发现 F-6（付款计划模型缺失）**：平台当前**没有应付侧的“付款计划”表**。`payment_plans` 属于业主/收入侧收款计划。因此“付款计划与实际支付偏差”“未来 30/60/90 天预计付款”缺少直接数据源。v0.11.0 必须明确“计划付款/预计付款”的建模来源（见 ADR-003）。

---

## 2. 口径分层（严禁互相相加）

| 层 | 名称 | 含义 | 数据来源 | 是否已发生 |
|---|---|---|---|---|
| L1 实际应付款（已发生未付） | **实际应付** `actual_payable` | 已确认应付但未付（含逾期） | `payable_items.amount - paid_amount`（未取消；`due_date ≤ today` 部分为逾期） | 已发生 |
| L2 已批准付款 | **已批准付款** `approved_payable` | 付款申请已 `approved` 未支付 | `payment_application_items.approved_amount` − 已付 | 已发生（已批） |
| L3 待审批付款申请 | **申请中** `pending_application` | 申请 `draft/submitted` 金额 | `payment_applications.total_applied_amount` | 已发生（待批） |
| L4 合同/订单付款计划（未履约） | **计划付款（应收侧）** | `payment_plans`（收款计划） | `contracts.payment_plans` | 计划（未履约） |
| L5 未来预计采购/分包/劳务付款 | **预计付款** `forecast_payable` | 尚在履约中的承诺按付款节奏推算 | `cost_commitments.open_commitment_amount` + 付款节奏参数（或 `payment_terms` 字段，需新增/裁定） | 预计 |
| L6 已支付并冲销 | `reversed` | 冲销金额，不计入净已付 | `payment_reversals` | 已冲销 |

**准则**：L1/L2/L3 为“已发生”层级，可并列为不同口径展示，**不得相加**（同一负债可能在 L1 与 L3 中重复被看）。L4/L5 为计划/预计。所有展示必须**标明口径标签**（`实际应付` / `已批准付款` / `申请中` / `计划付款` / `预计付款` / `预测区间`）。

---

## 3. 应付账龄

### 3.1 现状（`payables.aging`）
- 按 `PayableItem.due_date` 与 `as_of`（默认 today）分 5 桶：未到期 / 逾期1-30 / 31-60 / 61-90 / 90+，仅统计 `unpaid = amount - paid_amount > 0`。
- 仅按项目汇总；无往来方/成本类型维度；无“应付款项状态、来源域”过滤；无导出。

### 3.2 v0.11.0 增强（不改现有返回字段，新增接口）

- `GET /projects/{project_id}/cash-planning/aging`：
  - 参数：`as_of`、`bucket_scheme`（默认 5 桶）、`group_by=none|partner|cost_type|source_domain`、`page`。
  - 返回：`as_of`、`buckets[]`（每桶含 `label, amount`）、`by_group[]`（分维度桶）、`total_unpaid`、`overdue_total`、`items`（分页明细，可追溯 `payable_item_id → account_payable → source_domain/source_id`）。
  - 口径：L1 实际应付；**不含**已批准未付（另列 `approved_unpaid_amount` 独立字段/区块）。
  - 维度说明：往来方 `accounts_payable.counterparty_id`；成本类型可来自 `cost_entries`/来源域（`payable_items` 是否带 `source_domain` 需按实际模型核实，否则按 `account_payable.source` 或明细扩展）。

### 3.3 到期应付与已批准未支付

- `due_now_amount`：`due_date ≤ as_of` 未付 → 已逾期+到期。
- `approved_unpaid_amount`：复用 `payables.summary` 公式 `max(approved - paid, 0)`，并按往来方/项目分解。
- `pending_application_amount`：`payment_applications.status ∈ {draft, submitted}` 的 `total_applied_amount`（可排除 draft 仅计 submitted，参数化）。

---

## 4. 30/60/90 天资金预测

### 4.1 公式（**分段、可配置预测区间，不简单相加 L1–L5**）

定义预测窗口 `[today, today+30]`、`[today+1, today+60]`、`[today+1, today+90]`（“未来 30/60/90 天累计”或分段需明确，建议**累计**并提供分段拆分）。

**必备口径（已确定，纳入预测基数）**：

| 组成 | 纳入窗口判定 | 金额 |
|---|---|---|
| A. 到期/逾期应付（L1） | `due_date ≤ today+90`（按 `due_date` 落桶；已逾期归为“立即/0-逾期”桶） | `payable_items.amount - paid_amount`（排除已被已批准申请覆盖部分？见 §4.2 去重） |
| B. 已批准未支付（L2） | 按 `payment_application.reviewed_at` 或 `approved` 生效日落在窗口 → 计入；否则归“即期” | `approved - paid` |
| C. 付款计划（合同/订单，L4） | `planned_date ∈ 窗口` | 现有来源：合同**收款计划**（若业务口径用于资金预测需明确是否纳入“预计回收”侧；资金**需求**侧主要看应付）；采购/分包/劳务**付款计划缺失**（见 F-6） |
| D. 预计付款（L5，OPEN 承诺） | 按预测规则（默认：未履约承诺 `open_commitment_amount` 按剩余工期/参数分摊） | 需参数/配置，**标注“预测区间/假设”** |

**结果输出**（每项带来源标签与可追溯）：
```
{
  "as_of": "2026-12-19",
  "horizons": [
     {"days": 30, "due_now": ..., "approved_unpaid": ..., "planned": ..., "forecast": ..., "total": ...},
     {"days": 60, ...}, {"days": 90, ...}
  ],
  "by_project": [...], "by_partner": [...], "by_cost_type": [...],
  "sources": {"actual_payable","approved_payment","planned_payment","forecast_payment"}
}
```

### 4.2 去重规则（防止同一负债多口径重复累加）

- 对**实际应付**与**已批准付款**：若某 `payable_item` 已被某 `approved` 申请覆盖 `approved_amount`，则预测取 `max(remaining_payable_or_approved…)` 的**单一规则**，避免 A 和 B 双重计数：约定 **预测基数 = `payable_items.amount - paid_amount`（L1，实际应付）为主**；L2（已批准未付）仅作为“即将支付的时间加速器”而不是另加金额 —— 即**同一笔应付款在预测中计一次**，用 `approved` 决定其落桶时间（更早），未批准的按 `due_date` 落桶。`pending_application`（L3）不改变金额，只影响风险提示。
- **L5 预计付款**仅针对**尚无应付记录**的 `open_commitment_amount`（即有承诺未形成应付的部分），按其预计转化时间与参数分摊 → 与 L1 不重叠（L1 来自已形成的应付；`fulfilled`→应付，`open`→预计）。
- **不可相加**的展示层：页面以“口径分栏”呈现，总额给出“预测资金需求”= A（未覆盖的应付）+ L5（预计），并显著标注假设。

### 4.3 预测区间与假设标注

- 每项预测输出必须带 `basis`（来源标签：`actual_payable`/`approved_payment`/`planned_payment`/`forecast_payment`）与 `assumption`（预测参数/工期内分摊说明）。
- 不得把计划付款、实际应付、审批申请、实际支付合并为一张“金额表”字段级相加（遵守任务书 §5.4 禁止项）。

---

## 5. 资金压力分析

- 按项目：`due_now(30/60/90)`、`overdue_total`、`approved_unpaid`、`forecast_total`、`cash_stress_score`（建议规则化：逾期占比 + 未来30天需求 / 可用资金，但**平台无银行账户/资金余额数据**，因此只做“需求侧压力排序”，不做余额覆盖度）。→ 明确能力边界：只算“资金需求”，不算“资金余额/缺口覆盖”。
- 排序接口 `GET /workbench/enterprise/risk-ranking?dimension=cash_pressure`（或 `cash-planning` 汇总）；权限 `business.cashflow.read`。

---

## 6. 数据模型决策

- **不新建**“把各口径合并成一张金额表”；复用 `accounts_payable/payable_items/payment_applications/supplier_payments/payment_reversals`。
- 是否需要新表：
  - 预测参数（工期内分摊规则、默认假设）：可作为规则配置（租户级设置/规则表）或查询参数默认值，**v0.11.0 不强制新建**，可将默认假设写在代码常量 + 可覆盖参数。
  - 若业务需要“应付侧付款计划”（F-6），评估是否新增 `payable_payment_plans`（**先裁定**；MVP 可基于承诺+参数预测，**不新增**）。→ **ADR-003：v0.11.0 不新建应付付款计划表，以参数化预测提供“预计付款”，并在预测项标注 basis=forecast_payment；如后续需要精确计划再建表。**
  - 可选：若需历史资金需求趋势，可加 `cash_planning_snapshots`（每日快照）——列入 P2/延后，非 P1-C 必须。

---

## 7. 边界声明

- 不做：银行直连、资金池、跨项目合并付款、实际资金余额管理。
- 预测为**管理辅助**，须标注预测区间与假设，不得称为确定的资金安排。
- 所有金额来自 `Decimal`/`Numeric`，前端字符串渲染。
