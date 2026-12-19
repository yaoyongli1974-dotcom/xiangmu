# WBS 进度成本联动设计（WBS_PROGRESS_COST_LINKAGE）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 范围：P1-E（WBS 成本归集、工程量完成率、进度偏差、成本消耗率、来源追溯）。

---

## 1. 现有数据模型（审查核实）

| 实体 | 表 | 关键字段 | 与 WBS 关联 |
|---|---|---|---|
| WBS 节点 | `wbs_nodes` | `id, tenant_id, project_id, parent_id, code, name, node_type, status, version` | 树形；唯一 `(tenant_id, project_id, code)`；复合自引用 FK `(parent_id, project_id, tenant_id)` |
| WBS 历史 | `wbs_node_history` | append-only | — |
| 工程量 | `quantity_items` | `wbs_node_id`(可空), `planned_quantity, approved_quantity, completed_quantity`, `unit` | 复合 FK 到 `wbs_nodes(id, project_id, tenant_id)` |
| 工程量进度申报 | `quantity_progress_entries` | `quantity_id, task_id(可空), quantity, status(declared/confirmed/rejected/cancelled), submitted_at, reviewed_at` | 仅 `confirmed` 计入 `completed_quantity`；有 `submitted_at/reviewed_at` |
| 任务 | `project_tasks` | `progress(0-100), status, planned_start_at/planned_end_at, actual_start_at/actual_end_at` | `task_quantity_links(task_id, quantity_id)` 关联 |
| 预算明细 | `project_budget_items` | `wbs_node_id`(可空), `quantity, unit_price, amount, cost_category_id` | 经 `project_budget_versions → project_budgets.effective_version_id` |
| 成本承诺 | `cost_commitments` | `wbs_node_id`(可空), `commitment_amount, fulfilled_amount` | — |
| 实际成本 | `cost_entries` | `wbs_node_id`(可空), `occurred_at(date), amount, entry_type, source_domain, source_id` | — |
| 历史手工成本 | `project_cost_records` | `cost_category_id`（**无 `wbs_node_id`**） | 无法归集到 WBS → 计入“未分配/无 WBS” |

**已确认**：
- `four_quadrants(group_by='wbs')` 已能返回按 WBS 的 `budget_amount / commitment_amount / actual_amount / budget_remaining / actual_over_budget`，含 `wbs_node_id=None` 的“未分配”行（`quadrants.py::four_quadrants` L266-281）。
- `cost_entries` 允许 `wbs_node_id NULL`（"无 WBS 的历史成本"）；`cost_commitments` 同。

---

## 2. 目标维度模型

```
项目
  └── WBS
       ├── 预算成本        (project_budget_items.wbs_node_id)
       ├── 承诺成本        (cost_commitments.wbs_node_id)
       ├── 实际成本        (cost_entries.wbs_node_id)
       ├── 计划工程量      (quantity_items.planned_quantity)
       ├── 批准工程量      (quantity_items.approved_quantity)
       ├── 已完成工程量    (quantity_items.completed_quantity)
       ├── 计划进度        (由任务计划日期或工程量计划推导 — 待裁定)
       ├── 实际进度        (已完成工程量 / 批准工程量；或任务 progress 聚合)
       └── 成本偏差        (budget - actual / budget - commitment)
```

---

## 3. 指标定义

| 指标 | 公式 | 来源 | 备注 |
|---|---|---|---|
| 计划工程量 | Σ `quantity_items.planned_quantity`（按 WBS 聚合其下 `quantity_items`） | `quantity_items.wbs_node_id` | 直接挂该 WBS 的量；多级 WBS 需递归聚合（见 §4） |
| 批准工程量 | Σ `approved_quantity` | 同上 | — |
| 已完成工程量 | Σ `completed_quantity` | 同上 | = 已确认进度申报累计 |
| 工程量完成率 | `completed_quantity / approved_quantity` | 同上 | `approved_quantity=0` → 不计算（null） |
| 计划进度 | `已过计划工期/总计划工期`（按任务计划 `planned_start_at/planned_end_at` 或 WBS 下任务加权）；**或** `planned_quantity / total_planned_quantity` 作为计划消耗率 | `project_tasks` / `quantity_items` | ⚠️ 两种候选，需裁定（ADR-004），且**无进度来源则不返回** |
| 实际进度 | `completed_quantity / approved_quantity`（推荐，来自已确认工程量进度） | `quantity_items` / `quantity_progress_entries` | 不得用成本消耗率代替 |
| 预算成本 | Σ `project_budget_items.amount`（有效版本） | `project_budgets`+`items` | — |
| 承诺成本 | Σ `cost_commitments.commitment_amount`（active） | `cost_commitments` | — |
| 实际成本 | Σ `cost_entries`（含冲销负向，`occurred_at` 可过滤）+ legacy（仅可归入未分配） | `cost_entries` | — |
| 成本消耗率 | `actual_amount / budget_amount` | 四区 | `budget_amount=0` → null |
| 进度偏差 | `实际进度 - 计划进度`（pp） | 上两 | 仅在两者皆可得时计算 |
| 成本偏差 | `budget_amount - actual_amount`（可另给 `budget_amount - commitment_amount`） | 四区 | — |

**强约束（来自任务书）**：
- 不得用成本消耗率代替工程进度。
- 不得用工程进度百分比计算收入或利润。
- 进度百分比必须具备可信数据来源（`quantity_progress_entries` 已确认记录或任务 progress 明确来源）。

---

