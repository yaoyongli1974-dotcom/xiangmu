# v0.4.0 测试报告

> 版本：0.4.0 ｜ 分支：feature/v0.4.0-construction-quality-loop ｜ 日期：2026-12-15

## 一、总览

| 套件 | 数量 | 结果 | 说明 |
| ---- | ---- | ---- | ---- |
| 后端 pytest（unit+integration+security+db+acceptance） | 223 | 全部通过 | 含多租户隔离、RLS、状态机、并发、迁移 |
| 前端 vitest | 32（11 文件） | 全部通过 | 含新增施工执行/质量闭环标签页测试 |
| ruff（app+tests） | — | 通过 | lint 零告警 |
| mypy --strict（app，86 文件） | — | 通过 | 零类型错误 |
| 前端 tsc typecheck + eslint | — | 通过 | |
| 版本一致性 check_version_consistency.sh | — | 通过 | VERSION/pyproject/frontend package = 0.4.0 |

## 二、新增测试明细（v0.4.0 共 43 项）

- `tests/unit/test_v040_state_machines.py`（5）：任务/记录/质量问题状态机合法与非法转换。
- `tests/unit/test_v040_overdue.py`（3）：任务与整改期限逾期判定。
- `tests/integration/test_v040_quality_loop.py`（2）：质量问题指派→整改→复检退回→重新整改→复检通过→验收关闭→已关闭不可改→授权重开全闭环 + 跨租户 404。
- `tests/integration/test_v040_records_tasks.py`（3）：记录草稿→编辑→提交→确认/退回→重提；任务提交→退回→审批（跨租户审核人）；自审拦截 422。
- `tests/integration/test_v040_project_summary.py`（1）：项目执行统计精确计数 + 跨租户 404。
- `tests/integration/test_v040_attachments.py`（1）：证据挂接/重复 409/跨项目文件 422/跨租户 404/移除。
- `tests/integration/test_v040_concurrency.py`（2）：同一问题并发复检 [201,409]、同一任务并发提交 [200,409]（稳定 409 冲突码）。
- `tests/db/test_v040_constraints.py`（9）：记录编号项目内唯一、状态 CHECK、跨项目/跨租户复合外键、非法 entity_type、整改历史 append-only。
- `tests/db/test_v040_upgrade_drill.py`（1）：v0.3.1 数据升级 v0.4.0：数据保留、默认回填、RLS/FORCE RLS、权限 44→53、quality_inspector 角色生成。
- 前端 `project-execution-tab.test.tsx`（4）+ `project-quality-tab.test.tsx`（4）：统计渲染、创建走真实 API、只读隐藏操作、409 冲突文案。

## 三、既有回归

- v0.1–v0.3.1 既有 196 项测试全部通过（任务/问题旧状态机、工程数据底座、审计、RLS、迁移往返）。
- 迁移：空库直迁 `test_migration_fresh_install`、升级/降级往返 `test_migration_upgrade` 通过（HEAD=0011）。

## 四、结论

无未解释失败项；历史基线能力无回归。满足发布门禁（详见 docs/quality/QUALITY_GATE.md）。
