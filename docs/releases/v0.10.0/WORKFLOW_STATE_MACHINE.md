# v0.10.0 统一状态机设计

所有状态转换由服务端验证；前端仅展示按钮，直接改状态字段的请求必须被服务层拒绝。以下每个状态机列出状态、允许操作、权限、前置条件、后置状态、事务范围、审计事件、关联数据更新、失败回滚与重复请求行为。

## 通用约定

- **事务**：每个列出的操作在单个数据库事务中完成（业务单据 + 归集/应付/库存/历史/审计）；失败全部 `ROLLBACK`，不产生半成品。
- **重复请求**：创建/提交/确认/支付等关键写接口支持 `Idempotency-Key`；同 key 同载荷返回首次结果，同 key 不同载荷 `409`；非幂等键的重复业务请求（如重复验收、重复结算）由业务唯一约束/剩余量校验拒绝（`409`/`422`）。
- **审计**：均通过 `record_audit` 同事务写入，记录租户、项目、资源类型/ID、操作者/成员身份、结果、原因、金额/数量前后差异快照；下文“审计事件”为事件 action 名。
- **非法转换**：一律 `409 CONFLICT`（或项目既有错误规范对应冲突错误），不改变数据。
- **并发**：遵守 `PRODUCT_ARCHITECTURE_REVIEW.md` §2.6 全局锁顺序；行锁后重新校验状态与金额。
- **权限**：均为服务端权限依赖 + 项目级可见性校验；无权限统一 `403`（资源不可见时 `404`）。

---

## 1. 项目预算（`project_budget_versions`）

状态：`draft → submitted → approved | rejected`；`approved → superseded`（调整生效时）；`draft/submitted → cancelled`。

| 操作 | 权限 | 前置条件 | 后置状态 | 关联更新 / 审计 |
| --- | --- | --- | --- | --- |
| 创建草稿版本 | `budget.manage` | 项目可见；当前无 draft/submitted 并发编辑冲突；初始版本仅当项目尚无 approved 版本 | draft | 写版本/明细；`budget.created` |
| 编辑明细 | `budget.manage` | status=draft；科目/WBS 同项目；金额服务端计算 | draft | 历史/审计记录（由 `budget.submitted` 快照） |
| 提交 | `budget.submit` | status=draft；至少一条明细；版本总额≥0；同项目无其他 submitted 版本 | submitted | 记录提交人/时间；`budget.submitted` |
| 审批通过 | `budget.review` | status=submitted；非本人提交（默认）；明细校验通过；若为调整版本，base 版本仍为当前生效版本 | approved（同事务旧 approved → superseded） | 更新 `effective_version_id` 与明细快照；`budget.approved`；未超过预算校验由后续业务读取 |
| 驳回 | `budget.review` | status=submitted | rejected | 记录意见；`budget.reviewed`（或 `budget.rejected`）；释放草稿/提交锁 |
| 取消 | `budget.manage` 或 `budget.submit` | status=draft/submitted | cancelled | 不删除历史；审计 |

- **数据库保障**：每预算仅一个 `approved` 版本（部分唯一索引）；审批事务中先 supersede 旧版本后 approve 新版本，失败回滚保持原状。
- **重复请求**：重复提交/审批由状态校验拒绝或幂等键返回首次结果；不可覆盖已生效版本。
- **回滚**：任何步骤失败回滚版本状态、旧版本状态与 effective_version_id。

## 2. 预算调整（`project_budget_adjustments`）

状态：`draft → submitted → approved | rejected`；`draft/submitted → cancelled`。

- 创建（`budget.manage`）：项目存在生效预算版本；记录 base_version_id、原因；后置 draft；审计 `budget.adjusted`（创建）。
- 提交（`budget.submit`）：draft；明细调整合法（调整后金额≥0、数量/单价非负、科目/WBS 有效）；后置 submitted；`budget.submitted`。
- 审批通过（`budget.review`）：submitted；非本人提交；同事务生成新预算版本（复制 base 明细 + 应用 delta，`change_type='adjustment'`）并立即走审批生效逻辑，旧版本 superseded；写 adjustment.result_version_id、审批记录；审计 `budget.approved` / `budget.adjusted`。若 base 已不是当前生效版本则拒绝（409），要求基于最新版本重做。
- 驳回/取消：释放申请；保留记录。
- 事务/回滚：新版本创建、旧版本 supersede、effective_version_id、调整单状态、审批与审计全部同一事务，失败整体回滚。

## 3. 采购需求（`purchase_requests`）

