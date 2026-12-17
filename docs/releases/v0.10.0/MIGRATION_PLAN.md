# v0.10.0 数据库迁移计划

- 基线 head：`0018_v091_receipt_fingerprint`
- 原则：**不修改已发布迁移 0001–0018**；所有新结构通过独立 Alembic 迁移 `0019+` 增量添加；不删除/重建既有业务数据；兼容从 v0.9.1 数据库升级和空库完整迁移。

---

## 1. 迁移分组建议

| 迁移序号（建议） | 范围 | 主要对象 |
| --- | --- | --- |
| `0019_v010_budget` | 预算与目标成本 + 权限目录增量（首批） | `project_budgets`, `project_budget_versions`, `project_budget_items`, `project_budget_adjustments`, `project_budget_adjustment_items`, `project_budget_approvals`；新增权限种子（可拆独立权限迁移或按阶段追加） |
| `0020_v010_cost_foundation` | 成本统一归集/对账基础 | `cost_commitments`, `cost_commitment_history`, `cost_entries`, `cost_reconciliation_runs`, `cost_reconciliation_issues`；相关权限 |
| `0021_v010_partners_procurement` | 往来方与采购 | `business_partners`, `purchase_requests/items`, `purchase_orders/items`, `purchase_order_changes/items`, `purchase_receipts/items`, `purchase_returns/items` |
| `0022_v010_subcontract` | 分包 | `subcontracts/items`, `subcontract_changes/items`, `subcontract_measurements/items`, `subcontract_settlements/items` |
| `0023_v010_materials` | 材料与库存 | `material_categories`, `material_units`, `materials`, `warehouses`, `material_stock_balances`, `material_stock_transactions`, `material_receipts/items`, `material_issues/items`, `material_returns/items`, `material_adjustments/items` |
| `0024_v010_labor` | 劳务 | `labor_teams`, `labor_contracts/items`, `labor_contract_changes/items`, `labor_work_records`, `labor_measurements/items`, `labor_settlements/items` |
| `0025_v010_payables` | 应付与支付 | `accounts_payable`, `payable_items`, `payment_applications/items`, `supplier_payments/items`, `payment_reversals/items` |
| `0026_v010_cost_indexes_views`（按需） | 索引优化/可选可重建投影/权限与角色增量收尾 | 复合索引、部分唯一索引、必要汇总投影（若性能验收需要）；不作为事实源 |

> 上述序号为规划；实施时可按可分阶段验收拆分成更小迁移（如预算与 cost 分两版），但须保证已应用迁移不再修改。每阶段提交后不得改动已合并迁移文件。

---

## 2. 每张新表的统一迁移模板要求

每步 `alembic upgrade` 必须：

1. 建表：UUID 主键、`tenant_id NOT NULL`、`created_at/updated_at`（`server_default=now()`）、金额/数量/币种 `Numeric`/枚举 CHECK、复合 FK（`UNIQUE (id, tenant_id)` 及需要项目级的 `UNIQUE (id, project_id, tenant_id)`）；
2. 唯一业务编号约束（租户内/项目内）、幂等键唯一约束、防重复来源唯一约束；
3. CHECK 约束（数量/金额非负或正数范围、`paid_amount <= amount`、`quantity_on_hand >= 0` 等）；
4. 部分唯一索引（预算单一 approved 版本、唯一有效结算/领用来源等）；
5. 索引：
   - `(tenant_id, project_id)` 或 `(tenant_id, project_id, status)`；
   - 业务编号唯一索引；
   - 来源字段 `(tenant_id, source_domain, source_id, source_line_id)`；
   - 状态+时间组合 `(tenant_id, project_id, status, created_at/occurred_at)`；
   - 库存查询 `(tenant_id, warehouse_id, material_id)`；
   - 应付账龄 `(tenant_id, project_id, due_date, status)`；
   - 成本汇总 `(tenant_id, project_id, cost_category_id, occurred_at)` 等；
6. **RLS**（沿用 0017 模式）：
   - `ALTER TABLE <t> ENABLE ROW LEVEL SECURITY; ALTER TABLE <t> FORCE ROW LEVEL SECURITY;`
   - `CREATE POLICY p_<t>_tenant_isolation ON <t> USING (tenant_id = app_current_tenant()) WITH CHECK (tenant_id = app_current_tenant());`
   - `forbid_tenant_id_change()` 触发器（BEFORE UPDATE OF tenant_id）；
   - `GRANT SELECT, INSERT, UPDATE`（可变业务表）给 `app_runtime`；追加历史/流水/审计类表仅 `GRANT SELECT, INSERT`；**不授予 DELETE/TRUNCATE**；按 0017 模式撤销 `restore_operator` 对不应有权限对象的访问（至少新追加表不授予其写权限）；
   - 验证非超级用户、非表所有者、无 BYPASSRLS（`app_runtime` 已具备）；
   - 不开放给 `public`；
7. 权限种子：新权限插入 `permissions`（幂等 `ON CONFLICT DO NOTHING`），内置角色增量授权仅追加；
8. 注释/降级：
   - 新迁移 `downgrade()` 仅删除本次新增对象（先删策略/触发器/表/索引），**但文档明确降级会丢失新业务数据**；生产降级仅在已备份且确认无 v0.10.0 业务数据或经审批恢复方案下执行；不可逆迁移（如后加不可逆数据转换）必须记录原因；本次设计全为新增表/索引/种子，无历史数据转换，不修改既有行；
