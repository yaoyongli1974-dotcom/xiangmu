# v0.1.0 实施计划
> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[V010 基线](./V010_BASELINE.md)、[验收矩阵](./V010_ACCEPTANCE_MATRIX.md)、[租户隔离](../security/TENANT_ISOLATION.md)、[模块边界](../architecture/MODULE_BOUNDARIES.md)

## 1. 计划边界

本计划只覆盖 v0.1.0：认证、租户、租户成员、组织、项目、项目成员、角色权限、审计、文件元数据与本地存储、迁移与 seed、健康检查、CI、备份恢复、私有化部署。**不包含**合同、成本、采购、库存、计划、质量、安全、调试、设备、筑序同步、BIM、AI、离线、原生应用。Outbox/Celery 不在本轮（见[基线](./V010_BASELINE.md) DEV-06）。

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
    H --> I[WP-09 项目与编号]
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

## 2. 目录结构（目标态）

```text
xiangmu/
├── backend/
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/
│   │       ├── 0001_identity.py
│   │       ├── 0002_audit.py
│   │       ├── 0003_rbac.py
│   │       ├── 0004_organization.py
│   │       ├── 0005_project.py
│   │       ├── 0006_files.py
│   │       └── 0007_grants_and_hardening.py
│   ├── app/
│   │   ├── main.py
│   │   ├── cli.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── logging.py
│   │   │   ├── errors.py
│   │   │   ├── security.py
│   │   │   └── request_context.py
│   │   ├── db/
│   │   │   ├── engine.py
│   │   │   ├── session.py
│   │   │   ├── tenant_context.py
│   │   │   └── types.py
│   │   ├── api/
│   │   │   ├── deps.py
│   │   │   ├── router.py
│   │   │   └── health.py
│   │   └── modules/
│   │       ├── identity/
│   │       │   ├── models.py
│   │       │   ├── schemas.py
│   │       │   ├── service.py
│   │       │   ├── router.py
│   │       │   ├── passwords.py
│   │       │   ├── tokens.py
│   │       │   └── rbac.py
│   │       ├── tenancy/
│   │       │   ├── models.py
│   │       │   ├── schemas.py
│   │       │   ├── service.py
│   │       │   └── router.py
│   │       ├── organization/
│   │       │   ├── models.py
│   │       │   ├── schemas.py
│   │       │   ├── service.py
│   │       │   └── router.py
│   │       ├── project/
│   │       │   ├── models.py
│   │       │   ├── schemas.py
│   │       │   ├── service.py
│   │       │   ├── numbering.py
│   │       │   └── router.py
│   │       ├── audit/
│   │       │   ├── models.py
│   │       │   ├── schemas.py
│   │       │   ├── service.py
│   │       │   └── router.py
│   │       └── documents/
│   │           ├── models.py
│   │           ├── schemas.py
│   │           ├── service.py
│   │           ├── storage.py
│   │           └── router.py
│   ├── tests/
│   │   ├── conftest.py
│   │   ├── unit/
│   │   ├── api/
│   │   ├── security/
│   │   ├── db/
│   │   └── ops/
│   └── scripts/seed.py
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   └── src/
│       ├── main.tsx
│       ├── app/router.tsx
│       ├── app/providers.tsx
│       ├── shared/api/client.ts
│       ├── shared/auth/session.ts
│       ├── features/auth/
│       ├── features/tenants/
│       ├── features/projects/
│       ├── features/members/
│       ├── features/organizations/
│       ├── features/roles/
│       ├── features/audit/
│       └── features/files/
├── deploy/
│   ├── postgres/init/00_roles.sql
│   ├── nginx/default.conf
│   └── docker/backend.Dockerfile
├── scripts/
│   ├── backup.sh
│   ├── restore.sh
│   ├── dr_drill.sh
│   ├── verify_rls.sql
│   ├── verify_restore.sql
│   ├── apply_grants.sql
│   ├── count_rows.sql
│   ├── check_migrations.py
│   └── collect_release_evidence.sh
├── .github/workflows/
│   ├── backend.yml
│   ├── frontend.yml
│   ├── security.yml
│   └── release.yml
├── compose.yaml
├── .env.example
├── .dockerignore
└── README.md
```

## 3. 技术基线

