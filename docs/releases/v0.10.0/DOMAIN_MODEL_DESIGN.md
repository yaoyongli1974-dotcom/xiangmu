# v0.10.0 领域模型设计

- 依据：真实代码审查（见 `BASELINE_AUDIT_REPORT.md`）与目标架构决策（见 `PRODUCT_ARCHITECTURE_REVIEW.md`）
- 所有业务表遵循：UUID 主键；金额 `NUMERIC(18,2)`；数量 `NUMERIC(18,4)`；单价 `NUMERIC(18,4)`；库存平均成本 `NUMERIC(18,6)`；币种 `CHAR(3)`；时间 `TIMESTAMPTZ`；审计与历史表追加写入。
- 所有项目级表带 `tenant_id`、`project_id`，并使用复合外键 `(project_id, tenant_id) REFERENCES projects(id, tenant_id)`（或对应父表复合唯一键），防止跨租户关联。

---

## 1. 通用约定

### 1.1 通用字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | `UUID PK` | 服务端生成 |
| `tenant_id` | `UUID NOT NULL` | RLS 租户键，触发器禁止修改 |
| `project_id` | `UUID`（项目级对象必填） | 项目隔离 |
| `*_no` | `VARCHAR(64)` | 业务编号，`UNIQUE (tenant_id, project_id?, *_no)` |
| `created_at` / `updated_at` | `TIMESTAMPTZ NOT NULL` | 服务端默认/更新 |
| `created_by` / `updated_by` | `UUID` | 用户 ID |
| `status` | `VARCHAR(32)` | 状态机枚举，服务端校验 |
| `version` | `INTEGER DEFAULT 1` | 乐观/变更版本号（需要时） |
| `description` / `reason` | `TEXT` | 业务说明/调整/冲销原因 |

流水表（库存流水、审计、成本归集）采用专门结构：不可物理删除，不提供 DELETE 接口；冲销使用反向记录。

### 1.2 复合完整性约束

- 父表至少具有 `UNIQUE (id, tenant_id)`；项目级父表还具有 `UNIQUE (id, project_id, tenant_id)`；
- 子表用复合外键引用父表，数据库层拒绝跨租户/跨项目挂接；
- 所有租户内业务编号唯一约束、幂等键 `UNIQUE (tenant_id, idempotency_key)`（幂等键非空时）；
- 外键默认不级联删除；禁止物理删除业务单据。

### 1.3 新增领域模块结构

```text
backend/app/modules/
  partners/      # 统一往来方主数据
  budget/        # 预算与目标成本
  procurement/   # 采购需求、订单、验收、退货
  subcontract/   # 分包合同、变更、计量、结算
  materials/     # 材料目录、仓库、库存、入库/领用/退库
  labor/         # 劳务合同、班组、工作量、结算
  payables/      # 应付、付款申请、支付、冲销
  cost/          # 既有 + 统一归集、四区汇总、对账
  workbench/     # 既有 + 四区经营分析
```

---

## 2. partners 领域

### 2.1 `business_partners`

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `id` | UUID | PK |
| `tenant_id` | UUID | NOT NULL |
| `partner_no` | VARCHAR(64) | UNIQUE(tenant_id, partner_no) |
| `name` | VARCHAR(200) | NOT NULL |
| `partner_category` | VARCHAR(32) | CHECK IN ('supplier','subcontractor','labor','other') |
| `credit_code` | VARCHAR(32) NULL | 统一社会信用代码，可选，普通非敏感 |
| `contact_name` | VARCHAR(100) NULL | |
| `contact_phone` | VARCHAR(50) NULL | |
| `address` | VARCHAR(500) NULL | |
| `status` | VARCHAR(16) | active/disabled |
| `remark` | TEXT NULL | |
| `created_by/updated_by/created_at/updated_at` | | |

- 无 `project_id`（租户级主数据，可在多项目复用）；
- 敏感字段（身份证、银行账户）v0.10.0 不采集；若未来采集必须单独授权/脱敏/审计；
- 生命周期：创建 → 启用/禁用；禁用后不可被新单据选择，但历史单据仍可展示。

---

## 3. budget 领域

### 3.1 `project_budgets`

每个项目一个预算头：

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `id` | UUID | PK |
| `tenant_id` | UUID | |
| `project_id` | UUID | UNIQUE(tenant_id, project_id) |
| `currency` | CHAR(3) | 默认 CNY |
| `status` | VARCHAR(16) | active/archived |
| `effective_version_id` | UUID NULL | FK 到 `project_budget_versions(id, tenant_id)` |
| 审计字段 | | |

### 3.2 `project_budget_versions`

