# v0.10.0 API 设计

- 全局前缀：`/api/v1`（`backend/app/main.py` `API_PREFIX`）
- 认证：沿用现有 JWT + 租户上下文；每个请求由 `get_principal` 绑定租户/用户（`SET LOCAL`）。
- 所有项目级业务路由位于 `/api/v1/projects/{project_id}/...`；租户级主数据位于 `/api/v1/...`。
- 本文档定义边界、参考端点、请求/响应规则；具体字段在实现时用 Pydantic schema 固化，金额/数量返回规范化十进制**字符串**（如 `"12345.00"`），禁止前端 JS 浮点计算财务金额。

---

## 1. 通用协议

### 1.1 成功与错误响应

- 列表统一使用现有 `Page[T]`：`{items, page, page_size, total, next_cursor}`；所有列表分页，不提供无边界业务明细导出查询；
- 常见成功状态码：
  - `200`：查询/动作成功；
  - `201`：创建资源；
  - `204`：无内容（如软删除/取消草稿，按需使用）；
- 统一错误载荷（复用 `core/errors.py`）：`{code, message, request_id, details?}`；
  - `401 unauthorized`；`403 forbidden`；`404 not_found`（资源不存在或无权访问统一 404，避免 ID 枚举）；
  - `409 conflict`（状态冲突、重复业务、幂等键载荷不一致、余额不足/超验收/超结算/超付等业务冲突按模块约定可返回 409）；
  - `422 validation_error`（字段/金额精度/数量非法）；
  - `429 rate_limited`；`500 internal_error`（不泄露内部 SQL/堆栈）。

### 1.2 分页/排序/筛选

- 查询参数：`page`（默认 1）、`page_size`（默认 20，最大 `settings.max_page_size`）、`sort`（允许字段白名单，如 `created_at`/`-created_at`）、`keyword`（按编号/名称模糊，参数化查询防注入）；
- 业务筛选：`status`、`date_from`/`date_to`（按模块明确时间字段）、`wbs_node_id`、`cost_category_id`、`partner_id`、`warehouse_id`、`material_id` 等；
- 所有筛选/列表按当前主体可访问项目集合过滤（`accessible_project_ids` / `finance_access`）；项目路径参数不匹配或无权限返回 404/403。

### 1.3 幂等

- 关键写接口（采购验收、库存领用/退库、结算、应付生成、付款申请提交、支付登记、冲销、成本手工登记）接受请求头 `Idempotency-Key: <opaque>`；服务端按租户存储 `idempotency_key` 唯一键 + `request_fingerprint`（规范化 JSON 的 SHA-256）；
- 相同 key + 相同载荷：返回首次请求的结果（相同资源/状态码语义）；相同 key + 不同载荷：`409 conflict`；
- 无幂等键的重复业务提交（如重复验收同一订单行剩余量不足、重复结算同一计量行）由业务约束/行锁返回 `409`；
- 幂等记录与业务数据同事务写入。

### 1.4 状态与动作端点

- 不提供修改 `status` 字段的通用 PATCH；状态迁移使用动作端点：
  - `POST .../{id}/submit`、`.../{id}/review`（body 含 `approve: bool`、`comment`）、`.../{id}/confirm`、`.../{id}/cancel`、`.../{id}/reverse` 等；
- 动作端点校验服务端状态机、前置条件、权限、审批人与提交人分离（默认禁止自审）；
- 每次动作写 `audit_events`（同事务）及必要的域历史表。

### 1.5 事务与并发

- 每个写请求一个事务（`get_session` 依赖）；服务层完成 `commit`；异常 `rollback`；
- 涉及并发冲突的服务遵守全局锁顺序；可重试错误通过 `core/db_retry.run_with_retry` 在新的 Session/事务中有限重试（仅 40P01/40001），默认业务层包装控制器按需启用；不重试约束/校验错误。

---

## 2. 路由边界总览