| 层 | 选型 | 约束 |
| --- | --- | --- |
| 后端 | Python 3.13 + FastAPI + Pydantic v2 | 路由只做校验与调用，业务在 Service |
| ORM/驱动 | SQLAlchemy 2.x 同步 Session + psycopg 3 | 连接串 `postgresql+psycopg://`；FastAPI 同步端点走线程池 |
| 数据库 | PostgreSQL 17 | schema `public`；租户表 `tenant_id` + RLS FORCE |
| 迁移 | Alembic | 禁止 `create_all`；启动不自动迁移 |
| 前端 | React 19 + TS + Vite + Ant Design 5 + Router 7 + TanStack Query 5 | 真实 API，无 mock 开关 |
| 测试 | pytest + httpx + Playwright（最小 E2E） | 双租户夹具；直连数据库验证 RLS |
| 交付 | Docker + Compose + Nginx（可选） | 非 root；同源 `/` 与 `/api/v1` |

### 3.1 关键函数签名

```python
# app/core/config.py
class Settings(BaseSettings):
    database_url: PostgresDsn
    db_password_file: Path | None = None
    jwt_secret: SecretStr | None = None
    jwt_secret_file: Path | None = None
    access_token_ttl_seconds: int = 900
    refresh_token_ttl_seconds: int = 604800
    upload_root: Path
    max_upload_bytes: int = 52_428_800
    cors_origins: list[str] = []
    debug: bool = False

# app/db/tenant_context.py
@dataclass(frozen=True)
class TenantContext:
    tenant_id: UUID
    user_id: UUID
    membership_id: UUID
    permissions: frozenset[str]
    request_id: str

def bind_tenant_context(session: Session, ctx: TenantContext) -> None: ...
def clear_tenant_context(session: Session) -> None: ...

# app/db/session.py
def get_session() -> Iterator[Session]: ...
def install_pool_reset(engine: Engine) -> None: ...

# app/api/deps.py
def get_current_user(...) -> CurrentUser: ...
def require_tenant(...) -> TenantContext: ...
def require_permission(code: str) -> Callable[..., TenantContext]: ...

# app/modules/identity/service.py
class AuthService:
    def login(self, tenant_code: str, login_name: str, password: str, ip: str, ua: str) -> TokenPair: ...
    def refresh(self, refresh_token: str, ip: str, ua: str) -> TokenPair: ...
    def logout(self, session_id: UUID, user_id: UUID) -> None: ...
    def change_password(self, user_id: UUID, old: str, new: str) -> None: ...

# app/modules/identity/rbac.py
def resolve_permissions(session: Session, membership_id: UUID, project_id: UUID | None) -> frozenset[str]: ...
def assert_permission(ctx: TenantContext, code: str, project_id: UUID | None = None) -> None: ...

# app/modules/project/numbering.py
def next_biz_no(session: Session, tenant_id: UUID, scope: str, period: str) -> str: ...

# app/modules/audit/service.py
def record_audit(session: Session, event: AuditEventIn) -> UUID: ...

# app/modules/documents/storage.py
class FileStore(Protocol):
    def put(self, key: str, data: BinaryIO, *, max_bytes: int) -> StoredObject: ...
    def open(self, key: str) -> Iterator[bytes]: ...
    def delete(self, key: str) -> None: ...

class LocalFileStore(FileStore): ...
```

### 3.2 事务与上下文规则

1. 每个受保护业务请求一个数据库事务；登录先解析 `tenant_code`，再在同一事务内绑定 `app.tenant_id` 与 `app.user_id`，使用 `set_config(name, value, true)`。同步 Session 由 FastAPI 线程池承载，不阻塞事件循环。
2. 登录先按 `tenant_code` 解析全局 `tenant`，绑定上下文后再访问 `tenant_membership`；绑定前只允许访问 `tenant`、`app_user`、`auth_session`、`login_attempt` 等全局表，不得跨租户扫描租户表。
3. 业务 Service 不得自行拼接 `tenant_id` 过滤作为唯一防线；RLS 必须同时生效。
4. 审计写入与业务写入同事务；审计失败则业务回滚。
5. 连接归还池时执行 `rollback()` 与 `RESET ALL`；异常连接直接丢弃。

## 4. 数据模型与迁移顺序

| Revision | 表 | 要点 |
| --- | --- | --- |
| `0001_identity` | `tenant`、`app_user`、`tenant_membership`、`invitation`、`auth_session`、`login_attempt` | 全局身份；租户成员唯一 `(tenant_id,user_id)`；refresh token 仅存哈希 |
| `0002_audit` | `audit_event` | append-only；`tenant_id` 可空以承载平台事件；索引 `(tenant_id, occurred_at)` |
| `0003_rbac` | `permission`、`role`、`role_permission`、`membership_role` | 权限目录全局；角色按租户；`scope_type` 限定 tenant/project；内置权限幂等插入 |
| `0004_organization` | `organization` | 邻接表 + 物化路径 `path`；同租户内 `code` 唯一；禁止跨租户父节点 |
| `0005_project` | `business_sequence`、`project`、`project_membership`、`project_membership_role` | 项目编号租户内唯一；项目成员活跃记录唯一 `(tenant_id,project_id,user_id) WHERE exit_at IS NULL`，保留退出历史 |
| `0006_files` | `file_object` | 元数据与字节分离；`sha256`、`size_bytes`、`storage_key` 唯一 |
| `0007_grants_and_hardening` | 权限与触发器 | `app_runtime` 授权；`tenant_id` 不可变触发器；审计拒绝更新/删除触发器 |

