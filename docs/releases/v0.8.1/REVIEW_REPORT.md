# v0.8.1 前置质量门禁审查报告

- 版本：v0.8.1
- 分支：`fix/v0.8.1-gate`
- 基线 SHA：`edd4610b4a6cf4a971c88b827a87fb2ac10bb6ca`（= v0.8.0 Tag 实际指向 main）
- 最终代码 SHA：`cfa488f`（本报告随后单独提交）
- 审查日期：2026-12-16

## 1. 门禁结论

| 项目 | 结果 |
| --- | --- |
| P0 缺陷 | 0 |
| P1 缺陷 | 0 |
| 文档搜索分页 | 通过（服务端筛选 + 游标分页 + 前端真实调用） |
| 工作台权限 | 通过（租户管理员 / 普通项目成员范围隔离） |
| 临时文件清理安全 | 通过（租户隔离 + 上传租约 + 租户对账不跨租户） |
| 版本信息一致性 | 通过（`check_version_consistency.sh` → PASS (0.8.1)） |
| 数据库迁移 | 通过（无新增 migration；既有 0016 升降级与约束测试全部通过） |
| PostgreSQL 真实测试 | 通过（后端 338 passed，真实 PostgreSQL 17，非 SQLite） |
| 回归测试 | 通过（后端 338 passed；前端 16 files / 62 tests passed） |
| CI | 本分支未推送，尚未触发远端 CI；本地 ruff/mypy/typecheck/lint/test 全部通过（见第 4 节） |
| Git 工作树 | 干净（报告提交后） |

**结论：PASS**（P0=0，P1=0）。v0.9.0 业务开发前置门禁满足，可进入 Phase 2。

## 2. 问题 → 修复对照

### GATE-081-01 文档中心服务端搜索和分页

