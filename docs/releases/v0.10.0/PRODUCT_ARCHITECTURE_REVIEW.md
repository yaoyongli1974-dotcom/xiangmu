# v0.10.0 产品架构审查与目标架构

- 基线：`main @ b833dff`（v0.9.1 稳定线）
- 审查范围：真实代码 + 数据库迁移 + 现有前端 + 权限/RLS/审计测试
- 目标：在**复用既有基础设施**的前提下，为弱电工程 / 建筑智能化施工企业建立预算—承诺—实际—支付四区成本经营闭环。

---

## 1. 产品定位与边界

### 1.1 本版本做什么

- 以施工企业（弱电、建筑智能化、综合布线、视频监控、门禁、楼宇自控、机房、管线安装调试等）为核心客户；
- 建立可被真实项目业务驱动的四区成本数据：
  1. 目标成本（Budget）
  2. 合同承诺成本（Commitment）
  3. 实际发生成本（Actual）
  4. 已支付成本（Paid）
- 建立采购、分包、材料、劳务的最小业务闭环，以及统一应付款/付款申请/支付登记/冲销；
- 建立统一成本归集、来源追溯、对账、预算偏差与项目/企业经营分析；
- 所有新业务继承租户隔离、项目权限、状态机、审计、历史、事务一致性与 RLS。

### 1.2 本版本不做什么

- 不做财务总账、会计凭证、税务申报/发票自动核验、银行直连、工资代发；
- 不做招投标、供应商评分、全流程电子询价、复杂多仓调拨、完整盘点审批；
- 不引入微服务、消息中间件、分布式事务、Outbox 中间件；
- 不合并「筑序 BuildOrder」代码；BuildOrder 保持独立代码库/产品/部署/版本，未来仅通过 API/稳定业务标识/异步事件/幂等同步集成；
- 不改造或重建既有多租户、RBAC、RLS、审计、文档存储基础设施。

### 1.3 现有能力复用清单

| 基础设施 | 复用方式 |
| --- | --- |
| `core/tenant_context`, `tenant_dependencies`, `contracts/access.py` | 全部新路由复用 `project_access` / `project_access_by_row` / `finance_access` / `ensure_project_visible` / `accessible_project_ids`，不新建第二套权限框架 |
| `project`, `wbs`, `quantity`, `tasks` | 新单据通过复合外键 `(project_id, tenant_id)` 引用项目；通过 `wbs_node_id`、`quantity_item_id`、`task_id` 关联并做同项目校验 |
| `documents`, `attachments` | 付款凭证、验收单、计量附件复用文档存储元数据与权限体系 |
| `audit` + `record_audit` | 所有状态机写操作同事务记录审计；金额/数量/审批/支付/冲销记录前后差异 |
| `contracts` 模块 | 保持收入合同与 `payment_receipts` 语义不变；不将收款表用于任何供应商/分包付款 |
| `cost` 模块 | 保留既有 `project_cost_records` 手工成本（语义不变），新增统一归集表与服务 |
| `workbench` 模块 | 保留旧接口；新增四区经营分析接口与页面 |
| 迁移 0003/0017 模式 | 新增迁移 `0019+` 按同一模式启用/强制 RLS、租户触发器、最小化 `app_runtime` 授权 |
| 幂等实践（v0.9.1） | 关键写操作采用 `Idempotency-Key` + 持久化 `idempotency_key`（租户唯一）+ `request_fingerprint` |

---

## 2. 现有架构评估与关键决策

### 2.1 决策 D-01：成本侧合同与收入侧合同分离（不混用 `contracts`）

**事实**：`contracts` 当前承载业主施工合同、变更、付款计划、合同收款，`payment_receipts` 表示现金流入；虽然 `contract_type` 有 `subcontract/labor/material_purchase` 枚举，但没有履约计量、验收、结算、应付能力。

**决策**：
- 收入侧继续使用 `contracts`；
- 成本侧新建领域模型：采购订单、分包合同（`subcontracts`）、劳务合同（`labor_contracts`）；
- 不将成本承诺写入 `contracts.payment_receipts` / `payment_plans`；
- 最多允许分包/劳务合同保存一个可空的 `reference_contract_id` 仅作历史参考，不参与金额统计（v0.10.0 可暂不启用）。

**原因**：避免收入/支出混口径、避免误用收款逻辑、避免污染现有合同版本/收款汇总与工作台指标。

