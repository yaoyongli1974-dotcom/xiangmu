# 发布说明 — v0.4.1（施工执行与质量闭环可靠性修复）

> 版本状态：**发布准备中（Release pending）**。基线：v0.4.0（tag `v0.4.0`，Release 提交 `8b6c51f`）。
> 审查基线 main HEAD：`1551861`。分支：`fix/v0.4.1-integrity-state-machine`（PR #14）。
> 迁移 head：`0012_v041_integrity_hardening`。发布 Tag：`v0.4.1`（合并后创建）。

## 一、版本定位

v0.4.1 是 v0.4.0 施工执行与质量管理闭环的**可靠性修复版本**，不新增业务模块、不改变既有公开 API 的合法行为，只收紧被绕过的业务不变量、权限边界与数据库完整性约束。

本版本逐项复核并闭环 11 项审查发现（P1-01…P1-05、P2-01…P2-06），所有真实缺陷均先以 PostgreSQL 复现测试证明，再实施修复。

## 二、修复内容

### P1 业务状态机与权限边界

| 编号 | 修复 |
| ---- | ---- |
| P1-01 | 任务进度更新不再绕过完成校验：`PATCH /tasks/{id}` 将进度置 100% 时，与状态转换/审核通过共用同一完成规则（前置任务完成 + 已确认施工记录），否则 422 `task_completion_evidence_required`；持 `construction.task.review` 方可豁免。 |
| P1-02 | 质量问题禁止经通用 `POST /issues/{id}/transition` 关闭或跳过整改复检（422 `quality_transition_forbidden`），必须走指派→整改→复检→验收专用端点；`kind=risk` 的旧流程保持兼容。 |
| P1-03 | 任务负责人/执行人/复核人必须是当前租户的有效成员且账号启用，否则 422 `assignee_not_in_tenant` / `assignee_inactive`；跨租户分配被拒绝。 |
| P1-04 | 修正 Equipment/Point/ConstructionRecord 等 ORM 与 Alembic 的约束漂移：复合项目外键、缺失的 `uq_*_id_project_tenant`、已删除的过期租户外键声明，均以数据库实际 catalog 为准对齐。 |
| P1-05 | `equipment_point_bindings` 新增 `project_id` 列并由复合外键 `(equipment_id, project_id, tenant_id)` / `(point_id, project_id, tenant_id)` 强制同项目绑定；迁移回填存量数据并预检跨项目脏数据（发现即中止）。 |

### P2 并发与数据完整性

| 编号 | 修复 |
| ---- | ---- |
| P2-01 | 任务依赖创建在事务内获取项目级 PostgreSQL advisory lock 并重读依赖图，防止并发写入形成环（依赖创建后不可变，属纵深防御）。 |
| P2-02 | `entity_attachments` 新增活动关联部分唯一索引 `uq_entity_attachments_active (tenant_id, entity_type, entity_id, file_id) WHERE deleted_at IS NULL`；并发重复挂接稳定返回 409，不产生重复活动关联。 |
| P2-03 | 明确附件软删除与文件生命周期边界：移除业务关联不删除物理文件、不影响其他引用；新增只读巡检脚本 `backend/scripts/scan_evidence_lifecycle.py`（孤儿文件/悬挂关联/重复活动关联）。物理 GC 延期至 v0.5.0。 |
| P2-04 | 统一 `submitted_at` 语义为「当前提交轮次待审标记」：提交时写入，退回/驳回/状态转换时清除，历史以状态历史表为准。任务与施工记录一致。 |
| P2-05 | 质量验收关闭绑定当前复检轮次：必须存在 `current_reinspection_id`，其结果通过且属于 `current_rectification_id`；历史通过记录不可复用。重开后旧轮次不能关闭。 |
| P2-06 | 新增数据库 CHECK（施工记录 `submitted/confirmed/draft` 与时间戳组合、任务 `submitted_at` 仅用于 `in_progress`）并输出 `docs/architecture/DOMAIN_INVARIANTS.md` 统一不变量清单。 |

## 三、数据库迁移

- `0012_v041_integrity_hardening`（down_revision `0011_v040_construction_quality`）：
  - `equipment_point_bindings` 增加 `project_id`，按设备归属回填并置 NOT NULL，新增项目复合外键与索引，替换原租户级外键。
  - `entity_attachments` 活动关联部分唯一索引。
  - `construction_records` / `project_tasks` 状态-时间戳 CHECK。
  - 升级前置检查：跨项目绑定、状态时间戳不一致、重复活动关联，发现异常即中止并输出清单；提供 downgrade。
- 迁移验证：空库升级、v0.4.0→v0.4.1 带数据升级演练、可重复执行、RLS/约束回归。

## 四、兼容性

- 合法 API 行为不变；仅拒绝此前可绕过状态机/权限边界的非法请求。
- 新增错误码：422 `task_completion_evidence_required`、`quality_transition_forbidden`、`assignee_not_in_tenant`、`assignee_inactive`、`acceptance_evidence_required`；409 `attachment_exists` / `attachment_conflict`。
- 前端类型与提示同步；质量闭环、施工执行页面行为与服务端规则保持一致。

## 五、测试

- 后端全量 **239 通过**（新增 16 项：状态机旁路、权限边界、并发、迁移演练、不变量）。
- PostgreSQL 17 实测约束、RLS、并发；未使用 SQLite 替代。
- 前端 vitest **32 通过**，类型检查与 lint 通过。
- E2E 全量通过（真实 compose 栈）。
- 静态检查：ruff、mypy --strict、tsc、eslint、版本一致性。

## 六、风险与延期

- P2-03 物理文件 GC 延期 v0.5.0：当前已明确生命周期边界并提供巡检工具，不自动删除共享文件。
- Alembic `--autogenerate` 对表达式索引/复合索引命名存在既有反射噪声，schema 以数据库 catalog 与测试为准（详见 `docs/releases/v0.4.1/SCHEMA_DRIFT_REPORT.md`）。

## 七、文档

- `docs/releases/v0.4.1/REVIEW_FINDINGS.md` — 11 项验证矩阵与证据
- `docs/releases/v0.4.1/SCHEMA_DRIFT_REPORT.md` — ORM/数据库对照
- `docs/releases/v0.4.1/TEST_REPORT.md` — 测试与复现证据
- `docs/releases/v0.4.1/RELEASE_REPORT.md` — 发布验收报告
- `docs/architecture/DOMAIN_INVARIANTS.md` — 领域不变量
