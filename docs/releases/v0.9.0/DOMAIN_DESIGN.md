# v0.9.0 领域设计（合同 · 收款 · 成本 · 企业经营工作台）

- 版本：v0.9.0
- 基线：`edd4610b4a6cf4a971c88b827a87fb2ac10bb6ca`（v0.8.0）；v0.8.1 门禁后 `bda5158`
- 原则：复用 identity/tenancy/organization/project/audit/documents/attachments/gc；不复制基础设施；不合并 BuildOrder；金额统一 `Decimal`，数据库 `NUMERIC(18,2)`。

## 1. 上下文与聚合边界

```text
Tenant
 └── Organization
      ├── TenantMembership / MembershipRole
      ├── Project (tenant_id, status, ...)
      │    ├── ProjectMembership
      │    ├── Task / Issue / Milestone / Document (既有)
      │    ├── Contracts (contracts)
      │    │    ├── ContractVersion (append-only)
      │    │    ├── ContractChange
      │    │    ├── PaymentPlan
      │    │    └── PaymentReceipt (可关联 PaymentPlan)
      │    └── ProjectCostRecord ── CostCategory
      │         └── CostRecordHistory (append-only)
      └── Workbench 只读聚合 (EnterpriseWorkbench / ProjectBusiness)
```

- **contracts 模块**：拥有 contracts、contract_versions、contract_changes、payment_plans、payment_receipts。
  - 聚合根：Contract。合同变更在审核通过事务中锁定合同并更新 `current_amount`，同时追加版本快照与审计。
  - 金额恒等式：`current_amount = original_amount + Σ(approved changes.amount_delta)`；`outstanding = current_amount - 有效收款(active)合计`。
  - 合同状态：`draft → submitted → active | rejected`（另有 `cancelled`/`expired` 数据状态约束）。只有 `draft` 可编辑；只有 `submitted` 可审核；审核通过写 v1 版本快照。
  - 变更状态：`draft → submitted → approved | rejected`（`cancelled` 可存）。仅 `submitted` 可审核；仅 `approved` 影响当前金额；审批前不进入经营统计；重复审批返回 409。
  - 付款计划：非取消计划合计不得超 `current_amount`；合同变更导致当前金额下降时，若低于计划合计则拒绝变更（409 `change_conflicts_with_payment_plans`），避免计划失去一致性。
  - 收款：仅 `active` 合同可登记；`PaymentReceipt.status = active | reversed`；冲销保留原记录并记录原因/操作人/时间；累计收款按 active 记录求和；单计划累计不得超计划金额；合同累计不得超当前合同金额；`idempotency_key` 租户内唯一，重复提交返回已有记录；收款流水为人工登记（非银行确认流水）。
  - 计划状态为派生值：`cancelled`（显式取消）→ `received`（剩余≤0）→ `overdue`（计划日期<今日且剩余>0）→ `partially_received`（已收>0）→ `pending`。
- **cost 模块**：拥有 cost_categories、project_cost_records、cost_record_history。
  - CostCategory 为租户级数据；首次读取/登记时按租户惰性预置 7 个默认分类（LABOR/MATERIAL/EQUIPMENT/SUBCONTRACT/MACHINERY/TRANSPORT/OTHER），可维护/归档。
  - ProjectCostRecord 状态机：`draft → submitted → confirmed → reversed`；仅 `draft` 可编辑；确认后不可覆盖金额，只能冲销；修改/提交/确认/冲销均追加 `cost_record_history` 快照与审计。
  - 统计口径：`confirmed_cost`=confirmed；`unconfirmed_cost`=draft+submitted；`reversed_cost`=reversed；`total_registered_cost`=confirmed+draft+submitted；`registered_gross_margin = current_contract_amount - confirmed_cost`（明确为登记口径，不等同财务利润）。
- **workbench 模块**：只读聚合，不拥有业务表。
  - 数据可见范围：tenant_owner/tenant_admin 查看租户全量（`scope=tenant`）；其他用户仅 active ProjectMembership 所属项目（`scope=projects`）；无项目返回 0；跨租户/越权项目返回 404。
  - 指标：项目总数/在建/完工/暂停；合同原始/变更/当前金额；计划收款；有效收款；待收款；累计确认成本；未确认成本；登记口径毛利；风险数量。
  - 风险（均基于真实数据）：`contract_missing`、`contract_incomplete`、`overdue_payment_plan`、`overdue_receivable`、`pending_contract_change`、`cost_over_contract`、`abnormal_project_status`。

## 2. 权限模型

新增 9 个权限（目录总 77 个）：`contract.read`、`contract.manage`、`contract.review`、`payment.read`、`payment.manage`、`cost.read`、`cost.manage`、`cost.confirm`、`business.read`。
- tenant_owner / tenant_admin：全部。
- project_manager（项目范围）：9 项全部。
- member / viewer / quality_inspector：合同/收款/成本读权限（`contract.read`、`payment.read`、`cost.read`）。
- 项目级访问：对合同/收款/成本行执行 `project_access_by_row`（项目成员关系 + 角色权限）；非管理员访问未参与项目统一 404。
- 企业经营工作台 `/workbench/enterprise` 需 `business.read`（租户权限或项目角色授予）；`/workbench/summary` 延续 v0.8.1 策略。

## 3. 事务一致性、并发与幂等

- 合同审核、变更审核：`SELECT ... FOR UPDATE` 锁定合同行；状态校验防重复审批；变更审批在一个事务内完成变更状态、合同 `current_amount`、版本快照、审计。
- 付款计划创建/修改：锁合同汇总已计划金额并验证上限。
- 收款登记：锁合同行；支持 `Idempotency-Key` 请求头（租户唯一）；校验计划上限与合同上限；计划/合同/收款/审计同事务提交。
- 成本确认/冲销：状态机校验；历史快照与审计同事务。
- 金额计算全部 Decimal 并量化 0.01，禁止浮点。

## 4. 明确不在本轮范围

财务总账、银行流水自动对账、发票全生命周期、税务、采购供应链、库存、劳务实名制/工资、完整 ERP、可配置 BPM、BI 自助分析、BuildOrder 合并或集成实现。