| 字段 | 类型 | 约束/说明 |
| --- | --- | --- |
| `id` | UUID | PK |
| `tenant_id` | UUID | |
| `project_id` | UUID | 复合 FK |
| `budget_id` | UUID | FK(tenant_id) |
| `version_no` | INTEGER | UNIQUE(budget_id, version_no) |
| `status` | VARCHAR(16) | draft/submitted/approved/rejected/superseded/cancelled |
| `change_type` | VARCHAR(16) | initial/adjustment |
| `reason` | TEXT NULL | 调整原因（调整版本必填） |
| `tax_included` | BOOLEAN | 金额口径是否含税，默认 true；全版本/明细一致 |
| `total_amount` | NUMERIC(18,2) | 服务端由明细汇总，CHECK >= 0 |
| `submitted_by/submitted_at` | UUID/TIMESTAMPTZ | |
| `reviewed_by/reviewed_at/review_comment` | | |
| `created_by/updated_by/created_at/updated_at` | | |

**数据库约束**：部分唯一索引 `UNIQUE (tenant_id, budget_id) WHERE status = 'approved'`，保证每预算仅一个生效版本。审批通过时同事务把原 `approved` 版本置 `superseded`，再置新版本 `approved` 并更新 `project_budgets.effective_version_id`（在同一事务中先 supersede 后 approve 避免唯一冲突）。

### 3.3 `project_budget_items`

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `id` / `tenant_id` / `project_id` / `version_id` | UUID | 复合 FK 到版本 |
| `line_no` | INTEGER | UNIQUE(version_id, line_no) |
| `cost_category_id` | UUID | FK 到 `cost_categories(id, tenant_id)` 必填 |
| `wbs_node_id` | UUID NULL | 复合 FK 到 `wbs_nodes(id, project_id, tenant_id)` |
| `name` | VARCHAR(200) | NOT NULL |
| `unit` | VARCHAR(16) NULL | |
| `quantity` | NUMERIC(18,4) | >= 0 |
| `unit_price` | NUMERIC(18,4) | >= 0 |
| `amount` | NUMERIC(18,2) | 服务端计算 = round(quantity*unit_price, 2)，CHECK >=0 |
| `tax_included` | BOOLEAN | 继承版本 |
| `remark` | TEXT NULL | |

- 同一版本内同一科目/WBS可多行；汇总按科目、WBS聚合；
- 审批后版本明细不可修改；新版本通过复制后修改生成。

### 3.4 `project_budget_adjustments`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` / `tenant_id` / `project_id` / `budget_id` | UUID | |
| `adjustment_no` | VARCHAR(64) | UNIQUE(tenant_id, project_id, adjustment_no) |
| `base_version_id` | UUID | 调整所基于的生效版本 |
| `result_version_id` | UUID NULL | 审批时创建的草稿→提交版本关联 |
| `reason` | TEXT | NOT NULL |
| `status` | VARCHAR(16) | draft/submitted/approved/rejected/cancelled |
| `submitted_by/at`, `reviewed_by/at`, `review_comment` | | |

调整记录可附 `project_budget_adjustment_items`（`adjustment_id`, `budget_item_id`, `delta_amount`, `delta_quantity`, `delta_unit_price`, `reason`），审批时应用到新版本。

### 3.5 `project_budget_approvals`

追加审批历史：`id, tenant_id, project_id, version_id, adjustment_id NULL, actor_user_id, actor_membership_id, decision(approved/rejected), comment, decided_at`。

### 3.6 生命周期/约束

- 初始预算：草稿编辑明细 → 提交 → 审批通过（成为生效版本）；
- 调整：基于生效版本创建调整 → 提交 → 审批通过生成新版本（旧版本 `superseded`，保留全部明细/历史）；
- 被驳回版本保留；同一时间仅一个 draft/submitted 调整可针对同一预算操作（服务层校验 + 部分唯一索引可选）；
- `budget_remaining = effective total_amount - actual_amount`（按项目、科目、WBS 汇总）。

---

## 4. procurement 领域

### 4.1 表清单

```text
purchase_requests        purchase_request_items
purchase_orders          purchase_order_items
purchase_order_changes   purchase_order_change_items   (订单变更/版本差额)
purchase_receipts        purchase_receipt_items
purchase_returns         purchase_return_items
```

### 4.2 `purchase_requests` / `purchase_request_items`

- 头：`request_no` 租户/项目唯一；`project_id`；`status` draft/submitted/approved/rejected/cancelled；`requested_by`、`needed_date`、`reason`、提交/审批字段。
- 行：`line_no`、`material_id`（可空，服务/非库存项可空）、`description`、`unit`、`quantity NUMERIC(18,4)>0`、`estimated_unit_price NUMERIC(18,4)>0`、`estimated_amount NUMERIC(18,2)`（服务端计算）、`wbs_node_id`、`quantity_item_id`、`task_id`（可空，复合项目 FK）。
- 审批后不可改；可从批准的采购需求创建采购订单（记录 `purchase_request_id`）。

### 4.3 `purchase_orders` / `purchase_order_items`

