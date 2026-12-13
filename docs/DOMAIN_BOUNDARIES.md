# 领域边界（DOMAIN_BOUNDARIES v0.2.0）

> 本文档定义 v0.2.0 各领域模块的所有权与边界，与真实代码模块一一对应。
> 早期 `docs/architecture/MODULE_BOUNDARIES.md` 保留整体架构视角；本文档聚焦 v0.2.0 业务域。

## 1. 边界总原则

- 每个业务实体有且仅有一个**拥有模块**（owner module），负责其读写、约束与审计。
- 模块之间通过**标识引用**（外键/UUID）协作，不跨模块直接写对方的表。
- 跨域只读聚合（如工作台统计）由聚合模块在 SQL 层 join，不复制数据。
- `tenant_id` 为全局隔离键，任何业务表都必须携带。

## 2. 模块边界矩阵

| 模块 | 拥有实体 | 职责 | 不允许 |
| ---- | ---- | ---- | ---- |
| `identity` | User, TenantMembership, UserSession | 认证、会话、成员身份 | 管理项目业务 |
| `tenancy` | Tenant, Role, Permission, RolePermission, MembershipRole | 租户、RBAC 目录、角色分配 | 直接操作项目数据 |
| `organization` | Organization, OrganizationPosition, OrganizationMembership | 组织树、岗位、企业成员 | 读写项目或任务 |
| `project` | Project, ProjectParticipant, ProjectMilestone, ProjectStatusHistory | 项目主数据、生命周期、参与人、里程碑 | 管理任务/问题明细 |
| `tasks` | ProjectTask, TaskAssignment, TaskDependency, TaskStatusHistory | 任务、依赖、进度、状态历史 | 修改项目主状态 |
| `issues` | ProjectIssue, IssueComment, IssueStatusHistory | 问题/风险、评论、整改闭环 | 修改任务或项目状态 |
| `workbench` | （无写模型）只读聚合 | 驾驶舱统计 | 持有自己的业务表 |
| `audit` | AuditEvent（append-only） | 安全审计证据 | 被业务用户修改 |
| `documents` | FileObject | 文件对象存储 | 持有业务语义 |

## 3. 关键边界决策

### 3.1 Tenant ≠ Organization ≠ Project
- **Tenant**：SaaS 数据隔离根，一个订阅主体（企业账户）。
- **Organization**：租户内的组织/部门/岗位结构，可有多个节点。
- **Project**：租户内的工程项目，引用组织成员作为参与人。
- 三者不可混用，也不共享主键。

### 3.2 问题与任务独立
- `ProjectIssue` 与 `ProjectTask` 是独立聚合，**不可合并为同一实体**。
- 问题可关联任务（`issue.task_id`），但状态机、生命周期、权限独立。
- 任务负责执行进度，问题负责缺陷/风险的登记—整改—复核—关闭。

### 3.3 业务历史 ≠ 安全审计
- `*StatusHistory`（项目/任务/问题）是**业务历史**，服务业务查询与展示。
- `AuditEvent` 是**安全审计**，append-only，服务合规与取证。
- 二者不可互相替代，分别由各自模块拥有。

### 3.4 项目参与人 vs 项目成员（RBAC）
- `ProjectParticipant` 表达项目内业务角色（负责人/技术/施工/安全/质量/资料/普通/只读）。
- `ProjectMembership` + `MembershipRole` 表达系统级项目作用域 RBAC。
- 项目角色**不能直接替代**系统 RBAC；项目权限不得超越租户权限。
- v0.2.0 中项目级读权限（`project.read` 等）由租户 RBAC 授予；参与人角色用于责任与协作归属。

## 4. 跨域交互（被允许的方式）

| 交互 | 方式 |
| ---- | ---- |
| 项目引用组织成员作为参与人 | project 按 user_id 引用，RLS + 租户成员校验 |
| 问题关联任务 | issues 持有 task_id 外键，创建时校验任务同租户 |
| 工作台统计 | workbench 对 projects/tasks/issues/milestones 只读聚合 |
| 审计记录 | 各模块调用 audit.record_audit()，同一事务提交 |
| 生命周期变更 | 仅 project 领域服务执行，其他模块不可直接改 Project.status |

## 5. 禁止事项

- 禁止跨租户外键关联（数据库 RLS + FK 双重拦截）。
- 禁止把业务关系全部塞入 JSONB。
- 禁止 API 返回 ORM 内部对象或未过滤字段。
- 禁止绕过领域服务直接改状态字段。

> BuildOrder 集成边界见 `docs/BUILDORDER_INTEGRATION.md`。
