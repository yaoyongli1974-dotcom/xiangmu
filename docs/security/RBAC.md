# RBAC 权限模型
> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[租户隔离](./TENANT_ISOLATION.md)、[RLS 设计](./RLS_DESIGN.md)、[API 约定](../architecture/API_CONVENTIONS.md)、[数据所有权](../architecture/DATA_OWNERSHIP.md)

## 1. 定位

v0.1.0 采用 RBAC + 项目范围的两层授权：

- **租户角色**：决定用户在租户内能做什么管理动作（成员、组织、项目创建、角色、审计）。
- **项目角色**：决定用户在具体项目内能做什么（查看、更新、成员管理、文件）。

权限点采用 `resource:action` 命名。服务端在每个请求上按"认证 → 租户成员 → 资源归属 → 权限 → 数据操作"顺序校验；前端菜单隐藏只改善体验，不构成授权。

> 与既有文档的关系：[TENANCY_AND_AUTHORIZATION](../architecture/TENANCY_AND_AUTHORIZATION.md) 使用"项目负责人/技术负责人/施工员"等业务角色，属于后续版本的项目岗位。v0.1.0 只落地五个内置角色，业务岗位在 v0.2 之后再映射，避免本轮范围膨胀。

## 2. 权限点命名规范

格式：`resource.action`，全小写，点分隔，资源名用单数。实际目录见迁移 `0006_seed_permissions_roles` 与 `backend/app/modules/tenancy/catalog.py`，共 **22 个权限**。

| 部分 | 规则 | 示例 |
| --- | --- | --- |
| resource | 领域对象或受控能力，可多段 | `tenant`、`tenant.member`、`project`、`document` |
| action | 标准动作或明确业务动作 | `read`、`create`、`update`、`archive`、`delete`、`manage` |
| 禁止 | 动词前置、空格、驼峰、通配符 | `readProject`、`project.*`、`admin` |
| 平台权限 | 以 `platform.` 前缀隔离（v0.1.0 未落地） | `platform.tenant.manage` |

标准动作语义：

| action | 含义 |
| --- | --- |
| `read` | 读取列表/详情 |
| `create` | 创建新对象 |
| `update` | 修改既有对象 |
| `archive` | 归档项目 |
| `delete` | 软删除 |
| `invite` | 发起邀请 |
| `manage` | 管理关联关系（成员、角色、权限） |
| `upload` / `download` | 文件上传/下载 |

### 2.1 v0.1.0 权限目录（22 个）

| 权限点 | 说明 |
| --- | --- |
| `tenant.read` | 读取当前租户与配置 |
| `tenant.update` | 修改租户资料/状态 |
| `tenant.member.read` | 查看租户成员 |
| `tenant.member.invite` | 邀请成员 |
| `tenant.member.update` | 启停成员、调整租户角色 |
| `org.read` | 查看组织树 |
| `org.manage` | 新建/修改/删除组织节点 |
| `project.read` | 查看项目与项目成员 |
| `project.create` | 创建项目 |
| `project.update` | 修改项目 |
| `project.archive` | 归档项目 |
| `project.delete` | 软删除项目 |
| `project.member.read` | 查看项目成员 |
| `project.member.manage` | 添加/移除项目成员、调整项目角色 |
| `role.read` | 查看角色与权限 |
| `role.manage` | 创建/修改/删除角色 |
| `permission.read` | 查看权限目录 |
| `audit.read` | 查询审计事件 |
| `document.read` | 查看文件元数据 |
| `document.upload` | 上传文件 |
| `document.download` | 下载文件 |
| `document.delete` | 删除文件对象 |

权限目录由迁移 `0006` 幂等写入；应用不得在代码中硬编码权限字符串之外的新权限而不更新迁移与本文。

## 3. 角色模型

### 3.1 表结构

| 表 | 关键字段 | 约束 |
| --- | --- | --- |
| `roles` | `tenant_id`、`code`、`name`、`scope`、`is_builtin` | `(tenant_id, code)` 唯一；`scope ∈ {tenant, project}` |
| `permissions` | `code`、`name`、`description` | `code` 全局唯一 |
| `role_permissions` | `role_id`、`permission_id` | 复合主键；角色与权限关联 |
| `membership_roles` | `membership_id` 或 `project_membership_id`、`role_id` | 角色 scope 必须与绑定目标一致；检查约束校验 |

