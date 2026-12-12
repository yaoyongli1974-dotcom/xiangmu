# v0.1.0 实施基线
> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[版本计划](../roadmap/VERSION_PLAN.md)、[ADR 日志](../adr/ADR_LOG.md)、[模块边界](../architecture/MODULE_BOUNDARIES.md)、[ERD](../architecture/ERD.md)、[MVP 范围](../product/MVP_SCOPE.md)

## 1. 结论摘要

本文件记录 v0.1.0 开工前的基线 commit `1e23193` 的真实状态。基线结论：**该 commit 只有规划文档，没有任何应用代码、数据库迁移、测试、脚本或部署文件；v0.1.0 全部实现项在基线上均为"未实现"。**

时点说明：本轮为多车道并行实施。DOC 车道写文档期间，其他车道可能已在工作树生成 `backend/`、`frontend/`、`scripts/` 等未提交文件。那些文件不属于基线 commit，也不改变本文件的基线结论；核对基线与核对当前工作树必须分开，见第 3 节。

**2026-12-12 回填**：当前工作树已存在完整实现——`backend/`（含 `app/`、`alembic/`、`tests/`）、`frontend/`、`deploy/`、`scripts/`、`.github/workflows/`。后端 `cd backend && .venv/bin/python -m pytest -q` 为 **73 passed**；`ruff check` 通过；`mypy` 严格模式检查 **56 个文件**通过；迁移 head 为 `0007_session_rotation`；compose prod-like 栈已用当前代码重建并完成 E2E。实现状态按"工作树"记录在第 6、7 节，与基线 commit 的"未实现"结论并列，不混用。

| 类别 | 数量 | 判定 |
| --- | --- | --- |
| 已实现（基线 commit 中可运行、可验证的代码或数据对象） | 0 | 无 |
| 部分实现（有骨架但不可运行） | 0 | 无 |
| 仅有文档（规划、架构、产品、质量） | 42 篇 Markdown | 不属于实现 |
| 未实现（v0.1.0 范围内全部工程项） | 16 个工作包 | 待实施（以基线 commit 计） |

本基线不把"文档写了"当作"能力已实现"。任何"有界面但无持久化""有按钮但无服务端状态变更""有表结构但无 RLS"的实现，均按未实现处理，与 [MVP_SCOPE](../product/MVP_SCOPE.md) 第 3.1 节的四条一票否决一致。

## 2. 核对方法与命令

下列命令在仓库根目录 `/mnt/data/project/xiangmu` 执行。**基线事实以 commit `1e23193` 为准**；当前工作树可能被并行车道修改，不能用 `find` 的工作树结果反推基线。复核时先核对 baseline tree，再单独记录工作树差异。

```bash
# 1. Git 状态与基线
git rev-parse HEAD
git cat-file -t 1e23193
git log --oneline -5

# 2. 基线 commit 的文件构成（不受当前工作树影响）
git ls-tree -r --name-only 1e23193 | wc -l
git ls-tree -r --name-only 1e23193 | grep -v '^docs/' || true
git ls-tree -r --name-only 1e23193 | grep '^docs/' | wc -l

# 3. 基线 commit 是否存在应用代码与依赖清单
git ls-tree -r --name-only 1e23193 | grep -E '^(backend|frontend|scripts|deploy|\.github)/' || true
git ls-tree -r --name-only 1e23193 | grep -E '(pyproject\.toml|package\.json|compose\.yaml|Dockerfile|alembic\.ini)$' || true
git ls-tree -r --name-only 1e23193 | grep -E '\.(py|ts|tsx)$' || true

# 3.1 当前工作树差异（并行车道产物，单独记录）
git status --porcelain
find backend frontend scripts deploy .github -type f 2>/dev/null | wc -l

# 4. 运行环境
python3 --version
docker --version
docker compose version
docker ps --format '{{.Names}} {{.Image}} {{.Ports}}'

# 5. 临时 PostgreSQL 版本与状态
docker exec xm-pg psql -U postgres -tAc 'select version();'
docker inspect xm-pg --format '{{.Config.Image}} {{.State.Status}}'
```

## 3. 仓库事实

