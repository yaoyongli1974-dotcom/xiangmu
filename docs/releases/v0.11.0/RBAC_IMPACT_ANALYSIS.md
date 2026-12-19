# RBAC 影响分析（RBAC_IMPACT_ANALYSIS）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 范围：权限目录现状核查、现有角色、项目级范围、企业级汇总、明细权限分离、v0.11.0 候选权限。

---

## 1. 现状核查（真实）

### 1.1 权限目录
- 来源：`backend/app/modules/tenancy/catalog.py::PERMISSIONS`。
- **实际权限数 = 111**（本轮脚本去重统计；与 `docs/RBAC_MATRIX.md` 声明的 77 不一致，需文档治理）。
- 与 v0.11.0 相关的现有权限：
  - 经营/成本：`workbench.read`、`business.read`、`cost.read/manage/confirm/reconcile`、`contract.read/manage/review`、`payment.read/manage`
  - 预算/采购/分包/材料/劳务/应付：`budget.*`、`procurement.*`、`subcontract.*`、`materials.*`、`labor.*`、`payables.read/manage/submit/review/pay`（`payables.pay` 与 `manage` 分离，`payables.reverse` 独立）
  - 基础：`tenant.*`、`org.*`、`project.*`、`project.member.*`、`role.*`、`permission.read`、`audit.read`、`document.*`、`wbs.read/manage`、`quantity.read/manage/approve`、`project.task.*`、`engineering.*`、`equipment.*`、`construction.*`、`quality.*`、`evidence.*`、`commissioning.*`、`acceptance.*`、`location.*`、`partners.read/manage` 等

### 1.2 内置角色（`BUILTIN_ROLES`，6 个）
| 角色 | scope | 关键授权（与经营相关） |
|---|---|---|
| `tenant_owner` | tenant | 全部 111 |
| `tenant_admin` | tenant | 全部 111 |
| `project_manager` | project | 含 `workbench.read`、`business.read`、`contract.*`、`payment.*`、`cost.*`、v0.10 全部 `budget/procurement/subcontract/materials/labor/payables.*`（**不含** `payables.pay`/`payables.reverse`/`partners.manage`/`gc.admin`） |
| `quality_inspector` | project | 含 `contract.read`、`payment.read`、`cost.read`（**不含 `business.read`、`workbench.read`**） |
| `member` | tenant | 含 `contract.read`、`payment.read`、`cost.read`（**不含 `business.read`、`workbench.read`**） |
| `viewer` | project | 含 `contract.read`、`payment.read`、`cost.read`（**不含 `business.read`、`workbench.read`**） |

### 1.3 权限依赖与项目范围（代码现状）
- `v010_scope.project_data_access(permission)`：项目路由门禁；租户管理员/租户级授权放行；否则要求在该项目上的项目角色携带该权限（一个项目的授权不授权另一个项目）。
- `v010_scope.row_project_access`：按行解析归属项目，跨项目/无权限返回 404（不泄露存在性）。
- `contracts.access.accessible_project_ids(session, principal, permission)`：租户管理员=全部；否则：租户级角色授予该权限 → 该用户活跃成员项目集合；否则 → 仅项目角色在对应项目授予该权限的项目。
- `contracts.access.finance_access(permission)`：企业级路由门禁（租户级授权 或 任一活跃项目角色授权）；随后 service 层用 `accessible_project_ids` 再收敛（项目级授权不能聚合其他项目）。
- `workbench_access`（`workbench/router.py`）：`workbench.read` 租户级或项目级授权。

---

## 2. 发现的权限问题（F-4，需在 v0.11.0 前裁定）

| 端点 | 后端权限 | 前端入口权限 | 不一致 |
|---|---|---|---|
| `GET /workbench/enterprise` | `finance_access("business.read")` | `hasPermission('business.read')` | 一致（需注意：仅持 `business.read` 的项目级授权也能进入，靠 service 再收敛） |
| `GET /workbench/projects/{id}/business` | `project_access("workbench.read")` | `ProjectBusinessTab` 用 `hasPermission('workbench.read')` | 一致，但**与 `/projects/{id}/business-summary` 权限不同**（后者 `business.read`） |
| `GET /projects/{id}/business-summary` | `project_data_access("business.read")` | `ProjectBusinessWorkspace` 用 `hasPermission('business.read') \|\| hasPermission('cost.read')`，`enabled: canBusiness`（含 cost.read） | **不一致**：仅 `cost.read` 用户会调 `business-summary` → 403 |
| `GET /projects/{id}/cost/four-quadrants` | `project_data_access("cost.read")` | `ProjectBusinessWorkspace` `canCost = 'cost.read'` | 一致 |
| `GET /projects/{id}/cost/quadrants/detail` | `cost.read` | 同 | 一致 |
| `GET /projects/{id}/payables/*` | `payables.read` | `ProjectBusinessWorkspace` `canPayables='payables.read'` | 一致 |

**根因**：`member`/`viewer`/`quality_inspector` 有 `cost.read` 但无 `business.read`，导致四区可见但经营摘要 403；前端 gate 用 `business.read || cost.read` 触发错误态。