- 头：`order_no` 唯一；`project_id`；`supplier_partner_id` → `business_partners`（须 supplier 分类且 active）；`purchase_request_id NULL`；`contract_no`/`contract_name` 可选参考字段；`currency`；`tax_included`；`order_amount NUMERIC(18,2)`（服务端由行汇总）；`status` draft/submitted/approved/rejected/cancelled/closed；`order_date`、`expected_delivery_date`、`payment_terms`（文本条件，v0.10.0 不自动生成付款计划）、`change_version`、审批字段。
- 行：`line_no`、`material_id`（库存材料必须指定）、`item_name`、`spec`、`unit`、`quantity`、`unit_price`、`amount`（服务端计算）、`wbs_node_id`、`quantity_item_id`、`task_id`、`received_quantity NUMERIC(18,4) DEFAULT 0`（可重算/校验汇总）、`accepted_quantity`、`cancelled_quantity`。
- 约束：`0 <= 累计有效验收数量 <= 订单行数量`；验收数量不得超过剩余可验收数量。
- 状态与承诺：
  - `draft`：不计承诺；
  - `submitted`：仅计入“待审批承诺”（单独展示，不进入有效承诺）；
  - `approved`：有效承诺 = 订单当前有效金额 − 已验收/已取消冲减部分（口径见四区设计）；
  - `cancelled`：剩余未验收部分释放承诺，已验收/入库/已付款事实保留；
  - `closed`：全部验收或手工关闭。

### 4.4 `purchase_order_changes` / `purchase_order_change_items`

- 变更单：`change_no` 唯一、`order_id`、`reason`、`status` draft/submitted/approved/rejected/cancelled、审批字段、`amount_delta`（服务端汇总）。
- 变更行：`order_item_id`、`delta_quantity`、`delta_unit_price` 或 `new_quantity`、`new_unit_price`、`delta_amount`；审批后更新原订单行与订单金额，保留历史变更快照。
- 已验收数量不得因变更被降到低于累计有效验收数量。

### 4.5 `purchase_receipts` / `purchase_receipt_items`

- 头：`receipt_no` 唯一；`order_id`；`project_id`；`supplier_partner_id`；`warehouse_id`（材料入库仓库）；`received_at`；`status` posted/reversed（验收一次过账；撤销需生成反向记录）；`idempotency_key` UNIQUE(tenant_id,key)、`request_fingerprint`；`posted_by/at`。
- 行：`order_item_id`、`material_id`、`quantity NUMERIC(18,4)>0`、`unit`、`unit_price`（取订单行单价，记录快照）、`amount`（服务端计算）、`wbs_node_id`、`task_id`、`rejected_quantity`（可简化为仅合格验收进入入库；不合格走退货/拒收记录）。
- 规则：部分到货支持多次验收；`quantity <= 订单行剩余可验收量`；同一 `Idempotency-Key` 重复提交返回原结果；验收与材料入库在同一事务中完成（调用 `materials.receive_from_purchase`）；
- 验收成本口径：库存入库形成资产（`IN` 流水），**不**直接写项目实际成本；若为不入库的直接现场消耗类采购（如服务），需按业务类型另行明确进入实际成本，v0.10.0 首期对可入库材料统一走库存后再领用。

### 4.6 `purchase_returns` / `purchase_return_items`

- 关联原验收单/行与库存流水：`return_no`、`receipt_id`、`order_id`、`warehouse_id`、`status` posted/reversed、`reason`、`idempotency_key`；
- 数量 `<=` 该验收行可退数量（已扣已退）；同事务生成库存反向流水与应付/承诺调整，不删除原验收/入库。

### 4.7 采购闭环与应付

- 验收后可按合同/验收条款生成应付（`payables`）：应付金额依据实际验收数量×约定单价/条款，不得直接取订单总额；允许 `generate_payable` 在验收过账时自动生成（一条验收单对应一笔应付或按到期日拆分，需记录 `source_domain='purchase_receipt'`）；
- 付款申请与支付由 `payables` 统一处理。

---

## 5. subcontract 领域

### 5.1 表清单

```text
subcontracts              subcontract_items
subcontract_changes       subcontract_change_items
subcontract_measurements  subcontract_measurement_items
subcontract_settlements   subcontract_settlement_items
```

### 5.2 `subcontracts` / `subcontract_items`

- 头：`subcontract_no` 唯一；`project_id`；`subcontractor_partner_id` → partners（subcontractor，active）；`subcontract_name`；`scope_description`；`contract_amount NUMERIC(18,2)`（由明细服务端汇总或总价合同校验）；`currency`；`tax_included`；`start_date/end_date`；`payment_terms`；`status` draft/submitted/approved/rejected/cancelled/terminated/closed；审批字段；`change_version`；`idempotency_key`。
- 行：`line_no`、`item_name`、`spec`、`unit`、`quantity NUMERIC(18,4)`、`unit_price NUMERIC(18,4)`、`amount NUMERIC(18,2)`（服务端计算）、`wbs_node_id`、`quantity_item_id`、`task_id`、`measured_quantity`（累计已确认/已结算数量，服务端维护）、`settled_quantity`（已结算数量，服务端维护）。
- 无 `contracts` 表混用；可选 `reference_contract_id` 仅参考。

