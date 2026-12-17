# 合同与收款领域设计（v0.9.0）

## 1. 实体

- **Contract**：租户+项目下唯一 `contract_no`；`contract_type∈construction/subcontract/labor/equipment_purchase/material_purchase/service/other`；`status∈draft/submitted/active/rejected/cancelled/expired`；金额 `original_amount`、`current_amount` 为 `NUMERIC(18,2)`，`currency` 默认 CNY。
- **ContractVersion**：append-only；`(contract_id, version_no)` 唯一；`snapshot` JSONB 保存合同关键字段；合同审核通过生成 v1，后续每次已批准变更追加新版本；普通编辑不允许覆盖历史。
- **ContractChange**：`change_no` 合同内唯一；`amount_delta` 可正可负；`proposed_amount = current_amount + amount_delta` 必须 ≥0；`status∈draft/submitted/approved/rejected/cancelled`；记录提交人/时间、审核人/时间、审核意见、生效时间。
- **PaymentPlan**：`plan_no` 合同内唯一；`planned_amount>0`；`planned_date`；存储 `status`（含显式 cancelled），响应状态由服务按收款/日期派生（pending/partially_received/received/overdue/cancelled）。
- **PaymentReceipt**：`receipt_no` 合同内唯一；`received_amount>0`；`status∈active/reversed`；可选关联 `payment_plan_id`；`idempotency_key` 租户内唯一；冲销记录时间/操作人/原因。

## 2. 状态机与规则

```text
Contract: draft --submit--> submitted --approve--> active
                                  └--reject--> rejected
ContractChange: draft --submit--> submitted --approve--> approved
                                      └--reject--> rejected
PaymentReceipt: active --reverse--> reversed
```

- 仅 `draft` 合同可编辑；仅 `submitted` 可审核；审核通过写版本快照并激活合同（写 v1）。
- 仅 `active` 合同可创建合同变更、付款计划与登记收款。
- 变更审批通过：锁合同 → 校验 `new_amount>=0` → 校验非取消付款计划合计 ≤ `new_amount`（否则 409 `change_conflicts_with_payment_plans`）→ 更新 `current_amount` → 追加 `ContractVersion` → 写审计；重复审批 409，不得重复累计。
- 付款计划：非取消计划合计 + 新计划 ≤ `current_amount`；仅无有效收款时允许取消。
- 收款登记：锁合同；幂等键命中直接返回原记录；计划须属于本合同且非取消；单计划累计 ≤ 计划金额；合同 active 收款累计 ≤ 当前合同金额；均不满足时 409。
- 收款冲销：仅 active 可冲销；保留原记录，后续累计只计 active；重复冲销 409。
- 合同金额减少后，如已收款超过新当前金额，经营看板按公式显示待收款（可产生风险），不静默修改金额。
- 所有金额 Decimal 量化 0.01；不提供“删除收款/删除合同历史”接口。

## 3. 经营口径

- 合同变更金额 = `current_amount - original_amount`。
- 累计收款 = active 收款合计；待收款 = `current_amount - 累计收款`。
- 计划收款 = 非取消付款计划合计。
- 收款是人工登记，不代表银行确认流水；未包含发票/税务/总账。

## 4. 审计与权限

- 动作：`contract.created/updated/submitted/reviewed`、`contract_change.created/updated/submitted/reviewed`、`payment_plan.created/updated`、`payment_receipt.recorded/reversed`。
- 权限：`contract.read/manage/review`、`payment.read/manage`；项目成员项目范围 + 角色权限；非管理员不可见项目返回 404。