```text
租户级主数据：
  /api/v1/business-partners
  /api/v1/material-categories
  /api/v1/material-units
  /api/v1/materials
  /api/v1/labor-teams

项目级经营：
  /api/v1/projects/{project_id}/budgets
  /api/v1/projects/{project_id}/procurement/...
  /api/v1/projects/{project_id}/subcontracts/...
  /api/v1/projects/{project_id}/materials/...
  /api/v1/projects/{project_id}/labor/...
  /api/v1/projects/{project_id}/payables/...
  /api/v1/projects/{project_id}/cost/...
  /api/v1/projects/{project_id}/business-summary

既有保持：
  /api/v1/contracts, /api/v1/projects/{id}/contracts, payment-plans, receipts, ...（收入侧）
  /api/v1/cost-categories, /api/v1/projects/{id}/cost-records, /api/v1/cost-records/{id}
  /api/v1/workbench/...
```

---

## 3. 端点设计（参考；实现时命名可沿用项目规范但语义一致）

### 3.1 往来方 `partners`

| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| `GET /business-partners` | `partners.read`（新增）或复用的采购/分包/劳务读权限之一，按设计在 RBAC 统一：`partners.read` | 分页；筛选 `partner_category`/`status`/`keyword` |
| `POST /business-partners` | `partners.manage` | 创建；校验分类/编号唯一 |
| `GET /business-partners/{id}` | `partners.read` | 详情（租户内） |
| `PATCH /business-partners/{id}` | `partners.manage` | 修改非敏感字段/状态；审计；编号不可改 |
| `GET /business-partners/{id}/summary` | `payables.read` 或对应域权限 | 往来汇总（应付/已付/项目分布），无权限不返回金额 |

种子权限建议：`partners.read`、`partners.manage`；若为控制权限膨胀，可与各域读/管理权限合并，但 RBAC 文档按独立权限列出并说明绑定关系。实现时遵循最终 RBAC_DESIGN。

### 3.2 预算 `budget`

| 方法/路径 | 权限 | 请求/说明 |
| --- | --- | --- |
| `GET /projects/{project_id}/budgets` | `budget.read` | 返回项目预算头与版本摘要（未建立返回空/404 按设计：建议 200 + null/空列表，前端空状态） |
| `POST /projects/{project_id}/budgets/versions` | `budget.manage` | 创建初始/调整草稿版本 `{change_type, reason?, currency?, tax_included?, items:[{cost_category_id, wbs_node_id?, name, unit?, quantity, unit_price, remark?}]}`；金额服务端计算 |
| `GET /projects/{project_id}/budgets/versions/{version_id}` | `budget.read` | 版本详情 + 明细分页/总数（金额字符串） |
| `PATCH /projects/{project_id}/budgets/versions/{version_id}` | `budget.manage` | 仅 draft 可编辑明细；审计快照 |
| `POST /projects/{project_id}/budgets/versions/{version_id}/submit` | `budget.submit` | 提交 |
| `POST /projects/{project_id}/budgets/versions/{version_id}/review` | `budget.review` | `{approve, comment?}`；通过后生效并 supersede 旧版 |
| `POST /projects/{project_id}/budgets/versions/{version_id}/cancel` | `budget.manage` | 取消 draft/submitted |
| `GET /projects/{project_id}/budgets/versions` | `budget.read` | 版本历史分页，支持状态；支持 `?compare_to=version_id` 或独立 compare 端点返回行级差异 |
| `GET /projects/{project_id}/budgets/versions/compare?from=&to=` | `budget.read` | 版本差异（科目/WBS 维度金额差、数量差） |
| `POST /projects/{project_id}/budgets/adjustments` | `budget.manage` | 创建调整草稿（引用 base_version_id、原因、delta 行或缺省复制）；提交/审批端点类似 |
| `GET /projects/{project_id}/budgets/adjustments` | `budget.read` | 调整历史分页 |
| `POST /projects/{project_id}/budgets/adjustments/{id}/submit` / `review` | `budget.submit` / `budget.review` | 审批通过生成新版本并生效 |
| `GET /projects/{project_id}/budgets/versions/{version_id}/approvals` | `budget.read` | 审批历史 |
| `GET /projects/{project_id}/budgets/history` | `budget.read` | 预算历史/审计摘要 |