状态：`draft → submitted → approved | rejected`；`draft/submitted → cancelled`；`approved → converted`（部分/全部转订单，可保留 approved 直至关闭；用 `converted_quantity` 跟踪，状态可保持 approved 或 closed）。

- 创建/编辑（`procurement.manage`）：项目可见；明细可选 WBS/工程量/任务/材料；金额服务端计算；draft；`procurement.requested`（创建/提交）。
- 提交（`procurement.submit`）：draft；至少一行、数量/金额 >0、关联对象同项目；→ submitted；`procurement.requested`。
- 审批（`procurement.review`）：submitted；非本人提交；→ approved/rejected；`procurement.approved`（或 rejected 事件）。
- 取消（`procurement.manage`）：未转单/未产生订单的剩余部分；→ cancelled；保留历史。
- 转订单：只能基于 approved 需求，累计转单数量 ≤ 需求数量；写订单 `purchase_request_id`；审计 `procurement.ordered`（订单审批时）。
- 重复请求：幂等键防重复创建；状态机拒绝重复审批。
- 回滚：状态、明细、审计同事务。

## 4. 采购订单（`purchase_orders`）

状态：`draft → submitted → approved | rejected`；`approved → closed | cancelled`（变更不改变主状态，通过变更单记录）。

| 操作 | 权限 | 前置条件 | 后置 | 关联更新/审计 |
| --- | --- | --- | --- | --- |
| 创建/编辑草稿 | `procurement.manage` | 项目可见；供应商启用且 supplier；明细服务端计算；可引用 approved 需求 | draft | 金额重算；草稿不写承诺 |
| 提交 | `procurement.submit` | draft；至少一行；供应商/关联对象有效 | submitted | 仅展示为待审批承诺；`procurement.requested` |
| 审批通过 | `procurement.review` | submitted；非本人提交 | approved | 同事务 `cost.post_commitment` 写入有效承诺台账；`procurement.approved` + `procurement.ordered` |
| 驳回 | `procurement.review` | submitted | rejected | 释放提交；审计 |
| 取消 | `procurement.manage`（已批准取消可要求 review 或 manage，按权限设计：建议 `procurement.manage` 提交取消，若已有验收/入库/应付需校验） | draft 可直接取消；approved 且无验收时释放承诺；已有验收时仅释放未履行部分，不删除验收/库存/应付事实 | cancelled | `cost.close_commitment` 释放未履行；审计 `procurement.reversed`（含原因与前后承诺） |
| 关闭 | `procurement.manage` | approved；全部行已验收（或明确关闭剩余） | closed | 释放未履行承诺（若行关闭）；补写承诺关闭；审计 |

- 变更（`procurement.manage` + `procurement.review` 审批）：draft/submitted/approved/rejected/cancelled 的变更单；审批通过锁定订单头/行应用差额，校验已验收数量不被下调低于累计验收；更新 `cost.adjust_commitment` 与历史快照；审计 `procurement.ordered`（变更）/`procurement.approved`。
- 重复验收由验收状态机约束；重复审批状态机拒绝。
- 回滚：订单状态、行数量、承诺调整、变更状态与历史全部同事务。

## 5. 采购验收（`purchase_receipts`）

状态：一次过账 `posted`；撤销通过反向记录，不改变历史或主状态归档为 `reversed`（保留原行，`reversed_at/by/reason`）；前置创建校验后直接 posted（也可 `draft` 暂存再 `post`，但过账必须原子）。

| 操作 | 权限 | 前置条件 | 后置 | 关联更新/审计 |
| --- | --- | --- | --- | --- |
| 创建并过账（或从 draft 过账） | `procurement.receive` | 订单 `approved`；项目/供应商一致；每行验收数量 ≤ 订单行剩余可验收量；数量>0；库存材料指定仓库 | posted | 同事务写验收单/行 → `materials` 入库（流水/余额/移动加权）→ 更新订单行 received_quantity → `cost.fulfil_commitment` → `payables.create_payable_from_purchase_receipt`；审计 `procurement.received` |
| 撤销/退回 | `procurement.review`（或 `procurement.receive` 视组织；v0.10.0 用 `procurement.review` 控制撤销） | posted 且未超过可撤销；若已入库需先处理退货/库存冲销；若已生成应付/支付需按应付红字/退款流程；原因必填 | reversed（保留原记录）+ 反向 | 生成反向验收/退货与库存反向流水（如适用）、冲减承诺履约/应付（不删除支付）；审计 `procurement.reversed` |