### 3.2 内置角色（5 个，来自迁移 `0006`）

| 角色 code | scope | 权限数 | 定位 | 是否可改 |
| --- | --- | --- | --- | --- |
| `tenant_owner` | tenant | 22 | 租户所有者，拥有全部权限 | 内置，不可改权限/删除 |
| `tenant_admin` | tenant | 22 | 租户管理员，拥有全部权限 | 内置，不可改权限/删除 |
| `project_manager` | project | 12 | 项目负责人，管理项目与项目成员 | 内置，不可改权限/删除 |
| `member` | tenant | 8 | 普通成员，查看与参与项目 | 内置，不可改权限/删除 |
| `viewer` | project | 5 | 项目只读 | 内置，不可改权限/删除 |

说明：唯一键为 `(tenant_id, code)`，`scope` 区分 `tenant` 与 `project`。`tenant_owner` 与 `tenant_admin` 权限相同，但语义上前者用于租户创建者；租户管理员默认不自动成为项目成员，需要项目权限时由项目负责人或管理员显式添加，避免"管理员即全项目可见"。

## 4. 角色-权限矩阵

Y 表示授予，— 表示不授予。

| 权限点 | tenant_owner | tenant_admin | project_manager | member | viewer |
| --- | --- | --- | --- | --- | --- |
| `tenant.read` | Y | Y | Y | Y | Y |
| `tenant.update` | Y | Y | — | — | — |
| `tenant.member.read` | Y | Y | — | — | — |
| `tenant.member.invite` | Y | Y | — | — | — |
| `tenant.member.update` | Y | Y | — | — | — |
| `org.read` | Y | Y | Y | Y | Y |
| `org.manage` | Y | Y | — | — | — |
| `project.read` | Y | Y | Y | Y | Y |
| `project.create` | Y | Y | — | — | — |
| `project.update` | Y | Y | Y | — | — |
| `project.archive` | Y | Y | Y | — | — |
| `project.delete` | Y | Y | — | — | — |
| `project.member.read` | Y | Y | Y | Y | — |
| `project.member.manage` | Y | Y | Y | — | — |
| `role.read` | Y | Y | Y | Y | — |
| `role.manage` | Y | Y | — | — | — |
| `permission.read` | Y | Y | — | — | — |
| `audit.read` | Y | Y | — | — | — |
| `document.read` | Y | Y | Y | Y | Y |
| `document.upload` | Y | Y | Y | Y | — |
| `document.download` | Y | Y | Y | Y | Y |
| `document.delete` | Y | Y | Y | — | — |

矩阵解读：

1. `tenant_owner` 与 `tenant_admin` 拥有全部 22 个权限；两者差异仅在语义与创建路径，不在权限集合。
2. `project_manager` 是项目 scope 角色，可更新/归档项目、管理项目成员与文件，但不能创建/删除项目、不能管理租户角色与成员。
3. `member` 是租户 scope 角色，可读项目、上传/下载文件，但不能创建项目、不能管理成员或角色、不能读审计。
4. `viewer` 是项目 scope 角色，只读项目与文件元数据/下载，不能上传或删除。
5. v0.1.0 没有 `platform.*` 权限，也没有平台管理员界面入口；跨租户租户列表由 `GET /api/v1/auth/memberships` 仅返回本人成员关系。

## 5. 服务端校验链

```mermaid
flowchart TD
    A[请求] --> B{认证通过?}
    B -->|否| X1[401]
    B -->|是| C{租户成员 active?}
    C -->|否| X2[403]
    C -->|是| D{资源属于本租户?}
    D -->|否| X3[404]
    D -->|是| E{需要项目范围?}
    E -->|是| F{项目成员有效?}
    F -->|否| X3
    F -->|是| G{项目角色含权限?}
    E -->|否| H{租户角色含权限?}
    G -->|否| X2
    H -->|否| X2
    G -->|是| I[执行数据操作]
    H -->|是| I
    I --> J[同事务写审计]
```

### 5.1 校验顺序

