# v0.1.0 实施计划
> 状态：as-built（按仓库已实现结构校准） | 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[V010 基线](./V010_BASELINE.md)、[验收矩阵](./V010_ACCEPTANCE_MATRIX.md)、[租户隔离](../security/TENANT_ISOLATION.md)、[模块边界](../architecture/MODULE_BOUNDARIES.md)

## 1. 计划边界

本计划只覆盖 v0.1.0：认证、租户、租户成员、组织、项目、项目成员、角色权限、审计、文件元数据与本地存储、迁移与 seed、健康检查、CI、备份恢复、私有化部署。**不包含**合同、成本、采购、库存、计划、质量、安全、调试、设备、筑序同步、BIM、AI、离线、原生应用。Outbox/Celery 不在本轮（见[基线](./V010_BASELINE.md) DEV-06）。

本文档已由计划态转为 **as-built**：第 2 节目录树、第 4 节迁移链与第 6 节工作包文件路径均以仓库实际实现为准。目录中未出现的业务模块（合同、成本、采购、库存、计划、质量、安全、调试、设备、筑序同步等）没有实现，明确不在 v0.1.0 范围内，不是遗漏项。

实施顺序的唯一原则：**先建立不可绕过的租户与权限底座，再叠加业务对象。**任何业务接口在上线前必须已经具备认证、租户上下文、RLS、审计四件事，不允许"先做功能后补安全"。

```mermaid
graph TD
    A[WP-01 仓库脚手架] --> B[WP-02 应用骨架]
    B --> C[WP-03 数据库与租户上下文]
    C --> D[WP-04 迁移/角色/RLS]
    D --> E[WP-05 身份认证]
    E --> F[WP-06 租户与成员]
    F --> G[WP-07 角色权限]
    G --> H[WP-08 组织树]
    H --> I[WP-09 项目与编码]
    I --> J[WP-10 项目成员]
    J --> K[WP-11 审计]
    K --> L[WP-12 文件]
    D --> M[WP-13 Seed]
    G --> M
    F --> N[WP-14 前端壳]
    I --> N
    L --> N
    E --> O[WP-15 CI]
    D --> O
    O --> P[WP-16 部署/备份/演练]
    N --> P
```

## 2. 目录结构（as-built）

以下为 v0.1.0 实际实现的关键结构（省略 `__init__.py`、缓存、构建产物与依赖目录）。未列出的业务模块（合同、成本、采购、库存、计划、质量、安全、调试、设备、筑序同步等）不存在，明确不在 v0.1.0 范围。

```text
xiangmu/
├── backend/
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/
│   │       ├── 0001_extensions_and_roles.py
│   │       ├── 0002_core_tables.py
│   │       ├── 0003_rls_policies_and_triggers.py
│   │       ├── 0004_audit_append_only.py
│   │       ├── 0005_indexes.py
│   │       ├── 0006_seed_permissions_roles.py
│   │       └── 0007_session_rotation.py
│   ├── app/
│   │   ├── main.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── db.py
│   │   │   ├── tenant_context.py
│   │   │   ├── tenant_middleware.py
│   │   │   ├── tenant_dependencies.py
│   │   │   ├── security.py
│   │   │   ├── errors.py
│   │   │   ├── logging.py
│   │   │   ├── pagination.py
│   │   │   ├── audit_context.py
│   │   │   └── rate_limit.py
│   │   ├── db/
│   │   │   ├── base.py
│   │   │   ├── models.py
│   │   │   └── seed.py
│   │   └── modules/
│   │       ├── identity/{models,schemas,repository,service,router,cookies}.py
│   │       ├── tenancy/{models,schemas,service,router,catalog}.py
│   │       ├── organization/{models,schemas,repository,service,router}.py
│   │       ├── project/{models,schemas,repository,service,router}.py
│   │       ├── audit/{models,repository,service,router}.py
│   │       └── documents/{models,schemas,repository,service,router,storage}.py
│   └── tests/
│       ├── conftest.py
│       ├── helpers.py
│       ├── unit/
│       ├── db/
│       ├── integration/
│       ├── security/
│       └── acceptance/
├── frontend/
│   ├── package.json
│   ├── package-lock.json
│   ├── vite.config.ts
│   ├── vitest.config.ts
│   ├── tsconfig.json
│   ├── tsconfig.node.json
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── router.tsx
│       ├── queryClient.ts
│       ├── styles.css
│       ├── api/{client,auth,tenants,members,organizations,projects,roles,audit,normalize,types}.ts
│       ├── auth/{AuthContext.tsx,guards.tsx,session.ts}
│       ├── components/{AppShell,ErrorBoundary,PageHeader,States}.tsx
│       ├── pages/{LoginPage,DashboardPage,ProjectsPage,ProjectDetailPage,OrganizationsPage,RolesPage,TenantsPage,AuditPage,ErrorPages}.tsx
│       ├── test/
│       └── utils/format.ts
├── deploy/
│   ├── Dockerfile.api
│   ├── Dockerfile.web
│   ├── nginx.conf
│   └── postgres/init/00_roles.sh
├── scripts/
│   ├── backup/{backup.sh,verify_backup.sh}
│   ├── restore/{restore.sh,verify_restore.sh}
│   ├── dr_drill.sh
│   ├── healthcheck.sh
│   ├── check_version_consistency.sh
│   ├── lib/common.sh
│   └── README.md
├── .github/workflows/
│   ├── ci.yml
│   ├── security.yml
│   └── release.yml
├── compose.yaml
├── .env.example
├── .dockerignore
├── VERSION
└── docs/
```

