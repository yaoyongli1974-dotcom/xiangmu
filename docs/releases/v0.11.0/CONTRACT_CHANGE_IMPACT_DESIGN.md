# 合同/采购/分包/劳务变更影响设计（CONTRACT_CHANGE_IMPACT_DESIGN）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 范围：P1-D（统一变更分析模型：变更历史、有效金额、对承诺成本/预算/资金计划的影响）。
> 原则：**不得通过覆盖原合同/原订单金额实现变更；必须保留变更前后完整历史。**

---

## 1. 现有变更能力核查（真实）

| 域 | 表 | 状态机 | 审批后行为 | 前后快照 | 生效时间 | 对成本影响 |
|---|---|---|---|---|---|---|
| 合同（收入侧） | `contract_changes` | draft/submitted/approved/rejected/cancelled | `review_contract_change`（`contracts/service.py:926`）：校验 `planned ≤ new_amount`、`received ≤ new_amount`；`contract.current_amount = new_amount`；`_add_version` 写 `contract_versions`；`effective_at=now` | 通过 `contract_versions` 记录版本快照 | ✅ `effective_at`（审批时写入，DateTime tz） | 收入侧，不影响成本承诺 |
| 采购订单 | `purchase_order_changes` | 同上 | `review`（`procurement/service.py:480-516`）：逐行按 `after_snapshot` 更新 `quantity/unit_price/amount`；`order.status=='approved'` 时 `ledger.adjust_commitment(... source_version=change_version+1 ...)`；`order.order_amount=total`；`order.change_version+1` | ✅ `before_snapshot/after_snapshot`(JSONB) | ❌ **无 `effective_at`** | ✅ 调整承诺（active） |
| 分包合同 | `subcontract_changes` | 同上 | `review`（`subcontract/service.py:325` 调 `ledger.adjust_commitment`） | ✅ | ❌ 无 | ✅ 调整承诺 |
| 劳务合同 | `labor_contract_changes` | 同上 | `review`（`labor/service.py:354` 调 `ledger.adjust_commitment`） | ✅ | ❌ 无 | ✅ 调整承诺 |
| 预算调整 | `project_budget_adjustments` | 版本化 | 生成新版本并保留历史；`effective_budget_totals` 取有效版本 | 版本历史 | 版本生效 | ✅ 影响预算 |

**现有缺口**：
- **F-2**：采购/分包/劳务变更**缺 `effective_at`**（审批时间 `reviewed_at` 存在，但无“生效日期/业务生效时间”语义字段；`reviewed_at` 可近似，但审批时间≠业务生效时间）。
- **F-7**：无统一的“变更影响分析”模型/接口（跨四域汇总：原始金额、变更额、变更后金额、原因、依据、审批状态、审批人、生效时间、成本影响、预算影响、付款计划影响、关联单据）。
- 合同域变更`amount_delta`/`proposed_amount` 与采购/分包/劳务的 `amount_delta` + snapshot 形态不完全一致（合同有 `proposed_amount`，其余靠 snapshot）。统一视图需做归一化。
- 变更“对预算影响”：当前**任何变更都不自动改预算**（预算只经预算调整版本变化）——这是正确边界，但需在统一视图里**计算**“变更后承诺 vs 预算”的偏差（只读分析），不自动写预算。
- 变更“对付款计划影响”：合同变更只校验“计划 ≤ 新金额”；采购/分包/劳务无付款计划模型（F-6）。→ 影响分析只能做**可行时**（合同：计划 vs 新金额；其余：无付款计划则标注不适用/无数据）。

---

## 2. 统一变更分析模型（只读聚合，不新建金额表）

### 2.1 统一变更事件视图（跨域）

对每条变更记录归一化为统一结构（**查询时聚合，不落冗余表**，除非性能需要；见 §5）：

```
ChangeImpactItem {
  domain: "contract" | "purchase_order" | "subcontract" | "labor_contract",
  change_id, change_no,
  parent_id (contract_id / order_id / subcontract_id / labor_contract_id),
  parent_no,
  original_amount,               // 父单据原始金额（或变更前）
  change_amount,                 // 本次变更额（amount_delta）
  effective_amount,              // 变更后有效金额（审批通过后的当前值：contract.current_amount / order.order_amount / subcontract.contract_amount / labor_contract.contract_amount）
  reason,                        // change_reason / reason
  basis,                         // 变更依据（目前模型无独立“依据”字段，需裁定：可用 reason + 附件/说明；见 §4）
  status,                        // draft/submitted/approved/rejected/cancelled
  submitted_by, submitted_at, reviewed_by, reviewed_at,
  effective_at,                  // 合同有；采购/分包/劳务为空（缺口 F-2）
  cost_impact: {commitment_before, commitment_after, delta} | null,   // 仅采购/分包/劳务（active 承诺快照/历史）
  budget_impact: {budget_amount, commitment_after, variance} | null,  // 只读对比，不等于改预算
  payment_plan_impact: {planned_before?, planned_after?, applicable} | null, // 合同可算；其余无
  source_payments/links: ...
}
```

### 2.2 数据来源（映射）

