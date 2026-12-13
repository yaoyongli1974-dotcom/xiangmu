# v0.4.0 Baseline Review

审查日期：2026-12-14
执行分支：`feature/v0.4.0-construction-quality-loop`（从 `main` @ `a112e7d` 切出）
基线版本：`v0.3.1`

> 路径说明：任务书要求 `docs/reviews/v0.4.0/`。项目既有发布验收文档位于
> `docs/release/`，架构/领域文档位于 `docs/` 根目录。本目录为按任务书要求新增，
> 不与既有规范冲突，仅追加。特此说明偏差。

## 1. 远程与分支状态

| 项 | 值 |
| --- | --- |
| 远程 | `https://github.com/yaoyongli1974-dotcom/xiangmu.git` (origin) |
| 默认分支 | `main` |
| `main` HEAD | `a112e7d` (Merge PR #10 docs/v031-acceptance-evidence) |
| 工作区 | 干净，与 `origin/main` 同步（0 ahead / 0 behind） |
| `v0.3.1` Tag 对应提交 | `a799ff1` (Merge PR #9 fix/v0.3.1-integrity-hardening) |
| `main` HEAD 与 Tag 的关系 | HEAD = Tag 之上的一次 docs-only 合并（PR #10，无代码变更） |

`git fetch origin --tags` 未拉取到新对象；v0.3.1 为最新正式发布。

CI 证据（v0.3.1）：仓库 CI 工作流见 `.github/workflows/ci.yml`；最近三次 main 提交
`a112e7d` / `850fc70` / `a799ff1` 均已合并，`docs/release/` 下记录了 v0.3.1 PASS 证据。

## 2. 版本一致性现状

| 位置 | 当前值 | 目标 |
| --- | --- | --- |
| `VERSION` | `0.3.1` | `0.4.0` |
| `backend/pyproject.toml` | `0.3.1` | `0.4.0` |
| `backend/app/main.py` FastAPI `version=` | `0.3.0` ⚠️ 已滞后 | `0.4.0` |
| `frontend/package.json` | `0.3.1` | `0.4.0` |
| `frontend/src/components/AppShell.tsx` 页脚 `v0.3.0` ⚠️ 已滞后 | `v0.3.0` | `v0.4.0` |
| `e2e/package.json` | `0.1.0`（不在 `check_version_consistency.sh` 校验范围） | 保持 |

`scripts/check_version_consistency.sh` 断言 `VERSION == pyproject == frontend package.json == --tag vX.Y.Z`。
`main.py` 与 `AppShell` 的滞后字符串不在脚本内，但属「残留旧版本标识」，发布前必须修正。

## 3. 本地基线测试

命令：

```
cd backend
TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 \
  .venv/bin/python -m pytest -q tests
```

结果：**196 passed，全部通过（30.79s）**。基线为零历史失败。本地依赖
`xm-pg`(:55432) 与 `xm-redis-test`(:56379) 容器可用。

由此确立：v0.4.0 全量回归中出现的任何新失败均归因于本次改动，不允许以「历史失败」为由豁免。

## 4. 技术栈

- 后端：Python + FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL（RLS）。Pydantic v2。
- 前端：React 19 + antd 5.29 + @tanstack/react-query 5 + react-router 7 + Vite + vitest。
- E2E：Playwright（`e2e/`，当前 `e2e/specs` 目录在检出中为空，仅有配置与 fixtures）。
- 质量门禁：ruff、mypy --strict、pytest 分区（unit/integration/security/db/acceptance）、CI（ci.yml）、安全扫描（security.yml，gitleaks + trivy）、发布（release.yml）。

## 5. 模块边界（backend/app/modules）

| 模块 | 职责 | v0.4.0 处置 |
| --- | --- | --- |
| identity | 用户、会话、令牌轮换 | 复用 |
| tenancy | 租户、权限目录、内置角色、租户上下文 | 复用 + 追加权限 |
| organization | 组织树、企业成员、岗位 | 复用（负责人有效性校验来源） |
| project | 项目、里程碑、成员、参与者、生命周期历史 | 复用 |
| tasks | 项目任务、分配、依赖、状态历史 | **增量扩展** |
| issues | 问题/风险、评论、状态历史 | **增量扩展为质量闭环** |
| engineering | 工程系统树 | 复用（system 关联） |
| equipment | 设备、点位、绑定、施工记录、工程状态历史 | **增量扩展 construction_records** |
| documents | 文件对象、本地存储、MIME/大小校验 | 复用 + 新增业务附件关联 |
| audit | 审计写入、diff | 复用 |
| workbench | 租户级工作台统计 | 复用 + 新增项目级统计 |

## 6. 数据完整性与安全基线（已具备，v0.4.0 必须延续）

- 所有租户表：`tenant_id` FK + 索引、`UNIQUE(id, tenant_id)`。
- 跨对象关联采用复合外键：`(project_id, tenant_id) -> projects(id, tenant_id)`；
  迁移 0010 进一步将 `equipment/system`、`location_points/system`、
  `construction_records/{point,equipment,task}` 升级为 `(id, project_id, tenant_id)` 复合外键，
  使「同租户不同项目」在数据库层不可写。
- 所有租户表：`ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` + tenant isolation policy
  + tenant-immutable trigger + grant 给 `app_runtime`（NOBYPASSRLS）。
- 状态写入模式：`SELECT ... FOR UPDATE` 行锁 → `_apply_transition` → 状态历史 + 审计，同一事务提交。
- 迁移前数据检查：迁移体在 ALTER 前执行只读扫描，发现跨项目/孤儿关联时抛错中止（不猜、不改数据）。
- Alembic head：`0010_v031_integrity_hardening`。v0.4.0 新迁移为 `0011_*`，`down_revision="0010_v031_integrity_hardening"`。

## 7. 现有 API 面（v0.4.0 基线）

- 任务：`GET/POST /projects/{pid}/tasks`、`GET/PATCH /tasks/{id}`、`POST /tasks/{id}/transitions`、
  `POST /tasks/{id}/assignments`、`GET /tasks/{id}/history`。
- 问题：`GET/POST /projects/{pid}/issues`、`GET/PATCH /issues/{id}`、`POST /issues/{id}/transitions`、
  `POST /issues/{id}/comments`、`GET /issues/{id}/history`。
- 施工记录（设备模块）：`GET/POST /projects/{pid}/construction-records`、`PATCH /construction-records/{id}`、
  `POST /construction-records/{id}/transitions`。
- 文档：`/documents` 上传/列表/下载/删除。
- 工作台：`GET /workbench/summary`（仅租户级）。

## 8. 风险清单（Phase 0 识别）

| ID | 风险 | 级别 | 缓解 |
| --- | --- | --- | --- |
| R1 | `construction_records` 已在用（install-log 语义），扩展需保持历史行可读 | P1 | 仅新增 nullable 列 + 放宽 status CHECK 加入新枚举值，旧值保留 |
| R2 | `ProjectIssue` 生命周期扩展可能破坏既有 API/测试语义 | P1 | 保留旧状态与旧转换作为兼容子集；新增状态仅在质量闭环下可达 |
| R3 | 缺少通用业务附件关联表 | P1 | 新增 `entity_attachments`，复合外键 + RLS，复用 `file_objects` |
| R4 | 项目级统计缺失，易出现前端硬编码 | P1 | 新增后端真实 SQL 统计端点，按 tenant+project+授权过滤 |
| R5 | 并发验收/复检竞争 | P1 | 行锁 `FOR UPDATE` + 状态机校验，冲突返回 409 |
| R6 | 版本残留字符串（main.py / AppShell） | P2 | 发布前修正并入发布检查 |
| R7 | E2E specs 目录为空，前端闭环缺 E2E 证据 | P2 | 以 vitest 前端测试为主证据，记录 E2E 现状偏差 |
| R8 | 新增权限需对既有租户生效 | P1 | 同时写入 catalog.py 与迁移，幂等 seed |

## 9. 结论

基线稳定、测试全绿、数据完整性/RLS 体系成熟。v0.4.0 应**增量扩展**既有 tasks/issues/
construction_records 模块，复用租户上下文、审计、错误码、状态历史与复合外键/RLS 范式，
不新建并行的第二套实现。允许开始 Phase 1。