- 错误：无生效版本可返回 `409` 当业务需要生效预算（如对比/超预算校验）；预算版本号冲突 `409`；跨项目 WBS/科目 `422`。
- 幂等：创建版本/调整支持 `Idempotency-Key`。
- 审计：`budget.created`, `budget.submitted`, `budget.approved`, `budget.adjusted`。

### 3.3 采购 `procurement`

| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| `GET /projects/{project_id}/procurement/requests` | `procurement.read` | 分页/筛选 status/date/keyword |
| `POST /projects/{project_id}/procurement/requests` | `procurement.manage` | 创建草稿（items 可关联 wbs/quantity/task/material） |
| `PATCH .../requests/{id}` | `procurement.manage` | 仅 draft 可改 |
| `POST .../requests/{id}/submit` / `review` / `cancel` | `procurement.submit` / `procurement.review` / `procurement.manage` | 动作端点 |
| `GET /projects/{project_id}/procurement/orders` | `procurement.read` | 分页/筛选 |
| `POST /projects/{project_id}/procurement/orders` | `procurement.manage` | 创建订单草稿（可带 `purchase_request_id`） |
| `PATCH .../orders/{id}` | `procurement.manage` | 仅 draft |
| `POST .../orders/{id}/submit` / `review` / `cancel` / `close` | `procurement.submit` / `procurement.review` / `procurement.manage` | 审批通过写承诺 |
| `POST .../orders/{id}/changes` + `GET .../changes` | `procurement.manage` / `procurement.read` | 变更单创建/列表；`.../changes/{id}/submit` `review` 审批 |
| `GET .../orders/{id}` | `procurement.read` | 详情含明细、已验收数量、关联变更/验收/应付摘要 |
| `GET /projects/{project_id}/procurement/receipts` | `procurement.read` | 验收列表 |
| `POST /projects/{project_id}/procurement/receipts` | `procurement.receive` | 创建并过账验收：`{order_id, warehouse_id, received_at, items:[{order_item_id, quantity, ...}], note?}`；透传/校验 `Idempotency-Key`；返回验收 + 入库/应付摘要（或子资源引用） |
| `GET .../receipts/{id}` | `procurement.read` | 详情（关联入库流水/应付） |
| `POST .../receipts/{id}/reverse` | `procurement.review` | 撤销/退货冲销，原因必填 |
| `POST /projects/{project_id}/procurement/returns` | `procurement.review` 或 `procurement.receive`（退货权限建议 `procurement.review` 控制） | 采购退货：关联验收行、数量、仓库、原因 |

- 列表/详情均需项目权限；金额服务端计算；验收库存/应付失败整体回滚；审计事件 `procurement.requested`, `procurement.approved`, `procurement.ordered`, `procurement.received`, `procurement.reversed`。

### 3.4 分包 `subcontract`

| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| `GET /projects/{project_id}/subcontracts` | `subcontract.read` | 分页/筛选 |
| `POST /projects/{project_id}/subcontracts` | `subcontract.manage` | 创建草稿（明细含 wbs/quantity/task） |
| `PATCH .../subcontracts/{id}` | `subcontract.manage` | 仅 draft |
| `POST .../subcontracts/{id}/submit` / `review` / `terminate` | `subcontract.submit` / `subcontract.review` | 审批写承诺；终止释放未履行 |
| `POST .../subcontracts/{id}/changes`；`.../changes/{id}/submit` `review` | `subcontract.manage`/`subcontract.submit`/`subcontract.review` | 变更与历史 |
| `GET .../subcontracts/{id}` | `subcontract.read` | 详情（明细、已确认/已结算量、结算/应付摘要） |
| `GET /projects/{project_id}/subcontracts/measurements` | `subcontract.read` | 工程量申报列表 |
| `POST .../measurements` | `subcontract.measure`/`subcontract.manage` | 申报草稿/提交（支持动作端点 submit） |
| `POST .../measurements/{id}/submit` | `subcontract.measure` | 提交 |
| `POST .../measurements/{id}/review` | `subcontract.review` | 确认/驳回（确认人≠提交人） |
| `POST .../measurements/{id}/cancel` | `subcontract.manage` | 草稿/提交取消 |
| `GET /projects/{project_id}/subcontracts/settlements` | `subcontract.read` | 结算列表 |
| `POST .../settlements` | `subcontract.settle`/`subcontract.manage` | 创建结算草稿（引用 measurement_item_id）；提交/确认；确认写成本/应付 |
| `POST .../settlements/{id}/submit` / `confirm` / `reject` / `reverse` | `subcontract.settle` / `subcontract.review` | 权限按状态机文档（确认 `subcontract.settle` 且非自审，驳回 `subcontract.review`） |

