# v0.10.0 RBAC 权限设计

本设计扩展现有 `tenancy/catalog.py` 权限目录与 `contracts/access.py` 权限解析/项目范围工具，**不新建第二套权限框架**。所有权限最终通过既有 `tenant_access` / `project_access` / `project_access_by_row` / `finance_access` / `ensure_project_visible` / `accessible_project_ids` 执行。

---

## 1. 权限命名规范

沿用点号分层：`<resource>.<action>`，权限码精确匹配或通过通配（`*`、`<resource>:*`、`<perm>:*`）解析。新增权限在迁移中追加种子并沿用 `check_version_consistency` / 权限目录说明文档。

### 1.1 新增权限清单（最终名称按现有目录风格）

| 领域 | 权限码 | 说明 | 适用范围 |
| --- | --- | --- | --- |
| 往来方 | `partners.read` | 查看往来方主数据与基础汇总（金额汇总另需 payables 权限） | 租户级（可被项目角色持有并仅用于项目往来查询） |
| | `partners.manage` | 创建/更新往来方 | 租户级 |
| 预算 | `budget.read` | 查看项目预算、版本、历史、对比 | 项目级（也允许租户级授予） |
| | `budget.manage` | 创建/编辑预算草稿、创建调整 | 项目级 |
| | `budget.submit` | 提交预算/调整 | 项目级 |
| | `budget.review` | 审批/驳回预算/调整 | 项目级（不得审批本人提交） |
| 采购 | `procurement.read` | 查看采购需求/订单/验收/退货 | 项目级 |
| | `procurement.manage` | 创建/编辑/取消草稿及需求、订单、变更草稿 | 项目级 |
| | `procurement.submit` | 提交采购需求/订单/变更 | 项目级 |
| | `procurement.review` | 审批/驳回采购需求/订单/变更、验收撤销/退货 | 项目级（不得审批本人提交） |
| | `procurement.receive` | 执行采购验收（触发入库/应付） | 项目级 |
| 分包 | `subcontract.read` | 查看分包合同/变更/工程量/结算 | 项目级 |
| | `subcontract.manage` | 创建/编辑分包合同/变更/计量/结算草稿 | 项目级 |
| | `subcontract.submit` | 提交分包合同/变更/计量/结算 | 项目级 |
| | `subcontract.review` | 审批合同/变更、确认工程量、驳回、终止/冲销 | 项目级（不得审批本人提交；可配置与 measure 分离） |
| | `subcontract.measure` | 填报/提交分包工程量申报 | 项目级 |
| | `subcontract.settle` | 创建/确认分包结算（确认生成成本/应付） | 项目级（确认默认不得自审创建/提交人） |
| 材料 | `materials.read` | 查看材料目录/仓库/库存/流水/领用/退库 | 租户级读目录 + 项目级读库存；实际项目数据按项目授权 |
| | `materials.manage` | 维护材料主数据/分类/单位/仓库 | 租户级/项目级按资源；仓库维护项目级 |
| | `materials.stock_in` | 库存入库/退库（人工其他入库/退货入库等；采购入库随验收权限） | 项目级 |
| | `materials.stock_out` | 项目领用/退库申请 | 项目级 |
| | `materials.adjust` | 库存调整/冲销 | 项目级 |
| 劳务 | `labor.read` | 查看劳务合同/班组/工作量/结算 | 项目级 |
| | `labor.manage` | 维护劳务合同/班组/工作量草稿 | 项目级 |
| | `labor.submit` | 提交劳务合同/变更/工作量/计量 | 项目级 |
| | `labor.review` | 审批劳务合同/变更、审核确认工作量、驳回 | 项目级（不审批本人提交） |
| | `labor.settle` | 创建/确认劳务结算（生成成本/应付） | 项目级（确认默认不得自审） |
| 应付支付 | `payables.read` | 查看应付款、付款申请、支付、账龄、往来汇总 | 项目级（财务数据；不随 `project.read` 自动获得） |
| | `payables.manage` | 创建/编辑应付调整、付款申请草稿、取消申请 | 项目级 |
| | `payables.submit` | 提交付款申请 | 项目级 |
| | `payables.review` | 审批/驳回付款申请 | 项目级（不得审批本人提交） |
| | `payables.pay` | 登记实际支付 | 项目级（**不自动包含 manage**；不得自审/自付；建议仅财务授权） |
| | `payables.reverse` | 支付冲销 | 项目级（独立权限；不得自动由 pay 推导） |
| 成本 | `cost.read`（既有） | 查看成本分类、记录、四区汇总、对账 | 项目级/租户级 |
| | `cost.manage`（既有） | 维护成本分类、手工成本记录 | 既有 |
| | `cost.confirm`（既有） | 确认/反对人工成本 | 既有 |
| | `cost.reconcile` | 执行对账、处理差异（resolve/ignore） | 项目级 |
| 经营 | `business.read`（既有） | 查看企业经营汇总 | 租户级/项目级（`finance_access`） |
| 劳务班组 | `labor.teams.manage`（可选合并到 `labor.manage`） | 管理劳务班组主数据 | 租户级 |

