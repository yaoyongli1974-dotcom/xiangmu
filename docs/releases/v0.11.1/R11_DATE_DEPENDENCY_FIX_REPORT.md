# R-11 日期依赖测试修复报告

- 日期：2026-12-21
- 风险：R-11（既有测试日期依赖）
- 修复分支：`fix/v0.11.1-r11-date-dependent-test`
- 修复提交：`a4ba735da99567026d5434b66f20864cbf4b4fd8`（`test: remove hardcoded milestone date dependency`）
- 修复 PR：https://github.com/yaoyongli1974-dotcom/xiangmu/pull/42

## 1. 修复前失败事实

- 合并后 main（PR #40，merge commit `7dabce3e11e865e4f3b7dd61202ae3688bf6a7d1`）CI push run `50817379683`：`test-integration (postgres:17)` 失败，279 passed / 1 failed。
- 失败测试：`tests/integration/test_v081_gates.py::test_workbench_scope_for_admins_members_and_unrelated_members`。
- 断言：`assert data["upcoming_milestones"] == 2`，实际 `0`。

## 2. 根因（先核验业务实现再改测试）

- 业务实现 `backend/app/modules/workbench/service.py::workbench_summary`：
  - `today = date.today()`；
  - `upcoming_conditions` 包含 `ProjectMilestone.status != "completed"`、`target_date.is_not(None)`、`target_date >= today`、`target_date <= today + timedelta(days=30)`；
  - `target_date` 字段为 `Date`（`project/models.py::ProjectMilestone.target_date: Mapped[date | None]`）。
- 测试原数据硬编码 `"target_date": "2026-12-20"`；执行日为 2026-12-21，已超出 `[today, today+30]` 窗口，因此两条里程碑均不计入 `upcoming_milestones`。
- 结论：这是既有测试固定日期过期问题，不是 PR #40 引入的业务回归；PR #40 未修改 `workbench/service.py`、`test_v081_gates.py` 或该窗口逻辑。

## 3. 最小修复

仅修改 `backend/tests/integration/test_v081_gates.py`：

```diff
+import os
 import time
 import uuid
+from datetime import date, timedelta
...
 def test_workbench_scope_for_admins_members_and_unrelated_members(client, tenant_a, tenant_b):
     headers = tenant_a["headers"]
     project_a = create_project(client, headers, code="WB-A", name="Project A Visible")
     project_b = create_project(client, headers, code="WB-B", name="Project B Secret")
+    # Upcoming milestones are filtered to [today, today + 30 days]; derive the
+    # fixture date from the test run date so it never expires.
+    upcoming_target_date = (date.today() + timedelta(days=15)).isoformat()
...
-                "target_date": "2026-12-20",
+                "target_date": upcoming_target_date,
```

- 日期相对测试执行日生成并落在业务窗口中部（+15 天），与 `Date` 字段/UTC 语义一致；无 naive/aware datetime 混用。
- 未修改业务代码、API、数据库模型/迁移 0001–0025、RLS、数据库角色权限、Docker/CI 门禁、其他测试；未新增依赖；未使用 sleep/freeze clock 全局框架；未跳过或削弱任何权限/租户/可见性断言（管理员、项目成员、无项目 reader、普通 member 403、跨租户隔离均保留）。

## 4. 验证证据（真实 PostgreSQL 17 + Redis）

| 命令 | 结果 |
|------|------|
| `pytest -q tests/integration/test_v081_gates.py::test_workbench_scope_for_admins_members_and_unrelated_members` | 1 passed |
| 同目标测试连续 10 次 | 10/10 passed（1.89–2.45s/次） |
| `pytest -q tests/integration/test_v081_gates.py` | 3 passed |
| `pytest -q tests/integration` | **280 passed**（0 failed / 0 skipped） |
| `pytest -q`（全量后端） | **466 passed in 200.42s** |
| `ruff check tests/integration/test_v081_gates.py` | All checks passed |
| `git diff --check` / `git diff --stat` | 无错误；1 file changed, 5 insertions(+), 1 deletion(-) |

日期边界：`+15 天` 稳定位于 `[today, today+30]` 窗口内；跨日/月末/年末均由相对日期自动适配，无需修改系统时钟或冻结时钟框架（仓库未安装 freezegun/time_machine，不为本修复引入新依赖）。

## 5. GitHub 验证与状态

- PR #42 CI（提交 `a4ba735`）：CI pull_request run `50822244013` success；Security pull_request run `50822244025` success；18 条 check-run 全部 success。
- PR #42 状态：OPEN / MERGEABLE；**未合并**（本任务不授权合并新 PR，等待负责人明确授权）。
- main 当前 HEAD 仍为 `7dabce3e11e865e4f3b7dd61202ae3688bf6a7d1`；main CI run `50817379683` 仍为既有失败记录（12/13 Required Checks）。**MAIN_CI_RECOVERED 尚未成立**，须待负责人授权合并本 PR 后以最新 main SHA 重新验证。

## 6. 风险关闭依据（尚未完全满足）

R-11 关闭需同时满足：测试 diff ✅、目标测试 ✅、日期边界验证 ✅、integration 全量 ✅、**main CI 全部通过 ❌（待 PR #42 授权合并后复核）**。因此当前 R-11 状态为“修复完成、待合并授权”，不得标记为已关闭。
