# RBAC 权限矩阵（RBAC_MATRIX v0.11.0）

> 本文档定义权限码、内置角色与资源级授权矩阵，与 `backend/app/modules/tenancy/catalog.py`（114 项权限）
> 及迁移 0006–0022 一致（v0.10.0 增至 111 项，v0.11.0 增至 114 项）。v0.9.1 起，财务/经营数据的**项目级授权规则**以本文件第 7 节为准
> （v0.9.0 审查缺陷 F-091-09 的修复结果，测试见
> `backend/tests/integration/test_v091_rbac_matrix.py` 与
> `docs/releases/v0.9.1/RBAC_VERIFICATION_REPORT.md`）。
> 早期 `docs/security/RBAC.md` 保留 v0.1.0 视角；以本文档为准。

## 1. 权限模型

- 权限（Permission）为全局码；角色（Role）按租户存在，scope ∈ {tenant, project}。
- 租户级成员经 `TenantMembership` 分配租户角色（如 tenant_owner/member）。
- 项目级权限经 `ProjectMembership` + `MembershipRole` 分配项目作用域角色（如 project_manager/viewer）。
- `tenant_access(permission)` 依赖在 `principal.permissions` 中校验，缺失返回 403 并审计。
- 行级资源（按 id 寻址）经 `project_access_by_row` 先解析归属项目：跨租户/不存在一律 404
  （不泄露存在性），同租户但未授权返回 403。

## 2. 权限码总表（114 个）

### 2.1 基础平台（22 个，v0.1.0）

| 权限码 | 名称 | 说明 |
| ---- | ---- | ---- |
| tenant.read / tenant.update | 读/改租户 | 租户资料与设置 |
| tenant.member.read / invite / update | 成员读/邀/改 | 租户成员管理 |
| org.read / org.manage | 组织读/改 | 组织树 |
| project.read / create / update / archive / delete | 项目读/建/改/归档/删 | 项目主数据 |
| project.member.read / member.manage | 项目成员读/管 | 项目成员 |
| role.read / role.manage | 角色读/管 | 角色与权限目录 |
| permission.read | 权限读 | 权限目录 |
| audit.read | 审计读 | 审计事件 |
| document.read / upload / download / delete | 文档读/传/下/删 | 文件对象 |

### 2.2 v0.2.0 核心业务权限（12 个新增）

| 权限码 | 名称 | 说明 |
| ---- | ---- | ---- |
| organization.member.read | 企业成员读 | 列企业成员与岗位 |
| organization.member.manage | 企业成员管 | 增/改/停用企业成员 |
| organization.position.manage | 岗位管 | 建/改组织岗位 |
| project.milestone.manage | 里程碑管 | 建/改项目里程碑 |
| project.lifecycle.manage | 生命周期管 | 流转项目生命周期状态 |
| project.participant.read | 参与人读 | 列项目责任分配 |
| project.participant.manage | 参与人管 | 分配/移出项目参与人 |
| project.task.read | 任务读 | 查看任务与进度 |
| project.task.manage | 任务管 | 建/改/分配/流转任务 |
| project.issue.read | 问题读 | 查看问题与风险 |
| project.issue.manage | 问题管 | 登记/改/关闭问题 |
| workbench.read | 工作台读 | 查看项目驾驶舱统计 |

### 2.3 v0.3.0 工程数据底座权限（10 个新增）

| 权限码 | 名称 | 说明 |
| ---- | ---- | ---- |
| engineering.system.read | 工程系统读 | 查看工程系统树 |
| engineering.system.manage | 工程系统管 | 建/改/删工程系统 |
| equipment.read | 设备读 | 查看设备台账 |
| equipment.manage | 设备管 | 建/改设备 |
| equipment.import | 设备导入 | 批量导入设备 |
| equipment.point.read | 点位读 | 查看点位与绑定 |
| equipment.point.manage | 点位管 | 建/改点位、绑定/解绑 |
| equipment.point.import | 点位导入 | 批量导入点位 |
| construction.record.read | 施工记录读 | 查看施工记录 |
| construction.record.manage | 施工记录管 | 提交/更新施工记录 |

