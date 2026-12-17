# v0.10.0 分阶段实施计划

- 版本目标：v0.10.0（从基线 `b833dff` / v0.9.1 演进）
- 分支：`feature/v0.10.0-enterprise-cost`（已创建）；不得直接在 main 开发
- 发布纪律：不提前打 Tag/Release；发布前所有版本文件统一 `0.10.0`，`scripts/check_version_consistency.sh`、CI、E2E、迁移、备份恢复、安全/性能验证全部通过；工作区干净。
- 每阶段结束输出真实修改文件、函数、迁移/表、API、权限、状态变化、测试命令与真实结果、未解决问题、风险等级、是否允许进入下一阶段。

---

## 阶段 0：基线与代码审查（已完成）

**交付物**：
- `BASELINE_AUDIT_REPORT.md`
- `docs/releases/v0.10.0/evidence/lock-deadlock-repro.md`
- Git 基线核实：HEAD=main=`b833dff`；Tag v0.9.1=`2d1bffd`；版本一致性 0.9.1 通过；工作区初始干净。
- 真实代码清点与能力分类（已写入基线报告）。

**已完成的前置修复**：
- `backend/app/modules/contracts/service.py` 统一合同锁顺序 `contracts → contract_changes | payment_plans → payment_receipts`，修复 v0.9.1 `update_payment_plan`/`reverse_receipt`/合同变更反向锁定导致的 40P01 死锁；
- `backend/tests/integration/test_v010_lock_order.py`：锁顺序代理测试 + 真实 PostgreSQL 三线程并发测试；
- `backend/app/core/db_retry.py` + `backend/tests/unit/test_db_retry.py`：40P01/40001 有限重试（新事务），非重试错误不重试。

**门禁验证**：
```bash
cd backend
TEST_PG_PORT=55440 .venv/bin/python -m pytest -q \
  tests/integration/test_v010_lock_order.py \
  tests/integration/test_v090_business.py \
  tests/integration/test_v091_consistency.py \
  tests/integration/test_v091_idempotency.py   # 22 passed
TEST_PG_PORT=55440 .venv/bin/python -m pytest -q tests/unit/test_db_retry.py  # 5 passed
.venv/bin/ruff check ... && .venv/bin/mypy ...  # 通过
```
**风险等级**：低（修复已通过真实 PG 并发验证；后续阶段回归）。
**进入阶段 1**：允许。

---

## 阶段 1：产品架构与领域模型（已输出设计文档，待确认边界）

**交付物**（均在 `docs/releases/v0.10.0/`）：
- `PRODUCT_ARCHITECTURE_REVIEW.md`
- `DOMAIN_MODEL_DESIGN.md`
- `COST_FOUR_QUADRANTS_DESIGN.md`
- `PROCUREMENT_SUBCONTRACT_DESIGN.md`
- `MATERIAL_LABOR_DESIGN.md`
- `ACCOUNTS_PAYABLE_DESIGN.md`
- `DATA_OWNERSHIP_MATRIX.md`
- `WORKFLOW_STATE_MACHINE.md`
- `API_DESIGN.md`
- `RBAC_DESIGN.md`
- `MIGRATION_PLAN.md`
- `IMPLEMENTATION_PLAN.md`

**架构确认要点（需在实施前确认）**：
1. 收入合同（`contracts`）与成本侧合同（采购/分包/劳务）分离，不混用 `payment_receipts`；
2. 统一往来方 `business_partners`；
3. 成本归集事务内同步（无 Outbox/消息队列），实际成本：材料领用确认，分包/劳务结算确认；入库不计实际成本；
4. 付款申请 v0.10.0 限定同租户/同项目/同往来方/同币种；
5. 预算每项目单一生效版本；材料移动加权平均；
6. 全局锁顺序与 `db_retry` 重试策略；
7. RBAC 新权限与自审限制；内置角色仅扩展既有模板，不硬编码新业务角色；
8. 新表全部 RLS + 复合租户外键 + 追加历史权限最小化；迁移 `0019+` 不改旧迁移。

