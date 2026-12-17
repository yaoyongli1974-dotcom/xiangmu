# v0.9.1 阶段 0 基线核查与专项审查报告

- 审查日期：2026-12-17
- 仓库：`https://github.com/yaoyongli1974-dotcom/xiangmu`
- 专项分支：`feature/v0.9.1-integrity-hardening`（从 main 切出）

## 1. 实际 Git 基线

| 项 | 值 |
| --- | --- |
| 审查起点 main HEAD | `104eee515f0155d2074c8948d5b74174894727d8`（Merge PR #34 文档回填） |
| origin/main | 同 `104eee5`（`git ls-remote origin main` 一致） |
| v0.9.0 Tag 对象 | `5b1a4ca8198a888e7f84558b45ccc5fe572867ec` |
| v0.9.0 解引用提交 | `02ae53284deedaebb547148be392406c1f8472f9`（PR #33 merge commit） |
| v0.9.0 业务代码提交 | `8076732e276b17adf3bf70da6853a7d755c75ba0` |
| `02ae532` 之后提交 | `cc2f3e6`→合并；`104eee5` 仅文档回填（`docs/releases/v0.9.0/{FINAL_ACCEPTANCE_REPORT,REVIEW_REPORT}.md`），无代码变化 |
| 工作区 | 干净，无未合并 v0.9.1 开发 |
| VERSION | `0.9.0` |
| Alembic HEAD | `0017_v090_business` |
| 迁移/Tag 状态 | 无未发布迁移，无提前版本号修改 |

结论：以 `104eee5` 为实际代码审查基线；其代码与 v0.9.0 发布提交 `02ae532` 完全一致（仅文档差异）。

## 2. 当前版本与发布状态

- v0.9.0 已发布：GitHub Release `v0.9.0`，SBOM `sbom-source.spdx.json` 附件，CI run `49942402296` success（13/13），Security `49942402236` success。
- 版本路线图 `docs/roadmap/RELEASE_ROADMAP.md` 仍是早期战略草稿（v0.5=合同采购材料预算成本四区、v0.9=性能安全灾备），与 v0.9.0 实际交付（经营工作台/合同/收款/成本基础）不一致；`docs/roadmap/VERSION_PLAN.md` 已校准。
- `docs/RBAC_MATRIX.md` 标题为 `v0.8.0`，主体表格多处写 68 项权限，仅末尾 §新增 77 项，前后不一致。
- `README.md` 测试数量写 338 项，v0.9.0 实际 346 项（v0.9.1 将重新统计）。

## 3. 真实目录结构（相关模块）

```text
backend/app/modules/
├── contracts/  (access.py models.py router.py schemas.py service.py)   # 合同/变更/付款计划/收款
├── cost/       (models.py router.py schemas.py service.py)              # 成本分类/记录/历史/汇总
├── workbench/  (router.py schemas.py service.py)                        # 项目工作台 + 企业经营工作台
└── tenancy/    (catalog.py ...)                                         # 权限目录/内置角色
backend/alembic/versions/0017_v090_business.py
backend/tests/{db,integration,security,unit}/
frontend/src/{api/{contracts,cost,workbench,client,types}.ts, pages/{EnterpriseWorkbenchPage,ContractsPage,ContractDetailPage,ReceivablesPage,CostsPage,ProjectBusinessTab}.tsx, components/AppShell.tsx}
```

## 4. 数据库表与字段（迁移 0017）

| 表 | 关键字段/约束 |
| --- | --- |
| `contracts` | tenant_id, project_id, contract_no(unique tenant/project), type/status CHECK, original_amount/current_amount Numeric(18,2), currency, created_by；复合 FK `(project_id, tenant_id)` |
| `contract_versions` | contract_id, version_no(unique contract), snapshot JSONB, change_summary；append-only GRANT SELECT/INSERT |
| `contract_changes` | contract_id, change_no(unique contract), amount_delta, proposed_amount, status draft/submitted/approved/rejected/cancelled, submitted_by/at, reviewed_by/at, review_comment, effective_at |
| `payment_plans` | contract_id, plan_no(unique contract), planned_amount>0, planned_date, status, condition_description |
| `payment_receipts` | contract_id, payment_plan_id(nullable), receipt_no(unique contract), received_amount>0, received_at, payment_method, reference_no, description, status active/reversed, **idempotency_key(unique tenant/key)**, reversed_at/by/reason, recorded_by |
| `cost_categories` | tenant_id+code unique, name, status active/archived, sort_no（7 个默认分类惰性预置） |
| `project_cost_records` | project_id, contract_id(nullable 同项目), cost_category_id, cost_no(unique tenant/project), amount>0, occurred_at, source_type/source_id, status draft/submitted/confirmed/reversed, recorded_by, submitted/confirmed/reversed 审计列 |
| `cost_record_history` | record_id, action, snapshot JSONB, actor_user_id；append-only GRANT SELECT/INSERT |