1. **认证**：校验 JWT 签名、`exp`、`type=access`、`jti` 未撤销、`pwd_ver` 与用户当前密码版本一致。
2. **租户成员**：按 token 的 `tenant_id` 与 `sub` 查询 `tenant_memberships`，要求 `status=active`。
3. **资源归属**：按 ID 查询资源时先叠加 `tenant_id` 条件；不存在或不属于本租户统一 404。
4. **项目范围**：涉及项目的读写，要求 `project_memberships` 存在且 `status=active`、项目属于本租户。
5. **权限**：聚合租户角色与项目角色权限，检查目标权限点；任一显式拒绝即拒绝。
6. **数据操作**：Service 执行查询/写入；RLS 再次过滤；审计同事务写入。

### 5.2 权限聚合伪代码

```python
def authorize(ctx: TenantContext, permission: str, project_id: UUID | None) -> None:
    if permission not in ctx.tenant_permissions:
        if project_id is None:
            raise Forbidden(permission)
    if project_id is not None:
        if not is_active_project_member(ctx, project_id):
            raise NotFound()
        if permission not in ctx.project_permissions(project_id):
            raise Forbidden(permission)
```

实际实现中 `project_permissions` 按请求惰性解析并缓存于请求上下文，不跨请求复用。

### 5.3 租户切换的权限路径

`POST /api/v1/auth/switch-tenant` 不是普通资源操作，但必须走完整的成员与权限重算：

1. 请求携带目标 `tenant_id`；服务端不信任该值，先以 `app.user_id` 建立用户级上下文。
2. 查询 `tenant_memberships`（由 `p_tenant_memberships_self_lookup` 允许本人读取），要求目标租户存在、`status=active`。
3. 确认当前 `jti` 对应 `sessions` 行未撤销；把该行重指向目标租户（复用 jti）。
4. 重新解析目标租户的 `membership_roles -> role_permissions -> permissions` 集合，不使用旧租户的权限快照。
5. 写审计 `auth.switch_tenant`，并签发绑定目标租户、目标成员关系的新 access/refresh token。

任何一步失败（非成员、成员停用、租户停用、会话撤销）返回 403/401，原租户绑定不变。`GET /api/v1/auth/memberships` 只返回本人可加入的租户列表，不暴露其他成员或其他租户业务数据。

### 5.4 会话生命周期不是权限

刷新、轮换、撤销与租户切换属于认证/会话生命周期，不属于 RBAC 权限点：

1. 22 个权限中没有 `session.*` 或 `refresh.*`；任何内置或自定义角色都不能"授予刷新令牌读取权"。
2. 刷新令牌只通过 `HttpOnly`、`Secure`、`SameSite=Strict`、路径 `/api/v1/auth` 的 Cookie 传递，响应体（`TokenResponse`）不包含刷新令牌；任何角色都看不到刷新令牌值。
3. 已消费的刷新令牌再次出现时，服务端撤销同一 `family_id` 下的全部会话并写审计 `auth.refresh_reuse_detected`；该处置不依赖调用者角色，也不可被角色权限绕过。
4. 租户切换要求目标租户存在有效成员关系，属于成员校验而非权限授予；切换后旧 access token 因会话租户不匹配立即失效。
5. access token 在轮换或家族撤销后仍可能存活至其 `exp`（≤15 分钟），这是已记录的会话撤销窗口，不是 RBAC 授权延迟。

## 6. 角色变更与提权防护

| 规则 | 说明 |
| --- | --- |
| 内置角色不可改权限 | `is_builtin=true` 的角色拒绝 PATCH 权限 |
| 自定义角色权限子集 | 创建/修改角色时，授予的权限必须是操作者自身权限的子集 |
| 禁止平台权限下放 | 任何租户角色不得包含 `platform.*` |
| 最后一个管理员保护 | 不得停用/移除租户最后一个 `tenant_owner`/`tenant_admin` |
| 不能给自己加角色 | 操作者不得修改自己的 `membership_roles` 以提权 |
| 项目角色范围 | 项目成员只能绑定 `scope=project` 的角色 |
| 租户角色范围 | 租户成员只能绑定 `scope=tenant` 的角色 |
| 变更即时生效 | 权限变更提交后清理请求级缓存；access token 短 TTL，refresh 时重算 |
| 全量审计 | 角色创建、权限覆盖、成员角色变更、邀请、停用均写审计 |

## 7. 越权测试清单

