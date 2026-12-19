# 数据库变更计划（DATABASE_CHANGE_PLAN）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb` ｜ Alembic HEAD `0020_v010_business_tables`
> 原则：**不改 0001–0020 已发布迁移**；新迁移从 `0021_...` 起；向前兼容 v0.10.0 数据；金额 `NUMERIC`；所有新表 RLS `ENABLE+FORCE` + 租户不可变触发器 + 最小授权；append-only 历史。

---

## 1. 复用现有表（不新建）

| 能力 | 复用表 | 备注 |
|---|---|---|
| 四区指标（预算/承诺/实际/已支付） | `project_budgets`、`project_budget_versions`、`project_budget_items`、`cost_commitments`、`cost_entries`、`accounts_payable`、`payable_items`、`payment_applications(_items)`、`supplier_payments(_items)`、`payment_reversals(_items)`、`project_cost_records` | 只读聚合（新增只读查询函数） |
| 成本偏差 | 同上 + `cost_commitment_history`、`cost_record_history` | 查询时计算 |
| 应付账龄/资金预测 | `payable_items`(`due_date`)、`accounts_payable`、`payment_applications(_items)`、`supplier_payments`、`payment_reversals`、`contracts.payment_plans` | 查询时计算；无应付付款计划表（ADR-003） |
| 变更分析 | `contract_changes`+`contract_versions`、`purchase_order_changes`、`subcontract_changes`、`labor_contract_changes`、`cost_commitment_history` | 查询时聚合；需补 `effective_at` 字段（见 §2） |
| WBS 进度成本 | `wbs_nodes`、`wbs_node_history`、`quantity_items`、`quantity_progress_entries`、`quantity_progress_history`、`project_tasks`、`task_quantity_links`、`cost_entries.wbs_node_id`、`cost_commitments.wbs_node_id`、`project_budget_items.wbs_node_id` | 查询时聚合（递归 CTE/内存树） |
| 经营看板 | 上述 + `contracts`、`payment_plans`、`payment_receipts` | 只读 |

---

## 2. 需要的新表 / 字段（最小化）

### 2.1 新表：经营预警（P1-B，3 张）

参见 `COST_VARIANCE_AND_ALERT_DESIGN.md §3`：

| 表 | 用途 | 必要性 |
|---|---|---|
| `business_alert_rules` | 规则定义/阈值/启停/版本（含租户覆盖） | 规则可配置、可审计；禁止硬编码阈值 |
| `business_alert_instances` | 预警实例（去重指纹、状态机、指派、处理） | 持久化预警实例（处理/状态/审计必需） |
| `business_alert_events` | 实例状态流转/处理历史（append-only） | 审计与时间线；append-only |

**明确不建**：`business_alert_actions`（并入 events）、`business_alert_assignments`（单 assignee 字段足够）。

### 2.2 新增字段：变更生效时间（P1-D）

| 表 | 新列 | 类型 | 回填 |
|---|---|---|---|
| `purchase_order_changes` | `effective_at` | `TIMESTAMPTZ NULL` | 既有 `status='approved'` 行回填 `reviewed_at` |
| `subcontract_changes` | `effective_at` | `TIMESTAMPTZ NULL` | 同上 |
| `labor_contract_changes` | `effective_at` | `TIMESTAMPTZ NULL` | 同上 |

- 审批函数在 `approve` 分支写 `effective_at = reviewed_at`（或 payload 指定日期）。
- 若裁定不做（降级为用 `reviewed_at` 近似），则不迁移；本计划建议**做**（小改动、支撑统一生效口径）。

### 2.3 可选/暂缓

| 候选 | 决策 | 说明 |
|---|---|---|
| `payable_payment_plans`（应付付款计划） | **v0.11.0 不建**（ADR-003） | 以参数化预测 `forecast_payment` 表达；预算/人力有限；如后续需精确计划再建 |
| `cash_planning_snapshots`（资金需求日快照） | **P2/延后** | 预测可实时计算；只有做趋势才需要 |
| `business_alert_rule_overrides` | 不建 | 由 `business_alert_rules.tenant_id NULL/非空` 承载租户覆盖 |
| `change_impact` 汇总表 | 不建 | 查询时聚合四域 |
| `cost_variance_snapshots` | 不建 | 查询时计算；如性能不足再议 |