| 字段 | contract | purchase_order | subcontract | labor_contract |
|---|---|---|---|---|
| original_amount | `Contract.original_amount` | 初始 `before_snapshot`/订单原 `order_amount` | `Subcontract.contract_amount` 原值 | `LaborContract.contract_amount` 原值 |
| change_amount | `amount_delta` | `amount_delta` | `amount_delta` | `amount_delta` |
| effective_amount | `contract.current_amount` | `order.order_amount` | `subcontract.contract_amount` | `labor_contract.contract_amount` |
| reason | `change_reason` | `reason` | `reason` | `reason` |
| effective_at | `effective_at` | ❌（`reviewed_at` 近似；建议补字段） | ❌ | ❌ |
| cost_impact | —（收入侧） | `cost_commitments`/`cost_commitment_history`（source_domain=`purchase_order`） | `cost_commitments`（source_domain=`subcontract`） | `cost_commitments`（source_domain=`labor_contract`） |
| budget_impact | 需与项目预算比较（只读） | 同 | 同 | 同 |
| payment_plan_impact | `payment_plans`（合同收款计划）与 `current_amount` 比较 | 无 | 无 | 无 |

> 来源域字符串需按代码实际取值核对（实施时以 `cost_commitments.source_domain` 实际值为准，如 `purchase_order`/`subcontract`/`labor_contract`）。

### 2.3 状态与生效语义（统一）

- 只有 `status='approved'` 的变更才影响有效金额与承诺成本（现有实现已如此：审批通过才 `adjust_commitment`/改 `current_amount`）。
- `draft/submitted` 不生效（`pending_commitment_amount` 中有对 submitted 单据的轻量展示）；`rejected/cancelled` 无影响。
- 历史保留：合同用 `contract_versions`；采购/分包/劳务用 `before_snapshot/after_snapshot` + `cost_commitment_history`。→ 统一视图用这些历史展示“变更前/变更后”。

---

## 3. 统一接口设计（候选，见 API_DESIGN）

- `GET /projects/{project_id}/business/change-impacts`
  - 参数：`domain`（可选，多值）、`status`、`date_from/date_to`（按 `effective_at` 或 `reviewed_at`，缺 `effective_at` 的域用 `reviewed_at` 并标注）、`page`。
  - 返回：`items[]`（ChangeImpactItem）、`summary`（按域：变更次数、变更额合计、对承诺影响合计）、`sources` 元数据。
- `GET /projects/{project_id}/business/change-impacts/{domain}/{change_id}`
  - 单条详情（含快照、承诺历史、预算对比、付款计划对比、关联单据追溯）。
- 预算影响仅为**只读对比**（`budget_amount` vs `commitment_after` 的偏差），**不写预算**。
- 资金计划影响：只读引用 `CASH_PLANNING_DESIGN` 的口径。

---

## 4. 待裁定事项

1. **变更依据字段**：现模型只有 `reason`/`review_comment`，无独立“变更依据（依据单据/附件编号）”。建议 v0.11.0 **不新增**字段，变更依据以 `reason` + 文档/附件模块（`documents`/`attachments` 已存在）关联方式补充；如需结构化依据字段，列为 P2。
2. **`effective_at` 补齐**：是否在 v0.11.0 为采购/分包/劳务变更增加 `effective_at`（需新增迁移、回填 = `reviewed_at` for existing approved）→ 建议 **P1 小改动**（对齐合同域语义，支撑统一变更视图的生效时间口径）。列入 `VERSION_SCOPE.md` P1-D 子项。若不做，则统一视图用 `reviewed_at` 并标注“生效时间以审批时间为准（近似）”。
3. **付款计划影响**：受 F-6 影响，采购/分包/劳务无付款计划数据源 → 视图返回 `payment_plan_impact.applicable=false`。

---

## 5. 是否需要新表/新字段（最小化）

- **不新建**统一变更表（数据源四域已有；统一视图查询时聚合即可）。
- 推荐**新增字段**（1 个迁移，v0.11.0）：
  - `purchase_order_changes.effective_at TIMESTAMPTZ NULL`
  - `subcontract_changes.effective_at TIMESTAMPTZ NULL`
  - `labor_contract_changes.effective_at TIMESTAMPTZ NULL`
  - 审批函数写入 `effective_at = reviewed_at`（或 payload 可选生效日期）；历史 approved 行回填 `reviewed_at`。
  - 为变更查询补索引：`(tenant_id, project_id, status)` 或按需。
- 权限：变更分析读接口用 `business.read`（需能追溯到合同/采购/分包/劳务明细——**明细权限分离**：统一视图聚合读需要 `business.read`；点击追溯明细仍按各域读权限 `contract.read`/`procurement.read`/`subcontract.read`/`labor.read` 校验，见 RBAC 分析）。

---

## 6. 前端（见 FRONTEND_PAGE_PLAN）

- 不新建独立“变更分析”大页亦可，但 P1-D 要求体现统一变更影响；建议在现有 `ProjectBusinessWorkspace` 增加“变更影响”标签页 + 各域变更操作入口（补齐 P2 #8 的采购/分包/劳务变更页面，至少可在合同/订单/分包/劳务详情内操作变更）。
