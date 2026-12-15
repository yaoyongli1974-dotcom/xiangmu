# v0.4.1 测试报告（TEST_REPORT）

- 环境：PostgreSQL 17（真实实例，`xiangmu_test` 升级至 `0012_v041_integrity_hardening`）+ Redis；应用角色 `app_runtime`（NOBYPASSRLS）。
- 运行命令：`cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 .venv/bin/python -m pytest -q tests`
- 基线（v0.4.0）：223 通过。本版：**239 通过**（新增 16 项），无跳过、无 xfail、无删除既有测试。

## 1. 汇总

| 套件 | 结果 |
|---|---|
| 后端全量 | 239 passed |
| 其中 tests/db（约束/迁移/RLS/升级演练） | 29 passed |
| 后端 ruff（app + tests） | All checks passed |
| mypy `--strict`（app，86 文件） | Success |
| 前端 typecheck + lint | Clean |
| 前端 vitest | 32 passed（11 文件） |
| 版本一致性脚本 | PASS（0.4.1） |
| E2E（Playwright，真实栈） | 见 CI 与 §6 |

## 2. 新增复现/回归测试

### `tests/integration/test_v041_integrity.py`（7）

| 测试 | 验证 |
|---|---|
| `test_p1_01_progress_patch_cannot_complete_without_evidence` | 无确认施工记录时 PATCH progress=100 → 422，不产生 completed |
| `test_p1_01_progress_patch_cannot_complete_with_open_dependencies` | 前置依赖未完成 → 422 |
| `test_p1_02_quality_issue_cannot_close_via_generic_transition` | 质量类通用关闭 → 422 `quality_transition_forbidden` |
| `test_p1_02_risk_issue_legacy_transitions_still_work` | 风险类 legacy 流转保持 200（兼容） |
| `test_p1_03_assignee_must_be_tenant_member` | 跨租户负责人 → 422 |
| `test_p1_05_binding_rejects_cross_project_point_sql` | 直接 SQL 同租户跨项目绑定 → `IntegrityError` |
| `test_p2_02_concurrent_attachment_single_active_link` | 并发 attach → active 链接 ≤1，冲突为 409 |

### `tests/integration/test_v041_invariants.py`（8）

| 测试 | 验证 |
|---|---|
| `test_p2_05_reopened_issue_cannot_close_on_historical_pass` | 重开后历史 passed 不能关闭 → 422 |
| `test_p2_04_task_submitted_at_cleared_on_return` | 任务退回清空当前轮次时间 |
| `test_p2_04_record_submitted_at_cleared_on_reject` | 记录退回清空当前轮次时间 |
| `test_p2_03_detach_attachment_keeps_file_and_sibling_links` | 删除单个关联不破坏文件与兄弟引用 |
| `test_p2_01_self_and_unknown_dependency_rejected` | 自依赖/未知依赖 422 |
| `test_p2_01_concurrent_dependency_creation_serialised` | 4 并发带依赖创建全部成功且无环 |
| `test_p2_06_db_rejects_record_status_without_submitted_at` | DB CHECK 拒绝非法组合 |
| `test_p2_06_db_rejects_task_submitted_at_without_in_progress` | DB CHECK 拒绝非法组合 |

### `tests/db/test_v041_upgrade_drill.py`（1）

`test_v040_to_v041_upgrade_preserves_bindings_and_adds_constraints`：升级至 0011 → 写入 v0.4.0 结构数据（含无 project_id 的绑定）→ 升级 0012 → 校验版本、绑定保留、`project_id` 回填、组合外键名、部分唯一索引、两项 CHECK、权限 53、3 张表 FORCE RLS、合法绑定仍可创建。

## 3. 修复前复现证据

| 发现 | 修复前表现 | 修复后 |
|---|---|---|
| P1-01 | PATCH progress=100 → 200 且 `status='completed'`（无证据/依赖校验） | 422 `task_completion_evidence_required`，状态不变 |
| P1-02 | 质量 issue 通用 transition→closed → 200 | 422 `quality_transition_forbidden` |
| P1-03 | 跨租户负责人分配 → 201 | 422 `assignee_not_in_tenant` |
| P1-05 | 表无 `project_id`，同租户跨项目绑定可插入 | `IntegrityError` |
| P2-02 | 并发 attach 可产生 2 条 active 链接 | 409，active ≤1 |
| P2-04 | rejected 记录仍保留 `submitted_at` | 清空 |

## 4. 数据完整性 / RLS / 迁移

- 迁移 head：`0012_v041_integrity_hardening`；fresh 安装与 v0.4.0→v0.4.1 升级均通过。
- 迁移前预检在发现跨项目绑定、重复 active 附件、非法时间组合时中止并输出清单。
- FORCE RLS 回归：`issue_rectifications`、`issue_reinspections`、`entity_attachments` 策略与强制行级安全保持；跨租户访问 404。
- 复合外键测试覆盖租户/项目双维度；服务层校验保留。

## 5. 并发

| 场景 | 结果 |
|---|---|
| 并发附件关联 | 单 active 链接，另一方 409 |
| 并发依赖创建（同项目） | 串行化，全部成功且无环；不同项目不共享锁 |
| 并发状态转换（沿用 v0.4.0 测试） | 单一成功，其余 409 |

## 6. E2E 与 CI

- E2E 使用 compose 真实栈（nginx + FastAPI + PostgreSQL 17 + Redis），在 CI 中执行；本地以 `bash scripts/e2e/run.sh` 验证。
- 最终 CI 运行结果与链接在 `RELEASE_REPORT.md` §8 记录（以合并提交为准）。
