# v0.7.0 测试报告（TEST_REPORT）

- 版本：v0.7.0（项目级角色权限生效 + 设备型号与位置层级主数据）
- 分支：`feature/v0.7.0-permissions-and-masterdata`
- 起点基线：`22fe1ffc4ad0e67660f88eb16b3b976562823d6a`
- 执行日期：2026-12-16
- 环境：PostgreSQL 17.12 容器 `xm-pg`（host `55432`，postgres/xmdevpw）、Redis 容器 `xm-redis-test`（`56379`）；e2e 走真实 compose 栈 `xme2e2e`（nginx → FastAPI → PG17 → Redis）

## 1. 后端测试（真实 PostgreSQL，非 SQLite）

命令：

```bash
cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 \
  .venv/bin/python -m pytest -q tests
```

结果：**313 passed in 72.14s**

| 项 | 数量 |
| --- | --- |
| v0.6.0 基线 | 297 passed |
| v0.7.0 新增 | **16** |
| 合计 | **313 passed**，0 failed，0 skipped |

新增测试文件：

| 文件 | 用例数 | 覆盖 |
| --- | --- | --- |
| `tests/integration/test_v070_project_roles.py` | 4 | project_manager 仅在本项目获得 wbs.manage（另一项目 403）；quality_inspector 项目成员可读可提交验收但不能自签；移除成员后立即 403；资源 id 路由按项目合并权限 + 跨租户 404 + 加性不回退 |
| `tests/integration/test_v070_master_data.py` | 3 | 型号生命周期（建/重码 409/列表分页/详情/PATCH 改厂商与 spec_version 且 code 不变/归档与恢复/被引用 409/删除 204/软删后 404/跨项目 422/不存在 422）；位置树生命周期（三层层级 path 自动计算/重码 409/非法类型 422/点位挂接/跨项目 422/自为父与挂到后代 422/移动后自身与后代 path 重算/有子 409/被引用 409/清空引用后依次删除/列表剩 B2）；主数据权限为项目级（纯 tenant member 403、project_manager 项目 A 201 项目 B 403、跨租户 404） |
| `tests/db/test_v070_constraints.py` | 8 | 型号 code 项目内唯一（跨项目同码允许）+ status CHECK；位置 code/path 唯一 + location_type CHECK + 禁自环；跨项目三类 link 拒绝；跨租户 link 拒绝且 RLS 不可见；被引用型号硬删被拒而软删保留链接；两表 FORCE RLS + policy；物化路径前缀唯一；默认值/UUID |
| `tests/db/test_v070_upgrade_drill.py` | 1 | 0014 → 0015 升级：权限 64→68、既有 equipment/location_points 行 model_id/location_id 为 NULL 且列可空、两表存在且为空且 FORCE RLS、3 个复合外键存在、app_runtime 有 INSERT/UPDATE、同项目 link 成功、跨项目 model 与跨项目父节点 IntegrityError、downgrade 回 0014 后表与列消失、权限回 64、业务行保留 |

既有测试仅更新**版本/计数常量**（未删除、未弱化任何断言）：`tests/db/test_migration_fresh_install.py`（HEAD=0015、tables/policy_tables 各 +2、permission_count 68）、`test_migration_upgrade.py`（HEAD、68）、`test_v050_upgrade_drill.py`（HEAD、68）、`test_v060_upgrade_drill.py`（HEAD、64→68）、`test_rls_migrations.py`（TENANT_TABLES +2）、`tests/integration/test_project_flow.py`（权限目录 68）、`tests/integration/test_tenant_switch.py`（版本断言 0.7.0）。

## 2. 静态检查

```bash
cd backend && .venv/bin/python -m ruff check app tests   # All checks passed!
cd backend && .venv/bin/python -m mypy app               # Success: no issues found in 106 source files
```

（CI 只跑 `ruff check backend/app` 与 `backend/tests`，不跑 `ruff format`。）

## 3. 前端测试

```bash
cd frontend && npm run lint      # exit 0
cd frontend && npm run test      # Test Files 15 passed (15) / Tests 54 passed (54)
cd frontend && npm run typecheck # exit 0
cd frontend && npm run build     # ✓ built in 3.44s（仅既有 chunk 体积提示）
```