全部 8 张表 `ENABLE` + `FORCE ROW LEVEL SECURITY`、`p_<table>_tenant_isolation` 策略、`forbid_tenant_id_change` 触发器；运行时角色 `app_runtime` 非表 owner、非 superuser、无 BYPASSRLS。

## 5. 关键 API 与 service 函数

- 合同：`contracts/router.py` `GET/POST /projects/{project_id}/contracts`、`GET /contracts`、`GET/PATCH /contracts/{id}`、`POST /contracts/{id}/submit|review`、`GET /contracts/{id}/versions`；对应 `service.{list_contracts,list_project_contracts,get_contract,create_contract,update_contract,submit_contract,review_contract,list_contract_versions}`。
- 变更：`GET/POST /contracts/{id}/changes`、`GET /contract-changes`、`PATCH /contract-changes/{id}`、`POST /contract-changes/{id}/submit|review`；`service.{create/update/submit/review}_contract_change`。
- 付款计划：`GET/POST /contracts/{id}/payment-plans`、`PATCH /payment-plans/{id}`；`service.{list/create/update}_payment_plan`。
- 收款：`GET/POST /contracts/{id}/receipts`（Header `Idempotency-Key`）、`POST /payment-receipts/{id}/reverse`、`GET /contracts/{id}/payment-summary`；`service.{list_receipts,register_receipt,reverse_receipt,payment_summary}`。
- 成本：`GET/POST/PATCH /cost-categories`、`GET/POST /projects/{id}/cost-records`、`GET /projects/{id}/cost-summary`、`GET/PATCH /cost-records/{id}`、`POST /cost-records/{id}/submit|confirm|reverse`、`GET /cost-records/{id}/history`；`cost/service.py` 对应函数。
- 工作台：`GET /workbench/summary`、`GET /workbench/enterprise`（`business.read`）、`GET /workbench/projects/{id}/business`；`workbench/service.{workbench_summary,enterprise_workbench,project_business_summary}`。

## 6. 当前收款幂等实现逻辑

`contracts/service.py::register_receipt`（约 1013–1115 行）：

```text
1. 锁合同 SELECT ... FOR UPDATE
2. 若 idempotency_key 存在：按 (tenant_id, idempotency_key) 查已有 PaymentReceipt
3. 若存在：直接 return 已有记录（未比较 contract_id / payment_plan_id / receipt_no / received_amount / received_at）
4. 校验付款计划剩余、合同累计收款上限、receipt_no 唯一
5. INSERT receipt；IntegrityError → rollback 并统一 raise 409 receipt_exists
```

**确认缺陷（P1，专项一）**：

| 编号 | 位置 | 当前行为 | 期望行为 |
| --- | --- | --- | --- |
| F-091-01 | `register_receipt` 第 1031–1039 行 | 同租户同 Key、不同合同/付款计划/金额/单号/日期时直接返回旧记录并 201，把旧记录伪装成本次请求结果 | 校验请求指纹，不一致返回 409 `idempotency_key_conflict` |
| F-091-02 | `PaymentReceipt` 表 | 无请求指纹字段，无法判断一致性 | 新增 `request_fingerprint`（SHA-256 of canonical payload） |
| F-091-03 | `register_receipt` 第 1091–1095 行 | 并发同 Key 请求在唯一约束冲突后回滚，第二个请求返回 409 `receipt_exists` 而非读取原记录返回 | 唯一冲突后重新读取已有记录并比对指纹：一致返回原记录，不一致 409 `idempotency_key_conflict` |
| F-091-04 | `register_receipt` 第 1031 行 vs 锁合同 | 幂等查询在合同锁之后，若同 Key 原记录属于其他合同/项目且用户无权访问该项目，也未做一致性保护 | 指纹比对先于业务校验；保证同 Key 跨合同冲突返回 409 而不是数据泄露 |
| F-091-05 | `register_receipt` / `reverse_receipt` 事务边界 | 付款计划累计/状态为派生计算（`_plan_received_map` 实时聚合有效收款），冲销后自动恢复剩余；冲销记录保留且有审计；重复冲销 409；但收款成功后冲销再以原 Key 重试时：现有逻辑返回已冲销记录（200/201） | 明确语义：同 Key 同指纹重试返回原记录（含 reversed 状态，不新建）；新增测试固化 |

