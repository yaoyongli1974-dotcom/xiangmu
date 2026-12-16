# 项目成本领域设计（v0.9.0）

## 1. 边界

v0.9.0 仅建立项目成本基础：成本分类、手工成本登记、草稿/提交/确认/冲销、追加式历史、项目成本汇总与确认/未确认口径。不包含采购、库存、劳务工资、财务总账、税务、发票。

## 2. 实体

- **CostCategory**（租户级）：`(tenant_id, code)` 唯一；status `active|archived`；sort_no。代码不硬编码业务规则，仅提供默认预置数据：LABOR 人工成本、MATERIAL 材料成本、EQUIPMENT 设备成本、SUBCONTRACT 分包成本、MACHINERY 机械使用成本、TRANSPORT 运输成本、OTHER 其他费用；首次访问/登记时按租户惰性创建，可由租户维护。
- **ProjectCostRecord**：归属 `tenant_id + project_id`；可选关联同项目同租户 `contract_id`；必须关联同租户 `cost_category_id`；`(tenant_id, project_id, cost_no)` 唯一；`amount>0`；`occurred_at`；`source_type`（默认 manual）/`source_id`；`status∈draft/submitted/confirmed/reversed`；记录各阶段操作人/时间与冲销原因。
- **CostRecordHistory**：append-only（数据库仅 SELECT/INSERT GRANT）；保存每次创建/修改/提交/确认/冲销的动作、快照 JSONB、操作人、时间。

## 3. 状态机与规则

```text
draft --submit--> submitted --confirm--> confirmed --reverse--> reversed
```

- 仅 draft 可编辑（产生历史快照与审计）；已提交/已确认不得覆盖金额或关键字段。
- 确认需 `cost.confirm` 权限；重复确认/重复冲销返回 409；冲销须填写原因，保留原记录。
- 所有金额 Decimal `NUMERIC(18,2)`，默认币种 CNY。
- 项目权限：非管理员访问未参与项目返回 404；跨租户/跨项目合同或分类关联被服务与数据库复合外键双重拒绝。

## 4. 统计口径

- `confirmed_cost` = status=confirmed 合计。
- `unconfirmed_cost` = status∈(draft,submitted) 合计。
- `reversed_cost` = status=reversed 合计。
- `total_registered_cost` = confirmed + draft + submitted（不含已冲销）。
- `by_category` 提供分类 confirmed/unconfirmed。
- 项目经营指标：`登记口径毛利 = 当前合同金额 - 累计确认成本`，仅为合同收入与已登记确认成本的差额，不等同财务净利润或正式会计利润。

## 5. 审计与权限

- 审计动作：`cost_category.created/updated`、`cost_record.created/updated/submitted/confirmed/reversed`。
- 权限：`cost.read`、`cost.manage`、`cost.confirm`；项目成员范围 + 角色权限。