> 任务书建议的 `cost.manage`/`cost.confirm` 已存在于 v0.9.0；新增成本对账权限 `cost.reconcile`。`cost.read` 同时用于四区查看；经营汇总接口 `business.read` 与四区明细权限需同时满足（或按接口设计：汇总返回受控字段，下钻明细再查 `cost.read`/对应模块读权限）。

### 1.2 权限分离原则落实

| 原则 | 落实 |
| --- | --- |
| 普通项目成员不能因能看项目就查看成本/付款明细 | `project.read`/`workbench.read` 不隐含任何新财务读权限；列表/详情/统计接口逐一要求对应模块 `.read` |
| `business.read` 不自动获得采购/分包/材料/劳务/支付明细 | 经营汇总只返回汇总字段；所有明细端点独立权限检查；导出重查 |
| `payables.pay` 不自动获得 `payables.manage` | 权限码独立；服务接口分别校验；角色模板按需组合 |
| 业务创建者不能默认审批自己业务 | 服务层校验 `actor_user_id != submitted_by/created_by`（按业务：review/confirm/settle 动作），默认拒绝；例外需租户显式配置（默认关闭，若实现配置需审计） |
| 项目 A 财务授权不扩散到 B | 复用 `accessible_project_ids` 项目角色范围与 `ensure_project_visible`；项目路径/资源行必须属于当前有权限项目 |
| 租户管理员/项目管理员权限按现有模型解释 | `tenant_owner/tenant_admin` 租户范围全部权限；`project_manager` 项目范围模板（见 §2）；不硬编码新角色 |
| 列表/详情/导出/统计/附件/搜索同等权限 | 统一依赖 + 服务过滤；无权限资源 NotFound；附件下载校验文档权限 |
| 无权限不泄露存在性 | 资源不可见/跨项目返回 `404 not_found`（与现有 `ensure_project_visible` 行为一致） |
| 审批、付款、冲销单独审计 | 每个动作 `record_audit`，记录操作者/成员身份/结果/原因/前后金额 |
| 完整 RBAC 正反向测试矩阵 | 见 §5；覆盖既有角色 + 自定义角色组合 |

---

## 2. 内置角色模板调整（仅扩展现有 BUILTIN_ROLES）

