# v0.10.0 阶段 0 基线审计报告

- 审查日期：2026-12-17
- 项目：建筑项目管理平台（xiangmu）
- 审查基线：`main`，HEAD `b833dff2e2ece322b1c911f14d4f1c64899c09ad`
- 目标版本：v0.10.0
- 历史稳定版本：v0.9.1（Tag 指向 `2d1bffd`）
- 审查方式：直接检查真实代码、Alembic 迁移、种子目录、测试与真实 PostgreSQL 元数据；不以 README、历史任务书或模型推测代替代码事实。

---

## 1. Git 与版本基线核实

### 1.1 执行结果

```text
git status --short          -> 无输出（工作区干净）
git branch --show-current   -> main
git rev-parse HEAD          -> b833dff2e2ece322b1c911f14d4f1c64899c09ad
git rev-parse origin/main   -> b833dff2e2ece322b1c911f14d4f1c64899c09ad
```

- 当前 `main` 与任务书给定基线 `b833dff...` 完全一致，无差异。
- Tag `v0.9.1` → `2d1bffd`（Merge PR #35 `feature/v0.9.1-integrity-hardening`）。
- `v0.9.1` Tag 之后存在 2 个提交：
  - `057f545` docs: record v0.9.1 release；
  - `b833dff` Merge PR #36 `docs/v0.9.1-release-record`。
- 既有 Tag 序列包含 v0.1.0 … v0.9.1；HEAD 上无 Tag。
- 已从当前 `main` 创建特性分支：`feature/v0.10.0-enterprise-cost`。未在 `main` 上开发，未提前打 v0.10.0 Tag。

### 1.2 版本一致性

| 位置 | 当前值 | 检查结果 |
| --- | --- | --- |
| `VERSION` | `0.9.1` | 与基线一致 |
| `backend/pyproject.toml` | `0.9.1` | 与基线一致 |
| `frontend/package.json` | `0.9.1` | 与基线一致 |
| `scripts/check_version_consistency.sh` | PASS | 退出码 0 |
| `e2e/package.json` | `0.1.0` | 未被当前一致性脚本纳入；记录为发布前需核对的既有差异 |

v0.10.0 发布前所有受版本管理文件必须统一为 `0.10.0` 并再次通过脚本。

### 1.3 数据库迁移基线

- Alembic 历史：`0001` … `0018`，head 为 `0018_v091_receipt_fingerprint`。
- 测试库迁移后共 57 张表，全部业务表已 `ENABLE ROW LEVEL SECURITY` 且 `FORCE ROW LEVEL SECURITY`。
- 权限目录种子：77 个权限。
- 尚未存在 `0019+` 迁移；旧迁移未修改。
- 已存在角色：`migration_owner`、`app_runtime`、`backup_operator`、`restore_operator`；运行时使用 `app_runtime`（非超级用户、非表所有者、`NOBYPASSRLS`）。

---

## 2. 真实代码清点

### 2.1 后端模块

`backend/app/modules/` 实际存在：

```text
attachments  audit  commissioning  contracts  cost  documents
engineering  equipment  gc  identity  issues  organization
project  quantity  tasks  tenancy  wbs  workbench
```

`backend/app/core/`：`audit_context`、`config`、`db`、`errors`、`logging`、`pagination`、`rate_limit`、`redis`、`security`、`tenant_context`、`tenant_dependencies`、`tenant_middleware`。

`backend/app/db/`：`base.py`（UUID 主键、时间戳、软删除、约束命名规范）、`models.py`、`seed.py`。

### 2.2 前端实际页面

`frontend/src/pages/` 包含：`AppShell` 相关的 `DashboardPage`、`ProjectsPage`、`ProjectDetailPage`（含 `ProjectWorkbenchTab`、`ProjectEngineeringTab`、`ProjectExecutionTab`、`ProjectWbsQuantityTab`、`ProjectQualityTab`、`ProjectCommissioningTab`、`ProjectBusinessTab`）、`ContractsPage`、`ContractDetailPage`、`ReceivablesPage`、`CostsPage`、`EnterpriseWorkbenchPage`、`DocumentCenterPage`、`AuditPage`、`RolesPage`、`TenantsPage`、`OrganizationsPage`、`OrganizationMembersPage`、`LoginPage`、`ErrorPages`。

`frontend/src/api/` 包含 `contracts.ts`、`cost.ts`、`workbench.ts`、`projects.ts`、`quantity.ts`、`wbs.ts` 等客户端。