## 3. 技术基线

| 层 | 选型 | 约束 |
| --- | --- | --- |
| 后端 | Python 3.13 + FastAPI + Pydantic v2 | 路由只做校验与调用，业务在 Service |
| ORM/驱动 | SQLAlchemy 2.x 同步 Session + psycopg 3 | 连接串 `postgresql+psycopg://`；FastAPI 同步端点走线程池 |
| 数据库 | PostgreSQL 17 | schema `public`；租户表 `tenant_id` + RLS FORCE |
| 迁移 | Alembic | 禁止 `create_all`；启动不自动迁移 |
| 前端 | React 19 + TS + Vite + Ant Design 5 + Router 7 + TanStack Query 5 | 真实 API，无 mock 开关 |
| 测试 | pytest + httpx；前端 Vitest + Testing Library | 双租户夹具；直连数据库验证 RLS |
| 交付 | Docker + Compose + Nginx（可选） | 非 root；同源 `/` 与 `/api/v1` |

### 3.1 关键函数签名

以下签名来自已实现代码，路径均为实际文件。

```python
# app/core/config.py
class Settings(BaseSettings):
    database_url: str
    migration_database_url: str | None = None
    jwt_secret: str
    jwt_ttl: int = 900
    refresh_ttl: int = 604800
    storage_dir: str
    upload_max_bytes: int = 10 * 1024 * 1024
    cors_origins: str
    seed_demo: int = 0

# app/core/tenant_context.py
@dataclass(frozen=True, slots=True)
class TenantContext:
    tenant_id: UUID
    user_id: UUID | None = None
    membership_id: UUID | None = None
    request_id: str | None = None

def set_context(context: TenantContext) -> Token[TenantContext | None]: ...
def require_context() -> TenantContext: ...
def current_tenant_id() -> UUID | None: ...

# app/core/db.py
def get_session() -> Iterator[Session]: ...

# app/core/tenant_dependencies.py
class Principal:
    user_id: UUID
    tenant_id: UUID
    membership_id: UUID
    jti: UUID
    email: str
    full_name: str
    permissions: frozenset[str]
    roles: tuple[str, ...]

def bind_tenant_tx(session: Session, tenant_id: UUID, user_id: UUID) -> None: ...
def bind_user_tx(session: Session, user_id: UUID) -> None: ...
def get_principal(...) -> Principal: ...
def tenant_access(permission: str) -> Callable[..., TenantAccess]: ...
def path_tenant_access(permission: str) -> Callable[..., TenantAccess]: ...

# app/core/security.py
def hash_password(password: str) -> str: ...
def verify_password(password: str, password_hash: str) -> bool: ...
def create_access_token(...) -> str: ...
def create_refresh_token(...) -> str: ...
def decode_token(token: str, *, expected_type: str = "access") -> dict[str, Any]: ...

# app/modules/identity/service.py
def register(session: Session, data: RegisterRequest) -> RotationResult: ...
def login(session: Session, data: LoginRequest, *, source_ip: str | None = None) -> RotationResult: ...
def refresh(session: Session, refresh_token: str, *, source_ip: str | None = None) -> RotationResult: ...
def logout(session: Session, *, user_id: UUID, tenant_id: UUID, membership_id: UUID, jti: UUID) -> None: ...
def switch_tenant(session: Session, *, user_id: UUID, current_jti: UUID, tenant_id: UUID) -> RotationResult: ...

# app/modules/tenancy/service.py
def create_builtin_roles(session: Session, tenant_id: UUID) -> dict[str, Role]: ...

# app/modules/audit/service.py
def record_audit(
    session: Session,
    *,
    tenant_id: UUID,
    action: str,
    resource_type: str,
    actor_user_id: UUID | None = None,
    actor_membership_id: UUID | None = None,
    resource_id: UUID | None = None,
    result: str = "success",
    metadata: dict[str, Any] | None = None,
) -> AuditEvent: ...

# app/modules/documents/storage.py
class StorageBackend(Protocol):
    name: str
    def put(self, key: str, source: BinaryIO) -> int: ...
    def get(self, key: str) -> BinaryIO: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...

class LocalStorage(StorageBackend): ...
```