| 编号 | 用例 | 期望 | 当前证据 |
| --- | --- | --- | --- |
| P-01 | 普通成员创建项目 | 403，审计 `security.denied` | `tests/integration/test_project_flow.py::test_member_role_cannot_create_project` |
| P-02 | 跨租户读取/修改项目 | 404，目标不变 | `tests/security/test_authz_idor.py::test_other_tenant_cannot_read_or_mutate_project` |
| P-03 | 跨租户访问租户端点 | 403 | `tests/security/test_authz_idor.py::test_other_tenant_cannot_touch_tenant_endpoints` |
| P-04 | 跨租户下载文件 | 404 | `tests/security/test_authz_idor.py::test_other_tenant_cannot_download_file` |
| P-05 | 修改内置角色 | 403 `builtin_role_protected` | `tests/integration/test_project_flow.py::test_role_crud_and_permission_catalog` |
| P-06 | 权限目录数量与自定义角色权限子集 | 22 个权限；创建/更新/删除角色成功 | 同上 |
| P-07 | 停用成员后旧会话 | 403 `tenant_forbidden` | `tests/security/test_session_revocation.py::test_disabled_membership_invalidates_live_token` |
| P-08 | 登出后 access/refresh | 401 `session_revoked` | `tests/security/test_session_revocation.py::test_logout_revokes_access_and_refresh_tokens` |
| P-09 | 非成员切换租户 | 403 `tenant_forbidden` | `tests/integration/test_tenant_switch.py::test_switch_to_foreign_tenant_is_forbidden` |
| P-10 | 停用成员切换租户 | 403 | `tests/integration/test_tenant_switch.py::test_switch_to_suspended_membership_is_forbidden` |
| P-11 | 最后一个管理员保护、自提权、scope 类型错配 | — | 设计约束，尚无独立自动化用例，未执行 |

## 8. 权限变更审计

审计事件必须包含：

| 字段 | 示例 |
| --- | --- |
| `action` | `role.create`、`role.update`、`role.delete`、`tenant.member.invite`、`tenant.member.update` |
| `actor_user_id` | 操作者 |
| `actor_membership_id` | 操作者当前租户成员 |
| `resource_type` / `resource_id` | `role` / 角色 ID；`tenant_memberships` / 成员 ID |
| `result` | `success` / `denied` |
| `reason` | 管理操作可填备注；系统拒绝写拒绝原因码 |
| `metadata` | `before`/`after` 权限 code 列表，禁止放 token、密码 |

审计与角色变更同事务提交；审计写入失败则变更回滚。查询权限仅 `audit.read`；导出不在 v0.1.0 范围。

## 9. 实现检查清单

- [ ] 权限目录由迁移幂等写入，代码引用常量与目录一致。
- [ ] 内置角色每个租户独立实例，创建租户时初始化。
- [ ] `roles.scope` 与绑定表一致，数据库触发器兜底。
- [ ] 所有受保护路由声明所需权限；无"仅登录即可"的管理接口。
- [ ] 项目接口同时校验租户成员与项目成员。
- [ ] 自定义角色不能提权、不能包含平台权限、不能修改内置角色。
- [ ] 最后一个 `tenant_owner`/`tenant_admin` 受保护。
- [ ] 权限变更写审计并清理请求级缓存。
- [ ] 刷新令牌轮换/复用检测按会话生命周期处理，不新增为 RBAC 权限；角色无法读取刷新令牌。
- [ ] 越权测试 P-01 至 P-15 全部执行并留存证据。
- [ ] 前端仅做展示控制，不作为授权依据。

## 10. 待评审事项

1. 是否允许租户管理员查看 `audit.read` 全量审计，还是仅审计员可读；当前矩阵两者均可读。
2. `tenant_admin` 是否需要项目只读的默认可见性；当前设计为不可见，需产品确认是否符合管理员排障预期。
3. 外部协作人员角色不在 v0.1.0 范围；v0.2 引入时需增加"限定项目 + 限定模块"的最小权限模板。
4. 平台管理员 `is_platform_admin` 的授予流程尚未定义；v0.1.0 仅通过 seed/CLI 创建，不提供界面授予。

## 更新记录

- 2026-12-12: 补充会话生命周期与刷新令牌说明（不属于 RBAC 权限；复用即家族撤销）；按真实测试与演练结果回填。