### 2.2 决策 D-02：统一往来方主数据 `business_partners`

**问题**：采购需要供应商、分包需要分包商、劳务需要劳务方、应付需要 `counterparty_id`。若分别建 `suppliers`、`subcontractors`、`labor_teams` 独立表，将产生多套重复往来方，并且应付无法统一关联。

**决策**：
- 新建租户级主数据表 `business_partners`（`partner_no`、`name`、`partner_category`：`supplier/subcontractor/labor/other`、可选统一社会信用代码、联系人、电话、地址、状态、备注）；
- 采购订单引用 `supplier_partner_id`，分包合同引用 `subcontractor_partner_id`，劳务合同引用 `labor_partner_id`，应付款引用 `counterparty_id`，均指向 `business_partners.id`；
- 后台页面“供应商管理/分包商管理/劳务方管理”按 `partner_category` 过滤；
- 不在普通表收身份证号、银行账户；确需保存的敏感字段独立加密/脱敏/权限/审计（v0.10.0 默认不采集）。

### 2.3 决策 D-03：统一成本归集采用“事务内同步归集 + 来源唯一键”，不引入 Outbox 中间件

**候选方案**：
- A. 领域业务单据直接写统一成本表；
- B. 领域事件 + 成本归集记录（Outbox）；
- C. 事务内由领域服务调用 `cost` 领域服务生成归集流水与来源快照。

**决策**：采用 **C**。
- 每个领域拥有自己的业务事实表，是事实的唯一真源；
- 领域写入与成本归集在同一数据库事务内完成：先锁/写业务单据，再调用 `cost` 服务写入 `cost_commitments` / `cost_entries` 与来源快照；
- 归集表由 `cost` 领域独占写入，其他领域不得直接修改成本表；
- 通过唯一约束 `(tenant_id, source_domain, source_id, source_line_id, posting_kind)` 防止重复归集；
- 同一事务失败则业务与归集一起回滚，不存在最终不一致；
- v0.10.0 不引入 Outbox 表或消息队列；如未来出现跨系统异步集成，再单独设计 Outbox，且必须同事务写入、幂等消费、重试/失败/死信/对账。

**理由**：当前为模块化单体 + PostgreSQL，事务内同步归集最简单、最强一致、可追溯、维护成本低。

### 2.4 决策 D-04：材料验收/入库与实际成本口径

- 采购订单审批后形成**承诺成本**（订单未验收部分仍为承诺）；
- 采购验收 + 材料入库（同一事务）：增加库存资产与库存流水，**不直接计入项目实际成本**；
- 项目材料领用（出库）：按移动加权平均单价计入**项目实际成本**；
- 退库/退货：生成反向流水并冲减对应实际成本/库存，不删除原记录；
- 禁止把入库金额和领用金额同时计入项目实际成本。

详见 `COST_FOUR_QUADRANTS_DESIGN.md` 与 `MATERIAL_LABOR_DESIGN.md`。

### 2.5 决策 D-05：付款申请范围（v0.10.0 限定）

- 同一付款申请必须属于**同一租户、同一项目、同一往来方、同一币种**；
- v0.10.0 **不支持跨项目合并付款申请**，保证项目级财务权限与项目成本归属清晰；
- 后续版本如需跨项目资金池，必须单独设计并做项目级授权与分摊规则；
- 付款申请 ≠ 已支付；审批 ≠ 已支付；只有 `supplier_payments` 登记成功才计入已支付区。

### 2.6 决策 D-06：全局锁顺序与并发控制

在现有合同锁顺序基础上，定义跨领域全局锁顺序（所有资金/数量写入必须遵守）：

```text
1. 项目预算：project_budgets（按 project_id 单行锁 / project 级 advisory lock）
2. 业务单据头：purchase_orders / subcontracts / labor_contracts
3. 业务单据行/计量/结算/验收
4. 应付：accounts_payable（按 id 升序） → payable_items
5. 付款申请：payment_applications → payment_application_items
6. 支付/冲销：supplier_payments → payment_reversal
7. 库存：material_stock_balances（按 warehouse_id, material_id 排序锁定；互斥库存过账使用按 warehouse/material 排序的 advisory xact lock 或规范化行锁顺序）
8. 库存流水：material_stock_transactions（追加）
9. 成本归集：cost_commitments / cost_entries（追加，不反向锁业务表）
10. 合同模块既有顺序：contracts → contract_changes | payment_plans → payment_receipts
```