迁移链为线性：`0001 → 0002 → 0003 → 0004 → 0005 → 0006 → 0007`。每个 revision 必须实现 `upgrade()` 与 `downgrade()`；`downgrade()` 不得静默丢业务数据，无法安全回退时抛出显式异常并记录原因，细则见 [MIGRATION_POLICY](../database/MIGRATION_POLICY.md)。

### 4.1 角色初始化

数据库角色不能由 Alembic 创建（迁移以 `migration_owner` 运行，无 CREATEROLE）。角色由 `deploy/postgres/init/00_roles.sql` 在实例首次初始化时以超级用户创建：

| 角色 | 属性 | 用途 |
| --- | --- | --- |
| `migration_owner` | LOGIN、NOSUPERUSER、NOBYPASSRLS、表 owner | 执行 Alembic 与 seed |
| `app_runtime` | LOGIN、NOSUPERUSER、NOBYPASSRLS | API 运行；仅 DML |
| `backup_operator` | LOGIN、NOSUPERUSER、BYPASSRLS | `pg_dump` 全量逻辑备份；禁止 DDL |
| `restore_operator` | LOGIN、NOSUPERUSER、NOBYPASSRLS、CREATEDB | 恢复到新库；恢复窗口临时授予 `migration_owner` 的 SET 权限，结束后撤销 |

## 5. API 端点清单

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| POST | `/api/v1/auth/login` | 公开（限流） | 入参 `tenant_code`、`login_name`、`password`；返回 access token 与 refresh cookie |
| POST | `/api/v1/auth/refresh` | refresh cookie + CSRF | 轮换 refresh，签发新 access |
| POST | `/api/v1/auth/logout` | 已认证 | 撤销当前会话 |
| GET | `/api/v1/auth/me` | 已认证 | 当前用户、租户、权限摘要 |
| POST | `/api/v1/auth/switch-tenant` | 已认证 + 目标成员有效 | 入参 `tenant_code`；重新校验成员与权限后换取目标租户 token |
| POST | `/api/v1/auth/password/change` | 已认证 | 修改本人密码，撤销其他会话 |
| POST | `/api/v1/auth/password/reset` | 租户管理员 | 管理员签发一次性重置令牌 |
| GET | `/api/v1/tenants/current` | `tenant:read` | 当前租户与配置 |
| PATCH | `/api/v1/tenants/current` | `tenant:update` | 修改名称与扩展配置 |
| GET | `/api/v1/tenants` | `platform:tenant:manage` | 平台管理员列出租户 |
| POST | `/api/v1/tenants` | `platform:tenant:manage` | 创建租户并初始化内置角色 |
| GET | `/api/v1/tenant-memberships` | `membership:read` | 租户成员列表 |
| POST | `/api/v1/tenant-memberships/invitations` | `membership:invite` | 邀请成员 |
| POST | `/api/v1/tenant-memberships/invitations/{token}/accept` | 公开 + 已登录 | 接受邀请 |
| PATCH | `/api/v1/tenant-memberships/{id}` | `membership:update` | 启停、调整租户角色 |
| GET | `/api/v1/organizations` | `organization:read` | 组织树 |
| POST | `/api/v1/organizations` | `organization:create` | 新建节点 |
| PATCH | `/api/v1/organizations/{id}` | `organization:update` | 改名、移动、停用 |
| GET | `/api/v1/projects` | `project:read` | 按成员范围过滤的项目列表 |
| POST | `/api/v1/projects` | `project:create` | 创建项目并生成租户内编号 |
| GET | `/api/v1/projects/{id}` | `project:read` + 项目成员 | 项目详情 |
| PATCH | `/api/v1/projects/{id}` | `project:update` + 项目角色 | 更新，带 version |
| GET | `/api/v1/projects/{id}/members` | `project_member:read` | 项目成员 |
| POST | `/api/v1/projects/{id}/members` | `project_member:manage` | 添加成员与项目角色 |
| PATCH | `/api/v1/projects/{id}/members/{mid}` | `project_member:manage` | 调整角色、退出 |
| GET | `/api/v1/roles` | `role:read` | 租户/项目角色及权限 |
| POST | `/api/v1/roles` | `role:create` | 自定义角色（禁止提升为内置管理员） |
| PUT | `/api/v1/roles/{id}/permissions` | `role:update` | 覆盖角色权限集合 |
| GET | `/api/v1/permissions` | `permission:read` | 权限目录 |
| GET | `/api/v1/audit-events` | `audit:read` | 审计查询（游标分页） |
| POST | `/api/v1/files` | `file:upload` | multipart 上传 |
| GET | `/api/v1/files/{id}` | `file:read` | 文件元数据 |
| GET | `/api/v1/files/{id}/content` | `file:read` + 项目授权 | 下载字节流 |
| DELETE | `/api/v1/files/{id}` | `file:delete` | 软删除 |
| GET | `/healthz` | 公开 | 进程存活 |
| GET | `/readyz` | 公开 | 数据库可用且迁移版本匹配 |
| GET | `/api/v1/version` | 公开 | 应用版本与迁移 revision |