**尚未存在**预算、采购、分包、材料、劳务、应付款/支付、成本对账、项目经营分析页面。

---

## 3. 现有能力逐项审查与分类

分类标准：已完整实现 / 已有基础能力 / 仅有数据字段或接口 / 仅有前端页面 / 仅有文档设计 / 尚未实现 / 需要重构或修复。

| 能力域 | 现状事实（代码证据） | 分类 |
| --- | --- | --- |
| 多租户与租户上下文 | `bind_tenant_tx` 通过 `set_config('app.tenant_id', ..., true)` 绑定；RLS 策略 `p_<table>_tenant_isolation` + `FORCE RLS`；连接归还 reset hook | 已完整实现 |
| 项目与项目成员 | `projects`、`project_memberships`、`project_status_history`；生命周期状态转换、项目角色权限 | 已完整实现 |
| 项目级 RBAC | 权限目录 + 租户/项目角色合并；`project_access`、`project_access_by_row`、`accessible_project_ids`；v0.9.1 已修复财务权限项目范围（F-091-09） | 已完整实现 |
| WBS | `wbs_nodes` 树形结构、复合租户/项目外键、版本、`wbs_node_history` 追加历史、advisory lock | 已完整实现 |
| 工程量 | `quantity_items`（planned/approved/completed 精度 18,4）、`quantity_progress_entries` 申报/确认/驳回/取消、`quantity_revision`、`quantity_progress_history`、任务关联 | 已完整实现 |
| 施工任务 | `project_tasks`、`task_assignments`、`task_dependencies`、`task_status_history`；状态机与行锁 | 已完整实现 |
| 质量/调试/验收 | `issues`、`commissioning`、`acceptances` 等模型、历史、权限、审计 | 已完整实现（作为成本来源证据复用） |
| 文档与工程证据 | `documents`、`attachments`、`evidence` 权限、生命周期与 GC | 已完整实现 |
| 审计 | `audit_events` 追加表；`record_audit` 服务函数；合同/成本在业务事务内写审计 | 已完整实现 |
| 文件存储与 GC | attachments/documents/gc 模块 | 已完整实现 |
| 施工合同（收入侧） | `contracts`：`construction/...` 类型、金额、状态 draft/submitted/active/rejected/cancelled/expired；`contract_versions` 追加快照；`contract_changes` 差额审批；号段与复合约束 | 已完整实现（仅收入侧合同；不含采购/分包履约管理） |
| 付款计划与合同收款 | `payment_plans`、`payment_receipts`（含幂等、指纹、冲销保留原记录）、金额校验、汇总接口 | 已完整实现（**仅业主方收款，不得作为供应商/分包付款**） |
| 合同锁顺序 | v0.9.1 中 `update_payment_plan`（计划→合同）与 `register_receipt`（合同→计划）反向，可在真实 PostgreSQL 触发 `40P01` | **需要重构或修复 → 本阶段已修复** |
| 成本分类 | `cost_categories`（租户级、默认 7 类懒加载） | 已完整实现 |
| 成本记录 | `project_cost_records`：手工登记、草稿→提交→确认→冲销；`cost_record_history` 追加；仅 `confirmed` 计入工作台实际成本 | 已有基础能力（**仅发生额手工登记**） |
| 成本来源追溯 | `source_type` 默认 `'manual'`、`source_id` 为可空自由文本 `String(128)`；无来源类型枚举、无来源行、无版本、无唯一防重约束 | 仅有数据字段或接口，**不满足 v0.10.0 要求，需新模型替代** |
| 目标成本/预算 | 无预算表、版本、审批、调整模型 | 尚未实现 |
| 合同承诺成本 | 无供应商/分包/劳务承诺模型；施工合同仅表示收入 | 尚未实现 |
| 实际成本业务驱动 | 仅手工记录；无采购验收、领用、工程量确认等自动归集 | 尚未实现 |
| 已支付成本 | 无供应商付款/应付模型；`payment_receipts` 是收款 | 尚未实现 |
| 采购管理 | 无供应商、采购需求、订单、验收表/API/页面；`contracts` 中 `material_purchase` 仅类型枚举值 | 尚未实现 |
| 分包管理 | 无分包合同、工程量确认、结算表/API/页面；`contracts` 中 `subcontract` 仅类型枚举值 | 尚未实现 |
| 材料管理 | 无材料主数据、仓库、库存流水/余额、入库/领用/退库；`equipment` 是工程设备台账，不能混用 | 尚未实现 |
| 劳务管理 | 无班组、劳务合同、工作量、结算 | 尚未实现 |
| 应付款与支付 | 无应付、付款申请、支付登记、冲销 | 尚未实现 |
| 企业经营工作台 | `workbench` 聚合 active 合同、收款、付款计划、确认/未确认成本；`margin = 合同当前金额 - 已确认成本`；无预算/承诺/已支付口径 | 已有基础能力（**仅收入/成本二维，不是四区经营模型**） |
| 经营分析/对账 | 无成本对账、差异记录、四区汇总、WBS/科目维度经营分析 | 尚未实现 |