### 5.3 `subcontract_changes` / `subcontract_change_items`

- 同采购订单变更模式：`change_no`、`reason`、`status`、`amount_delta`、审批后更新合同金额/明细并保留历史；变更导致金额或范围变化必须走变更审批，分包结算不得超过合同有效范围；超范围必须先走变更审批。

### 5.4 `subcontract_measurements` / `subcontract_measurement_items`

- 头：`measurement_no` 唯一；`subcontract_id`；`period_start/period_end` 或 `measured_date`；`status` draft/submitted/confirmed/rejected/cancelled；`submitted_by/at`、`reviewed_by/at`、`review_comment`；`total_amount NUMERIC(18,2)`；`version`；`idempotency_key`。
- 行：`subcontract_item_id`、`wbs_node_id`、`quantity_item_id`、`task_id`（可空）、`quantity NUMERIC(18,4)>0`、`unit`、`unit_price`（取合同行价快照）、`amount`（服务端计算）、`evidence_document_id` / 说明（关联工程证据，如验收记录/现场照片/任务）。
- 规则：
  - 申报的累计确认数量 `<= 合同行有效数量 + 已批准变更增量`；
  - 已确认工程量不可直接覆盖；复核/调整生成新计量单或反向调整单，保留原记录；
  - `confirmed` 后写入的已确认工程量可作为结算依据；同一计量行不得重复结算；
  - 必须关联施工执行数据来源（可填写 `task_id`/`wbs_node_id`/`quantity_item_id` 或证据附件；弱电/智能化场景建议绑定任务或 WBS）。

### 5.5 `subcontract_settlements` / `subcontract_settlement_items`

- 头：`settlement_no` 唯一；`subcontract_id`；`status` draft/submitted/confirmed/rejected/cancelled；`settlement_amount NUMERIC(18,2)`；`reason`；审批字段；`idempotency_key`；`payable_id NULL`（生成应付后关联）。
- 行：`settlement_id`、`subcontract_item_id`、`measurement_item_id`（必填，唯一约束防重复结算：`UNIQUE (tenant_id, measurement_item_id) WHERE status NOT IN ('rejected','cancelled')` 或在服务层+唯一约束保证）、`quantity`（<= 计量行的未结算数量）、`unit_price`、`amount`（服务端计算）。
- 规则：
  - 只能引用 `confirmed` 的计量行；
  - 结算数量不得超过计量行已确认未结算数量；
  - 结算批准后更新合同行 `settled_quantity` 并生成/关联应付款（`source_domain='subcontract_settlement'`）；
  - 已结算金额与已支付金额分离；付款走 `payables`；
  - 冲销/调整保留历史，不删除已确认记录。

---

## 6. materials 领域

### 6.1 主数据

- `material_categories`：`id, tenant_id, code, name, parent_id NULL, status, sort_no`；租户内 `code` 唯一；首期可内置弱电/智能化常用分类。
- `material_units`：`id, tenant_id, code, name, precision(0-4)`, `status`；用于数量单位与精度校验。
- `materials`：`id, tenant_id, material_code UNIQUE(tenant_id, material_code), name, spec, brand, base_unit_id, auxiliary_unit_id NULL, category_id, technical_params JSONB/TEXT, status active/disabled, remark, created_by/updated_at`。
  - 首期资料覆盖：网线、光缆、光纤跳线、配线架、信息模块、交换机、摄像机、门禁控制器、读卡器、电源、机柜、桥架、管材、线槽、接插件、辅材等；
  - **不等于** `equipment` 工程设备台账；两者独立生命周期。

### 6.2 仓库与库存

- `warehouses`：`id, tenant_id, project_id, warehouse_no UNIQUE(tenant, project, no), name, location, status active/disabled`。
  - v0.10.0 仓库归属项目（支持一项目多仓），简化项目级权限与成本归集；库存查询按项目过滤。
- `material_stock_balances`：`id, tenant_id, project_id, warehouse_id, material_id, unit, quantity_on_hand NUMERIC(18,4), avg_unit_cost NUMERIC(18,6), total_value NUMERIC(18,2), version, updated_at`；
  - `UNIQUE (tenant_id, warehouse_id, material_id)`；CHECK `quantity_on_hand >= 0`（未经授权禁止负库存；v0.10.0 不允许负库存，特殊调整需通过盘点/调整角色显式操作）；仅库存服务可写，禁止直接 UPDATE 绕过流水。