- 同一验收行重复入库由 `material_receipts` 来源唯一约束阻止；同一 `Idempotency-Key` 重复提交返回首次验收。
- 并发：锁订单行按序校验剩余量；失败（含库存/应付创建失败）整体回滚，不留验收半成品。
- 重复请求：幂等返回或 409。

## 6. 分包合同（`subcontracts`）

状态：`draft → submitted → approved | rejected`；`approved → terminated | closed`；`approved` 期间变更通过变更单。

- 创建/编辑（`subcontract.manage`）：项目可见；分包商启用且 subcontractor；明细 WBS/任务同项目；金额服务端计算。
- 提交（`subcontract.submit`）：draft；明细合法；→ submitted（待审批承诺，不写有效承诺）；审计 `subcontract.created`/提交事件。
- 审批（`subcontract.review`）：submitted；非本人提交；→ approved；`cost.post_commitment` 写有效承诺；审计 `subcontract.approved`。
- 驳回：→ rejected；审计。
- 变更（`subcontract.manage` + `subcontract.review` 审批）：审批后调整合同金额/明细/有效数量，已确认计量数量不得被降到低于已确认累计；承诺差额调整；版本历史；审计 `subcontract.approved`/变更事件。
- 终止/关闭：`subcontract.manage` 申请，校验未结算/未支付情况（终止不删除已发生结算/应付/支付；释放未履行承诺）；→ terminated/closed；审计。
- 回滚：状态、明细、承诺、版本快照同事务。

## 7. 分包工程量（`subcontract_measurements`）

状态：`draft → submitted → confirmed | rejected`；`draft/submitted → cancelled`；已确认不可覆盖，调整/冲销生成新单（`adjustment` 类型或反向记录）。

| 操作 | 权限 | 前置条件 | 后置 | 关联更新/审计 |
| --- | --- | --- | --- | --- |
| 创建/编辑草稿 | `subcontract.manage`（或 `subcontract.measure`） | 合同 approved；项目可见；至少关联 WBS/任务/工程量/证据说明；数量>0、金额服务端计算 | draft | — |
| 提交申报 | `subcontract.manage` | draft；对象同项目 | submitted | 审计事件 `subcontract.measured`（申报/提交） |
| 审核确认 | `subcontract.review` 或 `subcontract.measure`（按设计：审核确认用 `subcontract.review`；计量填报用 `subcontract.measure`） | submitted；非本人提交（默认）；累计确认数量 ≤ 合同行有效数量（原+批准变更）；确认人记录 | confirmed | 更新合同行已确认累计（派生/字段）；不可直接进入实际成本；审计 `subcontract.measured`（确认） |
| 驳回 | `subcontract.review` | submitted | rejected | 保留记录；审计 |
| 取消 | `subcontract.manage` | draft/submitted | cancelled | 保留历史 |
| 复核调整/冲销 | `subcontract.review` | 原单 confirmed；生成新计量/调整单引用原行，校验调整后合同累计不超有效范围 | 新单走正常审批流 | 保留原确认行；审计；后续结算按净确认数量 |

- 并发重复确认/结算：合同行锁串行；已确认行唯一性；重复请求幂等/冲突。
- 回滚：状态、合同行累计、历史审计同事务。

## 8. 分包结算（`subcontract_settlements`）

状态：`draft → submitted → confirmed | rejected`；`draft/submitted → cancelled`；`confirmed` 后只能通过冲销/调整单反向。

| 操作 | 权限 | 前置条件 | 后置 | 关联更新/审计 |
| --- | --- | --- | --- | --- |
| 创建/编辑 | `subcontract.manage` 或 `subcontract.settle` | 合同 approved；引用 confirmed 且未结算的计量行，数量≤未结算量；服务端计算金额 | draft | — |
| 提交 | `subcontract.manage`/`subcontract.settle` | draft；明细合法 | submitted | 审计 `subcontract.settled`（提交/变更） |
| 确认 | `subcontract.review` | submitted；非本人提交；计量仍有效、未重复结算；金额≤合同有效范围（超额须已批准变更） | confirmed | 同事务：更新合同行 settled_quantity → `cost.fulfil_commitment` → `cost.post_actual`（实际成本，唯一来源键）→ `payables.create_payable_from_subcontract_settlement` 生成应付 → 审计 `subcontract.settled` |
| 驳回 | `subcontract.review` | submitted | rejected | 释放占用；审计 |
| 取消 | `subcontract.manage` | draft/submitted | cancelled | 保留记录 |
| 冲销/调整 | `subcontract.review` | 原结算 confirmed；若存在有效支付需先按应付模块处理退款/调整；生成反向结算单引用原单，写反向成本/应付调整，不删除原记录 | 原单保留 `reversed` 标记或反向单确认 | 审计 `subcontract.settled`（冲销）/ `cost.reversed` |