### 3.2 事务与上下文规则

1. 每个受保护业务请求一个数据库事务；登录先解析 `tenant_code`，再在同一事务内绑定 `app.tenant_id` 与 `app.user_id`，使用 `set_config(name, value, true)`。同步 Session 由 FastAPI 线程池承载，不阻塞事件循环。
2. 登录先按 `tenant_code` 解析 `tenants`，绑定上下文后再访问 `tenant_memberships`；绑定前只允许通过 bootstrap 策略访问 `tenants`、`users`、`tenant_memberships`、`sessions`，不得跨租户扫描业务表。登录失败计数由进程内 `LoginThrottle` 维护，不落库。
3. 业务 Service 不得自行拼接 `tenant_id` 过滤作为唯一防线；RLS 必须同时生效。
4. 审计写入与业务写入同事务；审计失败则业务回滚。
5. 连接归还池时执行 `rollback()` 与 `RESET ALL`；异常连接直接丢弃。

## 4. 数据模型与迁移顺序

v0.1.0 共 14 张表：`0002_core_tables` 创建 13 张业务/关联表，`alembic_version` 由 Alembic 自身维护。

| Revision | 表/对象 | 要点 |
| --- | --- | --- |
| `0001_extensions_and_roles` | `citext`、`pgcrypto`、角色断言、数据库/schema 授权、默认权限 | 不创建或修改集群角色；断言 `migration_owner`、`app_runtime`、`backup_operator`、`restore_operator` 存在且属性正确，并授予 schema/数据库权限 |
| `0002_core_tables` | `tenants`、`users`、`tenant_memberships`、`sessions`、`roles`、`permissions`、`role_permissions`、`membership_roles`、`organizations`、`projects`、`project_memberships`、`audit_events`、`file_objects` | 13 张核心表、复合外键与唯一约束；成员唯一 `(tenant_id,user_id)`；项目编码租户内唯一；组织使用邻接表 + `path` |
| `0003_rls_policies_and_triggers` | 9 张表的 RLS、11 条策略、7 个 `tenant_id` 不可变触发器、`app_current_tenant()`、`app_user_tenant_ids()`、运行时授权 | 8 张带 `tenant_id` 的业务表各 1 条 `p_<table>_tenant_isolation`；`tenants` 隔离策略与成员/会话自助策略共 3 条 bootstrap；`sessions` 不建不可变触发器 |
| `0004_audit_append_only` | `trg_audit_append_only`、审计权限 | 拒绝 `audit_events` 的 UPDATE/DELETE；撤销 `app_runtime` 的 UPDATE/DELETE/TRUNCATE，仅保留 SELECT/INSERT |
| `0005_indexes` | 17 个索引 | 8 张租户表 `(tenant_id,id)` 索引；审计、角色权限、成员角色外键索引；项目状态、组织父子、成员与文件查询部分索引 |
| `0006_seed_permissions_roles` | 22 个权限、5 个内置角色及角色权限 | 幂等写入；为已存在租户物化 `tenant_owner`、`tenant_admin`、`project_manager`、`member`、`viewer`；新租户由应用 provisioning 路径创建 |
| `0007_session_rotation` | `sessions.family_id`、`sessions.remember`、`ix_sessions_family_id` | 刷新令牌轮换家族与 remember 标记；`family_id` 可空，升级时回填为自身 `id` |