### 2.4 v0.4.0 施工执行与质量闭环权限（9 个新增）

| 权限码 | 名称 | 说明 |
| ---- | ---- | ---- |
| construction.task.review | 施工任务审核 | 任务提交审核的通过/退回（含豁免完成证据） |
| construction.record.confirm | 施工记录确认 | 确认/退回待确认施工记录 |
| quality.issue.assign | 指派整改责任人 | 质量问题指派与重指派 |
| quality.issue.rectify | 提交整改 | 开始/提交质量问题整改 |
| quality.issue.reinspect | 质量复检 | 复检通过/退回 |
| quality.issue.accept | 质量验收 | 验收关闭质量问题 |
| quality.issue.reopen | 重新打开质量问题 | 已关闭问题授权重开 |
| evidence.read | 查看施工证据 | 查看业务对象证据附件 |
| evidence.manage | 管理施工证据 | 上传/挂接/移除证据附件 |

### 2.5 v0.5.0 工程分解 / 工程量 / 文件回收权限（6 个新增）

| 权限码 | 名称 | 说明 |
| ---- | ---- | ---- |
| wbs.read | 查看工程分解 | 查看 WBS 树、子树、父路径与节点变更历史 |
| wbs.manage | 管理工程分解 | 新建/修改/移动/归档 WBS 节点 |
| quantity.read | 查看工程量 | 查看工程量、变更版本与完成量申报 |
| quantity.manage | 管理工程量 | 新建/修改工程量、申报与撤销完成量 |
| quantity.approve | 审核工程量 | 批准工程量基准、确认/退回完成量申报 |
| gc.admin | 文件回收管理 | 扫描/试运行/入队/执行/取消文件物理回收（运维专用） |

### 2.6 v0.6.0 调试验收权限（5 个新增，总数 59 → 64）

| 权限码 | 名称 | 说明 |
| ---- | ---- | ---- |
| commissioning.read | 读调试任务 | 查看调试任务、结果、历史与项目履约汇总 |
| commissioning.manage | 管理调试任务 | 新建/更新调试任务及其检查项 |
| commissioning.execute | 执行调试验收 | 提交测试结果、取消任务、登记复测 |
| acceptance.read | 读验收记录 | 查看验收记录及其签署结论 |
| acceptance.manage | 管理验收记录 | 新建、提交与签署分项/批次验收 |

### 2.7 v0.7.0 主数据权限（4 个新增，总数 64 → 68）

| 权限码 | 名称 | 说明 |
| ---- | ---- | ---- |
| equipment.model.read | 读设备型号 | 查看项目设备型号（产品定义）目录 |
| equipment.model.manage | 管理设备型号 | 新建、更新与归档设备型号定义 |
| location.read | 读位置层级 | 查看项目位置（楼栋/楼层/区域/房间）树 |
| location.manage | 管理位置层级 | 新建、更新、移动与归档位置节点 |

> 4 项均为**项目主数据**权限：通过 `project_access` / 按行解析的 `project_access_by_row`
> 判定，因此 `project_manager`（project 作用域）可在其项目内维护；`quality_inspector`、
> `member`、`viewer` **不含**这 4 项（与它们不含 `equipment.*` 的既有口径一致）。

### 2.8 v0.8.0 文档项目级授权（不新增权限码，总数仍 68）

- 规则：**租户级 `document.*` 权限不再等同于全租户项目文件访问权**。
  - 租户公共文件（`project_id IS NULL`）：需租户级 `document.<op>`。
  - 项目文件（`project_id IS NOT NULL`）：需 ① active 且未软删的项目成员资格 ② 合并权限（租户权限 ∪ 项目角色权限）包含 `document.<op>`。
  - 跨租户 / 同租户无权：404（避免枚举），并审计 `security.denied`。
- 实现：`backend/app/modules/documents/access.py` + `documents/router.py::document_access`（允许租户权限或任一项目角色权限通过端点门，再按文件/项目行级判定）。
- 角色矩阵（文档部分）：