### 3.1 本文档明确纠正的潜在误读

1. `contracts.contract_type` 中存在 `subcontract`、`labor`、`material_purchase` 枚举值，**不等于**分包/劳务/采购模块已实现；它们只是收入合同登记的类型选项，没有计量、验收、结算、应付或付款能力。
2. `project_cost_records.source_type/source_id` 是自由文本占位，**不能**作为 v0.10.0 的跨领域归集模型（禁止事项第 9 条）。
3. `payment_receipts` 是合同收款（现金流入），不能用于供应商/分包/劳务付款（现金流出）。
4. 工作台“利润/风险”中的成本目前是已确认手工成本，不包含材料领用、分包计量、劳务确认；也不包含目标成本与承诺成本。
5. 现有 `equipment` 为安装设备台账，**不得**与材料目录、库存混为一体。

---

## 4. 关键模型口径事实

### 4.1 合同与收款

- 合同金额 `original_amount` / `current_amount` 为 `Numeric(18,2)`，变更审批通过后累加到 `current_amount`，版本快照写入 `contract_versions`。
- 收款 `payment_receipts.received_amount > 0`，状态 `active/reversed`；冲销不物理删除，写 `reversed_*` 字段并保留原行。
- 付款计划状态由有效收款推导（`pending / partially_received / received / overdue / cancelled`）。
- 合同与收款均带 `tenant_id`、`project_id` 复合外键；合同变更、付款计划、收款均已有 `idempotency_key`/指纹实践（v0.9.1）。

### 4.2 成本

- `project_cost_records.amount Numeric(18,2) > 0`；
- 状态：`draft → submitted → confirmed → reversed`；仅 draft 可编辑；
- `cost_record_history` 追加记录每次动作快照；
- 工作台只将 `confirmed` 计入实际发生成本；`submitted`/`draft` 单独计为未确认；
- 成本记录 `contract_id` 可空，且服务要求与项目一致；
- 无重复来源唯一约束，存在同源重复登记风险；
- 无预算、承诺、已支付字段。

### 4.3 工作台

- `/api/v1/workbench/enterprise` 使用 `finance_access("business.read")` 与 `accessible_project_ids`，支持项目/日期过滤；
- 统计来源：active 合同（创建日期过滤）、active 收款（收款日期过滤）、付款计划（计划日期过滤）、confirmed/unconfirmed 成本（发生日期过滤）、待审批变更；
- 当前 `margin` = active 合同当前金额 − confirmed 成本，**不是**目标成本偏差，也不是四区口径，v0.10.0 必须扩展为独立经营分析入口并保持旧接口兼容（或明确字段语义）。

---

## 5. 权限、RLS 与安全基础设施

### 5.1 权限与项目隔离

- 权限命名使用点号分层（如 `cost.manage`、`payment.read`、`business.read`）。
- 权限匹配支持 `*`、`<resource>:*`、`<perm>:*`、精确码。
- `accessible_project_ids()`：租户管理员返回 None（全部）；否则按有效项目成员关系及权限授予范围决定可见项目；项目级财务权限修复后不会跨项目扩散。
- `finance_access(permission)` 同时接受租户级或项目角色授权，具体数据行由服务层按项目范围过滤。
- 资源不可见时统一返回 NotFound，避免 ID 枚举暴露存在性。

### 5.2 RLS

- 全部 57 张迁移表已验证 `ENABLE + FORCE RLS`；
- 策略函数 `app_current_tenant()` 读取事务局部 `app.tenant_id`；
- `forbid_tenant_id_change()` 触发器阻止修改租户字段；
- `app_runtime` 权限最小化，追加历史表（`contract_versions`、`cost_record_history`）仅 `SELECT, INSERT`，无 UPDATE/DELETE/TRUNCATE；
- 运行时连接归还时执行 `RESET ALL` 与清理 hook，支持连接池复用。

### 5.3 审计

- `record_audit(session, tenant_id, action, resource_type, resource_id, actor_user_id, actor_membership_id, result, reason, metadata)` 与业务写入同事务；
- 既有合同、收款、成本操作均已写审计；新业务必须复用。

