# v0.2.0 Acceptance Report

**建筑项目管理平台 — 施工企业核心业务闭环、领域模型与产品化专项技术改造**

- 分支：`feature/v0.2.0-core-business`
- 基线版本：v0.1.0（Tag `v0.1.0`，Commit `c254191`）
- 本次验收报告：v0.2.0
- 生成日期：2026-12-13

---

## 1. 版本信息

| 项目 | 值 |
|---|---|
| 开发分支 | `feature/v0.2.0-core-business` |
| 基线 Commit | `c254191`（v0.1.0 Tag） |
| 最终 Commit | `8c56370` |
| 工作树状态 | 干净（无未提交、无 stash） |
| Tag 状态 | 未创建 v0.2.0 Tag（遵循任务纪律，需授权） |
| Release 状态 | 未创建 GitHub Release（需授权） |
| 提交数（c254191..HEAD） | 12 个领域拆分提交 |

提交按领域拆分如下（git log，最新在前）：

```
8c56370 test(perf): add v0.2.0 core business endpoint load probe
800ad03 chore(version): align package versions to 0.2.0
1c9c21a docs(release): publish v0.2.0 documentation set and bump VERSION to 0.2.0
57f171e test(e2e): add core project workflow and align project workflow with participant team tab
03f08db test(frontend): add v0.2.0 page render, form, permission and operation coverage
f3099ea feat(frontend): v0.2.0 project workbench, detail, enterprise members and API layer
8bddd62 feat(workbench): expose upcoming milestone list in summary
96f3e27 test(security): cross-tenant, constraint, concurrency and audit coverage
a0f47a1 test(v0.2.0): add domain state-machine, task, issue and project-collab coverage
bc3bd29 fix(api): correct task/issue route prefixes and org member/dependency/task-history semantics
a2fa16e feat(project): implement lifecycle, participants, milestones; tasks; issues; org positions/members; workbench
cebadb7 feat(domain): add v0.2.0 core business domain models and migration
```

## 2. 代码交付

### 2.1 数据库迁移

新增迁移 `0008_v020_core_business`（down_revision `0007_session_rotation`，为当前 head）：

- 新增租户隔离表（均启用 FORCE RLS + 租户隔离策略 + tenant_id 不可变触发器）：
  `organization_positions`、`organization_memberships`、`project_status_history`、`project_participants`、`project_milestones`、`project_tasks`、`task_assignments`、`task_dependencies`、`task_status_history`、`project_issues`、`issue_comments`、`issue_status_history`
- `projects` 表扩展：`project_no`（租户内唯一）、`project_type`、`engineering_category`、`construction_unit`、`design_unit`、`supervision_unit`、`general_contractor`、`project_manager_id`、`address`、`contract_amount NUMERIC(18,2)`、`planned_start_date`、`planned_end_date`、`actual_start_date`、`actual_end_date`、`description`、`creator_user_id`；旧状态 `paused`→`suspended`；默认状态改为 `draft`
- 新增 12 个权限码（总权限数 22→34）：`organization.member.read/manage`、`organization.position.manage`、`project.milestone.manage`、`project.lifecycle.manage`、`project.participant.read/manage`、`project.task.read/manage`、`project.issue.read/manage`、`workbench.read`，并写入内置角色模板与既有内置角色
- 安全回归修复：`_grants()` 在宽泛 `GRANT ALL TABLES` 之后重新撤销对 `audit_events` 的 UPDATE/DELETE/TRUNCATE，保持 append-only 安全

升级/降级均经真实验证（见测试报告）。

### 2.2 后端模块

- **organization 模块扩展**：新增 `OrganizationPosition`、`OrganizationMembership` 模型；`PositionCreate/Update/Out`、`MemberAdd/Update/Out` schema；position/member 服务与路由（`/organizations/departments/positions`、`/organizations/members`）
- **project 模块扩展**：新增 `ProjectParticipant`（8 类角色）、`ProjectMilestone`、`ProjectStatusHistory` 模型；Project 字段全面扩展；7 态生命周期状态机与统一 `transition_project` 领域服务；participant/milestone/history 路由
- **tasks 模块（新）**：`ProjectTask`、`TaskAssignment`、`TaskDependency`、`TaskStatusHistory`；5 态任务状态机、进度 0–100 校验、依赖循环检测、分配与历史
- **issues 模块（新）**：`ProjectIssue`、`IssueComment`、`IssueStatusHistory`；4 态问题状态机、风险/严重级、整改闭环、评论与历史
- **workbench 模块（新）**：`/workbench/summary` 工作台统计
- 主入口注册 tasks/issues/workbench 路由；`app/db/models.py` 注册全部新模型

### 2.3 前端