迁移链为线性：`0001 → 0002 → 0003 → 0004 → 0005 → 0006 → 0007`，当前 head 为 `0007_session_rotation`。每个 revision 必须实现 `upgrade()` 与 `downgrade()`；`downgrade()` 不得静默丢业务数据，无法安全回退时抛出显式异常并记录原因，细则见 [MIGRATION_POLICY](../database/MIGRATION_POLICY.md)。

### 4.1 角色初始化

数据库角色不能由 Alembic 创建（迁移以 `migration_owner` 运行，无 CREATEROLE）。四个角色由 `deploy/postgres/init/00_roles.sh` 在实例首次初始化时以超级用户创建；`0001_extensions_and_roles` 只断言角色存在且属性正确，并授予 schema/数据库权限，不创建角色：

| 角色 | 属性 | 用途 |
| --- | --- | --- |
| `migration_owner` | LOGIN、NOSUPERUSER、NOBYPASSRLS、表 owner | 执行 Alembic 与 seed |
| `app_runtime` | LOGIN、NOSUPERUSER、NOBYPASSRLS | API 运行；仅 DML |
| `backup_operator` | LOGIN、NOSUPERUSER、BYPASSRLS | `pg_dump` 全量逻辑备份；禁止 DDL |
| `restore_operator` | LOGIN、NOSUPERUSER、NOBYPASSRLS、CREATEDB | 恢复到新库；恢复窗口临时授予 `migration_owner` 的 SET 权限，结束后撤销 |

## 5. API 端点清单

除健康检查外，全部挂在 `/api/v1` 下。权限码为路由实际使用的 `tenant_access()` / `path_tenant_access()` 参数。

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| POST | `/api/v1/auth/register` | 公开 | 注册用户，创建租户、内置角色与 owner 成员，返回令牌 |
| POST | `/api/v1/auth/login` | 公开（限流） | 邮箱、密码、可选 `tenant_code`；返回 access token 与 refresh cookie |
| POST | `/api/v1/auth/refresh` | refresh cookie 或请求体 | 轮换 refresh；重用已撤销令牌时撤销整个家族 |
| POST | `/api/v1/auth/logout` | 已认证 | 撤销当前会话并清除 refresh cookie |
| GET | `/api/v1/auth/me` | 已认证 | 当前用户、租户、角色与权限摘要 |
| GET | `/api/v1/auth/memberships` | 已认证 | 当前用户可切换的租户列表 |
| POST | `/api/v1/auth/switch-tenant` | 已认证 + 目标成员有效 | 校验目标租户成员身份后重签令牌 |
| GET | `/api/v1/tenants` | 已认证 | 当前用户可见租户列表（bootstrap RLS） |
| POST | `/api/v1/tenants` | 已认证 | 创建租户并初始化内置角色 |
| GET | `/api/v1/tenants/{tenant_id}` | `tenant.read` | 租户详情 |
| PATCH | `/api/v1/tenants/{tenant_id}` | `tenant.update` | 修改名称/状态并写审计 |
| GET | `/api/v1/tenants/{tenant_id}/memberships` | `tenant.member.read` | 租户成员列表 |
| POST | `/api/v1/tenants/{tenant_id}/memberships` | `tenant.member.invite` | 添加成员 |
| PATCH | `/api/v1/tenants/{tenant_id}/memberships/{membership_id}` | `tenant.member.update` | 调整成员状态与租户角色 |
| GET | `/api/v1/organizations` | `org.read` | 组织平铺列表 |
| GET | `/api/v1/organizations/tree` | `org.read` | 组织树 |
| POST | `/api/v1/organizations` | `org.manage` | 新建节点 |
| GET | `/api/v1/organizations/{org_id}` | `org.read` | 节点详情 |
| PATCH | `/api/v1/organizations/{org_id}` | `org.manage` | 修改名称、类型、排序 |
| DELETE | `/api/v1/organizations/{org_id}` | `org.manage` | 软删除；有子节点时拒绝 |
| GET | `/api/v1/projects` | `project.read` | 分页项目列表，支持 `status` 与 `q` |
| POST | `/api/v1/projects` | `project.create` | 创建项目；`code` 租户内唯一 |
| GET | `/api/v1/projects/{project_id}` | `project.read` | 项目详情 |
| PATCH | `/api/v1/projects/{project_id}` | `project.update` | 更新项目 |
| POST | `/api/v1/projects/{project_id}/archive` | `project.archive` | 归档项目 |
| DELETE | `/api/v1/projects/{project_id}` | `project.delete` | 软删除 |
| GET | `/api/v1/projects/{project_id}/members` | `project.member.read` | 项目成员 |
| POST | `/api/v1/projects/{project_id}/members` | `project.member.manage` | 添加成员与项目角色 |
| DELETE | `/api/v1/projects/{project_id}/members/{user_id}` | `project.member.manage` | 移除项目成员 |
| GET | `/api/v1/roles` | `role.read` | 租户/项目角色及权限 |
| POST | `/api/v1/roles` | `role.manage` | 创建自定义角色 |
| PATCH | `/api/v1/roles/{role_id}` | `role.manage` | 修改角色名称与权限集合 |
| DELETE | `/api/v1/roles/{role_id}` | `role.manage` | 删除自定义角色 |
| GET | `/api/v1/permissions` | `permission.read` | 权限目录 |
| GET | `/api/v1/audit` | `audit.read` | 审计查询（分页） |
| POST | `/api/v1/documents` | `document.upload` | multipart 上传，可关联项目 |
| GET | `/api/v1/documents` | `document.read` | 文件元数据分页列表 |
| GET | `/api/v1/documents/{file_id}/download` | `document.download` | 下载字节流并写审计 |
| DELETE | `/api/v1/documents/{file_id}` | `document.delete` | 软删除并删除存储对象 |
| GET | `/healthz` | 公开 | 进程存活 |
| GET | `/readyz` | 公开 | 数据库可连接；不可用返回 503 |
| GET | `/api/v1/version` | 公开 | 应用版本与 API 前缀 |