已核实正常的部分：收款登记使用合同行锁 + 计划行锁，计划/合同超额拦截，付款计划状态随有效收款派生，冲销不物理删除保留原始金额/操作人/时间/原因并写审计。多笔收款连续提交、收款与计划累计口径一致。

## 7. 合同、付款计划、收款数据关系

- 合同 `current_amount` 仅在 `review_contract_change` 审批通过时同事务更新，并追加 `ContractVersion` 与审计。
- 创建/更新付款计划：锁合同，校验有效计划合计 ≤ `current_amount`；单计划金额 ≥ 已收金额；有收款计划不可取消。
- 变更审批：检查新金额 ≥ 0、有效计划合计 ≤ 新金额（否则 409 `change_conflicts_with_payment_plans`）。
- 收款登记：锁合同 + 计划，校验计划剩余与合同当前金额上限。
- **潜在缺口（P1，专项二）**：
  - F-091-06 `update_contract_change`（599–643 行）与 `submit_contract_change`（646–683 行）加载合同未加锁；`update_contract_change` 以当前 `current_amount` 计算 `proposed_amount`，与并发变更审批存在竞态（提交时会重算，影响小）。`update_contract_change` 未校验 `change_no` 唯一（`ContractChangeCreate` 含 `change_no` 但更新时不改，无问题）。
  - F-091-07 `submit_contract_change` 重算 `proposed_amount = current + delta` 但未检查 `< 0`（更新/创建已拦截，若审批前合同金额已下降导致负值，提交阶段不拦截；审批阶段有 `negative_contract_amount` 保护）。建议提交阶段也拦截。
  - F-091-08 合同金额减少（负向变更）时仅校验计划合计 ≤ 新金额，未校验“有效收款累计 ≤ 新金额”。因 `update_payment_plan` 禁止计划金额低于已收、收款登记累计划且计划合计≤合同金额，理论上有效收款 ≤ 计划合计 ≤ 合同金额，但历史数据或计划被取消后存在漏洞可能：**直接校验收款上限**更稳妥（`approved change` 时检查 `active receipts <= new_amount`，并给明确错误码）。
  - F-091-09 `list_contracts` / `list_global_changes` 使用 `finance_access(permission)`：租户级权限 OR 任一项目授权。持有 `member` 租户角色（v0.9.0 目录含 `contract.read`）的用户可通过 `finance_access` 进入列表服务，而 `accessible_project_ids` 将其限制为 active 项目成员项目（`list_contracts` 正确过滤）；但 `finance_access` 依赖本身接受租户级 `contract.read` 后返回 `TenantAccess`，服务层 `accessible_project_ids` 对非管理员按项目成员过滤，实际不泄露。**但是**：`service.ensure_project_visible` 对非 admin 只检查 active 项目成员，不区分项目级角色权限：一个对项目无任何权限授予但仍是项目成员的 `member`（无 viewer 等角色）能读取该项目合同。需核实。检查 `accessible_project_ids` 仅查 `ProjectMembership.status='active'` 不检查角色。→ 列为潜在越权风险，需在权限专项确认并测试（是否构成项目权限绕过）。
  - F-091-10 `cost` 模块 `project_access_by_row` 经 `project_roles_permissions` 合并项目角色；成本服务对所有记录检查 `ensure_project_visible`。

## 8. 成本数据与合同/项目关系

- `_validate_contract`：合同必须同租户且 `contract.project_id == 成本记录 project_id`，否则 422 `contract_project_mismatch`；合同不存在（含跨租户）同样 422（不泄露存在性）。
- 生命周期 `draft→submitted→confirmed→reversed`；仅 draft 可编辑；确认需 `cost.confirm`；确认后不可改；冲销保留原记录与原因/人/时间，追加 `cost_record_history`（append-only GRANT）；每次状态变化同事务写审计。
- 汇总：`confirmed_cost`、`unconfirmed_cost`(draft+submitted)、`reversed_cost` 分开统计；工作台使用同一口径；工作台 `registered_gross_margin = current_contract - confirmed_cost` 并声明口径。与任务书 §4.5 一致，无差异。
- `reverse` 时合同/项目关联不变；合同状态变化不影响成本记录。

## 9. 权限矩阵与实际鉴权