## 6. 工作包与验收判据

### WP-01 仓库与工具链

- 文件：`backend/pyproject.toml`、`frontend/package.json`、`.editorconfig`、`.gitignore`、`.env.example`。
- 内容：固定依赖版本区间；`ruff`、`mypy`、`pytest`、`eslint`、`tsc` 配置；Python 3.13 与 Node 22 版本文件。
- 依赖：无。
- 验收：`pip install -e '.[dev]'` 与 `npm ci` 在干净环境成功；`ruff check`、`mypy app`、`tsc --noEmit` 可执行；无密钥入库。

### WP-02 应用骨架与可观测基础

- 文件：`app/main.py`、`core/config.py`、`core/logging.py`、`core/errors.py`、`core/request_context.py`、`api/health.py`。
- 内容：应用工厂、请求 ID 中间件、统一错误结构、JSON 日志、异常屏蔽堆栈、`/healthz`、`/readyz`、`/api/v1/version`。
- 依赖：WP-01、WP-03（readiness 查库）。
- 验收：未知异常返回 `INTERNAL_ERROR` 且不含堆栈；日志含 `request_id` 且不含密码与 token；readiness 在数据库不可用时返回 503。

### WP-03 数据库连接与租户上下文

- 文件：`db/engine.py`、`db/session.py`、`db/tenant_context.py`、`api/deps.py`。
- 内容：同步 engine、`sessionmaker`、`set_config` 绑定、checkin 复位、上下文缺失即拒绝。
- 依赖：WP-01。
- 验收：未绑定上下文访问租户表返回零行或拒绝；请求结束连接无残留设置；并发 50 请求无串租。

### WP-04 迁移、角色、RLS 与触发器

- 文件：`alembic/versions/0001..0007`、`deploy/postgres/init/00_roles.sql`、`scripts/verify_rls.sql`。
- 内容：全部表、索引、约束、四策略 RLS、`FORCE ROW LEVEL SECURITY`、`tenant_id` 不可变触发器、审计保护触发器、授权。
- 依赖：WP-03。
- 验收：fresh install `alembic upgrade head` 成功；`downgrade base` 再升级成功；`pg_policies` 每张租户表恰有 4 条策略；`app_runtime` 无法 UPDATE/DELETE 审计。

### WP-05 身份、密码、会话与登录限流

- 文件：`modules/identity/{models,schemas,service,router,passwords,tokens}.py`。
- 内容：Argon2id、JWT access、refresh 轮换与会话撤销、密码策略、失败计数与锁定、统一错误避免用户枚举。
- 依赖：WP-04。
- 验收：正确/错误密码路径可测；连续失败触发 429/锁定；登出后 refresh 失效；修改密码撤销其他会话。

### WP-06 租户与租户成员

- 文件：`modules/tenancy/*`、`modules/organization/models.py`（成员部分）。
- 内容：租户创建、配置、成员邀请/接受/停用、内置角色初始化。
- 依赖：WP-05。
- 验收：跨租户成员不可见；重复邀请幂等；停用成员立即失去访问；租户配置修改有审计。

### WP-07 角色、权限与鉴权依赖

- 文件：`modules/identity/rbac.py`、`modules/identity/router.py`（roles/permissions 子路由）。
- 内容：`resource:action` 权限目录、租户角色/项目角色、角色权限覆盖、`require_permission`。
- 依赖：WP-06。
- 验收：内置角色权限矩阵与 [RBAC](../security/RBAC.md) 一致；普通成员无法调用管理接口；权限变更即时生效。

### WP-08 组织树