规则：
- 任何“由 ID 直接进入子实体”的服务先无锁查出父级 ID，按上述顺序先锁父级，再锁子级，并在锁后重新校验状态/金额；
- 同一事务内多笔应付/库存行按主键升序锁定，防止不同顺序造成死锁；
- 数据库可重试错误仅通过 `core/db_retry.run_with_retry` 对 `40P01`/`40001` 进行全新事务重试，最多 3 次，其他错误不重试。

### 2.7 决策 D-07：预算唯一生效版本

- 一个项目同一时刻只允许一个生效（`approved/effective`）预算版本；
- 初始预算审批后成为生效基线；后续调整必须创建新版本（复制上版 + 调整明细），审批通过后旧版本置 `superseded`，新版本生效；
- 历史版本、明细、调整、审批记录不可覆盖/不可删除；
- 通过部分唯一索引保证数据库级“每项目最多一个生效版本”。

### 2.8 决策 D-08：旧成本记录兼容

- `project_cost_records` 保留原语义：手工登记成本，仅 `confirmed` 计入现有工作台实际成本；
- v0.10.0 新业务领域**不得**写 `project_cost_records`，也不得使用其自由文本 `source_type/source_id` 做来源关联；
- 新四区“实际成本” = 新 `cost_entries`（业务驱动实际成本）+ 旧 `project_cost_records` 中已确认且非新域来源的手工记录；因新域绝不再写旧表，不存在映射重叠；
- 对账报告中单列“手工成本”与“业务驱动成本”，并验证两者来源无交集。

---

## 3. 目标领域模块与依赖关系

新增/扩展模块（均位于 `backend/app/modules/<domain>`）：

| 模块 | 类型 | 职责 | 允许依赖（仅服务接口/只读或同事务调用） | 禁止 |
| --- | --- | --- | --- | --- |
| `partners` | 新增 | 统一往来方主数据 | 无（仅 tenant） | 被其他模块直接写表 |
| `budget` | 新增 | 项目预算、版本、明细、调整、审批 | `cost`（读取科目校验）、`project`/`wbs` 只读 | 不写实际成本/承诺/支付 |
| `procurement` | 新增 | 采购需求、订单、验收、退货 | `partners`（校验）、`wbs`/`quantity`/`tasks` 只读、`materials`（入库）、`cost`（承诺/实际归集）、`payables`（生成应付） | 不写应付/支付/库存余额 |
| `subcontract` | 新增 | 分包合同、变更、工程量申报/确认、结算 | `partners`、`wbs`/`quantity`/`tasks` 只读、`cost`、`payables` | 不写支付/实际成本表 |
| `materials` | 新增 | 材料主数据、仓库、库存流水/余额、入库/领用/退库/退货/调整 | `procurement`（验收来源只读）、`wbs`/`tasks` 只读、`cost`（领用实际成本归集） | 不直接改工程设备台账；不绕过流水改余额 |
| `labor` | 新增 | 班组、劳务合同、工作量记录、计量确认、结算 | `partners`、`wbs`/`tasks` 只读、`cost`、`payables` | 不做薪资/个税/代发 |
| `payables` | 新增 | 应付款、付款申请、审批、支付登记、冲销、账龄 | `partners`、`cost`（读取校验）、`documents`（凭证附件）、`budget` 只读（可选） | 不直接写成本表；不修改业务来源单据金额 |
| `cost` | 扩展 | 成本科目、手工记录、统一归集（承诺/实际）、四区汇总、对账 | 各域事务内调用其 posting 服务；读取 payables 已支付汇总 | 不反向锁业务表；不重复计算 |
| `workbench` | 扩展 | 项目/企业四区经营分析、资金计划缺口 | 只读各域汇总/明细 | 不写业务数据 |
| `contracts` | 保持不变（修复锁顺序） | 收入合同、收款 | 既有 | 不与成本侧合同混用 |

依赖方向（无循环）：`partners` ← `procurement/subcontract/labor` → `materials`（仅 procurement 调用入库）→ `cost` ← `payables` / `subcontract` / `labor`；`budget` 独立，被 `cost`/`workbench` 读取；`workbench` 只读所有域。