- `material_stock_transactions`（追加流水，事实真源）：
  - `id, tenant_id, project_id, warehouse_id, material_id, txn_no UNIQUE(tenant, txn_no), txn_type`（`purchase_receipt / project_issue / project_return / purchase_return / adjustment_in / adjustment_out / reversal_in / reversal_out`）、`direction IN/OUT`、`quantity NUMERIC(18,4)>0`、`unit`、`unit_cost NUMERIC(18,6)`、`amount NUMERIC(18,2)`、`balance_quantity_after NUMERIC(18,4)`、`balance_value_after NUMERIC(18,2)`、`source_domain`、`source_id`、`source_line_id`、`reverses_txn_id NULL`、`occurred_at`、`created_by`、`created_at`、`idempotency_key`（唯一）；
  - 唯一过账约束：`UNIQUE (tenant_id, source_domain, source_id, source_line_id, txn_type)`（冲销除外，使用 `reverses_txn_id` 唯一）防重复过账。

### 6.3 业务单据

- `material_receipts` / `material_receipt_items`：关联 `purchase_receipt_id`/`purchase_receipt_item_id`（必须来自采购验收）、仓库、材料、数量、单位成本、金额；状态 `posted/reversed`；与采购验收同事务写入；一个采购验收行不得重复入库。
- `material_issues` / `material_issue_items`：项目领用；头 `issue_no`、`warehouse_id`、`project_id`、`status posted/reversed`、`issued_at`、`issued_to`（班组/任务/WBS 说明）、`idempotency_key`；行 `material_id`、`quantity`、`unit`、`unit_cost`（出库时移动加权平均）、`amount`、`wbs_node_id`、`quantity_item_id`、`task_id`。过账时锁定余额行，校验库存充足，写 `OUT` 流水、更新余额、调用 `cost` 写入实际成本（`source_domain='material_issue'`）。
- `material_returns` / `material_return_items`：项目退库，必须关联原领用记录/领用行（`issue_id`、`issue_item_id`），数量 `<=` 原领用未退数量；写 `IN` 流水，按原领用出库单价冲减实际成本（写反向成本记录，不删除原归集）；可退至原仓库。
- `material_adjustments` / `material_adjustment_items`：库存调整（盘点差异最小版），记录原因、调整前后数量/金额，写 `adjustment_in/out` 流水并审计；需 `materials.adjust` 权限。
- 库存转移（`transfer_out`/`transfer_in`）表与流程在 v0.10.0 可预留表/仅基础实现，不建设复杂多仓调拨；若实现必须同一事务生成转出+转入两条流水。

### 6.4 移动加权平均计价

- 入库（采购验收/其他入库）：`new_value = old_value + receipt_qty * receipt_unit_cost`；`new_qty = old_qty + receipt_qty`；`new_avg = new_value / new_qty`；
- 领用出库：`issue_unit_cost = current avg_unit_cost`；`issue_amount = round(issue_qty * avg_unit_cost, 2)`；减少 qty 与 value；平均单价不变；若出清则 amount 使用剩余 `total_value` 清尾差，确保余额归零；
- 退库：按原领用单价入库冲减；采购退货：按原验收单价/当前平均处理并明确差额，确保库存价值不为负；调整记录差额；
- 精度：qty 4 位，avg 6 位，金额 2 位；服务端统一 Decimal 计算，尾差按行/单据归集。
- 并发：所有库存变动对余额行 `SELECT ... FOR UPDATE`（或按 `(warehouse_id, material_id)` 排序锁定），保证并发领用不超发、不出现负库存。

### 6.5 库存对账

- 余额表可由流水重建：`SUM(in) - SUM(out)` 与余额一致；总价值与流水累计一致（考虑计价精度规则）；
- 对账检查：余额非负；余额=流水累计；采购验收数量=入库数量（扣除退货）；领用数量=已领用成本对应数量；退库<=领用。

---

## 7. labor 领域

### 7.1 表清单

```text
labor_teams             labor_contracts          labor_contract_items
labor_contract_changes  labor_contract_change_items
labor_work_records      labor_measurements       labor_measurement_items
labor_settlements       labor_settlement_items
```

### 7.2 `labor_teams`

- 租户级：`id, tenant_id, team_no UNIQUE(tenant,no), name, leader_name, contact_phone, partner_id NULL (FK business_partners, category labor), status active/disabled, remark`；
- 不采集无关个人敏感信息（身份证、银行卡、工资明细）。

### 7.3 `labor_contracts` / `labor_contract_items`

- 头：`labor_contract_no` 唯一（项目内）；`project_id`；`labor_partner_id`（FK partners，labor）；`team_id`（可选，FK labor_teams，同租户）；`contract_name`；`work_scope`；`pricing_mode`（quantity/daywork/hourly 等枚举，v0.10.0 至少支持 quantity 与 daywork/hourly 记录型，但金额计算统一由行单价×确认数量/工日）；`contract_amount NUMERIC(18,2)`；`currency`；`tax_included`；`start_date/end_date`；`payment_terms`；`status` draft/submitted/approved/rejected/cancelled/terminated/closed；审批字段；`change_version`；`idempotency_key`。
- 行：`line_no, item_name, unit, quantity NUMERIC(18,4), unit_price NUMERIC(18,4), amount NUMERIC(18,2)`（服务端计算）、`wbs_node_id`、`quantity_item_id`、`task_id`、`confirmed_quantity`、`settled_quantity`。
- 变更表同分包模式：审批后调整有效范围与金额，保留历史。