- 审计：`subcontract.created`, `subcontract.approved`, `subcontract.measured`, `subcontract.settled`。

### 3.5 材料 `materials`

租户级主数据：
| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| `GET/POST /material-categories`，`PATCH /material-categories/{id}` | `materials.read` / `materials.manage` | 分类分页/维护 |
| `GET/POST /material-units` | `materials.read` / `materials.manage` | 单位（精度） |
| `GET/POST /materials`，`GET/PATCH /materials/{id}` | `materials.read` / `materials.manage` | 材料目录分页/筛选 keyword/category/status；禁用不删除 |

项目级：
| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| `GET/POST /projects/{project_id}/materials/warehouses` | `materials.read` / `materials.manage` | 仓库列表/创建；PATCH 状态/名称 |
| `GET /projects/{project_id}/materials/stock` | `materials.read` | 库存余额分页（按仓库/材料/关键字筛选） |
| `GET /projects/{project_id}/materials/stock/transactions` | `materials.read` | 库存流水分页（筛选仓库/材料/类型/时间/来源） |
| `POST /projects/{project_id}/materials/issues` | `materials.stock_out` | 创建并过账领用：`{warehouse_id, issued_at, issued_to?, items:[{material_id, quantity, wbs_node_id?, task_id?, quantity_item_id?}]}`；`Idempotency-Key`；返回单据/成本归集引用 |
| `GET .../materials/issues` / `{id}` | `materials.read` | 领用列表/详情 |
| `POST .../materials/returns` | `materials.stock_out` | 退库：引用原领用行/数量；写反向成本 |
| `GET .../materials/returns` | `materials.read` | 退库列表 |
| `POST .../materials/adjustments` | `materials.adjust` | 库存调整（原因必填、审计、流水） |
| `GET .../materials/adjustments` | `materials.read` | 调整列表 |
| 入库：由采购验收接口同事务生成；`GET /projects/{project_id}/materials/receipts`（或通过库存流水查询） | `materials.read` | 查看采购入库记录/关联来源 |

- 审计：`material.received`, `material.issued`, `material.returned`, `material.adjusted`。
- 库存不足 / 负库存：`409 conflict`（业务冲突，不回滚其他并发成功请求）；不允许修改余额绕过流水（不提供余额写入端点）。

### 3.6 劳务 `labor`

| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| `GET/POST /labor-teams`，`PATCH /labor-teams/{id}` | `labor.read` / `labor.manage` | 租户级班组管理 |
| `GET /projects/{project_id}/labor/contracts` | `labor.read` | 劳务合同列表 |
| `POST /projects/{project_id}/labor/contracts` / `PATCH` | `labor.manage` | 草稿（items、计价方式、WBS/任务关联） |
| `POST .../contracts/{id}/submit` / `review` / `terminate` | `labor.submit` / `labor.review` | 审批写承诺；终止释放未履行 |
| `POST .../contracts/{id}/changes`; `.../changes/{id}/submit` `review` | `labor.manage`/`labor.submit`/`labor.review` | 变更/历史 |
| `GET /projects/{project_id}/labor/work-records` | `labor.read` | 工作量记录列表 |
| `POST .../work-records` | `labor.manage` | 录入工作量（关联合同行/WBS/任务/证据） |
| `POST .../work-records/{id}/submit` / `confirm`(审核) | `labor.submit` / `labor.review`（或确认动作 `confirm` 用 `labor.review`） | 提交/审核；确认不可覆盖；不写实际成本 |
| `POST /projects/{project_id}/labor/measurements` / submit / confirm | `labor.manage`/`labor.submit`/`labor.review` | 计量单（如采用计量单汇总）；引用已确认记录 |
| `GET/POST /projects/{project_id}/labor/settlements`; submit/confirm/reverse | `labor.read` / `labor.manage` 或 `labor.settle` / `labor.review`（确认结算：`labor.settle`，驳回：`labor.review`） | 结算确认写实际成本+应付 |