商品/材料与工程设备分离：`materials` 管材料目录/库存；`equipment` 管安装设备台账，二者不共享表、不互相写。

---

## 4. 横切架构

### 4.1 事务边界

- 每个 API 写操作 = 一个数据库事务（路由依赖注入 Session，服务层完成提交）；
- 采购验收事务示例：锁订单剩余量校验 → 写验收单/行 → 调用 `materials` 入库（校验、流水、余额）→ 更新承诺履约额 → 生成应付（可选 or 明确节点）→ 写审计/历史；任一步失败整体回滚；
- 不以跨请求异步补救一致性。

### 4.2 幂等

- 所有创建类关键写接口支持 `Idempotency-Key` 请求头（也接受已有 `idempotency_key` body 风格保持一致）；
- 持久化 `(tenant_id, idempotency_key)` 唯一 + `request_fingerprint`（SHA-256 规范化请求载荷）；
- 重复相同请求返回首次结果（200/201 同语义）；同 key 不同载荷返回 `409 CONFLICT`；不重复过账。

### 4.3 金额与数量

- 金额：`NUMERIC(18,2)`，Python `Decimal`，JSON 返回规范化字符串；
- 数量：`NUMERIC(18,4)`；单价：`NUMERIC(18,4)`；库存平均单价：`NUMERIC(18,6)`；
- 税额与含税标志：预算/订单/合同行记录 `tax_included: bool`，金额为含税或明确按业务约定；同一单据行口径明确，不做隐式换算；
- 币种：`CHAR(3)` 默认 `CNY`；跨币种合并付款禁止；
- 服务端根据数量×单价计算行金额与头金额，不信任前端传入合计。

### 4.4 标识与追溯

- UUID 主键；业务编号租户内唯一（如 `CG-2026-0001`，采用租户内序列表或计数函数并在事务内生成）；
- 来源快照字段：`source_domain`、`source_id`、`source_line_id`、`source_version`；
- 历史/快照采用追加表（仅 `SELECT/INSERT`），冲销用反向记录而非删除。

### 4.5 审计事件

沿用 `audit_events`；新事件命名见 `WORKFLOW_STATE_MACHINE.md` 与各设计文档。审计记录包含 tenant/project/resource/actor membership/result/reason/金额数量前后差异快照，不写无关敏感个人信息。

### 4.6 RLS 与安全

- 所有新表（租户级或项目级）必须 `ENABLE + FORCE RLS`，策略 `tenant_id = app_current_tenant()`，`forbid_tenant_id_change` 触发器；
- 复合外键约束租户一致：如 `(project_id, tenant_id)` 复合 FK、`(contract_id, tenant_id)` 等，防止跨租户挂接；
- 运行角色 `app_runtime` 授权最小化：可变表 `SELECT, INSERT, UPDATE`（业务单据不授予 DELETE；不使用物理删除），流水/历史表仅 `SELECT, INSERT`；不授予 TRUNCATE；不授权给 `restore_operator`（遵循 0017 既有模式）；
- 所有列表分页、导出重查权限；
- 列表/详情/统计/附件统一做项目可见性与权限校验，资源不存在与无权限统一 NotFound。

---

## 5. 现有前端架构复用

- 复用 `AppShell` 导航、鉴权上下文、`api/client.ts`、错误提示、表格/金额展示规范；
- 新增项目经营二级导航：项目预算、合同管理（已有）、采购管理、分包管理、材料管理、劳务管理、成本管理（扩展）、应付款与支付、项目经营分析；
- 企业经营：多项目经营总览（扩展现有 `EnterpriseWorkbenchPage`）、供应商与分包商、成本分析、资金计划；
- 路由级懒加载，权限指令仅控制展示，服务端强制鉴权；
- 金额展示使用字符串/Decimal 解析，不使用 JS 浮点做汇总计算。

---

## 6. 架构审查结论

- 现有架构（模块化单体 + PostgreSQL RLS + 项目级 RBAC + 追加历史/审计）可扩展，无需引入新架构组件；
- 唯一前置资金并发缺陷已修复；
- 关键架构边界已明确：收入合同与成本合同分离、统一往来方、统一归集层、统一应付/支付、材料移动加权平均、付款申请单项目限制、预算单一生效版本；
- 可以据此进入阶段 2 基础模型开发；阶段 1 各专项设计见同目录文档。