---

## 3. 迁移设计

### 3.1 迁移顺序（建议）

| Revision | 内容 | 依赖 |
|---|---|---|
| `0021_v011_alert_tables` | 新建 `business_alert_rules`/`business_alert_instances`/`business_alert_events` + 约束/索引/RLS/触发器/授权 + seed 内置规则（全局 `tenant_id NULL`） | 0020 |
| `0022_v011_change_effective_at` | 给三张 `*_changes` 加 `effective_at` + 回填 approved 行 | 0021 |
| `0023_v011_permissions` | 权限目录新增 `business.alert.read`/`business.alert.manage`/`business.cashflow.read`（seed 到 `permissions` 表 + 角色映射：tenant_owner/tenant_admin 全部、project_manager 三项） | 0022 |

> 也可合并为一个 `0021_v011_business_intelligence`；按团队发布习惯裁定。本计划建议 **最多 2–3 个迁移**、顺序如上、均可 downgrade（drop 新表/列/权限 seed）且**不影响既有数据**。

### 3.2 表结构要点（约束/RLS/授权）

```text
business_alert_rules:
  PK id; tenant_id UUID NULL (FK tenants.id, NULL=全局默认)
  code VARCHAR(64) NOT NULL; name VARCHAR(200) NOT NULL
  scope_type VARCHAR(16) NOT NULL CHECK (scope_type IN ('project','category','wbs','partner'))
  condition_expr JSONB NOT NULL DEFAULT '{}'
  severity VARCHAR(16) NOT NULL CHECK (severity IN ('low','medium','high'))
  enabled BOOLEAN NOT NULL DEFAULT true
  version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1)
  created_at/updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
  UNIQUE (tenant_id, code)        -- 注意 tenant_id NULL 与唯一性的处理：可用 UNIQUE INDEX 或生成列
  -- RLS: ENABLE+FORCE, 策略 tenant_id = app_current_tenant() OR tenant_id IS NULL（全局规则可读）
```

> 注意：`tenant_id NULL` 的全局默认规则与 RLS `tenant_id = app_current_tenant()` 冲突 → 需要**专门策略**：`SELECT` 允许 `tenant_id IS NULL OR tenant_id = app_current_tenant()`；写仅租户行。实施时验证 RLS 测试（不要照抄其他表的单一策略）。

```text
business_alert_instances:
  PK id; tenant_id UUID NOT NULL; project_id UUID NOT NULL
  rule_code VARCHAR(64) NOT NULL
  scope_type VARCHAR(16) NOT NULL; scope_id UUID NULL
  fingerprint VARCHAR(64) NOT NULL
  severity VARCHAR(16) NOT NULL CHECK (...)
  status VARCHAR(16) NOT NULL CHECK (status IN ('OPEN','ASSIGNED','ESCALATED','RESOLVED','RECOVERED','CLOSED'))
  trigger_count INTEGER NOT NULL DEFAULT 1
  first_triggered_at TIMESTAMPTZ NOT NULL
  last_evaluated_at TIMESTAMPTZ NOT NULL
  last_value NUMERIC(18,2) NULL; threshold NUMERIC(18,2) NULL
  assignee_user_id UUID NULL REFERENCES users(id)
  resolved_by UUID NULL REFERENCES users(id)
  resolved_at TIMESTAMPTZ NULL; resolve_note VARCHAR(1000) NULL; closed_at TIMESTAMPTZ NULL
  created_at/updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
  UNIQUE (id, tenant_id)
  UNIQUE (id, project_id, tenant_id)
  FK (project_id, tenant_id) -> projects(id, tenant_id)
  UNIQUE INDEX ... ON (fingerprint) WHERE status IN ('OPEN','ASSIGNED','ESCALATED')  -- 活跃唯一
  INDEX (tenant_id, project_id, status)
  INDEX (project_id, rule_code)
  -- RLS: ENABLE+FORCE 租户隔离 + forbid_tenant_id_change 触发器
```

