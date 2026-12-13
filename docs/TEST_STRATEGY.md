# 测试策略 (TEST_STRATEGY) — v0.2.0

> 本文档与实现一致。基线测试策略见 `docs/testing/`（含 PLAYWRIGHT_E2E.md）。
> v0.2.0 在 v0.1.0（91 测试）之上新增功能、安全、约束、审计与前端/E2E 覆盖。

---

## 一、分层与数量

| 层 | 范围 | 数量 |
|----|------|------|
| 后端单元 | 状态机 truth-table、RBAC、租户上下文 | 若干 |
| 后端集成 | API 流、任务流、问题流、项目协作、审计 | 若干 |
| 后端安全 | 跨租户攻击、RLS 隔离/写策略/缺失上下文/连接池 | 若干 |
| 后端 DB | 约束、并发、事务回滚、迁移升级/全新安装/RLS 迁移 | 若干 |
| 前端 | 页面渲染、表单校验、API 错误、权限显示、项目/任务/问题流 | 11+ |
| E2E | 核心业务闭环（Playwright，真实 compose 栈） | 13 |

**当前后端总计 145 个测试通过**（91 基线 + 54 新增），前端 21 项通过，E2E 13 项通过。

---

## 二、后端测试目录

- `tests/unit/`：状态机（`test_v020_state_machines.py`）、RBAC、租户上下文。
- `tests/integration/`：`test_task_flow.py`、`test_issue_flow.py`、`test_v020_project_collab.py`、
  `test_v020_audit.py`、既有项目/审计/文件/租户切换等。
- `tests/security/`：`test_v020_cross_tenant.py`（10 类攻击）、既有 authz_idor、RLS 系列。
- `tests/db/`：`test_v020_constraints.py`（约束/并发/事务/审计敏感扫描）、
  `test_migration_*.py`、`test_rls_migrations.py`。
- `tests/acceptance/`：验收冒烟。

**运行**：`cd backend && .venv/bin/pytest -q -p no:cacheprovider`
（真实 PG `xiangmu_test`@55432 + Redis@56379，非 mock）。

---

## 三、关键测试保证

### 状态机（纯单元）
`PROJECT/TASK/ISSUE_TRANSITIONS` 与 `can_transition()` 精确真值表；终态不可转、无自环、合法边集合全等。

### 约束与并发（真实 DB）
- `progress` 越界、`completed`+progress≠100、任务依赖自环 → DB IntegrityError。
- 业务写 + 审计写单 commit（审计计数=1）。
- 失败迁移不留部分历史。
- 并发迁移：先者成功后者 `422`，状态保持一致。

### 跨租户攻击
见 `docs/MULTI_TENANCY_SECURITY.md` 第五节攻击矩阵（10 类，全部覆盖）。

### 审计敏感扫描
`audit_events.metadata::text` 不含 password/token/cookie。

### 迁移
- 全新安装 HEAD=0008、权限计数 34、19 张 RLS 保护表。
- 0007→0008 升级、downgrade round-trip（真实 PG）。

---

## 四、前端测试（Vitest）

`src/test/`：dashboard、organization-members、project-detail、projects-empty、login、route-guard、
api-client、contract-normalize。使用 `renderWithProviders`（ConfigProvider zhCN + AntD + QueryClient + AuthContext + MemoryRouter）。
**运行**：`cd frontend && npm run test`。

---

## 五、E2E（Playwright）

- `e2e/specs/core-workflow.spec.ts`：完整业务闭环（登录→建项目→加成员→设负责人→里程碑→任务→进度→
  问题→整改→关闭→完成→归档→审计→跨租户拒绝→未授权拒绝），驱动真实 UI + HTTP 隔离校验。
- 既有 audit/auth/project-workflow/session-security/tenant-isolation。
- 栈：nginx:8080 + FastAPI + PG17 + Redis（`scripts/e2e/run.sh`）。

---

## 六、质量门禁

pytest、覆盖率、ruff、mypy(strict)、前端 lint/typecheck/build、Playwright E2E、
Alembic upgrade/downgrade、Docker Compose 全栈、Trivy、Gitleaks、依赖扫描、SBOM。
（门禁命令见 CI：`ci.yml`；详情见 `docs/quality/QUALITY_GATE.md`。）