| 角色（作用域） | 公共文件 读/下/传/删 | 所属项目文件 读/下/传/删 | 非所属项目 |
| --- | --- | --- | --- |
| tenant_owner / tenant_admin | ✓✓✓✓ | ✓✓✓✓ | ✓✓✓✓ |
| member（tenant） | ✓✓✓✗ | ✓✓✓✗ | 404 |
| project_manager（project） | 仅租户 member 权限范围 | ✓✓✓✓ | 404 |
| viewer（project） | ✗ | ✓✓✗✗ | 404 |
| quality_inspector（project） | ✗ | ✗ | 404 |
| 移出项目成员后 | 不变 | 404 | 404 |

- 详见 `docs/releases/v0.8.0/DOCUMENT_PERMISSION_DESIGN.md`。

### 2.9 v0.9.0 经营业务权限（9 个新增，总数 68 → 77）

| 权限码 | 名称 | 说明 |
| ---- | ---- | ---- |
| contract.read | 合同读 | 合同/变更/版本/收款/付款计划查询 |
| contract.manage | 合同管理 | 创建/编辑/提交合同与变更 |
| contract.review | 合同审核 | 合同与合同变更的审核（通过/驳回） |
| payment.read | 收款读 | 付款计划/收款记录/收款汇总查询 |
| payment.manage | 收款管理 | 付款计划创建调整、收款登记与冲销 |
| cost.read | 成本读 | 成本分类/记录/汇总/历史查询 |
| cost.manage | 成本管理 | 成本登记/编辑/提交 |
| cost.confirm | 成本确认 | 成本确认与冲销 |
| business.read | 企业经营读 | 企业/项目经营工作台汇总指标 |

## 3. 内置角色模板

| 角色码 | 名称 | 作用域 | 关键权限 |
| ---- | ---- | ---- | ---- |
| tenant_owner | 租户所有者 | tenant | 全部 114 项权限（含 v0.5.0–v0.10.0 各版本权限及 v0.11.0 预警/资金预测 3 项） |
| tenant_admin | 租户管理员 | tenant | 全部 114 项权限（同上） |
| project_manager | 项目经理 | project | 项目/任务/问题/工程数据/施工执行/质量闭环/WBS/工程量全部权限 + v0.6.0 调试验收 5 项 + v0.7.0 主数据 4 项 + v0.9.0 经营 9 项（`contract.read/manage/review`、`payment.read/manage`、`cost.read/manage/confirm`、`business.read`），**不含 `gc.admin`** |
| quality_inspector | 质量检验员 | project | 各类只读 + `evidence.read`、`quality.issue.reinspect/accept`、`wbs.read`、`quantity.read`、`commissioning.read`、`commissioning.execute`、`acceptance.read`、`acceptance.manage`、v0.9.0 只读三项 `contract.read`/`payment.read`/`cost.read` |
| member | 普通成员 | tenant | tenant.read、org.read、project.read、project.member.read、role.read、文档读/传/下、`wbs.read`、`quantity.read`、`commissioning.read`、`acceptance.read`、v0.9.0 只读三项 `contract.read`/`payment.read`/`cost.read` |
| viewer | 只读查看者 | project | tenant.read、org.read、project.read、文档读/下、`wbs.read`、`quantity.read`、`commissioning.read`、`acceptance.read`、v0.9.0 只读三项 `contract.read`/`payment.read`/`cost.read` |

**重要**：

- v0.2.0 协作权限（任务/问题/里程碑/生命周期/参与人/工作台）**未授予** `member` 或 `viewer`。普通成员可读项目列表/详情，但**不能**管理任务、问题、生命周期或参与人 —— 服务端强制拒绝（403）。
- v0.5.0 `gc.admin` **仅** 授予 `tenant_owner` / `tenant_admin`。项目经理、质量检验员、普通成员、只读查看者调用任何 `/api/v1/gc/*` 端点一律 403（审计 `security.denied`），避免业务角色触发物理文件回收。
- ~~v0.6.0 已知限制 GAP-060-001~~ **v0.7.0 已修复**：project-scope 内建角色的权限现按请求所属项目合并——
  `/projects/{project_id}/...` 走 `project_access`，资源 id 型路由（`/equipment/{id}`、
  `/commissioning/tasks/{id}`、`/acceptances/{id}` 等）走 `project_access_by_row`（先按行解析归属项目，
  跨租户/不存在一律 404，再合并该项目的有效成员角色）。项目成员被移除（`status='removed'` 或软删除）
  后权限即时失效；无项目成员身份的用户仍只按租户级权限判定，行为与 v0.6.0 一致。
