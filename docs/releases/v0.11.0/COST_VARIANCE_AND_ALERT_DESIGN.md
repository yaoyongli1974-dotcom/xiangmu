# 成本偏差与经营预警设计（COST_VARIANCE_AND_ALERT_DESIGN）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 范围：P1-B（成本偏差分析 + 预警规则/实例/状态机/去重/处理/审计）。**方案，不实施。**

---

## 1. 成本偏差模型

### 1.1 数据来源（全部复用 v0.10，不新建金额表）

| 维度 | 来源 | 现成能力 |
|---|---|---|
| 项目 | `four_quadrants` 总览 | `budget_amount`/`commitment_amount`/`actual_amount`/`open_commitment_amount`/`paid_amount` 等 |
| 成本科目 | `four_quadrants(group_by='category')` | `by_category[]` 行：`budget_amount/commitment_amount/actual_amount/budget_remaining/actual_over_budget` |
| WBS | `four_quadrants(group_by='wbs')` | `by_wbs[]` 行（含 `wbs_node_id=None` 的“未分配”） |
| 来源域 | `cost_entries.source_domain` | `material_issue` / `subcontract_settlement` / `labor_settlement`（+ `legacy_manual` 单独） |
| 时间序列 | `cost_entries.occurred_at` | 按日/月聚合 |

### 1.2 偏差指标（增量计算，不落新表，按需查询）

| 代码 | 名称 | 公式 |
|---|---|---|
| `BUDGET_VS_COMMITMENT` | 预算-承诺偏差（额/率） | `budget - commitment`；`(budget - commitment)/budget` |
| `BUDGET_VS_ACTUAL` | 预算-实际偏差 | `budget - actual` |
| `COMMITMENT_VS_ACTUAL` | 承诺-实际偏差 | `commitment - actual` |
| `BUDGET_CONSUMPTION` | 预算消耗比例 | `actual / budget` |
| `COMMITMENT_CONSUMPTION` | 承诺消耗比例 | `commitment / budget` |
| `ACTUAL_TREND` | 实际成本增长趋势 | 分期 actual 环比增长率 |
| `OPEN_COMMITMENT_TREND` | 未履约承诺变化 | 分期 `open_commitment_amount`（需期间快照或事件推算，见 §2.6） |
| `CATEGORY_VARIANCE` | 成本科目偏差 | 按科目 `budget - actual` |
| `WBS_VARIANCE` | WBS 分项偏差 | 按 WBS `budget - actual` |
| `SOURCE_VARIANCE` | 来源域偏差 | 材料/分包/劳务分域 actual 与对应预算/承诺对比 |

### 1.3 面向 API 的偏差视图（候选，见 `API_DESIGN.md`）

- `GET /projects/{project_id}/business/cost-variance`：项目级偏差总览 + 维度排行（`dimension=category|wbs|source`，`date_from/date_to` 仅作用于 actual）。
- `GET /projects/{project_id}/business/cost-trend`：`granularity=month|week`，返回 `occurred_at` 聚合的 `actual`（+ 可选 `commitment` 增量）。
- 复用 `four_quadrants`：`cost-variance` 编排在 `cost` 模块内新增只读函数（`cost/variance.py`），由 `workbench` 或 `cost` 路由暴露，不重复计算。

---

## 2. 预警体系

### 2.1 是否持久化实例？——**决策：是（P1-B 必做）**

即时计算的条件（现有 `enterprise_workbench` 7 类风险、`cost_summary` 3 条）无法满足：处理人、处理状态、处理意见、关闭、审计、去重、升级、恢复。因此需要**持久化预警实例**，规则可先以内置常量（code/阈值/等级）驱动，**先不做完整可视化规则编辑器**（JSON 规则表可承载内置规则）。

**最小表集合（只建必要表，不一次性建 5 张）**：

| 表 | 必要性 | 说明 |
|---|---|---|
| `business_alert_rules` | 必要 | 规则定义（编码/名称/作用域/条件/阈值/严重级别/启停/版本）。内置 seed 规则由此表管理，阈值可按租户覆盖（`tenant_id` 可空=全局默认 + 租户覆盖行），避免硬编码。 |
| `business_alert_instances` | 必要 | 预警实例子：`rule_code`、`tenant_id`、`project_id`、`scope_type`(project/category/wbs)、`scope_id`、`severity`、`status`（state machine）、`fingerprint`（去重键）、`first_triggered_at`、`last_evaluated_at`、`trigger_count`、`last_value`、`threshold`、`assignee_user_id`、`resolved_by`、`resolved_at`、`resolve_note`、`closed_at`。 |
| `business_alert_events` | 必要（append-only） | 状态流转/重新触发/升级/恢复/关闭的处理历史 + 审计对证：`instance_id`、`event_type`、`from_status`、`to_status`、`actor_user_id`、`note`、`snapshot`(JSONB)、`created_at`。 |

**明确不做**（v0.11.0）：`business_alert_actions`（处理动作可并入 `events` 的 `event_type=action/assign/resolve`）、`business_alert_assignments`（单人指派字段足够，不做多人转派表）。→ 即 **3 张表**，而非 5 张。