**裁定建议（v0.11.0，见 ADR-005）**：
- 经营分析读权限统一为 **`business.read`**；`cost.read` 保留四区/成本明细；两者独立。
- 修正前端 `ProjectBusinessWorkspace` 的 `canBusiness` 判定为 `hasPermission('business.read')`（`business-summary`、`getBusinessSummary`、cost-variance 等经营接口用 `business.read`）；四区指标卡用 `cost.read`。
- `viewer/member` 是否应默认获得 `business.read`：**不自动**（仅项目成员/只读角色不应自动看到企业经营预测）。若业务希望只读角色可看项目经营，则应显式在对应项目角色授予 `business.read`。
- 修正 `/workbench/projects/{id}/business` 的权限与 `/projects/{id}/business-summary` 关系：在 v0.11.0 收敛为单一经营接口（建议 `business.read`），旧接口保留兼容并文档化（见 API_DESIGN）。

---

## 3. v0.11.0 候选权限（需评审裁定，禁止直接照搬）

| 候选 | 建议 | 说明 |
|---|---|---|
| `business.dashboard.read` | **不建议新增** | 使用现有 `business.read` 即覆盖企业+项目经营看板；不必要的权限碎片会增加角色配置负担 |
| `business.forecast.read` | **可选** | 若需把“预测（EAC/毛利/资金预测）”与“登记口径指标”分离，可新增；否则并入 `business.read` |
| `business.alert.read` | **建议新增** | 预警查看与处理分离 |
| `business.alert.manage` | **建议新增** | 预警指派/处理/关闭（与 `alert.read` 分离，满足任务书要求） |
| `business.cashflow.read` | **建议新增** | 资金预测查看；与实际付款权限（`payables.pay`/`payables.manage`）分离（满足要求 5） |
| `business.analysis.export` | **可选** | 若支持导出，需单独权限且导出复用页面数据权限过滤（满足要求 6）；否则暂不导出、不新增 |

**最小集裁定（见 ADR-005）**：新增 **3 项** `business.alert.read`、`business.alert.manage`、`business.cashflow.read`；`business.dashboard.*`/`business.forecast.read`/`business.analysis.export` 暂不新增（复用 `business.read`，导出若做则加 `business.analysis.export` 作为 P2）。权限总数 111 → **114**（若实施 alerts+cashflow）。

**角色授予建议**：
- `tenant_owner`/`tenant_admin`：全部（自动含新权限）。
- `project_manager`：加 `business.alert.read`、`business.alert.manage`、`business.cashflow.read`（项目经理可处理本项目预警、查看资金）。
- `quality_inspector`/`member`/`viewer`：**不加**（除非业务显式需要只读预警）。
- 财务/成本管理角色：当前无内置“财务/成本”角色（角色为 6 个内置 + 租户自定义）；v0.11.0 不强行新增内置角色（见 §4）。

---

## 4. 角色与权限分离要求落地（逐条对应任务书 §6.2）

1. **企业经营汇总只统计有权访问的项目**：`accessible_project_ids(principal,"business.read")` 已实现；新企业接口复用同一 helper（禁止另写过滤）。
2. **项目级预警不能跨项目访问**：预警路由用 `project_data_access("business.alert.read")`/`("business.alert.manage")` + 实例按 `project_id` 查询；详情 `row_project_access`。
3. **仅持 `business.read` 不自动获得合同/成本/支付明细权限**：经营汇总返回聚合值；点击追溯明细走各域读权限（`contract.read`/`cost.read`/`payables.read`...）。API 返回追溯链接的 `source_domain/source_id`，明细接口自身校验。
4. **预警处理权限与查看权限分离**：`business.alert.read`（GET）vs `business.alert.manage`（assign/resolve/close）。
5. **资金预测权限与实际付款权限分离**：`business.cashflow.read`（只读预测）vs `payables.pay`/`payables.manage`/`payables.reverse`（支付操作）。
6. **报表导出同页面数据权限过滤**：若提供导出（P2 或 P1 视范围），导出服务复用同一 `accessible_project_ids` 与查询逻辑；单独 `business.analysis.export` 权限。

### 4.1 权限审计
- 所有预警操作写 `audit_events`（`v010_common.audit`）。
- 权限拒绝沿用现有 `_check_permission` 记录被拒审计。
- `business_alert_manage` 操作要防止越权：处理人须为该 `project_id` 上被授权（`project_data_access`）。

---

## 5. 数据权限过滤要点（实施清单）

- 企业接口：先 `allowed = accessible_project_ids(principal, "business.read")`；再 `Project.tenant_id=tenant AND id ∈ allowed`（`None`=全租户）。
- 项目接口：`project_data_access(permission)` 依赖 + `ensure_project`；service 内所有查询带 `tenant_id`（RLS 兜底）。
- 不得在 SQL 中用前端传入的 `project_id` 列表做过滤而不与授权集合求交。
- 新表（预警）RLS：`tenant_id = app_current_tenant()` + FORCE；服务层追加 `project_id` 过滤。

---

## 6. 文档治理建议

- `docs/RBAC_MATRIX.md` 需更新为 **111** 项（并在 v0.11.0 实施后更新为 114）；列出 v0.10/v0.11 权限码与角色矩阵。本轮**不直接改**（任务纪律：规划分支可改文档，但矩阵大改动建议随实施），已在 `REVIEW_REPORT.md` 列为待办。