- 唯一约束防同一 `measurement_item` 重复有效结算；锁顺序：合同 → 计量/结算行。
- 失败回滚包括结算状态、合同已结算数量、成本记录、应付生成与审计。

## 9. 材料入库（`material_receipts` / `material_stock_transactions`）

状态：`posted`（一次过账）；撤销生成反向流水与原单标记 `reversed` 保留。

- 触发：采购验收过账同事务调用（权限由采购验收 `procurement.receive` 控制；物料主数据维护需 `materials.manage`）。
- 前置：采购验收 posted；仓库/材料/项目匹配；数量>0；来源唯一未入库。
- 后置：写 material_receipts/items、IN 流水、余额（qty/value/avg）更新；审计 `material.received`。
- 失败回滚：外层采购验收事务整体回滚，库存/流水/验收均不落库。
- 重复请求：来源唯一键 + `idempotency_key`；重复入库拒绝/幂等返回。

## 10. 材料领用（`material_issues`）

状态：`draft`（可选暂存）→ `posted`；撤销生成反向流水并标记 `reversed`；v0.10.0 建议创建即原子过账（无草稿占库存）。

| 操作 | 权限 | 前置条件 | 后置 | 关联更新/审计 |
| --- | --- | --- | --- | --- |
| 创建并过账 | `materials.stock_out` | 项目/仓库匹配；数量>0；关联 WBS/任务可选但建议至少一项；锁定余额行后库存充足；库存未禁用 | posted | 写领用单/行、OUT 流水、更新余额（移动加权平均出库成本）、同事务 `cost.post_actual`（材料类实际成本）；审计 `material.issued` |
| 冲销/退回 | `materials.stock_out` 或 `materials.adjust`（建议 `materials.adjust` 控制撤销） | posted；存在未退/未冲销数量；原因必填 | reversed（或由退库单处理部分） | 反向流水（IN）+ 反向成本记录，不删除原流水；审计 `material.returned`/`material.adjusted` |

- 并发：余额行锁；库存不足拒绝（不产生负库存/流水/成本）。
- 重复请求：幂等键；同来源唯一键防重复过账。
- 回滚：领用单、流水、余额、成本、审计同事务。

## 11. 材料退库（`material_returns`）

状态：`posted`；冲销按反向处理。
- 权限：`materials.stock_out`（或 `materials.manage`；设计采用 `materials.stock_out`）。
- 前置：关联原领用行 posted；退库数量 ≤ 原领用未退数量；数量>0；项目/仓库/材料一致。
- 后置：写退库单/行、IN 流水（按原领用出库单价）、更新余额、`cost.reverse_actual`（或 post reversal `material_return`）冲减实际成本；审计 `material.returned`。
- 事务/回滚/幂等：同领用；并发退库锁原领用行与余额行。

## 12. 劳务合同（`labor_contracts`）

状态：`draft → submitted → approved | rejected`；`approved → terminated | closed`；变更通过变更单。
- 创建/编辑（`labor.manage`）：项目可见；劳务方（partners labor）启用；明细/计价合法；金额服务端计算。
- 提交（`labor.submit`）：draft → submitted（待审批承诺）；审计。
- 审批（`labor.review`）：submitted；非本人提交 → approved；同事务 `cost.post_commitment`；审计。
- 变更（`labor.manage` + `labor.review`）：差额调整承诺、历史保留、已确认工作量不因变更回退。
- 终止/关闭（`labor.manage`/review）：释放未履行承诺，保留历史；审计。
- 回滚/重复：同分包合同。

## 13. 劳务工作量（`labor_work_records` / `labor_measurements`）

状态：`recorded → submitted → confirmed | rejected`；`draft/recorded/submitted → cancelled`；confirmed 不可覆盖。
- 录入（`labor.manage`）：合同 approved；关联合同行、WBS/任务（同项目）；数量>0；可关联工程证据；→ recorded/submitted（按接口）；审计 `labor.recorded`。
- 提交（`labor.submit`）：→ submitted。
- 确认（`labor.review`）：submitted；非本人提交；累计确认 ≤ 合同行有效数量；→ confirmed；审计 `labor.confirmed`；不写实际成本（结算时才写）。
- 驳回/取消：见状态；保留历史。
- 调整：新记录/反向记录，不能改已确认行。
- 并发/回滚/幂等：合同行锁；同事务状态/累计/审计；重复确认状态机拒绝或幂等返回。