### 2.2 候选规则（内置 seed，可经规则表启停/阈值覆盖）

| 规则编码 | 名称 | 适用范围 | 触发条件（阈值可配） | 默认严重度 |
|---|---|---|---|---|
| `COMMITMENT_OVER_BUDGET` | 承诺成本超预算 | 项目/科目/WBS | `commitment_amount > budget_amount * (1 + tolerance)`（默认 0%） | high |
| `ACTUAL_OVER_BUDGET` | 实际成本超预算 | 项目/科目/WBS | `actual_amount > budget_amount * (1 + tolerance)` | high |
| `COST_BURN_EXCEEDS_PROGRESS` | 成本消耗率高于进度消耗率 | 项目/WBS | `actual/budget > progress_rate + delta`（默认 delta 10pp；**进度需可信来源，见 WBS 文档；无进度不触发**） | medium |
| `CATEGORY_PERSISTENT_OVERSPEND` | 某成本科目持续超支 | 科目 | 科目 `actual > budget` 连续 N 次评估（默认 3 期/天） | medium |
| `OPEN_COMMITMENT_GROWTH` | 未履约承诺异常增长 | 项目 | `open_commitment` 环比增长 > X%（默认 20%） | medium |
| `MATERIAL_ISSUE_GROWTH` | 材料领用成本异常增长 | 项目/材料 | 期间领用成本环比 > X% | medium |
| `SUBCONTRACT_LABOR_OVER_BUDGET` | 分包/劳务结算超预算 | 项目/分包/劳务 | 对应来源域 actual > 预算/承诺 | medium |
| `BUDGET_ADJUST_FREQUENCY` | 预算调整频率异常 | 项目 | 期间内有效调整次数 > N（默认 3） | low |
| `EAC_OVER_BUDGET` | 预计完工成本超过预算 | 项目 | `EAC > budget` | high |
| `OVERDUE_PAYABLE` | 逾期应付 | 项目/往来方 | 存在逾期未付应付（`due_date < today`） | high |
| `PAYMENT_APPLICATION_STALE` | 付款申请长期未审批 | 项目 | 申请 `submitted` 超过 N 天 | low |

> 规则编码稳定、不可改名；阈值参数化。新增规则须登记到本表并更新迁移 seed。

### 2.3 预警实例状态机

```
             trigger(满足条件且无活跃实例)
   (none) ──────────────────────────────▶ OPEN
    ▲                                      │ assign
    │ close(已关闭)                         ▼
  CLOSED ◀── resolve(已处理) ── ASSIGNED / OPEN ── escalate ─▶ ESCALATED
    ▲                                      │
    │                                       └─ auto_recover(条件恢复) ─▶ RECOVERED
    │                                                                    │
    └─────────────────(条件重新满足 => 新建实例，fingerprint 复用/新周期)◀─┘
```

状态集合：`OPEN`（新触发）→ `ASSIGNED`（已指派处理人）→ `RESOLVED`（已处理待复核/已关闭）｜`ESCALATED`（升级）｜`RECOVERED`（条件自动恢复）｜`CLOSED`（人工关闭）。

- 只允许的有向流转在服务内强校验（非法流转返回 `409 invalid_state`）。
- 每次流转写 `business_alert_events`（append-only，`app_runtime` 仅 SELECT/INSERT，无 UPDATE/DELETE）。
- **不自动修改**预算/合同/成本/支付任何数据（预警只读评估 + 写预警域自己的表）。

### 2.4 去重（关键）

- **实例唯一指纹** `fingerprint = sha256(rule_code | tenant_id | project_id | scope_type | scope_id)`。
- **活跃实例唯一**：同 `fingerprint` 且 `status ∈ {OPEN, ASSIGNED, ESCALATED}` 的实例最多 1 条（部分唯一索引 `WHERE status IN (...)`）。再次满足条件时只**更新** `last_evaluated_at/last_value/trigger_count`，**不新建**。
- 恢复后转 `RECOVERED/CLOSED`；若条件再次满足，允许新建实例（新周期），历史保留。
- 并发扫描：评估以 `INSERT ... ON CONFLICT (fingerprint) WHERE active DO UPDATE` 或 `SELECT ... FOR UPDATE` 保证唯一；见 §2.7 并发。

### 2.5 升级与恢复

- **升级**：`trigger_count ≥ N` 或持续超过 X 天且未 RESOLVED → `ESCALATED`（提升严重度/通知责任人），写 event。
- **自动恢复**：评估时若条件不再满足，`OPEN/ASSIGNED/ESCALATED → RECOVERED`，写 event（`event_type='auto_recover'`）；随后可 `CLOSED`。
- **关闭**：人工 `POST .../resolve`（RESOLVED/CLOSED），需 `business.alert.manage`，写 event + audit。
- **去重周期**：评估任务（见 §2.7）以 `evaluation_key = date`（或 `tenant_id+project_id+period`）保证同一周期不重复产生。

### 2.6 触发时机（两种，均不实时阻塞业务写事务）