- 权限目录 77 项（`tenancy/catalog.py`），v0.9.0 新增 9 项：`contract.read/manage/review`、`payment.read/manage`、`cost.read/manage/confirm`、`business.read`。
- 内置角色：`tenant_owner`/`tenant_admin`（_all()）；`project_manager` 全部 9 项；`quality_inspector`/`member`/`viewer` 读取三项 `contract.read/payment.read/cost.read`。
- `business.read`：仅 owner/admin 与 project_manager（项目级授予后经 `finance_access` 通过）。普通 member/viewer/quality_inspector 无 `business.read` → `GET /workbench/enterprise` 403（已有测试）。
- `GET /workbench/enterprise` 返回汇总与项目列表金额，依赖 `finance_access("business.read")` 与 `_project_scope`（admin 全部，其他 active 项目成员项目）。**潜在问题**：仅持 `business.read` 的用户看不到明细（明细需 contract.read 等），符合任务书 §5.2；但反过来持明细权限的 `member`（租户级 contract.read/payment.read/cost.read）是否应该看到财务明细？任务书要求“普通项目成员不得默认获得企业全部合同、收款和成本数据”——当前 `member` 为租户角色且含 `contract.read/payment.read/cost.read`，持有这些租户级权限的用户经 `finance_access` 能通过 `/contracts` 列表，服务层 `accessible_project_ids` 按 active 项目成员过滤项目范围，故只能看参与项目。仍需明确验证并补测试。
- 项目级入口：`/projects/{id}/contracts`、`/projects/{id}/cost-records` 使用 `project_access(permission)`（合并项目角色）；行级接口使用 `project_access_by_row` + resolver（跨租户/不存在 404）。服务层再次 `ensure_project_visible`。
- 审计：合同/变更/付款计划/收款/成本均写 `audit_events`（含 actor/tenant/project 元数据/action）。
- **权限边界待确认项（P1/P2）**：`accessible_project_ids` 以“active ProjectMembership”定义可见范围，未要求项目角色授予相关权限；项目成员即便未授予任何项目角色（纯成员关系）也能被 `ensure_project_visible` 放行，从而在持有租户级 `contract.read`（如 `member` 角色）时读取参与项目的合同/成本明细。需核对项目成员创建是否强制至少一个角色、以及是否符合预期；并在 RBAC 验证报告中给出明确矩阵与负面测试。

## 10. RLS 运行时测试现状

- `tests/security/{test_rls_runtime_role,test_rls_isolation,test_rls_missing_context,test_rls_write_policy,test_rls_connection_pool}.py`：使用 `runtime_engine`（`app_runtime`，非 owner/非 superuser/无 BYPASSRLS，连接本地 PG17 `xiangmu_test`）验证 `rolsuper=false`、`rolbypassrls=false`、RLS+FORCE、跨租户读写删除、缺上下文、连接池复用不泄漏。
- `tests/integration/test_v090_integrity.py::test_new_tables_rls_and_append_only_grants` 使用 `runtime_engine` 验证 8 张新表 READ 隔离与历史表 UPDATE/DELETE 拒绝；**缺口（P2，专项四）**：
  - 未逐表验证 UPDATE/DELETE 跨租户拒绝（仅 contracts count 为 0；未验证 UPDATE/DELETE 0 行影响 + tenant_id 不可变触发器）。
  - 未验证未设置上下文时可读性为 0、连接池复用后新表上下文不泄漏。
  - 未输出可复现的逐表 SQL 证据文档 `RLS_RUNTIME_EVIDENCE.md`。
  - `tests/security/test_rls_runtime_role.py` 的 `TENANT_TABLES` 未包含 8 张新表（仅集成测试覆盖）。

## 11. 已有测试与缺口

- 现有：`test_v090_business.py`（全流程 + 权限 + 跨租户）、`test_v090_integrity.py` 6 项（并发变更审核、并发收款、幂等+计划超额、成本分类管理/历史/跨项目合同、新表 RLS/append-only、工作台范围/日期/空租户）、`test_v090_migration.py`（0016→0017 升级/降级/再升级）、交付文档中 E2E `e2e/v090-business.spec.ts`。
- 缺口（专项一/二/三/四/五/六）：
  - 幂等冲突矩阵（不同合同/计划/金额/单号/日期、跨租户同 Key、不同 Key 同单号、并发同请求、并发不同请求、冲销后重试、唯一冲突恢复、事务中途失败）。
  - 变更/收款跨模块负面与并发测试（负向变更低于已收、计划冲突、成本确认与统计并发、数据库最终状态校验）。
  - 角色权限矩阵正反测试（tenant_owner/admin/project_manager/member/viewer/quality_inspector × 9 权限 + 项目级越权 + 仅 business.read 访问明细）。
  - RLS 逐表运行时证据、安全测试新表列入。
  - 前端：收款 409 冲突提示测试、重复提交按钮状态、成本确认/冲销、工作台口径文案测试（部分已有）。
  - E2E 新增重复提交同请求仅一笔校验 + 冲销后金额/历史校验。

