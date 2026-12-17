# v0.9.0 Phase 0 — 代码基线核验报告（BASELINE_REVIEW）

- 核验日期：2026-12-16
- 任务书指定审查基线 SHA：`edd4610b4a6cf4a971c88b827a87fb2ac10bb6ca`
- 实际本地 HEAD：`edd4610b4a6cf4a971c88b827a87fb2ac10bb6ca`
- 远程 `origin/main`：`edd4610b4a6cf4a971c88b827a87fb2ac10bb6ca`（`git ls-remote origin main` 实时核验一致）
- 本地工作树：干净（`git status --porcelain` 空）
- `VERSION`：`0.8.0`；`backend/pyproject.toml`：`0.8.0`；`frontend/package.json`：`0.8.0`；`backend/app/main.py` FastAPI version：`0.8.0`
- Alembic HEAD：`0016_v080_document_lifecycle`（实时 `alembic heads` 核验）
- 基线后端测试：`cd backend && .venv/bin/python -m pytest -q tests` → **335 passed in 61.98s**（真实 PostgreSQL 17 + Redis 测试容器）

## 1. Git Tag / Release 核验

| 对象 | 实际值 |
| --- | --- |
| `v0.8.0` Tag 对象类型 | annotated tag |
| `v0.8.0` Tag 对象 SHA | `4d4fb3a5f715b24f2c89a3d4dd5478c2b26419c6` |
| `v0.8.0^{}`（Tag 实际指向提交） | `edd4610b4a6cf4a971c88b827a87fb2ac10bb6ca`（= 基线 main） |
| GitHub Release | https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.8.0 |
| Release `tagName` / `targetCommitish` | `v0.8.0` / `main` |
| Release `publishedAt` | 2026-12-16T08:23:08Z |

结论与文档偏差：

1. `docs/releases/v0.8.0/REVIEW_REPORT.md` 记录“Tag v0.8.0 → cf254b48…”，与 Git 实际不符；实际 Tag 指向基线 main `edd4610`（Tag 对象 `4d4fb3a5`）。
2. `docs/RELEASE_NOTES_v0.8.0.md` 记录终点 `66d943c`，早于实际 main `edd4610`（其后又合并了 PR #32 发布说明文档）。
3. 任务书指定的审查基线 `edd4610` 与远程 main、Tag 指向一致；不存在基线之后新增但未纳入的代码提交。
4. 本轮不修改历史 Tag/Release，仅在 v0.8.1 阶段修正文档记录并在本报告如实登记。

## 2. 代码结构盘点（以真实目录为准）

后端 `backend/app/modules/` 现有模块：
`identity`, `tenancy`, `organization`, `project`（非 `projects`）, `audit`, `documents`,
`attachments`, `gc`, `workbench`, `tasks`, `issues`, `engineering`, `equipment`,
`commissioning`, `quantity`, `wbs`。
**尚未存在** `contracts` / `cost` 模块及对应 ORM 表；`project` 表已有 `contract_amount` 字段。

前端：React + Ant Design + TanStack Query；已有 `DashboardPage`、`DocumentCenterPage`、
`ProjectsPage`、`ProjectDetailPage` 等；无合同 / 收款 / 成本 / 企业经营页面。

数据库：迁移 `0001`–`0016`；既有 RLS ENABLE+FORCE、`app_current_tenant()`、`tenant_id` 不可变触发器、
`app_runtime` 非 owner 角色；权限目录 68 个。

## 3. Phase 1 前置问题核验结果（Phase 0 发现，待 Phase 1 修复）

| 编号 | 领域 | 真实代码位置 | 现状（基线事实） |
| --- | --- | --- | --- |
| GATE-081-01 | 文档搜索/分页 | `documents/router.py:list_documents`、`documents/repository.py:list_files`、`frontend/src/pages/DocumentCenterPage.tsx`、`frontend/src/api/documents.ts` | 后端仅支持 `project_id` + offset `page/page_size`，无 `keyword`、无游标分页（`next_cursor` 恒 `None`）；前端先取 `page_size=100` 再在浏览器内按文件名过滤，无法全量搜索 |
| GATE-081-02 | 工作台权限 | `workbench/router.py:workbench_summary`、`workbench/service.py:workbench_summary` | `/workbench/summary` 仅校验租户级 `workbench.read`，聚合仅按 `tenant_id`，普通成员可看到未参与项目的名称、数量、逾期任务、问题、里程碑 |
| GATE-081-03 | 临时文件清理 | `documents/storage.py:LocalStorage.put/cleanup_tmp`、`documents/reconcile.py:reconcile_storage` | `.tmp` 为全租户共享目录；`reconcile_storage` 任意租户修复模式调用 `cleanup_tmp(older_than_seconds=...)` 会删除所有租户的临时文件；无活动上传租约/标记保护 |
| GATE-081-04 | 版本与发布文档 | `README.md`、`frontend/src/components/AppShell.tsx`、`docs/roadmap/VERSION_PLAN.md`、`docs/releases/v0.8.0/REVIEW_REPORT.md`、`docs/RELEASE_NOTES_v0.8.0.md` | README 仍写 v0.7.0；AppShell 页脚硬编码 v0.5.0；文档中 Tag/基线 SHA 与实际不符；规划文档将未交付能力混于规划 |

## 4. 执行分支

- 从基线 `edd4610` 创建 `fix/v0.8.1-gate`，先完成 Phase 1 门禁修复与验收；
- Phase 2 起在门禁通过后继续 v0.9.0 开发。

## 5. Phase 0 结论

**基线核验通过**：远程 main = 指定审查基线 `edd4610`，工作树干净，版本 `0.8.0`，Alembic HEAD
`0016_v080_document_lifecycle`，v0.8.0 Tag 实际指向 `edd4610`（annotated tag 对象 `4d4fb3a5`）；
基线测试 335 passed。可进入 Phase 1。
