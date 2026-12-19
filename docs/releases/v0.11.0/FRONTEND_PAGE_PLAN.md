# 前端页面规划（FRONTEND_PAGE_PLAN）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 原则：**优先扩展现有页面**；不重复建设四区总览与成本对账；不为页面数量增加路由；指标可追溯；筛选与后端一致；企业级/项目级明确区分。

---

## 1. 现有页面复用评估

| 现有路由/页面 | 处理 |
|---|---|
| `/enterprise-workbench`（`EnterpriseWorkbenchPage.tsx`） | **扩展**为企业经营驾驶舱（新增预算/承诺/实际/已付/应付未付指标卡 + 成本偏差排行 + 资金压力排行 + 跳转项目经营）。保留筛选（项目/日期）。 |
| `/projects/:id/business`（`ProjectBusinessWorkspace.tsx`） | **扩展**为项目经营驾驶舱（四区卡已存在 + 新增 EAC/毛利预测、成本趋势、成本偏差、资金计划、WBS 成本、变更影响、预警 tab）。**不新建重复四区总览页**。 |
| `/projects/:id/cost/reconciliation`（`CostReconciliationPage`） | 保留，不重复建设。 |
| `ProjectBusinessTab.tsx`（项目详情 business tab） | 复用/收敛到 `/projects/:id/business`（保持 tab 内摘要，链接到经营工作区）。 |
| `/projects/:id/budget`、采购/分包/材料/劳务/应付/付款页 | 保留；补齐下列 P2#8 缺失操作入口。 |
| `/projects/:id/wbs-quantity`（`ProjectWbsQuantityTab`） | 保留；WBS 成本进度联动作为 `/business` 内 tab 或链接到 WBS 成本分析视图。 |

---

## 2. 候选路由与页面（最终最小集）

| 路由 | 类型 | 页面/组件 | 数据来源（API） | 权限门禁 | 操作闭环 |
|---|---|---|---|---|---|
| `/enterprise-workbench`（现有） | 扩展 | `EnterpriseWorkbenchPage`（新增指标卡、排行表、风险列表） | `/workbench/enterprise/overview`、`/projects`、`/cost-ranking`、`/risk-ranking` | `business.read` | 点击项目 → `/projects/:id/business`；排行/风险可追溯来源（跳转项目经营） |
| `/projects/:id/business`（现有） | 扩展为主工作区 | `ProjectBusinessWorkspace` + 子 tab：`经营总览`（默认）、`成本偏差`、`成本预警`、`资金计划`、`WBS 成本`、`变更影响`、`预测` | `/business/overview`、`/business/cost-variance`、`/business/cost-trend`、`/business/alerts`、`/cash-planning/overview|aging|forecast`、`/business/wbs-costs`、`/business/change-impacts`、`/business/profit-forecast` + 现有四区接口 | 按 tab：`business.read` 主；预警 tab `business.alert.read`（管理按钮 `business.alert.manage`）；资金 tab `business.cashflow.read`；四区 tab `cost.read` | 指标卡可点击下钻到明细（quadrant detail/alerts detail/来源单据）；预警 assign/resolve 操作（`business.alert.manage`） |
| `/projects/:id/business/alerts`（或保持为 tab，不单开路由） | 推荐 **tab** | `CostAlertsTab` | `/business/alerts…` | `business.alert.read`/`manage` | 指派（选择处理人）、处理/关闭（填意见），状态机可见 |
| `/projects/:id/business/cost-variance` | 推荐 **tab** | `CostVarianceTab` | `/business/cost-variance`、`/business/cost-trend` | `business.read` | 维度切换（project/category/wbs/source）、排行下钻 |
| `/projects/:id/business/cash-planning` | 推荐 **tab** | `CashPlanningTab` | `/cash-planning/*` | `business.cashflow.read` | 账龄分维度、30/60/90 预测（口径标签）、明细追溯 |
| `/projects/:id/business/wbs-costs` | 推荐 **tab** | `WbsCostTab` | `/business/wbs-costs`、`/{wbs_id}` | `business.read` | WBS 树展开、节点明细 |
| `/projects/:id/business/change-impacts` | 推荐 **tab** | `ChangeImpactTab` | `/business/change-impacts` | `business.read` | 按域筛选、快照对比、追溯 |
| `/projects/:id/business/forecast` | 推荐 **tab**（可并入总览） | `ProfitForecastPanel` | `/business/profit-forecast` | `business.read` | 口径/假设/数据完整度展示 |

**裁定**：以 **现有页面扩展 + 项目经营工作区 tab** 实现，**不新增 7 个独立顶级路由**（任务书候选 `/enterprise-dashboard`、`/projects/:id/business-dashboard` 等无需新建，避免重复）。保留可选别名路由仅在需要深链时添加（如 `/projects/:id/business?tab=alerts`）。详见 `VERSION_SCOPE.md` / `ADR-006`。

---

## 3. 组件与交互规范

- **金额**：统一 `formatMoney(String(v))`（现有 `utils/format`），不 float。
- **空/加载/错误**：沿用 `components/States.tsx`（`LoadingBlock`/`EmptyState`/`ErrorState`）。
- **数据缺失 vs 0**：接口返回 `null` 显示“—/数据不足”，不显示 0。
- **口径提示**：预计毛利/预测/资金预测显示 `METRIC_NOTE` 类免责（经营预测口径，非会计利润）；资金预测标注 basis/assumption。
- **权限**：`hasPermission` 控制入口与操作按钮；修正 F-4：`business-summary`/经营接口用 `business.read`，四区指标卡用 `cost.read`，不要把 `cost.read` 当作 `business.read`。
- **服务端分页/筛选**：列表使用 `page/page_size` 与筛选参数传后端（沿用现有 Table + useQuery 模式）。
- **来源追溯**：聚合行提供“查看来源”→ 调对应明细接口（由后端权限校验）；四区明细已有 `getQuadrantDetail`。
- **懒加载**：新增 tab 组件沿用 `lazy` 分包（现有 `wrapLazy`）。

---

## 4. P2 #8 前端补齐（若纳入本版）

| 缺失前端 | 现有后端 | 建议 |
|---|---|---|
| 采购订单变更 | `/projects/{id}/procurement/orders/{id}/changes…` | 在 `ProcurementOrdersPage` 订单详情加“变更”抽屉（列表/新建/提交/审批）；前端 `api/v010.ts` 补函数 |
| 分包合同变更 | `/projects/{id}/subcontracts/{sub_id}/changes…` | `SubcontractsPage` 详情加变更入口 |
| 劳务合同变更 | `/projects/{id}/labor/contracts/{id}/changes…` | `LaborPage` 加变更入口 |
| 材料调整 | `/projects/{id}/materials/adjustments` | `MaterialsPage` 增加“调整”tab/入口 |
| 劳务计量单 | `/projects/{id}/labor/measurements…` | `LaborPage` 加计量单页/入口 |

> 这些是**已存在后端能力、缺前端闭环** → 优先补齐（见 `P2_DISPOSITION_MATRIX.md`，建议纳入 v0.11.0 P1-D 或作为 P1 前端补齐）。

---

## 5. 测试（前端）

- 新增 Vitest：企业经营驾驶舱指标渲染（Decimal 字符串）、项目经营各 tab 渲染与权限门禁、预警列表/操作（assign/resolve 调用）、资金预测 basis 标签、WBS 成本 tab、变更影响 tab；mock API（沿用 `v010-flows.test.tsx` 风格）。
- 修 F-4 权限测试：仅 `cost.read` 不请求 `business-summary`。
- 不新增 E2E 必须项（可按发布门禁补 1 条主流程 E2E）。