## 14. 劳务结算（`labor_settlements`）

状态：`draft → submitted → confirmed | rejected`；`draft/submitted → cancelled`；confirmed 通过反向调整。
- 创建/编辑（`labor.manage`/`labor.settle`）：引用 confirmed 计量/工作量；数量≤未结算；金额服务端计算。
- 提交（`labor.submit`/`labor.settle`）：→ submitted；审计。
- 确认（`labor.review`/`labor.settle` 权限按设计：结算确认使用 `labor.settle` 且不得自审；`labor.review` 用于工作量审核；文档 RBAC 明确）：校验无重复结算、范围合法；同事务更新已结算数量、`cost.fulfil_commitment`、`cost.post_actual`（劳务实际成本）、`payables.create_payable_from_labor_settlement`；审计 `labor.settled`。**修正：结算确认权限统一为 `labor.settle`，工作量审核为 `labor.review`。**
- 驳回（`labor.review` 或 `labor.settle` 按审批职责：驳回由 `labor.review` 执行）：释放占用。
- 冲销：有有效支付前需先处理应付；反向结算单+反向成本/应付调整；保留原记录；审计。
- 回滚/并发/幂等：合同行锁、计量唯一约束、同事务全回滚。

## 15. 应付款（`accounts_payable`）

状态：`open → partially_paid → paid`；`open/partially_paid → cancelled`（仅无有效支付且来源调整/取消经批准）；`paid` 因冲销可回到 `partially_paid/open`（金额驱动）。
- 生成：由来源确认事务内调用（`payables.manage` 权限隐含于来源流程，或独立生成接口需 `payables.manage`）；来源已确认；唯一来源键；→ open；写应付头/行；审计 `payable.created`。
- 调整/红字：`payables.manage` + 审批（`payables.review`）；校验调整后金额 ≥ 已支付金额；不删除原应付，新增调整/红字记录或通过明确调整单；保留历史；审计 `payable.approved`（调整）。
- 状态更新由支付/冲销事务自动计算，不允许人工直接改状态；取消仅未付且经授权并审计。
- 重复生成：来源唯一键幂等；并发：来源单据锁保证一次。
- 回滚：应付生成与来源确认同事务；独立调整事务失败回滚。

## 16. 付款申请（`payment_applications`）

状态：`draft → submitted → approved | rejected`；`draft/submitted/approved → cancelled`（approved 取消需校验无支付/申请未支付；v0.10.0 已批准申请默认不可取消，需驳回前或特殊审批；设计：仅 draft/submitted 可取消，approved 只能通过支付或由管理审批关闭未用额度——简化：approved 不支持取消，未支付额度可继续使用或保持，后续版本支持关闭）。

| 操作 | 权限 | 前置条件 | 后置 | 关联更新/审计 |
| --- | --- | --- | --- | --- |
| 创建/编辑草稿 | `payables.manage` | 项目可见；同一项目/往来方/币种；引用有效应付明细；申请行金额>0 服务端汇总 | draft | 不占用额度 |
| 提交 | `payables.submit` | draft；每行应付明细未取消；其他有效申请占用 + 本次 ≤ 应付明细金额 − 已支付；同项目/往来方/币种 | submitted | 占用额度；`payable.submitted` |
| 审批通过 | `payables.review` | submitted；非本人提交（默认限制）；项目权限 | approved | 记录审批人/时间/意见；审批≠支付；`payable.approved` |
| 驳回 | `payables.review` | submitted | rejected | 释放占用；审计 |
| 取消 | `payables.manage` | draft/submitted | cancelled | 释放占用；审计 |

- 已批准申请不可改金额；部分支付由支付累加，申请响应返回已付/未付额。
- 并发：提交/取消锁应付明细与申请行；重复提交幂等。
- 回滚：状态、占用派生查询（若用字段则同事务维护）、审计同事务。

## 17. 支付登记（`supplier_payments`）

状态：创建即可 `posted`（不可修改）；无草稿支付（或可选 draft，过账时才生效；v0.10.0 直接过账）。