| 项目 | 观测值 | 说明 |
| --- | --- | --- |
| 工作目录（基线时） | `/mnt/data/project/xiangmu` | 非空，仅含 `docs/` 与 `.git/` |
| Git 仓库 | 是，本轮之前已执行 `git init` | 分支 `main`；基线时工作树干净 |
| 基线 commit | `1e23193b90e6bab6bcae26bfe3deaa77981d7b0a` | 提交信息 `docs: BCP-STRATEGY-001 strategic baseline (pre-v0.1.0)` |
| Git 历史 | 1 个提交 | 无代码提交、无 tag、无远程记录 |
| 文档 | 42 篇 Markdown | 覆盖产品、架构、ADR、路线图、质量 |
| 应用代码（基线 commit） | 0 个 `.py`、0 个 `.ts`/`.tsx` | `backend/`、`frontend/` 在基线 commit 中不存在 |
| 依赖清单（基线 commit） | 无 `pyproject.toml`、无 `package.json` | 无锁文件 |
| 数据库迁移（基线 commit） | 无 `alembic.ini`、无 `backend/alembic/` | 无 revision |
| 容器与部署（基线 commit） | 无 `Dockerfile`、无 `compose.yaml` | 无 `deploy/`、无 `.github/workflows/` |
| 测试（基线 commit） | 无测试目录与测试文件 | 无覆盖率产物 |
| 脚本（基线 commit） | 无 `scripts/` | 无备份、恢复、演练脚本 |
| 代码行数（基线 commit） | 0 | 以 `git ls-tree` 结果为准 |
| 当前工作树（2026-12-12 回填） | `backend/`、`frontend/`、`deploy/`、`scripts/`、`.github/workflows/`；发布 commit 为 `ad1dd54`（文档基线仍为 `1e23193`） | 见第 6 节；不属于基线 commit |
| 当前测试（工作树） | 73 passed（unit/security/integration/db/acceptance 分组；security 组含 5 个 tenant-switch 测试） | `cd backend && .venv/bin/python -m pytest -q` |
| 当前静态检查（工作树） | ruff clean；`mypy` strict clean（56 files） | `ruff check`、`mypy` |
| 当前 compose（工作树） | 4 服务健康；`/healthz`、`/readyz`、`/api/v1/version` 200；`/api/v1/healthz` 为 404 | `docker compose -p xme2e up -d --build` |

基线 commit 的树只有 42 篇文档；工作树体量会随并行车道产物增加，不能用工作树大小判断基线。并行产物与本文规范的差异见[发布报告](../release/V010_RELEASE_REPORT.md) 6.3，本文件不据此修改基线结论。

## 4. 环境事实

| 组件 | 版本/状态 | 观测命令 | 备注 |
| --- | --- | --- | --- |
| Python | 3.13.5 | `python3 --version` | 本轮固定为 3.13，不再使用 ADR-002 的 3.12 |
| Docker | 29.10.1（build c48360f） | `docker --version` | 可运行 |
| Docker Compose | v5.8.0 | `docker compose version` | 插件形态 |
| PostgreSQL | 17.12（Debian 17.12-1.pgdg13+1） | `docker exec xm-pg psql ... select version()` | 临时容器 `xm-pg`，镜像 `postgres:17`，状态 running |
| PostgreSQL 端口 | 宿主 `55432` → 容器 `5432` | `docker ps` | 仅供开发与演练，不得视为生产配置 |
| 前端运行时 | 未安装/未锁定 | 无 `package.json` | 本轮固定 Node 22 LTS、React 19、Vite、Ant Design 5 |
| CI | 未配置 | 无 `.github/` | 本轮需新建工作流 |

> 环境说明：本机没有 Redis、Celery、S3 服务。v0.1.0 明确不引入异步任务与对象存储，文件使用本地存储适配器，会话与登录限流使用 PostgreSQL。该取舍见第 8 节技术债与差异表。

## 5. 已有能力（仅文档层面）

以下文档已经存在且构成本轮设计的约束，但**不构成可执行能力**。