- 原有实现位置：`backend/app/modules/documents/{router,service,repository}.py`、`frontend/src/api/documents.ts`、`frontend/src/pages/DocumentCenterPage.tsx`。
- 缺陷证据：后端列表仅接受 `project_id/page/page_size`，无搜索词/状态/类型筛选，`next_cursor` 恒为 `null`；前端请求固定取 100 条后在浏览器内过滤文件名。
- 修复内容：
  - 后端 `GET /api/v1/documents` 新增 `keyword`（文件名 ILIKE，转义 `%/_/\`）、`status`、`content_type`、`scope=all|public`、`cursor`；
    排序固定 `created_at DESC, id DESC`；游标 `base64url(JSON{created_at,id})`，返回 `next_cursor`；无效游标 422 `invalid_cursor`；
    保留 `page/page_size`（最大 `MAX_PAGE_SIZE=100`）。
  - 授权继续使用 `documents/access.py`：项目文件需 active 项目成员 + 合并权限，跨租户/越权 404；`scope=public` 只返回公共文件。
  - 前端移除客户端过滤：搜索词/项目/scope 均传给后端；游标前后翻页（上一页栈 + 下一页游标）；
    更换 scope/项目/搜索词时重置游标；加载/空/错误状态保留；项目资料未选项目时显示提示且不发查询。
- 测试：`backend/tests/integration/test_v081_gates.py::test_documents_server_search_cursor_and_scope`（服务端搜索、跨页游标无重复遗漏、
  状态/类型筛选、公共范围、成员项目越权 404、跨租户 404、非法游标 422）；前端 `document-center.test.tsx` 新增服务端搜索、游标翻页、未选项目提示用例。

### GATE-081-02 工作台租户级和项目级数据权限

- 原有实现位置：`backend/app/modules/workbench/{router,service}.py`。
- 缺陷证据：`/workbench/summary` 仅受租户级 `workbench.read` 限制，聚合只按 `tenant_id`，普通成员可看到未参与项目的名称、数量、逾期任务、问题与里程碑。
- 修复内容：
  - 新增明确策略：`tenant_owner` / `tenant_admin` 角色查看租户级汇总（`scope=tenant`）；其他用户仅聚合其 active `ProjectMembership` 项目（`scope=projects`），
    项目数量/名称、逾期任务、问题、里程碑、最近项目统一按同一项目集合过滤；无项目范围为 0。
  - 路由门禁允许租户级 `workbench.read` 或 active 项目角色授予的 `workbench.read`；不改变 v0.8.0 文档权限政策。
  - 响应新增 `scope` 字段。前端隐藏菜单不作为权限控制。
- 测试：`test_workbench_scope_for_admins_members_and_unrelated_members`：管理员看到 2 项目全量；项目成员仅看到所属 1 个项目（名称/计数/任务/问题/里程碑），
  查询参数无法绕过；仅有租户 `workbench.read` 但无项目成员关系返回 0；普通 member 无 `workbench.read` 返回 403；跨租户隔离。
  既有 workbench 回归测试全部通过。

### GATE-081-03 LocalStorage 临时文件清理安全

- 原有实现位置：`backend/app/modules/documents/storage.py`、`backend/app/modules/documents/reconcile.py`。
- 缺陷证据：`.tmp` 为共享目录；`reconcile_storage` 在任意租户修复模式调用 `cleanup_tmp(older_than_seconds=...)` 会删除其他租户临时文件；无活动上传保护。
- 修复内容：
  - 暂存路径改为 `.tmp/<tenant_scope>/<uuid>.part`（由服务端存储键首段推导并校验安全字符）；写入期间创建 `.lease` 并分块刷新 mtime，同时登记进程内活跃集合。
  - `stale_tmp_files(tenant_id=...)` / `cleanup_tmp(tenant_id=...)`：租户对账只扫描/清理本租户目录；全局清理 `tenant_id=None` 作为运维入口；
    活跃进程文件、未过期租约文件永不删除；删除失败跳过以便重试；重复执行幂等；正式对象不受影响。
  - `reconcile_storage` 改用租户范围扫描/清理并记录既有 `storage.reconcile` 审计。
- 测试：`test_tenant_reconcile_cleans_only_own_stale_tmp_and_preserves_uploads`：租户 A 对账只清理 A 的过期暂存，不删除 B 的暂存、
  B 的新鲜租约文件、共享范围文件或已提交正式对象；重复修复幂等；全局清理可清理全部过期暂存同时保护租约文件。

### GATE-081-04 发布文档和版本信息一致性

- 原有实现位置：`README.md`、`frontend/src/components/AppShell.tsx`、`docs/roadmap/VERSION_PLAN.md`、v0.8.0 发布文档。
- 缺陷证据：README 写 v0.7.0；AppShell 页脚硬编码 v0.5.0；v0.8.0 REVIEW_REPORT 记录 Tag `cf254b48`，而实际 `v0.8.0` annotated tag 对象
  `4d4fb3a5` 解引用为 `edd4610`；Release Notes 终点记录 `66d943c` 早于实际 main。
- 修复内容：
  - `VERSION`、`backend/pyproject.toml`、`backend/app/main.py`、`frontend/package.json`、`frontend/package-lock.json` 统一为 `0.8.1`。
  - AppShell 页脚使用构建注入 `__APP_VERSION__`（`vite.config.ts` / `vitest.config.ts` 读取仓库根 `VERSION`）。
  - 更新 README 当前版本与能力说明、CHANGELOG 新增 v0.8.1、VERSION_PLAN 增加 v0.8.1 交付校准并重校准 v0.9 范围、
    FILE_STORAGE 增补 v0.8.1 暂存隔离状态；修正 v0.8.0 文档 Tag/基线 SHA 并保留历史修订说明。
- 测试：`bash scripts/check_version_consistency.sh` → PASS (0.8.1)；`test_tenant_switch` 版本断言更新为 0.8.1。

## 3. 测试与检查证据

```text
cd backend && .venv/bin/python -m pytest -q tests
  338 passed in 69.18s   （真实 PostgreSQL 17 + Redis；含 db 迁移升级/降级、RLS、并发、安全）

cd backend
  .venv/bin/python -m ruff check app tests   → All checks passed!
  .venv/bin/python -m mypy app               → Success: no issues found in 109 source files

cd frontend
  npx vitest run --maxWorkers=1              → Test Files 16 passed, Tests 62 passed
  npm run typecheck                          → 通过
  npm run lint                               → 通过

bash scripts/check_version_consistency.sh    → version consistency: PASS (0.8.1)
```

注：前端默认并行运行曾出现一次既有 `project-quality-tab` 用例超时，单文件重跑与 `--maxWorkers=1` 全量均通过（非本次改动引入，测试超时环境抖动）。

## 4. 缺陷分级

- P0：0
- P1：0
- P2：0（门禁范围内）
- P3：
  1. 本分支未推送触发远端 CI（发布前在合并/PR 阶段运行）。
  2. 文档列表索引评估：现有 `(tenant_id, status)` 等索引可用；大批量数据下 `original_name ILIKE` 未建 pg_trgm 索引，记录为后续性能项。
  3. 前端 E2E 未在本阶段重新运行（后端/前端单测与集成测试已覆盖）；v0.9.0 发布前统一执行完整栈 E2E。

## 5. 结论

v0.8.1 前置质量门禁全部满足，无未解决 P0/P1。允许进入 Phase 2（v0.9.0 产品能力矩阵与领域设计）。