- v0.7.0 主数据权限仅授予 `tenant_owner` / `tenant_admin` / `project_manager`；`quality_inspector`、
  `member`、`viewer` 调用 `/projects/{id}/equipment-models`、`/projects/{id}/locations` 的写端点一律 403。
- v0.9.1 起，财务/经营数据遵循第 7 节的**授权范围规则**：租户级财务权限仅覆盖用户自己的
  active 项目成员关系；项目级授权仅覆盖被授予的项目；仅有 `business.read` 不能读取任何
  合同/收款/成本明细。

## 4. 资源级授权矩阵

下表为每个 v0.2.0 端点所需的权限：

### 项目
| 端点 | 所需权限 |
| ---- | ---- |
| GET /projects | project.read |
| POST /projects | project.create |
| GET/PATCH /projects/{id} | project.read / project.update |
| POST /projects/{id}/transition | project.lifecycle.manage |
| GET /projects/{id}/history | project.read |
| GET /projects/{id}/participants | project.participant.read |
| POST /projects/{id}/participants | project.participant.manage |
| DELETE /projects/{id}/participants/{pid} | project.participant.manage |
| GET/POST /projects/{id}/milestones | project.read / project.milestone.manage |
| PATCH /projects/{id}/milestones/{mid} | project.milestone.manage |
| GET /projects/{id}/members | project.member.read |
| POST /projects/{id}/members | project.member.manage |
| DELETE /projects/{id}/members/{uid} | project.member.manage |
| POST /projects/{id}/archive | project.archive |

### 任务
| 端点 | 所需权限 |
| ---- | ---- |
| GET /projects/{id}/tasks | project.task.read |
| POST /projects/{id}/tasks | project.task.manage |
| GET/PATCH /tasks/{id} | project.task.read / project.task.manage |
| POST /tasks/{id}/transition | project.task.manage |
| POST /tasks/{id}/assignments | project.task.manage |
| GET /tasks/{id}/history | project.task.read |

### 问题 / 质量闭环
| 端点 | 所需权限 |
| ---- | ---- |
| GET /projects/{id}/issues（及 /issues/page） | project.issue.read |
| POST /projects/{id}/issues | project.issue.manage |
| GET/PATCH /issues/{id} | project.issue.read / project.issue.manage |
| POST /issues/{id}/transition | project.issue.manage |
| POST /issues/{id}/comments | project.issue.manage |
| GET /issues/{id}/history | project.issue.read |
| POST /issues/{id}/assign | quality.issue.assign |
| POST /issues/{id}/rectify/start、/rectifications | quality.issue.rectify |
| GET /issues/{id}/rectifications、/reinspections | project.issue.read |
| POST /issues/{id}/reinspections | quality.issue.reinspect |
| POST /issues/{id}/accept | quality.issue.accept |
| POST /issues/{id}/reopen | quality.issue.reopen |

### 施工执行 / 证据（v0.4）
| 端点 | 所需权限 |
| ---- | ---- |
| POST /tasks/{id}/submit | project.task.manage |
| POST /tasks/{id}/review/approve、/review/return | construction.task.review |
| POST /construction-records/{id}/submit、PATCH /construction-records/{id} | construction.record.manage |
| POST /construction-records/{id}/confirm、/reject | construction.record.confirm |
| POST+GET /projects/{id}/attachments（列表为 evidence.read） | evidence.manage |
| DELETE /attachments/{id} | evidence.manage |
| GET /workbench/projects/{id} | workbench.read |