| 能力域 | 已有文档 | 可用结论 | 实现状态 |
| --- | --- | --- | --- |
| 版本范围 | [VERSION_PLAN](../roadmap/VERSION_PLAN.md) | v0.1 = 租户/组织/认证/项目/成员/权限，退出条件为隔离与权限负面用例全绿 | 未实现 |
| 架构决策 | [ADR_LOG](../adr/ADR_LOG.md) | ADR-001 模块化单体、ADR-004 RLS 双防线、ADR-005 UUIDv4、ADR-007 软删除与 append-only 审计、ADR-009 乐观锁 | 未实现 |
| 模块边界 | [MODULE_BOUNDARIES](../architecture/MODULE_BOUNDARIES.md) | 21 模块，禁止跨模块写表 | 未实现 |
| 数据所有权 | [DATA_OWNERSHIP](../architecture/DATA_OWNERSHIP.md) | identity/tenancy/organization/project/audit 的写权归属 | 未实现 |
| 租户与授权 | [TENANCY_AND_AUTHORIZATION](../architecture/TENANCY_AND_AUTHORIZATION.md) | 双重防线、默认拒绝、缺失上下文即拒绝 | 未实现 |
| 数据模型 | [ERD](../architecture/ERD.md) | 租户、用户、成员、角色、权限、项目、项目成员、审计、文件对象 | 未实现 |
| API 约定 | [API_CONVENTIONS](../architecture/API_CONVENTIONS.md) | `/api/v1`、统一错误结构、JWT、分页、幂等、追踪 | 未实现 |
| 产品范围 | [MVP_SCOPE](../product/MVP_SCOPE.md) | 19 项 P0；v0.1 覆盖认证、租户、组织成员、项目、权限、审计 | 未实现 |
| 质量门禁 | [QUALITY_GATE](../quality/QUALITY_GATE.md) | 九道门禁；设计/测试/安全/数据/发布门禁为阻断项 | 未实现 |
| 测试策略 | [TEST_STRATEGY](../quality/TEST_STRATEGY.md) | 14 类测试；租户隔离与权限负面用例强制 | 未实现 |
| 生产就绪 | [PRODUCTION_READINESS](../quality/PRODUCTION_READINESS.md) | 上线前检查框架 | 未实现 |

## 6. 当前工作树实现状态（2026-12-12 回填）

以下描述的是**工作树**，不是基线 commit `1e23193`。基线 commit 仍为"无实现"。

| 类别 | 当前工作树观测 | 证据 |
| --- | --- | --- |
| 后端代码 | `backend/`，含 `app/`、`alembic/versions/`、`tests/` | `find backend -path '*/.venv' -prune -o -type f -print` |
| 前端代码 | `frontend/`，`npm run lint`、`npm test -- --run`（5 文件/11 测试）、`npm run build` 均通过 | `cd frontend && npm run ...` |
| 数据库迁移 | 7 个 revision，head `0007_session_rotation` | `backend/alembic/versions/` |
| 测试 | 73 passed | `cd backend && .venv/bin/python -m pytest -q` |
| 静态检查 | ruff clean；`mypy` strict clean（56 files） | `ruff check`、`mypy` |
| 部署 | `Dockerfile`、`compose.yaml`、`deploy/`；compose 栈已用当前代码重建并验证 | `docker compose -p xme2e up -d --build` |
| CI | `.github/workflows/ci.yml`、`release.yml`、`security.yml`；仓库无远程，GitHub Actions 从未实跑 | 工作流文件 |
| 脚本 | `scripts/backup`、`scripts/restore`、`scripts/dr_drill.sh`、`scripts/healthcheck.sh` 等 | `scripts/` |
| 灾备演练 | 已真实执行多次，最新 `DRILL_RESULT=pass`，`total_ms=8523`，9 项检查通过 | `artifacts/dr_drill-20261212T155546Z.json` |

E2E 事实（`docker compose -p xme2e`，镜像由当前代码重建，nginx `:8080`）：`GET /healthz` 200 `{"status":"ok"}`；`GET /readyz` 200 `{"status":"ready"}`；`GET /api/v1/version` 200 `{"name":"Xiangmu Backend","version":"0.1.0","api":"/api/v1"}`。健康探针不在 `/api/v1` 下，`GET /api/v1/healthz` 返回 404 `not_found`。

演示账号说明：compose 全新 volume 默认未执行 `SEED_DEMO`，`admin@example.com`/`Demo12345` 登录返回 `invalid_credentials`。需要演示账号时必须显式启用 `SEED_DEMO` seed，或先注册新租户；不得把演示账号当作 compose 默认可用。

不存在可称为"半成品"的验收项：已实现的能力有测试或现场证据；未执行/未验证项在[验收矩阵](./V010_ACCEPTANCE_MATRIX.md)中单独标注，不按"部分完成"计入通过。

## 7. 未实现能力（v0.1.0 范围）