## 4. 聚合与历史兼容规则

### 4.1 多级 WBS 聚合
- WBS 为树（`parent_id`）。聚合策略：**自底向上**将子节点 `quantity_items`、预算、承诺、实际汇总到父节点（`summary` 语义）；明细保留在叶节点。
- 实现：递归 CTE（`WITH RECURSIVE`）或一次取全表后在 Python 侧构建树聚合。**不做逐节点 SQL 查询（避免 N+1）**。
- 指标只在**叶节点**计算比例（避免父子重复计算同一量）；父节点展示汇总金额与汇总工程量 + 由子集派生完成率（Σ completed / Σ approved）。

### 4.2 无 WBS 的历史成本
- `cost_entries` / `cost_commitments` 的 `wbs_node_id IS NULL` → 归入 `UNALLOCATED / 未分配` 行（`four_quadrants` 已有）。
- `project_cost_records`（legacy 手工成本）无 `wbs_node_id` → 单独标注为“未分配（历史手工）”，**不强行分配**。
- 页面与接口必须**显式列出“未分配”行**，不得静默丢弃；说明口径。

### 4.3 WBS 调整后历史成本可追溯
- `wbs_nodes` 有 `status ∈ {active, archived}` 与 `version`、`wbs_node_history`（append-only）保留变更历史。
- 当 WBS 被归档/结构调整：历史 `cost_entries.wbs_node_id` 仍指向原节点（复合 FK `ondelete=RESTRICT` 防删除）；查询时：
  - 默认按当前树聚合（归档节点若仍被历史成本引用则作为独立展示项/标记 archived）；
  - 提供 `include_archived` 参数或标注“已归档节点”行；
  - 不重写历史 `wbs_node_id`（保持原值可追溯）。
- 若需将成本“重映射”到新 WBS，只能通过新的业务调整流程（本期不做自动重映射）。

### 4.4 工程量 ↔ 材料领用关联（已核实）
- **已核实（`materials/service.py:440-476`）**：`material_issue_items` 带有 `wbs_node_id`、`quantity_item_id`、`task_id`（均可空）；`create_issue` 将 `item.wbs_node_id` 传给 `ledger.post_actual(... wbs_node_id=item.wbs_node_id ...)`。因此**材料领用可携带 WBS 与工程量项关联**（由领用录入时填写；未填则 `wbs_node_id IS NULL` → 归“未分配”）。
- 同样，`subcontract_items`/`subcontract_measurement_items`/`subcontract_settlement_items` 与 `labor_contract_items`/`labor_measurements` 均带 `wbs_node_id`（可空）。
- 结论：**成本可按 WBS 归集的数据链路存在**（但依赖业务录入时填写 `wbs_node_id`）；与工程量的关联是“领用行可选引用 `quantity_item_id`”，**不是**自动数量换算，不得虚构工程量↔材料的换算关系。API 返回中加入 `allocated`/`unallocated` 标记与 `basis` 元数据。

### 4.5 统计期间对齐
- 成本实际有 `occurred_at`（date）；工程量进度有 `submitted_at/reviewed_at`（timestamp）；任务有 `planned_*/actual_*`。
- **口径**：默认“截至当前时点累计”；若提供 `date_from/date_to`：
  - `actual` 用 `occurred_at` 过滤；
  - `completed_quantity` 的期间切片**当前无直接字段**（`quantity_items.completed_quantity` 是累计余额，非期间增量）；需用 `quantity_progress_entries(status='confirmed', reviewed_at ∈ 区间)` 求和作为期间完成量（可追溯）。→ 设计上提供两种口径并标注：`cumulative`（默认）与 `period`（基于确认时间）。

---

## 5. 新接口设计（候选，最终见 API_DESIGN）

- `GET /projects/{project_id}/business/wbs-costs`
  - 参数：`date_from/date_to`（可选，仅作用于实际/进度期间口径）、`include_archived`、`depth`、`page`（大列表分页）。
  - 返回：`nodes[]`：`wbs_node_id, code, name, parent_id, level, status, planned/approved/completed_quantity, completion_rate, budget_amount, commitment_amount, actual_amount, cost_consumption_rate, variance, progress_variance`（可空项为 `null`），加 `unallocated` 行与 `basis` 元数据。
- `GET /projects/{project_id}/business/wbs-costs/{wbs_id}`
  - 明细：该 WBS 下 `quantity_items[]`、`cost_entries[]`（来源追溯 `source_domain/source_id`）、预算项、承诺项、子节点汇总。

**权限**：`business.read`（或 `cost.read`？——见 RBAC 分析统一为 `business.read` + `cost.read` 关系裁定）。**范围**：`project_data_access("business.read")`（或新增 `business.wbs.read` 若需细分——见 RBAC 分析）。

**性能**：单项目 WBS 全量查询一次取 `wbs_nodes`+`quantity_items`+`budget_items`+`cost_commitments`+`cost_entries` 分组聚合（GROUP BY wbs_node_id），避免 N+1；WBS 数量大时以递归 CTE 或内存树聚合。

---

## 6. 放弃项与限制

- v0.11.0 **不**做：进度→收入百分比确认（完工百分比法）、工程量与材料消耗的自动换算、WBS 自动重映射。
- 无进度数据的项目：进度相关指标返回 `null` 并标注“无可靠进度数据”。
- 计划进度来源存在歧义 → 列为待裁定项 ADR-004；默认建议采用**工程量计划/批准量** 或简单“任务计划日期”二选一并文档化。