## 6. 工作包与验收判据

### WP-01 仓库与工具链

- 文件：`backend/pyproject.toml`、`frontend/package.json`、`frontend/package-lock.json`、`.gitignore`、`.env.example`、`VERSION`。
- 内容：固定依赖版本；`ruff`、`mypy`、`pytest`、`eslint`、`tsc` 配置；Python 3.13 与 Node 24（CI）。
- 依赖：无。
- 验收：`pip install -e './backend[dev]'` 与 `npm ci` 在干净环境成功；`ruff check`、`mypy app`、`tsc --noEmit` 可执行；无密钥入库。

### WP-02 应用骨架与可观测基础

- 文件：`backend/app/main.py`、`backend/app/core/{config,logging,errors,tenant_middleware}.py`。
- 内容：应用工厂、请求 ID 中间件、统一错误结构、JSON 日志、异常屏蔽堆栈、`/healthz`、`/readyz`、`/api/v1/version`。
- 依赖：WP-01、WP-03（readiness 查库）。
- 验收：未知异常返回 `INTERNAL_ERROR` 且不含堆栈；日志含 `request_id` 且不含密码与 token；readiness 在数据库不可用时返回 503。

### WP-03 数据库连接与租户上下文

- 文件：`backend/app/core/{db,tenant_context,tenant_dependencies}.py`。
- 内容：同步 engine 与 `sessionmaker`、ContextVar 租户上下文、`set_config` 绑定、checkin 复位、`get_principal`/`tenant_access`/`path_tenant_access` 鉴权依赖。
- 依赖：WP-01。
- 验收：未绑定上下文访问租户表返回零行或拒绝；请求结束连接无残留设置；并发请求无串租。

### WP-04 迁移、角色、RLS 与触发器

- 文件：`backend/alembic/versions/0001_extensions_and_roles.py` 至 `0007_session_rotation.py`、`deploy/postgres/init/00_roles.sh`、`backend/tests/db/test_rls_migrations.py`。
- 内容：全部表、索引、约束；9 张表 `ENABLE` + `FORCE ROW LEVEL SECURITY` 与 11 条策略；7 个 `tenant_id` 不可变触发器；审计保护触发器；`0001` 断言预置角色并授权（不创建角色）。
- 依赖：WP-03。
- 验收：fresh install `alembic upgrade head` 成功；`downgrade base` 再升级成功；`pg_policies` 为 11 条、覆盖 9 张表；`app_runtime` 无法 UPDATE/DELETE 审计。

### WP-05 身份、密码、会话与登录限流