## 12. 问题分级与修复建议

| 编号 | 分类 | 级别 | 位置 | 说明 | 迁移 |
| --- | --- | --- | --- | --- | --- |
| F-091-01/02/03/04 | 已确认缺陷 | P1 | `contracts/service.py::register_receipt`、`payment_receipts` | 幂等键不校验请求一致性，不同请求返回旧记录 | 需要（新增 `request_fingerprint`） |
| F-091-05 | 语义待固化 | P2 | `register_receipt`/`reverse_receipt` | 冲销后原 Key 重试语义需测试固化（返回原已冲销记录，不新建） | 否 |
| F-091-06/07/08 | 潜在风险 | P1/P2 | `update_contract_change`/`submit_contract_change`/`review_contract_change` | 提交阶段未拦截负向拟议金额；审批阶段未直接校验收款累计 ≤ 新合同金额；更新变更读合同未加锁 | 否 |
| F-091-09 | 潜在风险 | P1 | `contracts/access.py::accessible_project_ids` | 项目可见范围仅按 active 成员关系，未校验项目角色；`member` 租户角色含财务读权限 | 否（待验证） |
| F-091-10 | 证据不足 | P2 | `tests/security/test_rls_runtime_role.py`、`RLS_RUNTIME_EVIDENCE.md` | 新表未逐表 UPDATE/DELETE/缺上下文/连接池复用/TRUNCATE 运行时证据 | 否 |
| F-091-11 | 文档不一致 | P2 | `docs/RBAC_MATRIX.md`、`README.md`、`docs/roadmap/RELEASE_ROADMAP.md` | 68/77 混用、测试数量 338 vs 346、路线图与交付不符 | 否 |
| F-091-12 | 依赖风险 | P2 | semgrep 传递依赖 | 需复核并记录风险接受，重生成 SBOM | 否 |
| F-091-13 | 前端体验 | P2 | `ContractDetailPage.tsx` | 409 幂等冲突提示需明确展示、重试时复用同 Key 的语义确认 | 否 |

**已修复问题**（v0.9.0 已修复，不重复开发）：并发变更重复审核单赢家（行锁+状态机）、并发收款超合同拦截（行锁）、变更审批与付款计划冲突 409、成本确认不可改/重复冲销 409、跨项目合同关联校验、历史表 append-only GRANT。

**不属于本版本范围**：完整财务总账、应付/付款闭环、采购/分包/材料/劳务、目标成本、成本四区扩展（v0.10.0）。

## 13. 审计项处置结果（阶段 1–6 完成后回填）

| 编号 | 级别 | 处置 | 证据 |
| --- | --- | --- | --- |
| F-091-01/02/03/04 | P1 | 已修复：请求指纹 + 409 `idempotency_key_conflict` + 唯一约束竞争重读 | `test_v091_idempotency.py`（15）、迁移 `0018` |
| F-091-05 | P2 | 已固化：冲销保留原记录，原 Key 重试返回同一已冲销记录 | `test_v091_idempotency.py::test_reversal_keeps_record_and_original_key_retry_does_not_create_second_receipt` |
| F-091-06/07/08 | P1/P2 | 已修复：变更更新/提交锁合同、提交重算并拒绝负向、审批校验收款 ≤ 新金额 | `test_v091_consistency.py`（4） |
| F-091-09 | P1 | 已修复：可见项目集合按能力计算，裸成员身份不再获得财务明细 | `test_v091_rbac_matrix.py`（7）、`RBAC_VERIFICATION_REPORT.md` |
| F-091-10 | P2 | 已补齐：8 表逐表 `app_runtime` 运行时证据（98 条，0 FAIL） | `RLS_RUNTIME_EVIDENCE.md`、`test_v091_rls_runtime_evidence.py`（11） |
| F-091-11 | P2 | 已更新 README / RBAC_MATRIX / VERSION_PLAN / RELEASE_ROADMAP / CHANGELOG | 本目录各报告 |
| F-091-12 | P2 | 已复核并记录风险接受：semgrep 传递依赖，非运行时；运行时依赖 0 漏洞 | `SECURITY_REPORT.md` |
| F-091-13 | P2 | 已实现：409 专用提示、保留输入、轮换幂等键重试；新增真实栈 E2E | `contracts.test.tsx`、`e2e/v091-idempotency.spec.ts` |