### 7.4 `labor_work_records`

- 班组/现场工作量原始记录：`record_no` 唯一；`project_id`；`labor_contract_id`；`contract_item_id`；`team_id`；`work_date`；`quantity NUMERIC(18,4)>0`；`unit`；`description`；`wbs_node_id`/`quantity_item_id`/`task_id` 可空；`evidence_note`/`evidence_document_id`；`status` recorded/submitted/confirmed/rejected/cancelled；`submitted_by/at`、`reviewed_by/at`、`review_comment`；`version`；`idempotency_key`。
- 规则：工作量必须关联有效劳务合同行；单条记录可经审核确认（confirmed 后不可覆盖，调整走新记录/反向记录）；也可由 `labor_measurements` 汇总多条已提交记录。

### 7.5 `labor_measurements` / `labor_measurement_items`

- 计量单：`measurement_no` 唯一；`labor_contract_id`；`status` draft/submitted/confirmed/rejected/cancelled；`period_start/period_end`；`total_amount`；审批字段；`idempotency_key`。
- 明细：`labor_contract_item_id`、`work_record_id`（可空，若汇总多条则通过关联表或明细多行引用）、`quantity`、`unit_price`、`amount`、`wbs_node_id`、`task_id`；确认数量不得超过合同行有效数量 − 已确认数量；同一 `work_record_id` 不可重复计量（唯一约束或服务校验）。
- 确认后锁定；复核调整生成新计量/反向记录。

### 7.6 `labor_settlements` / `labor_settlement_items`

- 同分包结算：`settlement_no`、`labor_contract_id`、`status` draft/submitted/confirmed/rejected/cancelled、`settlement_amount`、`reason`、审批字段、`payable_id NULL`；
- 明细引用 `confirmed` 的计量行/工作量，`quantity <= 未结算数量`；唯一约束防同一计量行重复结算；批准后更新已结算数量并入统一应付款；不建工资/个税/社保/代发。

---

## 8. payables 领域

### 8.1 表清单

```text
accounts_payable              payable_items
payment_applications          payment_application_items
supplier_payments             supplier_payment_items
payment_reversals             payment_reversal_items
```

### 8.2 `accounts_payable` / `payable_items`

- 头（每笔来源形成的应付单）：
  - `payable_no UNIQUE(tenant_id, project_id, payable_no)`；
  - `project_id`、`counterparty_id`（FK partners）、`currency`；
  - `source_domain`（purchase_receipt / subcontract_settlement / labor_settlement / other_approved）、`source_id`、`source_document_no`；
  - `total_amount NUMERIC(18,2)>0`（来源确认金额）；
  - `applied_amount NUMERIC(18,2) DEFAULT 0`（已提交/审批中/已批付款申请占用额，口径明确：**已申请金额**=有效未取消申请金额之和，见下）；
  - `approved_amount`（已批准但未支付金额？为避免混淆，建议头表只存 `total_amount` 与 `paid_amount`，派生字段由查询汇总：申请/批准/支付从子表计算，必要时维护 `paid_amount` 缓存并 CHECK `0 <= paid_amount <= total_amount`）；
  - 简化设计：头字段 `total_amount`, `paid_amount NUMERIC(18,2) DEFAULT 0`, `status` open/partially_paid/paid/cancelled；`applied_amount`/`approved_amount` 通过 SQL 聚合 payment_application_items 计算，避免并发维护不一致；
  - `due_date`、`description`、`created_by/at/updated_at`；`UNIQUE(tenant_id, source_domain, source_id)` 可结合来源行（若一来源生成一笔应付；若需拆分到多到期日，则以 `source_line_id` 唯一：`UNIQUE(tenant_id, source_domain, source_id, source_line_id)` 其中行可为 0 表示头级）。
- 行 `payable_items`：
  - `id, tenant_id, project_id, payable_id, line_no, source_line_id, description, amount NUMERIC(18,2)>0, paid_amount NUMERIC(18,2) DEFAULT 0, due_date, status open/partial/paid/cancelled`；
  - CHECK `0 <= paid_amount <= amount`；
  - 付款申请/支付按 `payable_item_id` 分配，防止超额。

### 8.3 `payment_applications` / `payment_application_items`

