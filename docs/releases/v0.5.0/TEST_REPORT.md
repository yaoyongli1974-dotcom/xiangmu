# v0.5.0 测试报告（TEST_REPORT）

- 环境：PostgreSQL 17（真实实例，`xiangmu_test` 升级至 `0013_v050_project_execution`）+ Redis；
  应用角色 `app_runtime`（NOBYPASSRLS）；物理存储为真实本地目录（非 mock）。
- 运行命令：
  - 后端：`cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 .venv/bin/python -m pytest -q tests`
  - 前端：`cd frontend && npm test`
  - e2e：`bash scripts/e2e/run.sh`（compose 项目 `xme2e2e`，真实 nginx+FastAPI+PG17+Redis）
- 基线（v0.4.1）：后端 239、前端 32。本版：**后端 259 通过（+20）、前端 38 通过（+6）、e2e 15/15（+1）**；
  无跳过、无 xfail、无删除或弱化既有测试。

## 1. 汇总

| 套件 | 结果 |
|---|---|
| 后端全量 | 259 passed |
| 其中 tests/db（约束/迁移/RLS/升级演练） | 30 passed |
| 后端 ruff（app + tests + scripts/gc_admin.py） | All checks passed |
| mypy `--strict`（app，101 文件） | Success |
| 前端 typecheck + lint | Clean |
| 前端 vitest | 38 passed（13 文件） |
| 版本一致性脚本 | PASS（0.5.0） |
| E2E（Playwright，真实栈） | 15 passed |
| 性能基线 | `artifacts/perf-v050-baseline.json`（0 业务错误） |

## 2. 新增测试清单

### `tests/integration/test_v050_project_execution.py`（12）

| 测试 | 验证 |
|---|---|
| WBS 树创建/多层/移动/归档/变更历史 | 正常分解闭环与 append-only 历史 |
| 重复 code → 409 `wbs_code_exists` | 同项目编码唯一 |
| 环形移动 → 422 / 自身移动拒绝 | 树不产生循环 |
| 跨项目父节点 → 422 | 禁止跨项目挂接 |
| 归档被引用节点 → 422 `wbs_node_in_use` | 工程量/任务引用保护 |
| 跨租户访问节点 → 404 | 租户隔离 |
| 工程量单位/负值校验、Decimal 精度 | 无浮点、无隐式换算 |
| 基准锁定 → 409 `quantity_baseline_locked`、版本冲突 | 乐观锁与基线保护 |
| 完成量申报→他人确认→自审 422→超量 409 | 完成量闭环与竞争防护 |
| 任务关联工程量（重复 409、跨项目 422） | 关联一致性 |
| 执行工作台真实聚合（完成率 60% 与任务完成率分离） | 统计来自权威数据源 |
| GC：试运行保护活跃引用 / 入队执行仅回收孤儿 / 租约过期恢复 / 取消 / 路径穿越拒绝 | 安全回收链路 |

### `tests/integration/test_v050_gc_admin.py`（2）

| 测试 | 验证 |
|---|---|
| `test_gc_requires_admin_permission` | 匿名 401、普通成员 403 `permission_denied`、租户所有者 200 |
| `test_gc_lifecycle_via_api_protects_active_and_reclaims_orphan` | 上传→解挂→软删除→scan→dry-run→enqueue→execute→report，孤儿回收、活跃引用保留 |

### `tests/integration/test_v050_races.py`（5）

| 测试 | 验证 |
|---|---|
| `test_concurrent_quantity_confirm_single_winner` | 同一完成量并发确认：一个 200、另一个 409 |
| `test_concurrent_confirm_overrun_guard` | 并发确认不突破批准量（`completed ≤ approved`） |
| `test_concurrent_duplicate_wbs_code_single_winner` | 同项目并发创建同编码：一个 201、一个 409 |
| `test_cross_project_quantity_task_binding_rejected` | 跨项目任务绑定 422 `task_project_mismatch` |
| `test_concurrent_wbs_move_single_winner` | 并发移动同一节点：一个 200、另一个 409/422，版本不被覆盖 |

### `tests/db/test_v050_upgrade_drill.py`（1）

- `test_v040_to_v040_upgrade_preserves_data_and_adds_constraints`：在 v0.4.1 形态（迁移 `0012`）上写入
  租户/项目/任务/文件对象数据 → 升级到 `0013` → 断言数据无损、`project_tasks.wbs_node_id` 为 NULL、
  权限 59、8 张新表存在且 FORCE RLS、CHECK 生效（完成量 > 批准量被拒）、GC 表初始为空（无自动删除任务）。

### 前端（+6）

- `project-workbench.test.tsx`：执行工作台统计渲染、加载/错误/空态、无待办与无风险提示文案。
- `project-wbs-quantity-tab.test.tsx`：WBS 树与工程量列表渲染、新建节点表单提交、只读角色隐藏管理入口。

### E2E（+1，`e2e/v050-execution.spec.ts`）

覆盖任务书 §16.3 的 14 项场景：创建 WBS → 创建工程量 → 批准基准 → 创建任务并关联 WBS →
施工人员申报完成量 → 负责人（独立复核账号）确认 → 重复确认 409 → 执行工作台真实统计 →
施工记录上传附件 → 删除附件关联 → 文档删除（元数据）→ GC scan/dry-run/enqueue/execute/report
真实回收 → 活跃引用保护 → 跨租户项目 404 且 GC 扫描不泄漏数据 → 普通成员 GC 403 →
匿名 401 → UI 冒烟（工程分解标签页）。全量 **15 passed**。

## 3. 回归

- v0.4.1 的 239 项全部保留并通过（含 RLS、状态机、并发、迁移测试）。
- 前端 32 项既有测试全部通过（含标签页去重修复后里程碑/工程系统切换场景）。
- 既有 e2e 14 项全部通过。

## 4. 结论

**通过**：后端 259 / 前端 38 / e2e 15 全绿，静态检查与版本一致性干净，无跳过与弱化断言。
