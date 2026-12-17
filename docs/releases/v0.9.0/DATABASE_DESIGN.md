# v0.9.0 数据库设计

- Migration：`0017_v090_business`（down_revision `0016_v080_document_lifecycle`）
- 新增 8 张业务表，全部含 `tenant_id`、`id UUID`、`created_at/updated_at`（append-only 表仅 `created_at`），全部启用 `ENABLE + FORCE RLS`、策略 `p_<table>_tenant_isolation`（`app_current_tenant()`）、`forbid_tenant_id_change()` 触发器；应用运行角色 `app_runtime` 非表 owner。
- 租户归属通过复合外键 `(id, tenant_id)` / 同项目复合外键 `(id, project_id, tenant_id)` 保证跨租户/跨项目引用失败。

## 1. 新增表

| 表 | 归属模块 | 关键字段 | 约束 / 索引 | 写权限 |
| --- | --- | --- | --- | --- |
| `contracts` | contracts | tenant_id, project_id, contract_no, contract_name, contract_type, counterparty_name/type, signed_at/effective_at/expired_at, original_amount/current_amount NUMERIC(18,2), currency, status, description, created_by | UNIQUE(tenant_id,project_id,contract_no)；FK `(project_id,tenant_id)`→projects；CHECK status∈draft/submitted/active/rejected/cancelled/expired；CHECK type 枚举；CHECK 金额≥0；indexes tenant_id、project_id、(tenant_id,status) | SELECT/INSERT/UPDATE/DELETE |
| `contract_versions` | contracts | tenant_id, contract_id, version_no, change_summary, snapshot JSONB, created_by | UNIQUE(contract_id,version_no)；FK `(contract_id,tenant_id)`→contracts；indexes tenant_id、contract_id | SELECT/INSERT（append-only） |
| `contract_changes` | contracts | tenant_id, contract_id, change_no, change_type, change_reason, amount_delta, proposed_amount, status, submitted_by/at, reviewed_by/at, review_comment, effective_at, created_by | UNIQUE(contract_id,change_no)；FK contract tenant；CHECK status∈draft/submitted/approved/rejected/cancelled；CHECK proposed_amount≥0；indexes tenant_id、contract_id、status | SELECT/INSERT/UPDATE/DELETE |
| `payment_plans` | contracts | tenant_id, contract_id, plan_no, installment_name, planned_amount, planned_date, condition_description, status, created_by | UNIQUE(contract_id,plan_no)；FK contract tenant；CHECK planned_amount>0；indexes tenant_id、contract_id | SELECT/INSERT/UPDATE/DELETE |
| `payment_receipts` | contracts | tenant_id, contract_id, payment_plan_id nullable, receipt_no, received_amount, received_at, payment_method, reference_no, description, status active/reversed, idempotency_key, reversed_at/by/reason, recorded_by | UNIQUE(contract_id,receipt_no)；UNIQUE(tenant_id,idempotency_key)；FK contract/plan tenant；CHECK status∈active/reversed；CHECK received_amount>0；indexes tenant_id、contract_id、payment_plan_id | SELECT/INSERT/UPDATE/DELETE（业务只做状态冲销，不物理删除） |
| `cost_categories` | cost | tenant_id, code, name, description, status active/archived, sort_no | UNIQUE(tenant_id,code)；CHECK status 枚举；index tenant_id | SELECT/INSERT/UPDATE/DELETE |
| `project_cost_records` | cost | tenant_id, project_id, contract_id nullable, cost_category_id, cost_no, cost_name, amount, currency, occurred_at, source_type, source_id, description, status draft/submitted/confirmed/reversed, recorded/submitted/confirmed/reversed 人/时间, reversal_reason | UNIQUE(tenant_id,project_id,cost_no)；FK project/contract/category 同租户；CHECK status 枚举；CHECK amount>0；indexes tenant_id、project_id、contract_id、category_id、status | SELECT/INSERT/UPDATE/DELETE（已确认不可改金额） |
| `cost_record_history` | cost | tenant_id, record_id, action, snapshot JSONB, actor_user_id | FK record tenant；indexes tenant_id、record_id | SELECT/INSERT（append-only） |

## 2. 迁移行为

- `upgrade()`：建表 → 索引/约束 → 启用/强制 RLS + 策略 + 不可变租户触发器 → GRANT（append-only 表仅 SELECT/INSERT）→ 向内置角色授予 9 个新权限（owner/admin 全部；project_manager 全部；member/viewer/quality_inspector 授予 contract.read/payment.read/cost.read）。
- `downgrade()`：按依赖逆序删表（history→records→categories→receipts→plans→changes→versions→contracts），并清理新权限的 role_permissions 与 permissions 行；既有数据/表不受影响。
- 已验证：`alembic upgrade head` 从 0016 升级成功、`downgrade 0016` 成功、再升级成功；`tests/db/` 迁移升级/降级/RLS 测试通过。
- 既有迁移文件未修改。

## 3. 数据一致性与并发

- 金额列统一 `NUMERIC(18,2)`，应用层 Decimal 量化 0.01。
- 合同审核/变更审批/收款登记在事务内 `SELECT ... FOR UPDATE` 锁合同行；`payment_receipts(tenant_id,idempotency_key)` 防止重复登记；状态机 CHECK/应用双重校验防止重复审批。
- 历史表 append-only 权限由数据库 GRANT 限制，仅允许追加。
- 未确认成本（draft/submitted）与确认成本（confirmed）分口径统计，冲销（reversed）保留可追溯记录。