### 组织 / 工作台
| 端点 | 所需权限 |
| ---- | ---- |
| GET /organizations | org.read |
| GET/POST/PATCH/DELETE /organizations/{id} | org.read / org.manage |
| GET /organizations/departments/positions | organization.member.read |
| POST/PATCH /organizations/departments/positions | organization.position.manage |
| GET /organizations/members | organization.member.read |
| POST /organizations/members | organization.member.manage |
| PATCH /organizations/members/{id} | organization.member.manage |
| GET /workbench/summary | workbench.read（租户级）或项目角色授予 |

## 5. 授权原则

- **服务端强制**：权限校验在依赖层完成，不依赖前端隐藏按钮。
- **租户隔离**：所有查询经 RLS 限定到当前租户；跨租户资源返回 404 而非 403（不泄露存在性）。
- **项目权限不超越租户权限**：项目角色仅在租户已授予权限范围内生效。
- **即时回收**：参与人移除后立即失去项目访问权限。
- **授权范围收敛（v0.9.1）**：财务/经营数据的可见项目集合按能力（capability）计算，
  不因“是项目成员”而自动获得财务明细访问权（见第 7 节）。

> 租户隔离与 RLS 详见 `docs/MULTI_TENANCY_SECURITY.md`。

## 6. v0.4.0 职责分离要点

- **提交/确认分离**：施工记录提交人（construction.record.manage）不能自确认（construction.record.confirm 持有者确认）；
- **整改/复检分离**：整改责任人不能自复检（quality.issue.reinspect）；复检人不能验收自己复检的整改（验收用 quality.issue.accept）；
- **验收门槛**：验收关闭（accept）要求最近复检结果为 passed 且填写验收结果；
- **重开需授权**：质量问题重开与任务重开均要求专用权限并强制填写原因，全部落审计。

内置角色 `quality_inspector`（v0.4 新增）：复检/验收/证据查看的只读组合（tenant.read、org.read、
project.read、project.member.read、project.task.read、project.issue.read、construction.record.read、
document.read、document.download、evidence.read、quality.issue.reinspect、quality.issue.accept）。

### 工程分解 / 工程量 / 完成量（v0.5.0）
| 端点 | 所需权限 |
| ---- | ---- |
| GET /projects/{id}/wbs/tree、GET /wbs/nodes/{id}{,/subtree,/path,/history} | wbs.read |
| POST /projects/{id}/wbs/nodes、PATCH /wbs/nodes/{id}、POST /wbs/nodes/{id}/{move,archive} | wbs.manage |
| GET /projects/{id}/quantities、GET /quantities/{id}{,/revisions}、GET /projects/{id}/quantity-progress、GET /quantity-progress/{id}/history | quantity.read |
| POST /projects/{id}/quantities、PATCH /quantities/{id}、POST /projects/{id}/quantity-progress、POST /quantity-progress/{id}/{reject,cancel}、POST/DELETE /quantities/{id}/tasks[/{task_id}] | quantity.manage |
| POST /quantities/{id}/approve、POST /quantity-progress/{id}/confirm | quantity.approve |

### 文件回收（v0.5.0，运维专用）
| 端点 | 所需权限 |
| ---- | ---- |
| POST /gc/{scan,dry-run,enqueue,execute,report} | gc.admin |
| POST /gc/jobs/{id}/cancel | gc.admin |
| DELETE /documents/{id}（业务删除，仅元数据软删除） | document.delete |

> v0.5.0 起，业务侧删除文档**不再**直接删除物理文件；物理回收只能经 `gc.admin` 端点或 `backend/scripts/gc_admin.py`（`execute` 需 `--confirm`）执行。

### 调试验收 / 履约汇总（v0.6.0）
| 端点 | 所需权限 |
| ---- | ---- |
| GET /projects/{id}/commissioning/tasks、GET /commissioning/tasks/{id}、GET /commissioning/tasks/{id}/history、GET /projects/{id}/compliance | commissioning.read |
| POST /projects/{id}/commissioning/tasks、PATCH /commissioning/tasks/{id} | commissioning.manage |
| POST /commissioning/tasks/{id}/execute、/cancel、/retest | commissioning.execute |
| GET /projects/{id}/acceptances、GET /acceptances/{id} | acceptance.read |
| POST /projects/{id}/acceptances、PATCH /acceptances/{id}、POST /acceptances/{id}/submit、/decide | acceptance.manage |