**门禁**：设计文档评审通过；无重复领域/重复表/循环依赖/跨模块直接写表冲突。
**进入阶段 2**：允许（在上述决策确认后）。

---

## 阶段 2：前置风险修复与基础模型

**目标**：预算与成本归集机制稳定后再做业务域。

**任务**：
1. 迁移 `0019_v010_budget`、`0020_v010_cost_foundation`（实际编号按实施）：
   - 预算表、版本/明细/调整/审批；
   - `cost_commitments`、`cost_commitment_history`、`cost_entries`、对账表；
   - 复合租户 FK、CHECK、唯一/部分唯一索引、RLS/trigger/授权、权限种子（`budget.*`, `cost.reconcile` 等）；
2. `budget` 模块：models/schemas/service/router（创建/编辑/提交/审批/版本对比/调整/历史），自审限制，审计事件；
3. `cost` 扩展：归集服务函数（post/adjust/fulfil/close/reverse/idempotent）、四区汇总查询基础（先含旧手工成本 + 预算 + 承诺/实际台账结构）、对账框架表/服务基础；
4. `partners` 模块（若与采购迁移同批或独立迁移）：模型/服务/API/权限；
5. 单元 + PostgreSQL 集成测试：
   - 预算单一有效版本约束/并发审批/历史不可改；金额/数量精度；跨租户 FK；
   - 成本归集唯一键幂等/金额不一致冲突/冲销反向；四区汇总公式基础；
   - RLS 运行时证据（SQL 执行）与权限正反向；
   - 旧数据升级与空库迁移测试骨架；
6. 回归：v0.9.0/v0.9.1 全部后端测试 + 新测试通过；ruff/mypy 通过。

**门禁/退出条件**：
- 预算与成本基础模型可迁移、可回滚测试（测试库）、RLS 强制生效、测试通过；
- 无 P0；未解决问题不影响继续采购/分包开发；
- 报告测试命令与真实输出。
**风险等级**：中（新模型基础）；未通过不得进入阶段 3。

---

## 阶段 3：采购、分包、材料、劳务

按领域逐项完成后端 + 数据库（+对应最小前端页面）并单独验收，不得只交页面。顺序可并行但每个域写作用域 disjoint，建议顺序：

### 3.1 采购（`procurement`）
- 迁移 `0021_v010_partners_procurement`（或 partners 已在阶段 2）；
- 需求/订单/变更/验收/退货模型、服务、状态机、幂等、审计；
- 验收同事务调用 `materials.receive_from_purchase`（需先有 materials 基础入库服务；可与材料域协同先实现材料表 + 入库服务）与 `cost.fulfil_commitment` + `payables.create_payable_from_purchase_receipt`（payables 表可在阶段 4，若阶段 3 先实现采购则先预留服务接口/同事务写入应付款需阶段 4 表已建——建议阶段 3 迁移包含所需下游基础表或调整顺序：材料库存基础在采购验收前就绪，应付生成接口可在阶段 4 接入但设计上避免采购验收后缺应付；实施计划建议：材料迁移与应付迁移在采购 E2E 验收前完成，或采购验收先完成库存+承诺，应付生成在阶段 4 接通并通过阶段 4 回归补全采购闭环。**决策：阶段 3 内先完成 materials 基础表与入库服务，再完成采购验收联调；应付款生成接口在阶段 4 完成后补跑采购 E2E 场景 A，确保最终闭环。**）
- 测试：金额、状态机、并发验收/重复验收、入库一致、跨租户。
- 前端：采购需求/订单/验收/退货页面 + API client。

### 3.2 分包（`subcontract`）
- 迁移 `0022_v010_subcontract`；合同/变更/计量/结算模型与服务；
- 结算确认同事务 `cost.fulfil_commitment` + `cost.post_actual` + 应付生成（阶段 4 接入/联调）；
- 并发重复结算/计量、工程量超范围拒绝、证据关联校验；
- 前端：分包合同/工程量确认/结算页面。

