# 文档权限模型设计（DOCUMENT_PERMISSION_DESIGN）

## 1. 文件分类与授权原则

| 文件类型 | project_id | 授权原则 |
| --- | --- | --- |
| 租户公共文件 | NULL | 仅凭**租户级**角色权限：`document.<op> ∈ tenant_permissions`。项目成员身份不授予任何公共文件操作权，`viewer`/`project_manager` 等项目角色权限也不适用 |
| 项目文件 | 非 NULL | ① 项目属于当前租户且未删除；② 存在 active 且未软删的 `ProjectMembership(project_id, user_id)`；③ `document.<op> ∈ (tenant_permissions ∪ project_roles_permissions)`。三者同时成立 |
| 不存在 / 其他租户 / 同租户无权 | — | 一律 404（`not_found`），避免资源枚举；无权访问写入 `security.denied` 审计 |

- 保留既有加性合并模型（tenant 权限 ∪ project 权限），不引入 DENY。
- 收紧点：**租户级 `document.*` 权限不再等同于对租户内所有项目的文档访问权**——项目文件必须叠加项目成员范围。

## 2. 实现：`app/modules/documents/access.py`（文档专用授权模块）

| 函数 | 语义 |
| --- | --- |
| `tenant_roles(session, membership_id)` | 仅取 tenant 作用域角色码（不含项目角色） |
| `is_tenant_admin(session, principal)` | `tenant_owner` / `tenant_admin` 在租户角色中 → 全租户文档操作权限 |
| `has_tenant_document_permission(session, principal, permission)` | 租户级 `permission ∈ principal.permissions`（`principal.permissions` 仅含租户成员角色权限） |
| `has_project_document_permission(session, principal, project_id, permission)` | 项目属于 tenant 且 active 项目成员且 `permission ∈ principal.permissions ∪ project_roles_permissions`（或 is_tenant_admin） |
| `require_document_access(session, principal, file_object, permission)` | 公共文件 → 需租户权限否则 403；项目文件 → 需项目文档权限否则 404 + 审计拒绝 |
| `accessible_project_ids(session, principal, permission)` | 返回用户可访问文档的项目 id：tenant admin → 全部项目；否则 active 项目成员 ∩ 权限合并满足 permission 的项目（SQL 计算） |
| `require_project_document_access(session, principal, project_id, permission)` | 指定 project_id：项目不存在/跨租户/无权 → 404 + 审计拒绝 |

**授权判定均通过依赖注入的 `Principal`（每次请求从数据库重新加载 membership 与权限）**，因此移除项目成员/停用成员后下一次请求立即生效（无需会话失效）。

## 3. 端点映射

| 端点 | 权限门 | 行级/范围授权 |
| --- | --- | --- |
| `POST /documents` | `document.upload` | `project_id=None`：公共文件，需租户权限（不要求项目成员）；`project_id` 给定：`require_project_document_access(... , "document.upload")` |
| `GET /documents` | `document.read` | 不传 `project_id`：公共文件（仅当租户权限含 `document.read`）∪ `project_id ∈ accessible_project_ids(...)`；传 `project_id`：`require_project_document_access` 后过滤。列表与 total 共用同一 WHERE 条件 |
| `GET /documents/{id}/download` | `document.download` | 取元数据 → 判断 `project_id` → `require_document_access` → 再打开存储流；审计在打开流前 commit |
| `DELETE /documents/{id}` | `document.delete` | `require_document_access` → 引用保护（见 FILE_LIFECYCLE_DESIGN）→ 软删 |

## 4. 权限矩阵（文档部分）

| 角色（作用域） | 公共文件 读/下/传/删 | 所属项目文件 读/下/传/删 | 非所属项目文件 |
| --- | --- | --- | --- |
| tenant_owner / tenant_admin | ✓✓✓✓ | ✓✓✓✓ | ✓✓✓✓ |
| member（tenant：document.read/upload/download） | ✓✓✓✗ | ✓✓✓✗ | 404 |
| project_manager（project：read/upload/download/delete） | ✗（作为 tenant member 可读/传/下公共文件） | ✓✓✓✓ | 404 |
| viewer（project：read/download） | ✗ | ✓✓✗✗ | 404 |
| quality_inspector（project：无 document.*） | ✗ | ✗ | 404 |
| 被移出项目成员 | 不变 | 404 | 404 |

> `project_manager`/`viewer` 的项目角色权限不进入租户权限列表（`/auth/me` 不含），因此普通租户成员身份下不能访问公共文件；但他们若同时持有 tenant 级 `member` 角色（测试通过 `_invite_as_member` 流程），其租户权限中的 document.read/upload/download 作用于公共文件。

## 5. 状态码

- 跨租户资源、同租户无权访问的项目文件：404 `not_found`。
- 公共文件缺少租户文档权限：403 `permission_denied`（由 `tenant_access` 权限门拦截）。
- 有有效引用的文件删除：409 `file_in_use`。

## 6. 审计

- 无权访问/删除：`security.denied`（resource_type=`file_object` 或 `project`，含 permission、project_id；不含文件内容）。
- 上传/下载/删除：`document.upload|download|delete`，metadata 含 name、size、sha256、project_id、public（是否公共文件）。