> 职责分离：验收提交与签署可由 `acceptance.manage` 持有者执行，但**提交人不能签署自己的验收**
> （422 `acceptance_self_review_forbidden`）；调试验收的非法流转返回 409
> `commissioning_invalid_transition` 等稳定错误码（见 `docs/API_CONTRACTS.md` 第十一节）。

### 设备型号 / 位置层级主数据（v0.7.0）
| 端点 | 所需权限 |
| ---- | ---- |
| GET /projects/{id}/equipment-models、GET /equipment-models/{model_id} | equipment.model.read |
| POST /projects/{id}/equipment-models、PATCH/DELETE /equipment-models/{model_id} | equipment.model.manage |
| GET /projects/{id}/locations、GET /locations/{location_id} | location.read |
| POST /projects/{id}/locations、PATCH/DELETE /locations/{location_id} | location.manage |

> 既有端点的权限未变：`POST/PATCH /projects/{id}/equipment` 仍是 `equipment.manage`，
> `POST/PATCH /projects/{id}/points` 仍是 `equipment.point.manage`；新增的 `model_id` / `location_id`
> 字段在同一权限下提交，服务端校验引用必须落在同一租户与项目（422 `model_project_mismatch` /
> `location_project_mismatch`），数据库另有复合外键兜底。

### 合同 / 收款 / 成本 / 企业经营工作台（v0.9.0，v0.9.1 修订）
- 权限目录由 68 项增至 77 项（v0.10.0 后为 111 项，v0.11.0 为 114 项）：`contract.read`、`contract.manage`、`contract.review`、`payment.read`、`payment.manage`、
  `cost.read`、`cost.manage`、`cost.confirm`、`business.read`。
- tenant_owner / tenant_admin：全部 77 项；project_manager（项目范围）：全部 9 项新权限；
  member / viewer / quality_inspector：`contract.read`、`payment.read`、`cost.read`。
- 合同/收款/成本端点：GET 需 `*.read`，写操作需 `*.manage`，合同/变更审核需 `contract.review`，成本确认/冲销需 `cost.confirm`。
- 行级授权：合同/变更/付款计划/收款/成本记录按 id 寻址的端点经 `project_access_by_row` 解析归属项目；
  付款计划与收款端点分别要求 `payment.read` / `payment.manage`（v0.9.1 起不再复用 `contract.read` 作为读门槛）。
- 企业经营工作台 `GET /workbench/enterprise` 需 `business.read`；`GET /workbench/projects/{id}/business` 需该项目 `workbench.read`。

## 7. v0.9.1 财务/经营数据授权范围（F-091-09 修复）

v0.9.0 审查发现：`accessible_project_ids` / `ensure_project_visible` 仅校验 active 项目成员资格，
导致“在项目 A 被授予财务权限的用户”可以仅凭“是项目 B 的成员”读取 B 的合同/收款/成本明细。
v0.9.1 修复后（`backend/app/modules/contracts/access.py`）：

1. **能力决定可见范围**：可见项目集合 = 按“当前请求所需权限”计算，而不是固定成员集合。
   - `contract.read` → 有 `contract.read` 授权的项目集合；
   - `payment.read/manage` → 有对应授权的项目集合；
   - `cost.read/manage/confirm` → 有对应授权的项目集合；
   - `business.read` → 企业工作台聚合的项目集合。
2. **租户级授权的边界**：租户级（tenant scope）财务权限授权用户**自己的全部 active 项目成员关系**内的对应数据；
   不会延伸到用户未参与的项目。
3. **项目级授权的边界**：项目作用域（project scope）授权**仅覆盖被授予的项目**；
   同一用户在其他项目即使拥有成员资格，无对应授权即无财务明细访问权（404/403，且不返回业务数据）。