- 文件：`backend/app/modules/identity/{models,schemas,repository,service,router,cookies}.py`、`backend/app/core/{security,rate_limit}.py`。
- 内容：密码哈希与策略、JWT access、refresh 轮换与家族撤销、HttpOnly refresh cookie、失败计数与锁定、统一错误避免用户枚举。
- 依赖：WP-04。
- 验收：正确/错误密码路径可测；连续失败触发 429/锁定；登出后 access 与 refresh 均失效；refresh 重用触发家族撤销。

### WP-06 租户与租户成员

- 文件：`backend/app/modules/tenancy/{models,schemas,service,router,catalog}.py`、`backend/app/modules/identity/router.py`（成员子路由）、`backend/app/modules/identity/service.py`（租户 provisioning 与成员服务）。
- 内容：租户创建/列表/详情/更新、成员添加/调整、内置角色初始化。
- 依赖：WP-05。
- 验收：跨租户成员不可见；重复成员冲突；停用成员立即失去访问；租户配置修改有审计。

### WP-07 角色、权限与鉴权依赖

- 文件：`backend/app/modules/tenancy/{router,service,catalog}.py`、`backend/app/core/tenant_dependencies.py`。
- 内容：22 个 `resource.action` 权限、5 个内置角色、租户/项目角色 CRUD、权限目录、`tenant_access`/`path_tenant_access`。
- 依赖：WP-06。
- 验收：内置角色权限矩阵与 [RBAC](../security/RBAC.md) 一致；普通成员无法调用管理接口；权限变更即时生效。

### WP-08 组织树

- 文件：`backend/app/modules/organization/{models,schemas,repository,service,router}.py`。
- 内容：邻接表 + `path`、平铺与树查询、创建/更新/软删除、有子节点时拒绝删除、跨租户父节点拒绝。
- 依赖：WP-07。
- 验收：跨租户父节点拒绝；有子节点删除返回 409；树查询按租户隔离；删除为软删除并审计。

### WP-09 项目与租户内编码

- 文件：`backend/app/modules/project/{models,schemas,repository,service,router}.py`。
- 内容：项目 CRUD、客户端传入 `code` 的租户内唯一约束、分页/状态/关键字过滤、归档、软删除。
- 依赖：WP-08。
- 验收：同租户 `code` 唯一、跨租户可重复；重复创建返回 409；跨租户项目不可见；归档与删除均写审计。

### WP-10 项目成员与项目角色

- 文件：`backend/app/modules/project/{models,schemas,repository,service,router}.py`。
- 内容：项目成员列表/添加/移除；租户成员与项目成员双校验；`membership_roles.project_membership_id` 绑定项目角色。
- 依赖：WP-09。
- 验收：非租户成员不能加入项目；项目角色只能绑定 `scope=project` 的角色；移除后历史保留且访问被拒。

### WP-11 审计

- 文件：`backend/app/modules/audit/{models,repository,service,router}.py`。
- 内容：事件分类、同事务写入、字段脱敏、查询权限与分页；响应模型定义在 router 内。
- 依赖：WP-10。
- 验收：关键写操作均有审计；审计写入失败时业务回滚；`app_runtime` 无 UPDATE/DELETE 权限；查询按租户隔离。

### WP-12 文件元数据与本地存储

- 文件：`backend/app/modules/documents/{models,schemas,repository,service,router,storage}.py`。
- 内容：上传、MIME 白名单、大小限制、SHA-256、服务端存储键、下载授权、软删除、路径规范化。
- 依赖：WP-11。
- 验收：`../` 路径被拒；不支持的类型被拒；跨租户下载 404/拒绝；删除后存储对象不可下载；悬挂元数据可清理。

### WP-13 迁移 seed 与幂等初始化

- 文件：`backend/app/db/seed.py`、`backend/app/modules/tenancy/catalog.py`、`backend/app/modules/tenancy/service.py`。
- 内容：`seed_permissions()` 幂等写入权限目录；`SEED_DEMO=1` 时创建演示租户、owner/member 用户与演示项目；`create_builtin_roles()` 为新租户物化内置角色。
- 依赖：WP-04、WP-07。
- 验收：连续执行两次无重复行；权限数量稳定为 22；重复租户 code 返回明确冲突；演示数据默认关闭。

### WP-14 前端壳应用