### 3.3 材料（`materials`）
- 迁移 `0023_v010_materials`；材料目录、仓库、余额/流水、入库/领用/退库/退货/调整服务；
- 移动加权平均计价、并发领用防超发、负库存禁止、余额=流水对账；
- 领用/退库调用 `cost.post_actual/reverse_actual`；
- 前端：材料目录、仓库库存、入库/领用/退库页面。

### 3.4 劳务（`labor`）
- 迁移 `0024_v010_labor`；班组/合同/变更/工作量/计量/结算；
- 结算确认调用成本与应付（同分包）；
- 前端：劳务合同/工作量/结算页面。

**门禁/退出条件（每域单独）**：
- 后端/数据库/接口/权限/审计/幂等/并发测试通过；
- 前端使用真实 API（无 Mock），空/加载/错误/无权限状态齐全；
- 与既有测试回归通过；无 P0；
- 每域报告文件/迁移/函数/API/权限/测试/风险/是否允许进入下一域。

---

## 阶段 4：应付款与支付

**任务**：
- 迁移 `0025_v010_payables`：accounts_payable/payable_items/payment_applications/items/supplier_payments/items/payment_reversals/items；RLS/约束/权限；
- `payables` 模块：应付生成（供采购验收/分包结算/劳务结算同事务调用）、调整/红字、付款申请（单项目限制/占用校验/审批自审限制）、支付登记（Idempotency-Key、锁顺序、凭证附件）、冲销（保留原记录、反向记录、并发控制）、账龄/往来汇总；
- 权限：`payables.*`（含 pay/reverse 独立）、角色模板更新；
- 测试：
  - 单元：占用/批准/支付/冲销状态机、金额精度、跨项目拒绝、自审拒绝、部分支付累计；
  - 真实 PG：同一应付并发申请、同一申请并发支付、重复支付请求、冲销与新支付并发、锁顺序无死锁；
  - 打通采购验收/分包结算/劳务结算生成应付（补跑场景 A/B/C 后端闭环）；
- 前端：应付款列表/详情、付款申请、支付登记/冲销、应付账龄页面。

**门禁**：支付幂等/并发/超付防护/冲销保留原记录全部通过；无 P0。
**风险等级**：高（资金相关），未通过不得进入阶段 5 发布准备。

---

## 阶段 5：成本四区归集与经营分析

**任务**：
- 完成四区汇总服务/API：项目、科目、WBS 维度；字段与公式按 `COST_FOUR_QUADRANTS_DESIGN.md`；
- 实现所有对账检查（PO_RECEIPT、RECEIPT_STOCK、STOCK_LEDGER、ISSUE_COST、SUBCONTRACT_SETTLE、LABOR_SETTLE、SETTLE_PAYABLE、PAYABLE_PAYMENT、QUADRANT_SOURCE、LEGACY_COST_OVERLAP）；对账持久化/差异处理/审计；
- 工作台扩展：项目经营分析、企业多项目经营总览（保留旧字段兼容）；资金计划缺口/预算偏差/风险标记；
- 权限：`cost.reconcile`、四区读取/经营读取；导出（如做）重查权限；
- 性能：索引验证/EXPLAIN；如需要可重建投影（带重建与对账）；
- 测试：四区金额口径、示例场景数值断言、对账差异定位、权限隔离、汇总性能基准脚本（1 租户/20 项目/10 万成本业务流水/1 万库存流水/1 万应付支付明细；记录 P50/P95/P99/查询次数/扫描行/慢查询/锁等待/死锁数）。

**门禁**：四区口径与来源对账全部一致；示例场景通过；性能达标无 P0/P1 性能退化；工作台无 N+1。

---

## 阶段 6：前端业务工作台