4. **读/管/审/确认分离**：`*.read`、`*.manage`、`contract.review`、`cost.confirm` 是独立能力；
   拥有其中一项不等于拥有其他项。
5. **`business.read` 不授予明细**：仅有 `business.read`（租户级或项目级）可查看经营工作台汇总指标，
   但访问合同/收款/成本明细一律 403/404（有负面测试）。
6. **服务层二次校验**：router 依赖通过后，service 层仍以相同规则调用
   `ensure_project_visible(session, principal, project_id, <capability>)` 与
   `accessible_project_ids(..., <capability>)` 复核，前端/参数篡改 `project_id` 不扩大访问范围。

### 角色 × 能力验证结论（详见 RBAC_VERIFICATION_REPORT）

| 角色 | 合同查看 | 合同管理 | 合同审核 | 收款查看 | 收款管理 | 成本查看 | 成本管理 | 成本确认 | 企业经营汇总 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tenant_owner / tenant_admin | ✓（本人 active 项目范围） | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓（全租户） |
| project_manager（项目角色） | ✓（该项目） | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓（business.read，scope=projects） |
| member（租户级只读三项） | ✓（本人 active 项目范围） | ✗ 403 | ✗ 403 | ✓ | ✗ 403 | ✓ | ✗ 403 | ✗ 403 | ✗ 403 |
| viewer（项目角色只读三项） | ✓（该项目） | ✗ 403 | ✗ 403 | ✓ | ✗ 403 | ✓ | ✗ 403 | ✗ 403 | ✗ 403 |
| quality_inspector（项目角色） | ✓（该项目，contract.read） | ✗ 403 | ✗ 403 | ✓ | ✗ 403 | ✓ | ✗ 403 | ✗ 403 | ✗ 403 |
| 仅有 business.read | ✗（明细 403/404） | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✓（仅汇总） |

> `✓` 均指“在授权范围内”；授权范围由第 7 节规则决定。全部结论有
> `tests/integration/test_v091_rbac_matrix.py`（7 组测试）背书。


## 8. v0.11.0 经营分析权限（111 → 114）

迁移 `0022_v011_permissions` 新增 3 项权限（不新增 `business.dashboard.read` / `business.forecast.read` / `business.analysis.export`，ADR-005）：

| 权限码 | 名称 | 说明 |
| ---- | ---- | ---- |
| `business.alert.read` | 成本预警查看 | 查看项目预警列表/详情/事件时间线；**不授予**指派/处理 |
| `business.alert.manage` | 成本预警处理 | 触发预警评估、指派、处理、升级、重开、关闭；与 `business.alert.read` 分离 |
| `business.cashflow.read` | 资金计划查看 | 查看应付账龄与 30/60/90 天资金预测；**不授予** `payables.manage` / `payables.pay` 等付款操作权限 |

角色映射：

| 角色 | 新权限 |
| --- | --- |
| tenant_owner / tenant_admin | 全部 114 项（含新增 3 项） |
| project_manager | 新增 3 项（共 98 项） |
| viewer / member / quality_inspector | 不自动增加 |

授权边界（前端与后端一致，测试见 `tests/integration/test_v011_business.py`、`frontend/src/test/v011-business.test.tsx`）：

1. 企业经营驾驶舱 / 项目经营驾驶舱 / 经营预测 / 成本偏差 / 成本趋势 / WBS 成本 / 变更影响：`business.read`。
2. 成本四区及四区明细（`/cost/four-quadrants`、`/cost/quadrants/detail`）：`cost.read`；`business.read` 不等于 `cost.read`。
3. 旧接口 `GET /projects/{id}/business-summary` 仍为 `business.read`；旧 `GET /workbench/enterprise` 仍为 `business.read`。
4. 企业级汇总只统计当前用户 `business.read` 可见项目（`accessible_project_ids`）；项目级接口跨项目返回 403/404。
5. 预警接口 `business.alert.read` 查看、`business.alert.manage` 处理；资金预测 `business.cashflow.read` 与付款权限严格分离。
6. 变更影响聚合与明细在同一 `business.read` + 项目范围校验下返回；来源明细追溯仍受各来源域自身权限约束。