---

## 6. v0.9.1 前置门禁与修复结论

### 6.1 锁顺序审计

已逐一检查 `backend/app/modules/contracts/service.py` 中所有加锁函数：

- `create_payment_plan`、`create_contract_change`、`register_receipt`：原本即为 `contracts → 子表`；
- `update_payment_plan`：原为 `payment_plans → contracts`（反向）；
- `update_contract_change` / `submit_contract_change` / `review_contract_change`：原为 `contract_changes → contracts`（反向）；
- `reverse_receipt`：原为先锁 `payment_receipts`，再以无锁方式读取合同，未遵循统一顺序。

修复后统一顺序：**`contracts` → `contract_changes` / `payment_plans` → `payment_receipts`**。详见 `PRODUCT_ARCHITECTURE_REVIEW.md` 与证据文档 `evidence/lock-deadlock-repro.md`。

### 6.2 并发与重试

- 修复前已在真实 PostgreSQL 上复现 `40P01` 死锁；
- 修复后新增锁顺序代理测试与三线程并发真实 PG 压力测试，均通过；
- 新增 `app/core/db_retry.py`：仅对 `40P01`/`40001` 重试，每次重试开启全新 Session/事务，有界退避，其他异常不重试。

### 6.3 测试证据

```text
TEST_PG_PORT=55440 .venv/bin/python -m pytest -q \
  tests/integration/test_v010_lock_order.py \
  tests/integration/test_v090_business.py \
  tests/integration/test_v091_consistency.py \
  tests/integration/test_v091_idempotency.py
-> 22 passed in 10.76s

tests/unit/test_db_retry.py (TEST_PG_PORT=55440) -> 5 passed
ruff / mypy (变更文件) -> 全部通过
```

---

## 7. 风险清单与架构影响

| 编号 | 风险/缺口 | 等级 | 处理阶段 |
| --- | --- | --- | --- |
| F-100-01 | 锁顺序反向导致真实死锁 | P0（已修复，待随阶段 2 迁移测试回归） | 已在本阶段修复 |
| F-100-02 | `project_cost_records.source_type/source_id` 自由文本无法追溯/防重 | P0（进入阶段 2 前必须建立新归集模型） | 阶段 2 |
| F-100-03 | 收款、付款、应付概念若混用将导致资金数据错误 | P0（通过领域隔离与独立表避免） | 阶段 2–4 |
| F-100-04 | 无预算模型，无法计算目标成本偏差 | P0 | 阶段 2 |
| F-100-05 | 材料入库/领用若同计实际成本会重复计算 | P0（设计固定：验收入库不直接进项目实际；领用进实际） | 阶段 3/5 |
| F-100-06 | 多领域并发（库存、应付、支付）锁顺序未定义，可能死锁/超付 | P0 | 阶段 2–4（全局锁顺序写入设计） |
| F-100-07 | 既有 `contracts` 收入模型与成本承诺合同混用风险 | P1（设计为独立成本侧合同域，仅共享租户/项目/审计基础设施） | 阶段 1 决策完成 |
| F-100-08 | 版本文件在发布时需要统一为 0.10.0，`e2e/package.json` 为 0.1.0 | P2 | 阶段 7 |
| F-100-09 | 工作台旧接口“利润”字段语义与新四区分析不同 | P1（保留旧字段并新增独立四区接口，避免破坏已有调用） | 阶段 5 |
| F-100-10 | 缺少新域 RBAC 权限与角色组合测试 | P1 | 阶段 2–4、7 |
| F-100-11 | 旧迁移不可修改，需要新增 0019+ 并通过空库/升级双路径验证 | P0 | 阶段 2 起 |
| F-100-12 | 供应商/分包商/劳务方主体若重复建表会产生多套往来方 | P1（设计统一 `business_partners` 主数据） | 阶段 2 |

---

## 8. 阶段 0 结论

- Git 基线、版本与迁移基线已核实且一致；
- 现有可复用能力边界清晰，禁止误把字段/页面当作闭环；
- 资金相关前置阻塞（锁顺序死锁）已修复并具备真实 PostgreSQL 复现与修复证据；
- 有限重试策略已建立并有测试；
- 可以进入阶段 1 架构与领域模型设计（见同目录其他文档）；
- 在阶段 1 架构确认及阶段 2 基础模型（预算、成本归集、迁移、RLS）完成前，不实施采购/分包/材料/劳务/支付业务编码。