**任务**：
- 导航与路由：项目管理 / 项目经营（预算、合同、采购、分包、材料、劳务、成本、应付款与支付、经营分析）/ 企业经营（多项目总览、供应商与分包商、成本分析、资金计划）；
- 交付最少 22 个页面（按任务书第十六节清单；阶段 3/4 已交付的部分补全统一体验）：项目成本四区总览、预算列表/版本明细、采购需求/订单/验收、分包合同/工程量确认/结算、材料目录/仓库库存/入库/领用/退库、劳务合同/工作量/结算、应付款/付款申请/支付登记、成本对账、项目经营分析；
- 共用状态：空/加载/错误/无权限、表单校验、金额精度、操作确认、审批记录、历史记录、关联单据跳转；路由级懒加载；
- 前端测试（Vitest 等既有框架）：页面渲染、权限隐藏与服务端拒绝、表单校验、金额展示、状态/审批操作、跳转、分页、搜索、空/错误状态、重复点击/网络失败恢复；
- 不得使用 Mock/静态数据伪造闭环。

**门禁**：前端测试/构建通过；真实 API 联调（E2E）；无 P0。

---

## 阶段 7：质量验证和发布准备

**任务**：
1. 全量后端测试（unit/integration/security/db/acceptance）在真实 PG + Redis 下通过；
2. 真实 PostgreSQL 并发与 RLS 专项：
   - 任务书 12 个并发场景（重复/并发验收、库存领用/不足、重复结算、并发申请/支付/重复提交、冲销并发、合同变更与付款计划、付款计划与收款等）；
   - RLS：非超级用户/非所有者/无 BYPASSRLS 下无上下文拒绝、跨租户读写拒绝、连接池复用、回滚恢复、tenant_id 不可改、历史不可删、TRUNCATE 拒绝，保存实际 SQL 执行输出到 `RLS_RUNTIME_EVIDENCE.md`；
3. 安全专项：依赖漏洞、SQL 注入、越权读、项目级财务权限、附件访问、敏感字段、编号枚举、金额篡改、重复提交、状态伪造、负库存、重复支付、跨租户外键、审计绕过、导出泄露；
4. 性能基准（规模与指标写入 `PERFORMANCE_REPORT.md`）；
5. 迁移演练：空库完整迁移 + v0.9.1 数据升级 + 历史数据保持 + 备份恢复验证，写入 `DATABASE_REPORT.md` / `DATA_INTEGRITY_REPORT.md`；
6. E2E 场景 A/B/C/D（采购材料闭环、分包闭环、劳务闭环、异常与冲销/租户隔离）全部通过，写入 `TEST_REPORT.md`；
7. 文档定稿：`IMPLEMENTATION_REPORT.md`、`DATABASE_REPORT.md`、`DATA_INTEGRITY_REPORT.md`、`COST_RECONCILIATION_REPORT.md`、`RBAC_VERIFICATION_REPORT.md`、`RLS_RUNTIME_EVIDENCE.md`、`SECURITY_REPORT.md`、`PERFORMANCE_REPORT.md`、`TEST_REPORT.md`、`RELEASE_CHECKLIST.md`、`FINAL_ACCEPTANCE_REPORT.md`（均为真实证据，非模板）；
8. 版本文件统一为 `0.10.0`（VERSION、pyproject、package.json、版本注入、发布文档等；关注 e2e 版本差异），运行版本一致性脚本与 CI；
9. 发布门禁：P0 全部关闭；P1 关闭或有批准的遗留风险（不得把 P1 改名 P2 绕过）；工作区干净；记录最终 SHA；合并 main、打 v0.10.0 Tag、GitHub Release 仅在验收通过后执行（本计划不在阶段 1 执行）。

**最终判定**：按任务书 PASS / CONDITIONAL PASS / NOT READY 标准。

---

## 交叉实施要求

- 每次提交保持可审查提交信息，阶段完成提交 commit；不修改历史迁移；不覆盖用户未提交修改；
- 各领域先数据库/后端再前端；每域完成后立即单独测试与阶段验收，不集中到最终；
- 所有新表继承 RLS、复合租户外键、审计/历史、权限体系；禁止事项全部遵守；
- 新增依赖需评估漏洞与版本锁定；前端路由级代码分割；
- 报告必须引用真实命令与输出，不得宣称未验证功能完成。