| 操作 | 权限 | 前置条件 | 后置 | 关联更新/审计 |
| --- | --- | --- | --- | --- |
| 登记支付 | `payables.pay` | 申请 approved；请求幂等键检查；锁应付/申请后校验每行金额 ≤ 批准额 − 已支付；申请/应付未取消；项目权限；币种一致；凭证文档权限合法 | posted | 同事务写支付头/行；更新应付明细/头 paid_amount 与状态（partial/paid）；记录凭证关联；审计 `payment.paid`（含前后差异、关联申请/应付） |

- 重复请求：同 key 同载荷返回首次支付；同 key 不同载荷 409；并发唯一约束保障单一支付。
- 失败回滚：支付、应付累计、审计全部回滚，不影响申请额度。
- 禁止 API 直接修改支付记录金额/状态或物理删除。

## 18. 支付冲销（`payment_reversals`）

状态：创建即 `posted`（有效冲销）；原支付保持原始记录（可派生显示为部分/全部已冲销）。

- 操作：`payables.reverse`；前置：原支付 posted；冲销金额>0 且 ≤ 原支付未冲销余额（行级同样限制）；项目权限；原因必填；幂等键。
- 后置：写冲销头/行；减少应付已付、更新状态（paid→partially_paid/open）；更新申请支付统计（通过应付/支付计算）；审计 `payment.reversed`。
- 事务/回滚：锁定应付→申请→支付→写冲销→更新已付→审计，同事务；失败回滚。
- 重复请求：幂等键返回首次结果或 409；累计冲销不超原支付。

## 19. 成本归集（`cost_commitments` / `cost_entries`）

状态：归集记录写入即 `posted`（有效）；变更通过调整/新版本快照；冲销为反向记录。成本承诺有 `active/closed/cancelled` 生命周期。

| 操作 | 触发/权限 | 前置条件 | 后置 | 关联更新/审计 |
| --- | --- | --- | --- | --- |
| 写入承诺 | 领域审批事务内部调用（无需独立 API 权限；领域审批权限控制） | 来源单据 approved；来源键唯一；金额服务端核算；科目/WBS 同项目 | active 承诺记录 | 写 `cost_commitments` + 历史；审计由来源审批事件承载，另可写 `cost.posted` 元数据 |
| 调整/履约/关闭承诺 | 领域变更/验收/结算/取消事务内部调用 | 来源键存在；锁顺序合规；变更/关闭原因记录 | 金额更新 + 历史快照 / closed | `cost_commitments_history`；来源审计事件 |
| 写入实际成本 | 领域确认事务内部调用 `cost.post_actual`（领域权限控制） | 来源已确认（领用过账/结算确认）；来源键唯一；金额>0；科目/WBS 合法 | posted `cost_entries` | 来源唯一键防重；审计 `cost.posted`（可带来源事件共同记录） |
| 手工成本（旧） | `cost.manage` 创建草稿 → 提交 `cost.submit`？既有：`cost.manage` 提交与 `cost.confirm` 确认 | 既有状态机 draft→submitted→confirmed→reversed；仅 draft 可编辑 | confirmed 计入实际 | 既有 `project_cost_records`/history/audit 保持不变 |

- 无效/重复归集：唯一约束冲突时校验金额一致则幂等返回既有记录，不一致 `409`。
- 回滚：归集与来源业务同事务；失败不再产生孤立成本记录。

## 20. 成本冲销

- 操作：由来源域冲销/调整事务调用 `cost.reverse_actual`（权限由来源域审批/调整权限控制）；或旧手工成本 `cost.confirm` 权限反对已确认手工成本执行冲销（既有行为）。
- 前置：原成本记录存在且有效；冲销金额>0 且 ≤ 原记录未冲销金额；原因必填；幂等键。
- 后置：写反向 `cost_entries`（`entry_type='reversal'`，关联 `reverses_entry_id`）或旧手工记录 `status='reversed'`（保留原记录）；更新来源汇总；不回改已确认来源单据；审计 `cost.reversed`。
- 事务/回滚：与来源冲销同事务；失败回滚。
- 重复请求：幂等键/唯一冲销约束（同一原记录累计冲销不超原额）。

---

## 21. 状态机实现要求

1. 每个模块使用显式转换表/校验函数（如 `ALLOWED_TRANSITIONS[status][action]`），集中在服务层；
2. API 不提供任意状态 PATCH；仅提供动作端点（submit/review/approve/confirm/cancel/reverse 等）；
3. 重试策略使用 `core/db_retry.run_with_retry`（仅 40P01/40001，每次新事务）；
4. 所有状态转换必须写审计与历史；测试覆盖非法转换、越权转换、自审限制、并发与回滚。