| 项 | 数量 |
| --- | --- |
| v0.6.0 基线 | 44（13 文件） |
| v0.7.0 新增 | **10**（`src/test/engineering-masterdata.test.tsx`） |
| 合计 | **54 passed（15 文件）** |

新增用例覆盖：有权限时显示型号区/位置区与操作；无读权限时不渲染且不发查询；只读权限时隐藏写操作；新建型号提交值并刷新列表；新建位置带 `parent_id`；设备表单提交 `model_id`；点位表单提交 `location_id`；型号编码/所属位置列渲染 `model_code` / `path`；`equipment_model_in_use` 与 `location_has_children` 的友好提示。`engineering-tab.test.tsx` 仅追加一个 `vi.mock('../api/masterdata')` 空页 mock，既有断言未改。

## 4. E2E（真实栈）

```bash
WEB_PORT=18080 E2E_SKIP_INSTALL=1 bash scripts/e2e/run.sh   # 17 passed (51.4s), exit 0
```

（`WEB_PORT=8080` 被既有 `xiangmu-web-1` 容器占用，故用 18080；v0.6.0 同为 16 passed。）

| 项 | 数量 |
| --- | --- |
| v0.6.0 基线 | 16 |
| v0.7.0 新增 | **1**（`e2e/v070-masterdata.spec.ts`） |
| 合计 | **17 passed** |

新 spec 覆盖：project-scope 成员（`project_manager`，经「邀请 tenant member → 加入项目成员」两步授权）在本项目创建型号 201 / 重码 409 / 另一项目 403；位置树三层 path 自动计算、自为父与挂到后代 422、移动后自身与后代 path 重算；带 `model_id` 的设备与带 `location_id` 的点位 201 且回读一致；跨项目型号引用 422 `model_project_mismatch`；资源 id 路由按项目合并权限（本项目 200、跨项目 403）；被引用型号 409 `equipment_model_in_use`、有子位置 409 `location_has_children`、被引用位置 409 `location_in_use`；移除项目成员后立即 403；匿名 401 `missing_token`。

首次运行失败原因与修复：匿名请求期望错误码写成 `unauthorized`，实际为 `missing_token`（`tenant_dependencies.py` 缺失 bearer 时抛 `UnauthorizedError("Missing bearer token", code="missing_token")`）——修正该断言后 17 passed。

## 5. 安全测试

```bash
cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 \
  .venv/bin/python -m pytest -q tests/security
```

随全量套件一并执行（含 `test_authz_idor.py`、`test_rls_*`、`test_v020_cross_tenant.py`、`test_v030_cross_tenant.py` 等），全部通过；详见 [SECURITY_REPORT.md](./SECURITY_REPORT.md)。

## 6. 迁移与版本一致性

- 迁移链：0001 → … → 0014 → **`0015_v070_master_data`**；`test_migration_fresh_install.py`（全新安装）、`test_migration_upgrade.py`（增量升级）、`test_v070_upgrade_drill.py`（0014→0015 升级与 downgrade）均通过。
- `bash scripts/check_version_consistency.sh` → **PASS (0.7.0)**（`VERSION` / `backend/pyproject.toml` / `frontend/package.json` 一致；git tag 检查在打 tag 前为 SKIP）。

## 7. 未执行项（如实标注）

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 后端/前端/e2e/migration/security 测试 | **已执行** | 见 §1–§6 |
| ruff / mypy | **已执行** | 全绿 |
| 性能压测 | **已执行** | 见 [PERFORMANCE_REPORT.md](./PERFORMANCE_REPORT.md)（13 端点，30 次采样，0 错误） |
| pip-audit / npm audit / semgrep p/python | **已执行** | 见 [SECURITY_REPORT.md](./SECURITY_REPORT.md) §3 |
| gitleaks / filesystem-scan / dependency-scan / sbom / semgrep auto | **未在本地执行** | 本地无对应工具或引擎崩溃；由 CI workflow 取证 |
| Docker 镜像构建 | **未在本地执行** | 由 CI `build-docker` job 取证 |
| 并发/负载压测、写路径延迟、生产规模数据 | **未执行** | 环境限制，见 PERFORMANCE_REPORT §6 |