9. 现有表 `contracts/cost/cost_categories/project_cost_records` 等**不做结构破坏性变更**；如必须添加新列仅可空/有默认且不改变旧语义（v0.10.0 计划不新增旧表列，优先新表隔离）。

---

## 3. 升级路径与验证

### 3.1 空数据库完整迁移

- 创建空测试库（`xiangmu_test` 等）；
- `alembic upgrade head` 从 `base` 到最新（包含 0001–0018 + 新迁移）；
- 验证：表数量、所有新表 RLS enabled+forced、权限目录数量、外键/约束/索引存在；执行关键 SQL  smoke（插入预算版本唯一生效约束、租户隔离等）。

### 3.2 从 v0.9.1 数据库升级

- 准备 v0.9.1 数据集（通过旧版迁移至 0018 并插入代表性业务数据：租户、项目、合同、付款计划、收款、成本记录、成本历史、审计等）；
- 运行新迁移到 head；
- 验证：
  - 旧表行数/金额/状态/审计历史逐项保持不变（checksum/对比查询）；
  - 旧功能测试（v0.9.0/v0.9.1 contract/cost/workbench 测试）通过；
  - 新表为空且约束就绪；
  - 复核旧 `project_cost_records` 未改写；
  - 记录迁移耗时与锁等待（`ALTER TABLE ... ENABLE RLS` / `CREATE INDEX` 使用常规创建；大表新表为空无锁风险；对既有表仅权限种子增量，无 ALTER 大表操作）；
- 备份/恢复演练：
  - 迁移前执行 `pg_dump`（custom 格式）或容器快照；
  - 迁移后模拟损坏/回滚测试恢复到备份库并验证数据完整；
  - 记录恢复步骤与耗时到联想报告/FINAL。

### 3.3 迁移执行命令（计划）

```bash
cd backend
# v0.9.1 -> head（测试端口）
TEST_PG_PORT=55440 .venv/bin/alembic upgrade head
# 或使用项目既有迁移脚本/环境变量
.venv/bin/alembic current
```

（实际命令以仓库 `alembic.ini`/环境变量为准，测试报告记录真实输出。）

---

## 4. 数据完整性设计要点

1. **复合租户外键**：所有引用项目/合同/供应商/材料的业务表通过复合 FK 防止跨租户挂接；应用服务仍做项目一致性校验（双保险）；
2. **来源唯一约束**：`cost_commitments`、`cost_entries`、`material_stock_transactions`、`accounts_payable/payable_items` 等来源键唯一约束防止重复归集/重复生成；
3. **幂等**：关键写表含 `idempotency_key` 与 `request_fingerprint`（支付/验收/领用/申请等）；`UNIQUE (tenant_id, idempotency_key)`；
4. **账实一致**：库存余额 CHECK 非负，余额仅服务写；成本汇总由明细驱动，允许可重建投影且提供重建/对账；
5. **历史不可删**：追加历史表仅 SELECT/INSERT 授权；业务单据不授予 DELETE；
6. **预算版本唯一**：部分唯一索引保证单一生效版本；审批事务内先旧 superseded 再新 approved；
7. **应付金额约束**：`0 <= paid_amount <= amount`、申请占用 ≤ 未付、支付 ≤ 批准未付由服务锁校验 + DB CHECK/唯一约束兜底；
8. **迁移锁评估**：新表创建/索引建立无既有大表重写；如未来对既有表加索引需使用 `CREATE INDEX CONCURRENTLY`（需在事务外/单独迁移处理并评估）。

---

## 5. 数据回填与兼容说明

- v0.10.0 **不自动改写** v0.9.1 的 `project_cost_records`、`contracts`、`payment_receipts` 等任何历史数据；
- 旧手工成本继续按已有口径（仅 `confirmed` 计入实际）纳入四区报表，并在 `actual_breakdown` 单独列出；
- 旧合同收款仍为收入侧，不迁移为任何成本/付款数据；
- 如后续需要将历史手工成本映射到新成本归集，须单独立项、保留原记录与审计并验证无重复，不属 v0.10.0 自动迁移。

---

## 6. 迁移风险与监控

| 风险 | 缓解 |
| --- | --- |
| 新表漏 RLS / 漏 tenant 触发器 | 每个迁移测试断言 RLS enabled+forced + 无上下文查询为空/报错；跨租户写拒绝；静态 SQL 检查 |
| 超级用户误用于运行 | 运行引擎使用 `app_runtime`；RLS 运行时证据由该角色执行 |
| 回滚脚本误删数据 | downgrade 文档标注数据丢失；生产迁移前备份恢复演练；发布门禁要求备份证据 |
| 复合外键遗漏导致跨租户关联 | 迁移评审逐表检查，集成测试跨租户注入失败用例 |
| 唯一索引与业务规则不一致 | 单测/集成测试覆盖预算单一 active、重复来源、重复结算/支付约束 |
| 升级影响旧功能 | v0.9.0/v0.9.1/V0.10 全量后端测试 + 旧数据升级测试 + 发布前版本一致性检查 |