### 7.1 后端与数据

| 编号 | 能力 | 基线状态 | 工作树状态（2026-12-12） | 目标产物 |
| --- | --- | --- | --- | --- |
| U-01 | 应用骨架、配置、日志、请求追踪、统一错误 | 未实现 | 已实现 | `backend/app/main.py`、`core/*` |
| U-02 | 数据库引擎、会话、租户上下文、连接池复位 | 未实现 | 已实现 | `backend/app/core/db.py` |
| U-03 | Alembic 迁移链、角色初始化、RLS、触发器、授权 | 未实现 | 已实现（0001–0007） | `backend/alembic/versions/*`、`deploy/postgres/init/00_roles.sh` |
| U-04 | 认证、密码、会话、刷新、登出、登录限流 | 未实现 | 已实现（刷新轮换 + HttpOnly Cookie + 复用检测；限流仍为进程内） | `backend/app/modules/identity/*` |
| U-05 | 租户生命周期与租户配置 | 未实现 | 已实现 | `backend/app/modules/tenancy/*` |
| U-06 | 租户成员、邀请、租户角色绑定 | 未实现 | 已实现 | `backend/app/modules/identity/*` |
| U-07 | 组织树 | 未实现 | 已实现 | `organization` 模块 |
| U-08 | 项目、项目编号（`code`，客户端指定；业务序列未在 v0.1.0 实现）、项目成员与项目角色 | 未实现 | 已实现 | `backend/app/modules/project/*` |
| U-09 | 权限目录、角色、角色权限、服务端鉴权依赖 | 未实现 | 已实现（22 权限、5 内置角色） | `backend/app/modules/tenancy/catalog.py` |
| U-10 | append-only 审计写入与查询 | 未实现 | 已实现 | `backend/app/modules/audit/*` |
| U-11 | 文件元数据、本地存储适配器、安全上传下载 | 未实现 | 已实现 | `backend/app/modules/documents/*` |
| U-12 | 迁移后幂等 seed（权限目录、内置角色、首个租户） | 未实现 | 已实现（0006 + 应用 provisioning） | `python -m app.db.seed`、`backend/app/modules/tenancy/*` |

### 7.2 前端与交付

| 编号 | 能力 | 基线状态 | 工作树状态（2026-12-12） | 目标产物 |
| --- | --- | --- | --- | --- |
| U-13 | 前端壳应用、登录、租户切换、项目/成员/组织/角色/审计/文件页面 | 未实现 | 已实现（lint/test/build 通过） | `frontend/src/*` |
| U-14 | 健康与就绪探针、版本端点 | 未实现 | 已实现（`/healthz`、`/readyz`、`/api/v1/version`） | `backend/app/main.py` |
| U-15 | CI 门禁（lint、类型、单测、迁移、隔离、前端构建、依赖扫描） | 未实现 | 工作流已编写，GitHub Actions 未实跑 | `.github/workflows/*.yml` |
| U-16 | Dockerfile、compose、Nginx 同源部署 | 未实现 | 已实现（compose 栈已验证） | `Dockerfile`、`compose.yaml`、`deploy/nginx/*` |
| U-17 | 备份、恢复、灾备演练脚本与报告 | 未实现 | 已实现（演练 pass） | `scripts/backup`、`scripts/restore`、[演练报告](../operations/V010_DR_DRILL_REPORT.md) |

## 8. 时点决策与既有文档差异

本轮技术决策已固定，不再变更。以下差异必须在实现与评审中显式承认，禁止"两份文档各自表述"。