| 角色 | 作用域 | 新增权限建议 | 说明 |
| --- | --- | --- | --- |
| `tenant_owner` / `tenant_admin` | tenant | 全部（`_all()` 自动包含新权限） | 现有 `_all()` 自动获得新权限 |
| `project_manager` | project | `partners.read`、`budget.read/manage/submit/review`、`procurement.read/manage/submit/review/receive`、`subcontract.read/manage/submit/review/measure/settle`、`materials.read/manage/stock_in/stock_out/adjust`、`labor.read/manage/submit/review/settle`、`payables.read/manage/submit/review`、`cost.read/manage/confirm/reconcile`、`business.read` | **不授予** `payables.pay`、`payables.reverse`、`partners.manage`（往来方主数据租户级由租户管理员/专角色管理）；项目经理可审批业务与成本，但资金实际支付/冲销由财务权限角色或租户管理员执行；自审限制仍生效 |
| `quality_inspector` | project | 不新增财务/商务写权限；保持 `cost.read` 等既有读权限（如需查看材料质量可后续单独授予 `materials.read`，v0.10.0 默认不加） | 避免默认扩大敏感数据面 |
| `member` | tenant | 不新增新域权限（保持既有 `contract.read`/`payment.read`/`cost.read` 等现有授权不扩大；新域默认不可见） | 普通成员需通过项目角色/租户角色显式授权才能看到采购/分包/材料/劳务/应付数据；成本/应付读权限按任务书建议应仅给有需要者，v0.10.0 不自动赋给 member（若 v0.9.1 member 已有 `cost.read`，保留既有行为并记录，新域除 `materials.read`/`procurement.read` 等是否单列按最小权限：默认不加，后续按需授予 custom role） |
| `viewer` | project | 保持只读既有权限；不新增财务/支付写权限；新域读权限默认不授予（确需只读查看可由 custom role 显式授予） | 最小权限 |

> 任务书要求的“采购人员、成本管理人员、财务人员、审批人员”在当前系统不存在内置角色，**不硬编码隐式角色**；通过现有 `role.manage` 创建自定义角色并组合权限实现（推荐组合见 §3）。

---

## 3. 推荐权限组合（自定义角色，不自动创建）

| 业务岗位 | 推荐组合权限 | 说明 |
| --- | --- | --- |
| 采购员 | `procurement.read/manage/submit/receive`、`partners.read`、`materials.read`、`materials.manage`（可选目录维护） | 无审批/付款 |
| 采购审批人 | `procurement.read/review`、`budget.read`、`cost.read` | 与创建人分离（服务校验） |
| 分包管理员 | `subcontract.read/manage/measure/submit`、`partners.read`、`wbs.read`、`quantity.read`、`project.task.read` | 无合同审批/结算确认/付款 |
| 分包审批/计量审核 | `subcontract.read/review`、`cost.read`、`budget.read` | 审核/审批，自审被拒 |
| 材料员/仓管 | `materials.read/manage/stock_in/stock_out/adjust`、`procurement.read`（验收联动仅查看） | 调整权限按需收紧；采购验收需 `procurement.receive` |
| 劳务管理员 | `labor.read/manage/submit`、`labor.teams.manage`、`partners.read`、`wbs.read`、`project.task.read` | 无审核/结算确认 |
| 成本管理员 | `cost.read/manage/confirm/reconcile`、`budget.read`、`business.read` | 汇总/对账 |
| 财务人员（付款） | `payables.read`、`payables.pay`、`payables.reverse`、`payables.review`（如兼任审批需与提交分离）、`cost.read`、`business.read` | 不自动拥有 manage；付款/冲销独立审计 |
| 项目经营查看 | `business.read`、`budget.read`、`cost.read`、`procurement.read`、`subcontract.read`、`labor.read`、`materials.read`、`payables.read` | 只读；不含写/审批/支付 |

---

## 4. 资源级与敏感数据控制

1. **项目级隔离**：所有项目路径与资源行均校验项目属于 `accessible_project_ids(session, principal, permission)`；否则 NotFound；
2. **租户级主数据**：`business_partners`、`materials`、`material_categories/units`、`labor_teams` 租户内可见/可管理，但仍受权限与 RLS 约束；
3. **金额汇总与明细**：
   - `/projects/{id}/cost/four-quadrants` 要求 `cost.read`（`finance_access` 若支持跨项目汇总时按项目过滤）；
   - `/business-summary` 要求 `business.read` 或 `cost.read`（实现时二选一/双依赖明确：建议 `business.read` 查看经营摘要，明细下钻要求对应模块 `.read`）；
   - 应付/支付/账龄/往来金额要求 `payables.read`；