- 审计：`labor.recorded`, `labor.confirmed`, `labor.settled`。

### 3.7 应付款与支付 `payables`

| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| `GET /projects/{project_id}/payables` | `payables.read` | 应付款列表：筛选 status/partner/due_date/keyword；分页 |
| `GET /projects/{project_id}/payables/{id}` | `payables.read` | 详情：来源、明细、已申请/已批准/已付/未付、付款申请与支付历史 |
| `POST /projects/{project_id}/payables/{id}/cancel` | `payables.manage`（+审批？设计：无有效支付且经 `payables.review` 批准/或直接 manage+审计；按状态机文档采用 manage 且校验无支付，涉及来源确认取消需来源域权限） | 取消无支付应付（保留历史） |
| `GET /projects/{project_id}/payables/aging` | `payables.read` | 应付账龄汇总（按到期区间/往来方） |
| `GET /projects/{project_id}/payables/summary` | `payables.read` | 项目应付/申请/批准/已付汇总 |
| `GET /projects/{project_id}/payment-applications` | `payables.read` | 付款申请列表/筛选 status/partner |
| `POST /projects/{project_id}/payment-applications` | `payables.manage` | 创建草稿（items:[payable_item_id, applied_amount]）；同一项目/往来方/币种校验 |
| `PATCH .../payment-applications/{id}` | `payables.manage` | 仅 draft 可改行 |
| `POST .../payment-applications/{id}/submit` | `payables.submit` | 提交占用；可带 `Idempotency-Key` |
| `POST .../payment-applications/{id}/review` | `payables.review` | `{approve, comment?}`；默认非自审 |
| `POST .../payment-applications/{id}/cancel` | `payables.manage` | draft/submitted 取消释放占用 |
| `GET .../payment-applications/{id}` | `payables.read` | 详情（行批准额、已付、未付） |
| `GET /projects/{project_id}/supplier-payments` | `payables.read` | 支付列表 |
| `POST /projects/{project_id}/supplier-payments` | `payables.pay` | 登记支付：`{application_id, paid_at, method, reference_no?, voucher_document_id?, items:[{payable_item_id, amount}]}`；`Idempotency-Key` |
| `GET .../supplier-payments/{id}` | `payables.read` | 支付详情（原记录、冲销记录、凭证链接） |
| `POST /projects/{project_id}/payment-reversals`（或 `supplier-payments/{id}/reverse`） | `payables.reverse` | 冲销：`{payment_id, amount 或 items, reason}`；保留原支付 |
| `GET .../payment-reversals` | `payables.read` | 冲销记录 |
| `GET /projects/{project_id}/payables/reconciliation` | `cost.read`/`payables.read`（对账接口建议 `cost.read` 或 `cost.reconcile`） | 应付与支付对账结果/问题列表 |

- 错误：跨项目/跨往来方/跨币种申请 `422`/`409`；超额申请/支付 `409`；重复支付幂等返回或 `409`。
- 审计：`payable.created`, `payable.submitted`, `payable.approved`, `payment.paid`, `payment.reversed`。
- 凭证附件上传复用 `/api/v1/documents`（如已有项目文档接口）或按现有附件上传方式；支付接口只接收 `voucher_document_id` 并校验项目/可见性。

### 3.8 成本四区与对账 `cost`

| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| `GET /projects/{project_id}/cost/four-quadrants`（或 `/business-summary` 同数据） | `cost.read` | 四区汇总：支持 `cost_category_id`、`wbs_node_id`、`date_from/date_to`、`group_by=category|wbs`；返回 Decimal 字符串；无权限 404/403 |
| `GET /projects/{project_id}/cost/quadrants/detail` | `cost.read` | 按区（budget/commitment/actual/paid）分页明细与来源跳转；禁止无界导出 |
| `GET /projects/{project_id}/cost/reconciliations` | `cost.read`（或 `cost.reconcile`） | 对账运行历史与问题分页 |
| `POST /projects/{project_id}/cost/reconciliations` | `cost.reconcile` | 触发对账检查（项目范围，必要时指定检查码）；返回 run 与问题汇总；差异不自动修正 |
| `GET /projects/{project_id}/cost/reconciliations/{run_id}` | `cost.read` | 对账详情与差异定位 |
| `POST /projects/{project_id}/cost/reconciliations/issues/{id}/resolve` | `cost.reconcile` | 人工处理差异 `{resolution_note, action: resolve|ignore}`，审计 `cost.reconciled` |
| `GET /projects/{project_id}/cost/reconciliation/summary` | `cost.read` | 四区与来源对账摘要 |
| 既有手工成本接口保持：`/cost-categories`、`/projects/{id}/cost-records`、`/cost-records/{id}` | 既有 `cost.read/manage/confirm` | 语义不变；确认计入实际成本 |

- 审计：`cost.posted`, `cost.reconciled`, `cost.reversed`。
- 导出接口若提供，必须重新按权限与项目范围过滤并写审计；禁止复用未授权汇总数据。

### 3.9 经营分析 `workbench`

| 方法/路径 | 权限 | 说明 |
| --- | --- | --- |
| `GET /projects/{project_id}/business-summary` | `business.read` 或 `cost.read`（按 RBAC：经营汇总 `business.read`，明细需各模块权限） | 项目四区经营总览 + 预算偏差 + 未履约承诺 + 待审批承诺 + 应付未付 + 风险标记；支持日期过滤 |
| `GET /api/v1/workbench/enterprise`（既有扩展） | `finance_access("business.read")` | 多项目汇总；保留旧字段语义，可新增 `budget_amount/commitment_amount/actual_amount/paid_amount` 汇总；行级项目权限过滤 |
| `GET /api/v1/workbench/projects/{project_id}/business`（既有扩展示例） | `business.read` 等 | 项目经营 tab 数据：四区摘要/趋势（按日期聚合）/科目/WBS 维度 |
| 既有 `/workbench/summary`、`/workbench/projects/{id}` | 既有权限 | 保持向后兼容，不改变原 return 语义 |

- 性能：所有汇总使用集合查询/聚合，避免 N+1；四区接口查询计划需走索引；必要时使用可重建投影；
- 返回金额全部为字符串（两位小数），前端直接展示不做浮点运算。

### 3.10 跨模块审计/历史查询

- 各资源历史端点模式：`GET /.../{id}/history`（预算版本审批历史、采购订单变更历史、计量/结算历史、库存流水、支付/冲销记录）；
- 审计事件统一通过既有 `GET /api/v1/audit`（权限 `audit.read`）查询，支持按 resource_type/resource_id 过滤；新增业务事件命名遵循任务书要求。

---

## 4. 兼容性约定

- 既有 `/contracts`、`/payment-receipts` 等收入侧 API 不改变语义/字段；
- 既有 `workbench` 响应字段不删除、不改名，新增字段可选；
- 既有 `cost-records` 手工成本接口保持；
- 新 API 默认统一 `/api/v1` 前缀并注册到 `main.py` 现有 router 包含机制；
- 所有新路由依赖复用现有 `project_access`/`project_access_by_row`/`finance_access` 与会话依赖，不新建认证/租户上下文。

---

## 5. 验收检查

- 所有列表分页、筛选、排序有边界；
- 所有写接口验证项目/租户归属与权限；
- 关键写接口具备幂等行为与并发测试；
- 金额/数量精度与 Decimal 字符串返回；
- 403/404 不泄露跨租户/跨项目资源存在性；
- 每个动作产生对应审计事件及前后快照。