- 文件：`modules/organization/{models,schemas,service,router}.py`。
- 内容：邻接表、移动子树、环路拒绝、停用节点不可挂新成员。
- 依赖：WP-07。
- 验收：跨租户父节点拒绝；形成环拒绝；移动后路径一致；树查询深度限制生效。

### WP-09 项目与租户内业务编号

- 文件：`modules/project/{models,schemas,service,router,numbering}.py`。
- 内容：项目 CRUD、`PRJ-YYYY-NNNN` 序列、乐观锁、软删除、成员范围过滤。
- 依赖：WP-08。
- 验收：同租户编号唯一、跨租户可重复；并发创建无重号；非成员列表不可见；version 冲突返回 409。

### WP-10 项目成员与项目角色

- 文件：`modules/project/models.py`、`modules/project/service.py`、`modules/project/router.py`。
- 内容：项目成员添加/退出/角色绑定；租户成员与项目成员双校验。
- 依赖：WP-09。
- 验收：非租户成员不能加入项目；项目角色只能绑定 `scope_type=project` 的角色；退出后历史保留且访问被拒。

### WP-11 审计

- 文件：`modules/audit/{models,schemas,service,router}.py`。
- 内容：事件分类、同事务写入、字段脱敏、查询权限与游标分页。
- 依赖：WP-10。
- 验收：关键写操作均有审计；审计写入失败时业务回滚；`app_runtime` 无 UPDATE/DELETE 权限；查询按租户隔离。

### WP-12 文件元数据与本地存储

- 文件：`modules/documents/{models,schemas,service,storage,router}.py`。
- 内容：上传、魔数校验、大小限制、SHA-256、服务端存储键、下载授权、软删除、路径规范化。
- 依赖：WP-11。
- 验收：`../` 路径被拒；伪造扩展名被拒；跨项目下载 404；删除后字节不可下载；悬挂元数据可清理。

### WP-13 迁移 seed 与幂等初始化

- 文件：`app/cli.py`、`backend/scripts/seed.py`、`scripts/seed.sh`。
- 内容：权限目录、内置角色模板、首个租户与管理员、演示项目（可选，默认关闭）。
- 依赖：WP-04、WP-07。
- 验收：连续执行两次无重复行；权限数量稳定；重复租户 code 返回明确冲突；seed 不使用硬编码明文密码。

### WP-14 前端壳应用

- 文件：`frontend/src/**`。
- 内容：登录、租户切换、项目列表/详情、成员、组织树、角色、审计、文件；统一 API 客户端、401 刷新、403 提示、queryKey 含 tenant。
- 依赖：WP-06、WP-09、WP-12。
- 验收：所有页面调用真实 API；无 mock 数据；刷新后会话可恢复；跨租户切换清空查询缓存；构建产物可静态部署。

### WP-15 CI 门禁

- 文件：`.github/workflows/backend.yml`、`frontend.yml`、`security.yml`、`release.yml`。
- 内容：lint/type/unit/integration/隔离/迁移/前端构建/依赖扫描；PostgreSQL 17 service；缓存；失败阻断。
- 依赖：WP-05、WP-04。
- 验收：故意引入跨租户泄漏时 CI 失败；迁移链断裂时 CI 失败；高危依赖时 CI 失败；工作流日志可归档。

### WP-16 部署、备份与演练

- 文件：`Dockerfile`、`compose.yaml`、`deploy/nginx/default.conf`、`scripts/backup.sh`、`scripts/restore.sh`、`scripts/dr_drill.sh`、`scripts/verify_restore.sql`、`scripts/apply_grants.sql`。
- 内容：多阶段构建、非 root、db/migrate/api/frontend、健康检查、备份加密与校验、恢复脚本、演练记录。
- 依赖：WP-13、WP-15。
- 验收：`docker compose up -d` 后 readiness 通过；备份可在新库恢复并通过校验 SQL；容器以非 root 运行；密钥不在镜像层。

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
cd backend && pytest -q tests/unit tests/api
cd backend && pytest -q tests/security tests/db

# 迁移双路径
cd backend && alembic upgrade head
cd backend && alembic downgrade base && alembic upgrade head

# RLS 静态校验
psql "$DATABASE_URL" -f scripts/verify_rls.sql

# 前端
cd frontend && npm ci && npm run lint && npm run typecheck && npm run build

# 交付
docker compose build
docker compose up -d db migrate api frontend
curl -fsS http://localhost:8080/healthz
curl -fsS http://localhost:8080/readyz

# 备份恢复
./scripts/backup.sh
./scripts/restore.sh /backup/<file>.dump.gpg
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