4. **审批/支付自审限制**：默认服务层拒绝 `reviewer == submitter/creator`（预算、采购需求/订单、分包/劳务合同/工作量/结算、付款申请等），异常需显式租户配置且审计；测试覆盖正反向；
5. **支付与冲销**：`payables.pay` 与 `payables.reverse` 独立；不因有 `payables.manage` 自动拥有；
6. **附件**：支付凭证/验收证据等附件通过既有 documents 权限（`document.read`/`document.download` + 项目/资源权限），不提供裸对象 URL 越权访问；
7. **导出**：如后续增加导出端点，必须重新按权限/项目范围查询并写审计，不复用缓存汇总；v0.10.0 不提供绕过权限的导出；
8. **敏感字段**：不采集身份证、银行卡、工资；供应商信用代码/联系方式仅限业务必要；不进入审计 metadata 的多余敏感信息。

---

## 5. RBAC 测试矩阵要求

### 5.1 正向（允许）

- 租户 owner/admin：各域读写审批支付（受自审限制仍生效，除非自身非提交人）；
- project_manager：业务读写/审批（不含 pay/reverse），项目内可见，跨项目不可见；
- 自定义采购员/仓管/劳务/成本/财务角色：按组合权限操作成功；
- `business.read` 持有者可查看经营汇总；不含明细权限时无法访问明细端点。

### 5.2 反向（拒绝）

至少覆盖以下角色/场景：
- `tenant_owner`/`tenant_admin` 之外无权限用户访问各新域列表/详情/统计/导出 → 403/404；
- `project_member`（仅项目可见/普通读）访问预算、成本、应付、支付明细 → 403（资源不可见 404）；
- `viewer` 写操作/审批/支付 → 403；
- `quality_inspector` 访问应付/支付/成本写 → 403；
- 采购人员尝试审批本人提交的采购订单 → 403/409（业务拒绝，审计失败尝试可选）；
- 拥有 `payables.pay` 但无 `payables.manage`：可支付、不能创建/编辑付款申请；
- 拥有 `payables.manage` 但无 `payables.pay`：可创建申请、不能登记支付；
- 项目经理（无 pay/reverse）登记支付/冲销 → 403；
- 项目 A 的财务角色持有者访问项目 B 的预算/成本/应付/支付 → 404/403（跨项目隔离）；
- 跨租户（租户 B 主体 + 租户 A 资源 ID）访问 → 404，不泄露存在性；
- 服务层直接调用路径（绕过 API 路由依赖）仍执行 `project_access_by_row`/`ensure_project_visible` 校验（服务测试覆盖）；
- 附件凭证无文档权限下载 → 403/404。

### 5.3 审计验证

- 成功与拒绝的敏感操作（审批、付款、冲销、状态伪造尝试）均有测试验证审计记录/拒绝行为（审计至少记录成功关键操作；失败尝试按现有审计策略记录 result=failure 如已实现）。

---

## 6. 迁移与目录同步

- 权限新增通过 Alembic 新迁移 `0019+` 追加到 `permissions` 表（幂等 `ON CONFLICT DO NOTHING`），并同步更新 `backend/app/modules/tenancy/catalog.py` 与文档 `docs/RBAC_MATRIX.md`；
- 更新内置角色模板时，仅对已存在角色做增量授权（不删除已有自定义角色权限）；
- 现网已有 77 权限保持不删；新权限总数在 `DATABASE_REPORT.md` / `RBAC_VERIFICATION_REPORT.md` 报告；
- 权限检查实现复用 `contracts/access.py` 的 `_permission_codes` 匹配逻辑（支持通配）；不在新模块重复造轮子。