| 编号 | 既有文档表述 | 本轮固定决策 | 处理方式 |
| --- | --- | --- | --- |
| DEV-01 | ADR-002：Python 3.12 | Python 3.13 | 以本轮决策为准；建议后续新增 ADR 记录升级 |
| DEV-02 | ADR-003：React 18 | React 19 + React Router 7 + TanStack Query 5 | 以本轮决策为准；前端按 19 实现 |
| DEV-03 | 部署架构：PostgreSQL 16 | PostgreSQL 17 | 以本轮决策为准；镜像 `postgres:17` |
| DEV-04 | ERD：`USER.tenant_id`，用户属于单一租户 | User 为全局身份，可跨租户；由 `tenant_memberships` 建立租户归属 | 以本轮决策为准；`users` 不含 `tenant_id`，ERD 需后续校准 |
| DEV-05 | ERD：`MEMBERSHIP` 直接绑定 `org_id` 与单一 `role_id` | 租户成员与组织成员分离；角色经 `membership_roles` 多对多绑定，并区分租户角色/项目角色 | 以本轮决策为准；租户成员不强制挂组织节点 |
| DEV-06 | VERSION_PLAN：v0.1 含 Outbox 骨架 | Outbox 与 Celery 不列入 v0.1.0 范围 | 本轮不做；在发布报告中列为已知缺口与 v0.2 前置 |
| DEV-07 | 部署架构：Redis 7 用于缓存与 Celery | v0.1.0 不引入 Redis | 会话存 PostgreSQL；限流计数存 PostgreSQL；缓存不启用 |
| DEV-08 | ADR-011：S3 兼容对象存储 | v0.1.0 仅实现本地存储适配器，保留 `FileStore` 接口 | 接口抽象保留，S3 适配器后续实现 |
| DEV-09 | 租户上下文变量名 `app.current_tenant` | 固定 `app.tenant_id` 与 `app.user_id` | 以本轮决策为准；旧文档示例不直接复制 |
| DEV-10 | 既有文档以泛称指代数据库角色 | `migration_owner`、`app_runtime`、`backup_operator`、`restore_operator` | 以本轮决策为准 |

> 上述差异不是"文档错误"，而是本轮实现范围与既有战略文档的时点差。发布前必须由架构负责人在 ADR 中确认 DEV-01 至 DEV-05，避免后续版本继续漂移。

## 9. 基线对象

| 对象 | 值 | 用途 |
| --- | --- | --- |
| 基线 commit | `1e23193b90e6bab6bcae26bfe3deaa77981d7b0a` | 代码提交的父基线；发布报告必须引用 |
| 基线分支 | `main` | 本轮不新建长期分支 |
| 发布候选 commit | `ad1dd54` | 当前 `main` 最新提交；未打 tag |
| 基线 tag | 无 | 截至 2026-12-12 未创建 `v0.1.0` tag |
| 基线文档数 | 42 | 以 `find docs -name '*.md' | wc -l` 为准 |
| 基线代码数 | 0 | 以 `find` 结果为准 |
| 契约版本 | `/api/v1` | 本轮不引入 v2 |
| 迁移起点 | 空 | 首个 revision 为 `0001_extensions_and_roles`；当前 head `0007_session_rotation` |

## 10. 风险登记（v0.1.0 专项）

| 编号 | 风险 | 可能性 | 影响 | 缓解 | 责任 |
| --- | --- | --- | --- | --- | --- |
| R-01 | RLS 策略遗漏或未 FORCE，导致跨租户读 | 中 | 极高 | 每表单条 FOR ALL 隔离策略 + `pg_policies` 校验测试 + 双租户直连测试 | 后端/数据库 |
| R-02 | 连接池复用残留租户上下文 | 中 | 极高 | 事务级 `set_config(..., true)` + checkin 回滚与 `RESET ALL` + 并发测试 | 后端 |
| R-03 | User 全局化与既有 ERD 冲突，评审未收敛 | 高 | 中 | 基线 DEV-04 显式记录；本轮按全局 User 实现；补 ADR | 架构 |
| R-04 | 登录限流依赖数据库，成为写热点 | 中 | 中 | 短事务、按 `(email, ip)` 聚合、索引与清理任务；压测确认 | 后端 |
| R-05 | 文件本地存储路径穿越或 MIME 伪造 | 中 | 高 | 服务端生成存储键、路径规范化、魔数校验、大小限制、下载授权 | 后端/安全 |
| R-06 | 审计表被应用角色更新或删除 | 低 | 极高 | 仅授予 INSERT/SELECT、拒绝策略、触发器、CI 直连验证 | 数据库/安全 |
| R-07 | 备份不完整（RLS 导致 pg_dump 漏行） | 中 | 极高 | 备份角色使用受控 BYPASSRLS，备份后行数与校验和比对 | 运维 |
| R-08 | 迁移不可回滚或 downgrade 丢数据 | 中 | 高 | 每个 revision 成对实现；破坏性变更显式拒绝；双路径 CI | 数据库 |
| R-09 | 前端仍为 mock，验收被判不合格 | 中 | 高 | 前端只调用真实 API；CI 禁止 mock 开关进入构建 | 前端 |
| R-10 | 私有化部署密钥误入镜像或仓库 | 中 | 极高 | `.dockerignore`、secret 扫描、运行时注入、镜像非 root | 运维/安全 |
| R-11 | refresh token 存于浏览器 `sessionStorage`，非 HttpOnly Cookie | 中 | 高 | 已改为 HttpOnly/Secure/SameSite=Strict Cookie；access token 仅存内存（已关闭） | 安全/前端 |
| R-12 | 登录限流为进程内内存计数，多 worker 失效 | 中 | 中 | 引入 Redis 或共享存储；P1-02 backlog，未关闭 | 后端 |
| R-13 | refresh token 未轮换，登出撤销共享 jti | 中 | 中 | 已实现每次刷新轮换、复用检测与家族撤销（已关闭） | 后端/安全 |