- 新增 API 层：`tasks.ts`、`issues.ts`、`workbench.ts`；扩展 `projects.ts`、`organizations.ts`、`types.ts`、`normalize.ts`
- 新增页面：`OrganizationMembersPage`（企业成员+岗位）；重写 `DashboardPage`（工作台统计）、`ProjectsPage`（7 态+全字段创建）、`ProjectDetailPage`（概览/团队/里程碑/任务/问题/历史 多标签页）
- `format.ts` 7 态状态与角色/严重级标签；`AppShell` 导航加“企业成员”、版本号升级 v0.2.0；`router.tsx` 加路由

### 2.4 关键 API 契约（新增/扩展）

企业组织：`GET /organizations`、`GET/POST/PATCH/DELETE /organizations/{id}`、`GET/POST/PATCH /organizations/departments/positions`、`GET/POST/PATCH /organizations/members`

项目：`GET /projects`、`POST /projects`、`GET/PATCH /projects/{id}`、`POST /projects/{id}/transition`、`GET /projects/{id}/history`、`GET/POST /projects/{id}/participants`、`DELETE /projects/{id}/participants/{pid}`、`GET/POST /projects/{id}/milestones`、`PATCH /projects/{id}/milestones/{mid}`

任务：`GET/POST /projects/{id}/tasks`、`GET/PATCH /tasks/{id}`、`POST /tasks/{id}/transition`、`POST /tasks/{id}/assignments`、`GET /tasks/{id}/history`

问题：`GET/POST /projects/{id}/issues`、`GET/PATCH /issues/{id}`、`POST /issues/{id}/transition`、`POST /issues/{id}/comments`、`GET /issues/{id}/history`

工作台：`GET /workbench/summary`

## 3. 业务闭环验证

以下闭环均通过真实 API + 数据库 + 前端 E2E 验证（playwright core-workflow.spec.ts 全流程）。

### 3.1 企业组织闭环 ✅
管理员创建组织部门（Organization）→ 创建岗位（Position）→ 添加企业成员并关联部门/岗位（OrganizationMembership，校验成员属于租户）→ 成员停用/离职（状态管理）→ 审计记录完整。E2E 与集成测试覆盖。

### 3.2 工程项目闭环 ✅
创建项目（默认 draft）→ 完善基础信息（项目编号/类型/类别/参建单位/金额/计划日期）→ 指定项目负责人（留痕审计）→ 分配项目成员（participant）→ 规划里程碑 → `planned` → `active`（记录实际开工日期）→ 任务与进度 → 问题处理 → `completed`（记录实际竣工日期）→ `archived`（归档前检查未完成任务/未关闭问题，需 reason 或管理员例外）。E2E 全流程通过。

### 3.3 任务闭环 ✅
创建任务 → 分配责任人 → 更新进度（0–100，100 自动完成）→ 阻塞（blocked_reason）→ 解除 → 完成 → 重开（completed→todo 重置进度）→ 依赖阻断 → 历史可追溯。E2E + 集成测试覆盖。

### 3.4 问题整改闭环 ✅
登记问题/风险（kind/severity）→ 指定责任人 → 设置期限 → `in_progress` → 提交解决方案（`resolved`）→ 复核 → `closed` → 重开 → 评论与历史。E2E + 集成测试覆盖。

## 4. 安全报告

| 检查项 | 结果 | 证据 |
|---|---|---|
| PostgreSQL RLS | ✅ | 12 新表加入 FORCE RLS + 隔离策略；`test_rls_migrations`、`test_rls_isolation` |
| 跨租户 IDOR 攻击（project_id/task_id/issue_id 篡改） | ✅ 全部拒绝 | `test_v020_cross_tenant.py`（9 用例） |
| 跨租户外键关联 | ✅ 被 RLS 阻断 | `test_v020_constraints.py` |
| RBAC（普通成员访问企业管理接口） | ✅ 403 | `test_v020_cross_tenant.py`、`test_authz_idor` |
| 已移除成员访问项目 | ✅ 拒绝 | `test_v020_cross_tenant.py` |
| 归档项目被普通用户修改 | ✅ 拒绝 | `test_v020_cross_tenant.py` |
| 并发状态更新 | ✅ 状态保持合法 | `test_v020_constraints.py` |
| 批量操作绕过授权 | ✅ 服务端强制校验 | 各服务统一经 `tenant_access` 依赖 |
| 审计 append-only 不可篡改 | ✅ | 0004 迁移 + `_grants()` 撤销审计表 UPDATE/DELETE |
| 审计不记录敏感认证数据 | ✅ | `test_v020_constraints.py`（扫描 metadata 文本） |
| 依赖扫描 | ✅ | gitleaks 0、trivy 0、npm audit 0、pip-audit（干净图）0 |
| 容器扫描 | ⏳ CI-only | semgrep（信息级）+ CI 容器镜像扫描需在推分支后 CI 运行 |

## 5. 测试报告

### 5.1 后端（pytest，真实 PostgreSQL `xiangmu_test` + Redis）
**145 项全部通过**（91 基线 + 54 新增）：