- 头：`application_no` 唯一；`project_id`；`counterparty_id`；`currency`；`status` draft/submitted/approved/rejected/cancelled；`total_applied_amount NUMERIC(18,2)`（服务端汇总）；`total_approved_amount NUMERIC(18,2) NULL`（审批后汇总；审批可逐行批准或整单批准，v0.10.0 简化为整单审批并按行全额批准，若需部分批准则行级审批字段）；`submitted_by/at`、`reviewed_by/at`、`review_comment`；`idempotency_key`、`request_fingerprint`；`created_by`。
- 行：`application_item_id` 自身 id、`application_id`、`payable_item_id`、`applied_amount NUMERIC(18,2)>0`、`approved_amount NUMERIC(18,2) NULL`；
- 约束：
  - 只能引用同一 `tenant_id`、`project_id`、`counterparty_id`、`currency` 的应付明细（服务校验 + 数据冗余字段检查）；
  - 同一 `payable_item_id` 在有效申请（draft/submitted/approved 且未支付/未取消）下的 `applied_amount` 合计不得超过应付明细未申请余额（已申请占用规则：提交后占用，驳回/取消释放）；
  - 审批不得改变已批准金额超过申请额；已批准未支付金额计入“已批准付款金额”，但**不**计入已支付；
  - 状态由服务端验证；草稿可改（若未提交）；提交后不可直接改金额。

### 8.4 `supplier_payments` / `supplier_payment_items`

- 头：`payment_no` 唯一；`project_id`；`counterparty_id`；`currency`；`application_id`（FK，须 status=approved，且未支付余额>0）；`amount NUMERIC(18,2)>0`；`paid_at`；`payment_method`；`reference_no`；`voucher_document_id NULL`（关联 documents 元数据/附件）；`status` posted（原始支付不可修改）；`idempotency_key` UNIQUE(tenant,key)、`request_fingerprint`；`recorded_by/created_by/created_at`；
- 行：`payment_id, payable_item_id, amount NUMERIC(18,2)>0`，合计=头金额，且每行 `<=` 对应申请行批准额 − 已支付额；
- 规则：
  - 支付登记必须检查申请状态 approved、批准金额、未支付余额；
  - 同事务锁定应付相关行（按 id 升序）、付款申请行、支付记录；
  - 更新应付明细/头 `paid_amount`、申请与应付状态（部分/全部）；
  - 支付登记成功才计入 Paid 区；
  - 幂等：相同 key+相同载荷返回已创建支付；不同载荷返回 409；并发同 key 通过唯一约束保证只创建一笔。

### 8.5 `payment_reversals` / `payment_reversal_items`

- 头：`reversal_no` 唯一；`payment_id`；`project_id`；`amount NUMERIC(18,2)>0`（支持全额/部分冲销，累计冲销不超过原支付金额）；`reason`；`reversed_at`；`reversed_by`；`idempotency_key`；`created_at`；
- 行：`payment_id`、`payable_item_id`、`amount`（<= 对应支付行未冲销金额）；
- 规则：
  - 保留原 `supplier_payments` 记录，不删除/不改原支付状态为已删除（可保留 `status=posted`，有效支付=支付−冲销）；
  - 冲减应付已支付金额，必要时状态回退 open/partially_paid；
  - 已冲销金额不可再次冲销；冲销不自动恢复已取消的申请，如需再次付款需重新申请（或按业务规则明确：若原 application 未取消，可在其批准余额内重新支付）；
  - 冲销与新增支付并发时按统一锁顺序串行，保证有效支付不超过应付/申请金额。

### 8.6 应付账龄与往来汇总

- 按 `due_date` 与当前日期计算：未到期、逾期 1–30、31–60、61–90、90+；
- 供应商往来汇总：按 `counterparty_id` 汇总应付总额、已付、未付、已申请、已批准；
- 采购/分包/劳务各自只调用 `payables.create_payable_from_*`，不得自建支付表。

---

## 9. cost 领域扩展

### 9.1 保留既有表

- `cost_categories`、`project_cost_records`、`cost_record_history` 保留，语义不变；仅作为“手工成本登记”与历史兼容。
- 新域不得使用 `project_cost_records.source_type/source_id` 自由文本关联；新归集表拥有来源强类型列与唯一约束。

### 9.2 新增 `cost_commitments`

投影/台账，记录有效承诺及履约消耗：

| 字段 | 说明 |
| --- | --- |
| `id, tenant_id, project_id` | |
| `source_domain` | `purchase_order / subcontract / labor_contract / other` |
| `source_id, source_line_id, source_version` | 来源单据/行/版本 |
| `cost_category_id, wbs_node_id NULL` | 维度（行继承） |
| `commitment_amount NUMERIC(18,2)` | 当前有效承诺额 |
| `fulfilled_amount NUMERIC(18,2) DEFAULT 0` | 已验收/已确认计量/已结算等履约消耗额（口径按来源定义，明确记录 `fulfilled_basis`） |
| `status` | active/cancelled/closed |
| `currency` | |
| `UNIQUE (tenant_id, source_domain, source_id, source_line_id)` | 防重复归集 |

- 有效承诺 = `status='active'` 的 `commitment_amount`；未履约承诺 = `fulfilled_amount < commitment_amount` 的差额（按来源定义：验收/计量/结算确认后消耗，不因订单取消抹去已履行部分）；
- 订单/合同变更审批时通过 `cost` 服务写差额/更新版本历史，保留历史归集（追加 `cost_commitment_history` 或事件快照）；
- 待审批承诺（采购订单/合同 submitted 状态）由业务表查询单独展示，不写有效承诺台账。