```text
business_alert_events:
  PK id; tenant_id UUID NOT NULL; project_id UUID NOT NULL; instance_id UUID NOT NULL
  event_type VARCHAR(32) NOT NULL; from_status VARCHAR(16) NULL; to_status VARCHAR(16) NOT NULL
  actor_user_id UUID NULL REFERENCES users(id)
  note VARCHAR(1000) NULL; snapshot JSONB NULL
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
  FK (instance_id, tenant_id, project_id) -> business_alert_instances(id, tenant_id, project_id)
  INDEX (instance_id, created_at)
  -- RLS: ENABLE+FORCE + 租户触发器 + append-only 授权 (app_runtime SELECT, INSERT only)
```

### 3.3 必需项清单（对照任务书 §5.5）

- 主键、唯一约束（如上）。
- 复合外键 `(project_id, tenant_id) → projects(id, tenant_id)`、`(instance_id, tenant_id, project_id) → instances(...)`。
- CHECK 状态/等级/版本/非负。
- 索引：`(tenant_id, project_id, status)`、`(project_id, rule_code)`、`(instance_id, created_at)`、活跃指纹部分唯一索引。
- RLS：`ENABLE + FORCE`、策略（租户隔离；规则表特殊读策略）。
- 租户不可变触发器：`trg_<table>_tenant_immutable BEFORE UPDATE ... EXECUTE forbid_tenant_id_change()`。
- 最小授权：`app_runtime` SELECT/INSERT/UPDATE（events 仅 SELECT/INSERT）；`REVOKE DELETE, TRUNCATE`；`backup_operator SELECT`。
- append-only：`business_alert_events` 仅 SELECT/INSERT（`app_runtime` 及 `restore_operator` 不授 UPDATE/DELETE）。
- 幂等：活跃实例唯一索引 + `fingerprint`；评估任务用 advisory lock / 唯一评估键防并发重复。
- 并发：状态流转 `SELECT ... FOR UPDATE` + 状态校验。
- 审计：`audit_events`（现有）。
- 金额 `NUMERIC(18,2)`，禁止 float。

### 3.4 数据迁移风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| `tenant_id NULL` 全局规则与 RLS 策略 | 规则不可读或越权 | 定制读策略 + RLS 测试（`tests/security`）；规则主体由 seed 写入 |
| `effective_at` 回填 | 历史 approved 变更时间口径 | 回填 `reviewed_at`；NULL 兜底；迁移幂等（`IF NOT EXISTS`/条件回填） |
| 新权限 seed 冲突 | 已存在同名权限 | `INSERT ... ON CONFLICT DO NOTHING`（参照 0006 现有 seed 写法） |
| 迁移后旧代码 | 向前兼容（新列可空、新表不影响旧路径） | 旧代码不依赖新列/表；downgrade 可逆 |
| 权限角色映射影响现有用户 | 新增权限被授予 tenant_admin/owner 自动（角色 `_all()`）；对 project_manager 是新授权 | 测试断言角色权限变化；审计 |
| `0021` 迁移与 0006 权限种子重复 | 权限计数 | 测试断言权限总数 111 → 114 |

---

## 4. 迁移校验（实施阶段）

- `tests/db/test_migration_fresh_install.py`、`test_migration_upgrade.py`、`test_rls_migrations.py` 需覆盖 0021–0023（fresh + upgrade，旧库→新库）。
- 新增 `tests/security`：新表 RLS 运行时（`app_runtime` 非 owner）跨租户 SELECT=0；append-only 不可 UPDATE/DELETE。
- 数据迁移演练：v0.10.0 数据（确认 404 测试基线库）升级后仍通过既有集成测试。
- 版本一致性脚本检查 v0.11.0（实施时更新 VERSION 等）。