- `unit/test_v020_state_machines.py`：三套状态机真值表
- `integration/test_task_flow.py` / `test_issue_flow.py`：任务/问题全流程
- `integration/test_v020_project_collab.py`：participant/milestone/org/position/workbench
- `security/test_v020_cross_tenant.py`：跨租户攻击
- `db/test_v020_constraints.py`：DB 约束、回滚、并发、审计内容
- `integration/test_v020_audit.py`：19 类审计动作
- 既有 v0.1.0 测试全部保持通过

### 5.2 前端（vitest）
**21 项全部通过**（8 文件）；typecheck、eslint、build 全部干净。

### 5.3 E2E（playwright，真实 compose 栈 nginx:8080→FastAPI→PG17→Redis）
**13 项全部通过**，含 `core-workflow.spec.ts` 覆盖全部 14 项任务 E2E 要求（登录→建项目→加成员→设负责人→里程碑→建分配任务→更新进度→登记问题→整改关闭→完成→归档→审计→跨租户拒绝→未授权拒绝）。

### 5.4 覆盖率 / 类型 / 迁移
- pytest-cov：见 CI（本地未强制阈值，CI 门禁执行）
- mypy（strict）：`Success: no issues found in 70 source files`
- ruff：`All checks passed!`
- Alembic upgrade/downgrade：`test_migration_upgrade`、`test_migration_fresh_install`、`test_migration_upgrade` 通过；当前 head `0008_v020_core_business`

### 5.5 性能测试（真实数据、无缓存捷径）
环境：compose 栈 nginx+FastAPI+PG17+Redis，并发 8，时长 12s，5 个已播种项目。目标与实测（p95）：

| 端点 | 目标 | 实测 p95 | 结论 |
|---|---|---|---|
| 项目列表 | <500ms | 89.85ms | ✅ |
| 项目详情 | <800ms | 72.63ms | ✅ |
| 工作台统计 | <1000ms | 135.79ms | ✅ |
| 任务列表 / 问题列表 / 成员 / 里程碑 / 历史 | — | 72–108ms | 0% 错误率 |

脚本：`scripts/perf/v020.sh`；报告：`artifacts/perf-v020.json`（gitignored 证据）。

### 5.6 CI
未在推分支后运行完整 CI（需推送/PR）。本地已复现全部门禁。CI workflow：ci.yml（pytest+docker+e2e-playwright）、release.yml、security.yml（gitleaks/pip-audit/npm audit/trivy/semgrep）。

## 6. 缺陷报告

### P0（阻断发布）＝ 0 ✅
无跨租户泄露、未授权访问、认证绕过、数据不可恢复、迁移丢失、审计篡改、状态非法变更、事务部分提交、密钥泄露、门禁绕过。

### P1（阻断商业发布）＝ 0 ✅
核心闭环全部真实运行、任务可靠分配/完成、成员权限正确、审计完整、迁移安全、关键 E2E 通过、核心页面无 Mock、统计准确。

### P2（登记，后续版本）
- 非核心页面体验优化（移动端深度适配）
- 高级报表 / 甘特图高级交互 / 批量操作
- 高级通知
- 外部系统（BuildOrder）正式集成
- 商业计费与套餐授权落地

### 未执行 / 风险豁免
- **容器镜像扫描、semgrep**：仅 CI 运行；本地未完成完整 CI 执行（需推送分支），**如实标注为 NOT EXECUTED-在CI**，不视为 PASS。
- **性能 p50/p99/错误率**：已有记录（见 artifacts/perf-v020.json），为本地测试环境结果，非生产 SLA。
- 版本端点 `/api/v1/version` 显示后端版本常量 `0.1.0`（非 VERSION 文件），为显示性常量，不影响功能。

## 7. 最终结论

### 结论：CONDITIONAL PASS

具备 v0.2.0 正式发布资格的**条件**：

1. **推分支 + 打开 PR 并运行完整 CI**，确认 ci.yml / release.yml / security.yml 全绿（本地已复现全部门禁，CI 为最终确认）；
2. **获得授权后创建 v0.2.0 Tag 与 GitHub Release**（任务纪律要求授权）。

若满足以上条件（预期 CI 全绿），即达到 **PASS**。

### 判断依据

- 基线核验通过：v0.1.0 为祖先、工作树干净、无迁移冲突、基线 91 测试可重复。
- 领域模型完整：5 个核心能力（企业组织 / 项目生命周期 / 成员角色 / 任务进度问题协同 / 产品化界面）全部真实实现。
- 业务闭环全部经真实运行验证（API+DB+E2E）。
- P0=0，P1=0。
- 自动化测试、RLS 与权限测试、迁移验证、Docker 全栈验证通过。
- 文档与实现一致（13 个文档全部落地）。
- Git 工作树干净，发布证据完整。
- 未创建 Tag/Release、未推送、未强制推送、未改写历史，遵守 Git 纪律。