## 11. 基线复核清单

发布前由非实现者逐项复核，全部通过才可将基线转为"已确认"。

- [ ] `git rev-parse HEAD` 与本文第 9 节一致，或差异有变更记录。
- [ ] 基线时工作树干净；当前工作树差异已单独记录，不混入基线结论。
- [ ] 基线 commit 中无 `backend/`、`frontend/`、`scripts/`、`deploy/`、`.github/` 文件（以 `git ls-tree -r 1e23193` 为准）。
- [ ] 42 篇文档中，本文件引用的 12 篇权威文档均存在且链接可解析。
- [ ] `python3 --version` 为 3.13.x；PostgreSQL 为 17.x。
- [ ] 无任何测试报告声称"通过"但缺少命令、时间戳、环境与原始输出。
- [ ] DEV-01 至 DEV-10 已由架构负责人确认或转入 ADR。

## 12. 变更控制

1. 本基线只描述事实，不描述计划；计划见 [V010_IMPLEMENTATION_PLAN](./V010_IMPLEMENTATION_PLAN.md)。
2. 基线 commit 变更（rebase、force push、重建仓库）必须在本文件追加"基线变更记录"，写明旧值、新值、原因、审批人。
3. 技术决策变更必须走 ADR；不得直接修改本文件第 8 节来"追认"既成事实。
4. 验收状态只由 [V010_ACCEPTANCE_MATRIX](./V010_ACCEPTANCE_MATRIX.md) 维护；本文件不记录"通过/失败"。


## 13. 覆盖率与性能基线（2026-12-12 实测）

### 13.1 覆盖率

`cd backend && .venv/bin/python -m pytest --cov=app --cov-report=term -q`

- 结果：**73 passed**，TOTAL 语句覆盖率 **90%**（2150 statements / 209 missed，9.04s）。
- 说明：覆盖率为语句口径，未纳入分支覆盖；`rate_limit.py`、部分错误分支为主要缺口。前端未统计覆盖率。

### 13.2 性能基线（单机 compose，非生产容量结论）

`bash scripts/perf/baseline.sh`（python3 线程压测，8 并发，10 秒/端点，真实 PostgreSQL 17）

| 端点 | 请求数 | 错误率 | P50 | P95 | P99 |
| --- | --- | --- | --- | --- | --- |
| GET /auth/me | 634 | 0 | 28.15 ms | 62.69 ms | 84.06 ms |
| GET /projects | 571 | 0 | 31.86 ms | 67.42 ms | 95.92 ms |
| GET /auth/memberships | 568 | 0 | 31.82 ms | 68.45 ms | 95.05 ms |
| GET /audit | 549 | 0 | 33.77 ms | 72.06 ms | 102.38 ms |

- 环境：Docker Desktop 本机、单 API worker、单 Postgres 容器、数据量为空的性能库（1 租户 0 项目）；**不得作为生产容量结论**。
- 报告：`artifacts/perf-20261212T161051Z.json`（已被 .gitignore 排除）。
- 待验证：多 worker、万级项目、并发 50/100、慢查询与连接池饱和度。

### 13.3 浏览器层

前端 SPA 经 nginx 验证：`/` 200、`/login` 200、`/projects/abc` 回退 200、指纹 JS 资源 200 且带安全头；未执行 Playwright 真实浏览器 E2E（P2 开放）。

## 更新记录

- 2026-12-12: 回填 73 passed、mypy 56 files、迁移 head 0007、compose E2E 健康路径与 SEED_DEMO 说明；关闭 R-11/R-13，保留 P1-02。
