# v0.9.0 API 设计

统一前缀 `/api/v1`，认证使用 Bearer JWT + 租户上下文（`X-Tenant-ID` 等现有机制），响应错误沿用 `{code,message,request_id,details}`；分页使用 `Page[T] = {items,page,page_size,total,next_cursor}`。金额 JSON 序列化为字符串（Decimal）。所有接口校验租户 + 项目权限；非管理员访问未参与项目返回 404。

## 1. 企业工作台（workbench）

| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| GET `/workbench/enterprise?project_id=&date_from=&date_to=` | `business.read`（租户或项目角色） | 企业经营总览、项目经营列表、经营风险；按数据范围过滤；日期按合同 created_at 过滤（可选） |
| GET `/workbench/projects/{project_id}/business` | 项目 `workbench.read` | 项目经营指标：当前合同额、变更额、计划收款、已收款、待收款、确认/未确认成本、登记口径毛利、风险数 |
| GET `/workbench/summary` | v0.8.1 策略 | 保持；管理员租户级、成员按项目成员范围 |

响应 `EnterpriseWorkbenchOut { overview{...metric_note}, projects[], risks[] }`；`metric_note` 声明登记口径毛利不等同财务利润。

## 2. 合同与变更（contracts）

| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| GET `/projects/{project_id}/contracts?page=&page_size=&status=&keyword=` | 项目 `contract.read` | 项目合同分页（含收款/待收汇总字段） |
| POST `/projects/{project_id}/contracts` | 项目 `contract.manage` | 创建合同（draft） |
| GET `/contracts?project_id=&status=&keyword=&page=&page_size=` | `contract.read`（授权范围过滤） | 跨项目合同列表 |
| GET `/contracts/{contract_id}` | 项目 `contract.read` | 合同详情 |
| PATCH `/contracts/{contract_id}` | 项目 `contract.manage` | 仅 draft 可编辑 |
| POST `/contracts/{contract_id}/submit` | 项目 `contract.manage` | draft→submitted |
| POST `/contracts/{contract_id}/review` body `{approve, comment}` | 项目 `contract.review` | submitted→active 或 rejected；通过写 v1 版本快照；重复审核 409 |
| GET `/contracts/{contract_id}/versions` | 项目 `contract.read` | 历史版本（append-only 快照） |
| GET `/contracts/{contract_id}/changes` | 项目 `contract.read` | 合同变更列表 |
| POST `/contracts/{contract_id}/changes` body `{change_no?, change_type, change_reason, amount_delta}` | 项目 `contract.manage` | 仅 active 合同；draft；proposed=current+delta≥0；锁合同 |
| GET `/contract-changes?status=&page=&page_size=` | `contract.read` | 待审核/全部变更列表（范围过滤） |
| PATCH `/contract-changes/{change_id}` | 项目 `contract.manage` | 仅 draft |
| POST `/contract-changes/{change_id}/submit` | 项目 `contract.manage` | draft→submitted |
| POST `/contract-changes/{change_id}/review` body `{approve, comment}` | 项目 `contract.review` | submitted→approved/rejected；通过时同事务更新 current_amount、追加版本、写审计；计划合计超过新金额则 409；重复审核 409 |

错误码示例：`invalid_state_transition`(409)、`duplicate_review`/`conflict`(409)、`change_conflicts_with_payment_plans`(409)、`not_found`(404)。

## 3. 付款计划与收款

| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| GET `/contracts/{contract_id}/payment-plans` | 项目 `payment.read` | 付款计划（派生状态、已收、剩余） |
| POST `/contracts/{contract_id}/payment-plans` body `{plan_no?, installment_name, planned_amount, planned_date, condition_description?}` | 项目 `payment.manage` | 仅 active 合同；非取消计划合计≤当前合同额，否则 409 |
| PATCH `/payment-plans/{plan_id}` | 项目 `payment.manage` | 调整计划；`cancelled=true` 仅限无有效收款；校验计划总额上限 |
| GET `/contracts/{contract_id}/receipts` | 项目 `payment.read` | 收款记录（含 reversed） |
| POST `/contracts/{contract_id}/receipts`（Header `Idempotency-Key` 可选） | 项目 `payment.manage` | 登记收款；仅 active 合同；计划归属/单计划上限/合同上限校验；重复 receipt_no 409；同 idempotency_key 返回已有记录 |
| POST `/payment-receipts/{receipt_id}/reverse` body `{reason}` | 项目 `payment.manage` | active→reversed，保留原记录 |
| GET `/contracts/{contract_id}/payment-summary` | 项目 `payment.read` | 当前合同额、计划额、已收、待收 |

业务口径：累计收款=active 收款之和；待收=当前合同额-累计收款；不自动修改合同金额来容纳超额收款；人工收款非银行确认流水。

## 4. 成本（cost）

| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| GET `/cost-categories` | `cost.read` | 租户成本分类（首次惰性预置 7 个默认分类） |
| POST `/cost-categories` | `cost.manage` | 新建分类（code 唯一） |
| PATCH `/cost-categories/{category_id}` | `cost.manage` | 改名/描述/排序/归档 |
| GET `/projects/{project_id}/cost-records?page=&page_size=&status=&category_id=&contract_id=&date_from=&date_to=` | 项目 `cost.read` | 成本记录分页 |
| POST `/projects/{project_id}/cost-records` body `{contract_id?, cost_category_id?, cost_category_code?, cost_no?, cost_name, amount, currency?, occurred_at, source_type?, source_id?, description?}` | 项目 `cost.manage` | 新建 draft；合同/分类必须同项目同租户 |
| GET `/cost-records/{record_id}` | 项目 `cost.read` | 详情 |
| PATCH `/cost-records/{record_id}` | 项目 `cost.manage` | 仅 draft；追加历史 |
| POST `/cost-records/{record_id}/submit` | 项目 `cost.manage` | draft→submitted |
| POST `/cost-records/{record_id}/confirm` | 项目 `cost.confirm` | submitted→confirmed；重复确认 409；确认后不可改金额 |
| POST `/cost-records/{record_id}/reverse` body `{reason}` | 项目 `cost.confirm` | confirmed→reversed；保留记录 |
| GET `/cost-records/{record_id}/history` | 项目 `cost.read` | 追加式历史快照 |
| GET `/projects/{project_id}/cost-summary` | 项目 `cost.read` | confirmed / unconfirmed(draft+submitted) / reversed / total 及按分类汇总 |

## 5. 权限与审计

- 权限：`contract.read/manage/review`、`payment.read/manage`、`cost.read/manage/confirm`、`business.read`（迁移 0017 已授予内置角色，权限目录 77 项）。
- 审计事件动作：`contract.created/updated/submitted/reviewed`、`contract_change.created/updated/submitted/reviewed`、`payment_plan.created/updated`、`payment_receipt.recorded/reversed`、`cost_category.created/updated`、`cost_record.created/updated/submitted/confirmed/reversed`，包含 actor、tenant、resource 及变更摘要。
- 幂等/并发：合同及变更审核行锁 + 状态机；收款 idempotency_key+行锁+上限校验；成本状态机+历史追加。