1. **按需/只读评估**：`GET /business/alerts` 可触发“轻评估”或读取已评估结果（建议：读接口**不写**，评估由定时/显式触发）。
2. **定时扫描**：新增后台任务（复用现有调度/CLI 方式，不引入消息中间件/微服务）按 `tenant × project` 扫描规则，写实例/事件。评估以“每项目一次四区汇总”批量化，避免逐科目 N+1。

> 未履约承诺增长趋势若无历史快照，需评估周期性快照（可基于已有 `cost_commitment_history` 的 `created_at` 与变更快照推算，或追加轻量快照）——列入待裁定项（见 `RISK_REGISTER.md`）。

### 2.7 并发与幂等

- 评估任务以 `(tenant_id, project_id, period)` 唯一锁（advisory lock 或 `evaluation_runs` 轻量行）防重复评估。
- 实例 upsert 用唯一指纹 + 部分唯一索引；状态流转使用 `SELECT ... FOR UPDATE` 行锁 + 版本/状态校验。
- 指派/处理接口需权限 `business.alert.manage`，幂等（同请求重复返回当前状态）。

### 2.8 审计

- 复用 `audit_events`：`business_alert.assigned / resolved / escalated / recovered / closed`，附 `project_id`、`instance_id`、`rule_code`。
- `business_alert_events` 自身为 append-only 历史，供预警详情页时间线展示。

---

## 3. 数据表设计草案（供 DATABASE_CHANGE_PLAN 迁移）

```sql
business_alert_rules(
  id uuid pk, tenant_id uuid null,          -- null=全局默认，非空=租户覆盖
  code varchar(64) not null, name varchar(200) not null,
  scope_type varchar(16) not null,          -- project|category|wbs|partner
  condition_expr jsonb not null,            -- 结构化条件（metric/operator/threshold）
  severity varchar(16) not null,            -- low|medium|high
  enabled boolean not null default true,
  version integer not null default 1,
  created_at/updated_at timestamptz,
  unique(tenant_id, code)  -- 允许租户覆盖
)
business_alert_instances(
  id uuid pk, tenant_id uuid not null, project_id uuid not null,
  rule_code varchar(64) not null, scope_type varchar(16) not null, scope_id uuid null,
  fingerprint varchar(64) not null,
  severity varchar(16) not null,
  status varchar(16) not null,              -- OPEN|ASSIGNED|ESCALATED|RESOLVED|RECOVERED|CLOSED
  trigger_count integer not null default 1,
  first_triggered_at timestamptz not null, last_evaluated_at timestamptz not null,
  last_value numeric(18,2), threshold numeric(18,2),
  assignee_user_id uuid null, resolved_by uuid null, resolved_at timestamptz, resolve_note varchar(1000),
  closed_at timestamptz,
  created_at/updated_at timestamptz,
  unique(id, tenant_id),
  FK(project_id, tenant_id)->projects(id, tenant_id),
  FK(assignee_user_id)->users(id), FK(resolved_by)->users(id),
  CHECK(status in (...)), CHECK(severity in (...)),
  partial unique (fingerprint) WHERE status in ('OPEN','ASSIGNED','ESCALATED'),
  index(tenant_id, project_id, status), index(project_id, rule_code)
)
business_alert_events(
  id uuid pk, tenant_id uuid not null, project_id uuid not null, instance_id uuid not null,
  event_type varchar(32) not null,          -- trigger|assign|escalate|recover|resolve|close|note
  from_status varchar(16), to_status varchar(16) not null,
  actor_user_id uuid null, note varchar(1000), snapshot jsonb,
  created_at timestamptz not null default now(),
  FK(instance_id, tenant_id, project_id)->business_alert_instances(id, tenant_id, project_id),
  index(instance_id, created_at)
)
```

- 全部表：RLS `ENABLE+FORCE`、租户隔离策略、`forbid_tenant_id_change()` 触发器、`app_runtime` 最小授权；`business_alert_events` 为 append-only（仅 SELECT/INSERT）。
- 金额字段 `numeric(18,2)`，禁 float。

---

## 4. 阈值与边界原则

- 所有阈值可配置但不强制“规则编辑器 UI”；内置规则 seed 于迁移，默认阈值写在本表 §2.2。
- 分母为 0（无预算/无进度）→ 不触发对应规则、不计算比例，返回 `null`/“不适用”。
- `COST_BURN_EXCEEDS_PROGRESS` 依赖可信进度来源；若项目无工程量/进度数据则**跳过**，不得用成本消耗率冒充进度（见 WBS 文档）。

## 5. 与现有即时风险的关系（收敛）

- v0.10 的即时风险（`enterprise_workbench.risks`、`cost_summary.risks`）在 v0.11.0 **保留兼容**，但页面主展示切换为持久化预警实例；在 `VERSION_SCOPE.md` 明确二者关系（即时风险 = 轻量派生；预警实例 = 可处理闭环）。
- 不删除现有风险字段（向后兼容），但统一术语与口径在 `API_DESIGN.md` 说明。
