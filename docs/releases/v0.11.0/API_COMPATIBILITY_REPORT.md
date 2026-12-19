# v0.11.0 API 兼容性报告 (API_COMPATIBILITY_REPORT)

> 基线：v0.10.0（`189d190b...`）。本轮仅新增接口/字段；既有路由、参数与响应字段保持兼容。旧测试 404 项零修改断言通过（除权限数/版本号/迁移 head 期望外）。

## 1. 保留兼容的旧接口（deprecated，不删除）

| 接口 | 状态 | 权限 | 行为变化 |
|------|------|------|----------|
| `GET /api/v1/workbench/enterprise` | 保留兼容（内部切换统一指标服务） | `business.read`（`finance_access`） | F-1：实际成本改为 `business_actual + legacy_manual`，增加预算/承诺/实际/已支付/应付未付/EAC/预计毛利等可选字段；原有字段（合同、收款、确认/未确认成本、登记口径毛利、risk_count、scope、projects、risks）保留且语义与既有测试一致（`test_v090_business`、`test_v090_integrity`、`test_v091_rbac_matrix` 通过）。`scope` 仍区分 tenant/projects；`date_from/date_to` 继续过滤合同/收款/计划/成本。 |
| `GET /api/v1/workbench/projects/{id}/business` | 保留兼容 | `workbench.read`（项目） | 未改动逻辑（经 `project_business_summary` 沿用旧实现），旧测试通过 |
| `GET /api/v1/projects/{id}/business-summary` | 保留兼容 | `business.read` | 未改动（仍四区 + risks），`test_v010_flows` 通过 |

`workbench/schemas.py` 新增字段全部为**可选且带默认值**（`ProjectOperatingOut`/`EnterpriseOverviewOut`），旧前端 mock 数据仍可反序列化（`enterprise-workbench.test.tsx` 未修改通过）。

## 2. 新增接口（v0.11.0）

详见 `docs/API_CONTRACTS.md` 第 14 节。摘要：

- 企业：`GET /workbench/enterprise/{overview,projects,cost-ranking,risk-ranking}`（`business.read`；`risk-ranking?dimension=cash_pressure` 需 `business.cashflow.read`）。
- 项目：`GET /projects/{id}/business/{overview,profit-forecast,cost-trend,cost-variance,wbs-costs,wbs-costs/{wbs_id},change-impacts,change-impacts/{domain}/{change_id}}`（`business.read`）。
- 预警：`GET /projects/{id}/business/alerts`、`GET .../{alert_id}`（`business.alert.read`）；`POST .../{alert_id}/assign`、`POST .../{alert_id}/resolve`、`POST .../alerts/evaluate`（`business.alert.manage`）。
- 资金：`GET /projects/{id}/cash-planning/{overview,aging,forecast}`（`business.cashflow.read`）。
- 变更响应新增可选字段 `submitted_at`、`reviewed_at`、`review_comment`、`effective_at`（采购/分包/劳务 change 输出 schema，additive）。

## 3. 错误码与参数校验

- 预警非法状态流转 / 重复关闭或处理：`409 invalid_state`。
- 非法 `group_by`：`422 invalid_group_by`；非法 `metric`/`dimension`/`granularity`/`status`：`422`（FastAPI/Pydantic）。
- 跨项目/跨租户/未知资源：`403` 或 `404`（不泄露存在性）。
- 金额序列化：字符串（`Decimal` 量化 2 位）；比率 `null` 当分母为 0。
- 分页：`{items, page, page_size, total}`（与企业/项目列表既有约定一致）；WBS 成本分页对 `nodes` 切片并保留 `unallocated`/`legacy_manual` 与 `total`。

## 4. 与规划的差异记录

- 迁移顺序按任务书（0021 alert → 0022 permissions → 0023 effective_at），与 `DATABASE_CHANGE_PLAN.md` §3.1 的 0022/0023 次序不同（见 IMPLEMENTATION_REPORT §2.1）。
- WBS 成本响应 `legacy_manual` 为数组（当存在历史手工成本时含 1 行；否则 `[]`），与 `unallocated` 数组保持一致。
- 变更影响 `cost_impact` 字段使用 `basis_domain`/`commitment_before`/`commitment_after`/`fulfilled_amount`/`differential`/`note`；合同域 `cost_impact=null`、`budget_impact=null`、`payment_plan_impact.applicable=true`。
- 预警状态机额外允许 `RECOVERED → OPEN`（条件再次满足时重新激活）与 `RESOLVED → RECOVERED`；其余按规划。补：已关闭（CLOSED）实例不可再流转；同一指纹在活跃状态唯一。
- `business_alert_rules.tenant_id` 无 FK（见 DATABASE_MIGRATION_REPORT §2.1）。

## 5. 前端 API 层

- 新模块 `frontend/src/api/business.ts`（避免破坏既有 `vi.mock('../api/v010' | '../api/workbench')` 的旧测试）；`frontend/src/api/types.ts` 仅追加可选字段。
- 旧 `src/api/v010.ts`、`src/api/workbench.ts` 导出与签名未变。

## 6. 未验证项

- 未运行 GitHub Actions 的 OpenAPI/契约检查（如有）；本地仅以测试与 `npx tsc --noEmit` 验证。