- 文件：`frontend/src/**`（`api/`、`auth/`、`components/`、`pages/`、`router.tsx`、`queryClient.ts`）。
- 内容：登录、租户列表/切换、项目列表/详情、组织树、角色、审计；统一 API 客户端、401 刷新、403 提示、queryKey 含 tenant。
- 依赖：WP-06、WP-09、WP-12。
- 验收：所有页面调用真实 API；无 mock 数据；刷新后会话可恢复；跨租户切换清空查询缓存；构建产物可静态部署。

### WP-15 CI 门禁

- 文件：`.github/workflows/ci.yml`、`security.yml`、`release.yml`。
- 内容：lint/type/unit/integration/安全与 RLS/迁移/前端构建/Docker 构建/依赖与镜像扫描/SBOM；PostgreSQL 17 service；缓存；失败阻断。
- 依赖：WP-05、WP-04。
- 验收：故意引入跨租户泄漏时 CI 失败；迁移链断裂时 CI 失败；高危依赖时 CI 失败；工作流日志可归档。

### WP-16 部署、备份与演练

- 文件：`compose.yaml`、`deploy/Dockerfile.api`、`deploy/Dockerfile.web`、`deploy/nginx.conf`、`deploy/postgres/init/00_roles.sh`、`scripts/backup/{backup.sh,verify_backup.sh}`、`scripts/restore/{restore.sh,verify_restore.sh}`、`scripts/dr_drill.sh`、`scripts/healthcheck.sh`。
- 内容：多阶段构建、非 root、postgres/migrate/api/web/backup 服务、健康检查、备份加密与校验、恢复脚本、演练记录。
- 依赖：WP-13、WP-15。
- 验收：`docker compose up -d` 后 readiness 通过；备份可在新库恢复并通过校验脚本；容器以非 root 运行；密钥不在镜像层。

## 7. 实施顺序与并行建议

| 阶段 | 工作包 | 可并行 | 出口条件 |
| --- | --- | --- | --- |
| 阶段一 地基 | WP-01、WP-02、WP-03、WP-04 | WP-14 脚手架可并行 | 迁移与 RLS 在空库可重复建立 |
| 阶段二 身份与租户 | WP-05、WP-06、WP-07 | WP-13 权限目录可并行 | 登录、租户、角色闭环 |
| 阶段三 业务对象 | WP-08、WP-09、WP-10 | WP-14 页面可并行 | 组织、项目、成员闭环 |
| 阶段四 证据与交付 | WP-11、WP-12、WP-15、WP-16 | 文档与演练并行 | 审计、文件、CI、部署可验证 |

## 8. 统一验证命令

```bash
# 后端
cd backend && ruff check app tests
cd backend && mypy app
cd backend && pytest -q tests/unit tests/integration
cd backend && pytest -q tests/security tests/db tests/acceptance

# 迁移双路径
cd backend && alembic upgrade head
cd backend && alembic downgrade base && alembic upgrade head
cd backend && pytest -q tests/db/test_rls_migrations.py

# 幂等 seed（权限目录始终执行；SEED_DEMO=1 时附加演示租户）
cd backend && python -m app.db.seed

# 前端
cd frontend && npm ci && npm run lint && npm run typecheck && npm run build

# 交付
docker compose build
docker compose up -d postgres migrate api web
./scripts/healthcheck.sh --base http://localhost:8080

# 备份恢复
BACKUP_DIR=./backups ./scripts/backup/backup.sh
RESTORE_ADMIN_URL='postgresql://postgres:***@localhost:5432/postgres' \
  ./scripts/restore/restore.sh <target_db> --from backups/<file>.dump
```

## 9. 完成定义

v0.1.0 实施完成需同时满足：

1. 16 个工作包全部有可执行产物，且无"仅文档"占位。
2. [验收矩阵](./V010_ACCEPTANCE_MATRIX.md) 41 条全部有执行记录与证据路径。
3. `app_runtime` 在任何路径都无法跨租户读写；RLS 与租户上下文双防线均被独立测试。
4. 关键写操作有同事务审计，审计不可更新/删除。
5. 迁移 fresh install 与 upgrade 双路径通过，seed 幂等。
6. 备份可恢复，演练报告状态由主控真实执行后回填。
7. 前端为真实壳应用，构建产物可部署，无 mock 数据。

未满足任一条即为未完成，不得以"大部分完成"进入发布。