### 9.3 新增 `cost_entries`（业务驱动实际成本）

| 字段 | 说明 |
| --- | --- |
| `id, tenant_id, project_id` | |
| `entry_no UNIQUE(tenant, project, entry_no)` | |
| `entry_type` | `actual / reversal` |
| `source_domain` | `material_issue / material_return / subcontract_measurement? or settlement / labor_settlement / manual_other ...`（明确按成本确认节点：分包结算确认、劳务结算确认；材料领用确认） |
| `source_id, source_line_id, source_version` | 强类型来源 |
| `cost_category_id` | 非空，映射系统科目（材料/分包/劳务等） |
| `wbs_node_id NULL` | 可空维度 |
| `amount NUMERIC(18,2)` | 正数；反向记录 `entry_type='reversal'` 并增加 `reverses_entry_id` |
| `currency` | |
| `occurred_at` | 业务发生日期 |
| `status` | posted（追加即生效；冲销用反向记录）；可保留 `posted/reversed` 便于查询但不可物理删除 |
| `description`, `created_by`, `created_at` | |
| `reverses_entry_id NULL` | 冲销关联 |
| `idempotency_key` / `UNIQUE (tenant_id, source_domain, source_id, source_line_id, entry_type)` | 防重复归集（反向记录使用唯一 `reverses_entry_id`） |

- 所有实际成本写入必须经 `cost.post_actual(...)` 在调用方同一事务完成；
- 事务内按来源唯一键幂等：已存在则校验金额一致后返回既有记录，不一致报冲突，不重复记账；
- 分包/劳务实际成本确认节点建议统一为**结算确认**（避免计量确认+结算重复计入实际）；如企业口径要求计量确认即确认成本，则必须确保结算只做应付不再二次计入实际，设计中默认以结算确认为准并记录 `cost_recognition_point` 配置（项目级/租户级固定，v0.10.0 默认为结算确认）。材料实际成本确认为**项目领用**；退库冲减。

### 9.4 四区查询与汇总

- 不新建不可维护的汇总表作为事实；初期通过索引化聚合查询 + 可选可重建投影表 `project_cost_summary_projection`（仅在性能验收不足时引入，必须有重建/对账接口）；
- 支持按项目、成本科目、WBS 维度输出四区 JSON（字段见 `COST_FOUR_QUADRANTS_DESIGN.md`）。

### 9.5 对账表

- `cost_reconciliation_runs`：`id, tenant_id, project_id, run_no, status completed/failed, started_at/finished_at, created_by, summary JSONB`；
- `cost_reconciliation_issues`：`id, tenant_id, project_id, run_id, check_code, severity, source_domain, source_id, expected_amount, actual_amount, difference_amount, details JSONB, status open/resolved/ignored, resolution_note, resolved_by/at`；
- 不对差异自动静默修正；解决需显式操作并审计。

---

## 10. workbench 领域扩展

- 保留现有 `/api/v1/workbench/*` 字段与行为（旧 `margin` 语义仍是合同额 − 确认成本，以免破坏既有用户）；
- 新增 `/api/v1/projects/{project_id}/business-summary`（或 `/workbench/projects/{id}/cost-summary`）返回四区汇总；
- `/api/v1/workbench/enterprise` 扩展可选四区指标，权限继续 `business.read` + 项目范围控制；明细下钻仍需各模块读权限；
- 汇总查询避免 N+1，使用批量 SQL 聚合与索引；
- 允许时间维度（按 occurred_at / paid_at / etc. 的日期过滤）及项目集合过滤；统计口径与筛选字段写入 API 文档。

---

## 11. 关系总览

```text
projects ──< wbs_nodes / quantity_items / tasks
   │
   ├──< project_budgets ──< budget_versions ──< budget_items
   ├──< purchase_orders ──< purchase_receipts ──< material_receipts ──< material_stock_transactions
   │        │                                         │
   │        └──< accounts_payable ──< payable_items ──< payment_application_items ──< payment_applications
   │                                                                   │
   ├──< subcontracts ──< measurements ──< settlements ──< payables ──────┼──< supplier_payments ──< payment_reversals
   ├──< labor_contracts ──< work_records ──< measurements ──< settlements ┘
   ├──< material_issues ──< material_returns
   │
   └── cost_commitments / cost_entries / legacy project_cost_records ──> business summary

business_partners <── suppliers/subcontractors/labor parties (all via partner_id)
```

---

## 12. 生命周期与不可变性要点

1. 业务单据审批后金额/数量不可原地修改，只能通过变更单/新版本/冲销；
2. 追加历史表只允许 INSERT/SELECT（数据库授权层面限制）；
3. 支付/收款/库存流水/成本归集不允许物理删除；
4. 已确认工程量、结算、支付保留原记录，冲销/反向记录关联原记录；
5. 预算生效版本不可覆盖，调整必须新版本；
6. 所有状态由服务端校验并有审计事件。
