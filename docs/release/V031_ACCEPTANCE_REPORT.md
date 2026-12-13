# v0.3.1 专项验收报告 — 跨项目完整性 · 状态机 · 导入事务 · 审计追溯

> 报告类型：专项技术改造验收
> 基线版本：v0.3.0 / tag `v0.3.0` / main `ce487c2`
> 实施分支：`fix/v0.3.1-integrity-hardening`
> 迁移 head：`0010_v031_integrity_hardening`
> 证据来源：本分支真实代码、真实 PostgreSQL 集成测试、真实 Alembic 迁移、真实前端构建。
> CI / PR / Tag / Release 证据在合并后补齐，见 §9。

---

## 1. 基线与最终 SHA

| 项 | 值 |
|---|---|
| 基线 main SHA | `ce487c2` |
| 基线 tag | `v0.3.0`（VERSION `0.3.0`） |
| 基线回归 | 原有 32 用例全绿 |
| 实施分支 | `fix/v0.3.1-integrity-hardening` |
| 目标版本 | `0.3.1` |
| 工作树（提交前） | 29 变更（30 文件 staged 统计，含删除/重命名计入） |
| 分支提交 SHA | `eb85617883199843d900bdd1077e5c178c060d23` |
| PR | #9 https://github.com/yaoyongli1974-dotcom/xiangmu/pull/9（已合并） |
| 合并提交（main） | `a799ff1bcfc92c6624c50c2967c6e147f7eb29b3` |
| Tag | `v0.3.1`（annotated，指向 a799ff1） |
| GitHub Release | https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.3.1 |

## 2. P0 阻断项关闭情况

| # | P0 项 | 状态 | 证据 |
|---|---|---|---|
| P0-1 | 同租户跨项目关联可写入 | **关闭** | 服务层 `ensure_system_in_project`/`ensure_task_in_project` + DB 项目+租户复合外键；`test_v031_integrity.py`(9) |
| P0-2 | 跨租户数据访问成功 | **关闭** | 既有 RLS 未削弱；新表 `engineering_status_history` FORCE RLS；`test_v031_audit.py` 租户隔离用例 |
| P0-3 | 状态可绕过状态机任意修改 | **关闭** | PATCH 移除 `status`；仅 `/transitions` 入口；`test_v031_state_machine.py`「PATCH 不能改状态」 |
| P0-4 | 并发状态转换导致非法/丢更新 | **关闭** | 同事务 + `SELECT FOR UPDATE`；并发双线程仅 1 成功用例 |
| P0-5 | 导入出现未声明部分提交 | **关闭** | 全批原子；`test_v031_import.py` 全批回滚用例 |
| P0-6 | 并发导入绕过唯一约束 | **关闭** | DB 唯一索引最终防线 + `IntegrityError` 回滚转稳定错误 |
| P0-7 | 业务数据与审计不一致 | **关闭** | 审计同事务；非法转换无成功审计用例 |
| P0-8 | migration 丢数据或 RLS 失效 | **关闭** | 迁移前只读预扫描中止机制；`test_migration_*`+`test_rls_migrations` 7 通过 |
| P0-9 | 现有关键回归失败 | **关闭** | 全量 196 全绿 |

**P0 = 0（全部关闭）**

## 3. P1 质量项关闭情况

| # | P1 项 | 状态 | 证据 |
|---|---|---|---|
| P1-1 | 导入异常稳定可理解错误 | **关闭** | 结构化 `error_details[{row,field,type,message}]` + 稳定错误码 |
| P1-2 | 审计变更字段完整准确 | **关闭** | `build_diff` 仅记录实际变更；`test_v031_audit.py` |
| P1-3 | 导入行数上限与性能基线 | **关闭** | `MAX_IMPORT_ROWS=1000`；去除 `limit=100000` 全量预加载改 `IN` 查询 |
| P1-4 | 数据扫描工具可输出历史异常清单 | **关闭** | `scripts/scan_data_integrity.py`（只读，零发现） |
| P1-5 | 文档与代码/API/Release 一致 | **关闭** | 本文档 + RELEASE_NOTES + ENGINEERING_INTEGRITY_HARDENING_v0.3.1 + SCHEMA/AUDIT/FOUNDATION 更新 |

**无未解释 P1。**

## 4. 修改文件清单（关键）

**后端实现**
- `backend/app/modules/equipment/schemas.py`：三个状态矩阵 + `can_transition` + `StatusTransitionRequest/Result` + `ImportRowError`；更新 Schema 移除 `status`。
- `backend/app/modules/equipment/models.py`：新增 `EngineeringStatusHistory`。
- `backend/app/modules/equipment/integrity.py`（新）：`ensure_system_in_project` / `ensure_task_in_project`。
- `backend/app/modules/equipment/service.py`：create/update 全路径归属校验；`_apply_transition` 同事务状态机引擎；`transition_equipment/point/record`；导入上限/批内去重/IN 查询/IntegrityError 处理/结构化错误/审计。
- `backend/app/modules/equipment/repository.py`：`get_*_for_update`、`existing_*_codes`。
- `backend/app/modules/equipment/router.py`：3 个 `/transitions` 路由。
- `backend/app/modules/audit/diff.py`（新）：`build_diff` / `is_sensitive` / 脱敏。
- `backend/scripts/scan_data_integrity.py`（新）：只读完整性扫描。

**数据库迁移**
- `backend/alembic/versions/0010_v031_integrity_hardening.py`（新）。

**测试**
- 新增：`test_v031_integrity.py`(9) `test_v031_state_machine.py`(11) `test_v031_import.py`(8) `test_v031_audit.py`(8) = **36**。
- 更新：`test_v030_engineering.py`（3 处状态 PATCH 改走 transitions）、`test_migration_fresh_install.py`/`test_migration_upgrade.py`（HEAD→0010）、`test_rls_migrations.py`（加入 `engineering_status_history`）。

**前端**
- `api/equipment.ts`（3 个 transition 函数）、`api/types.ts`（新增 transition 类型、移除 update.status）、`pages/ProjectEngineeringTab.tsx`（完成记录改走 transition）、`test/engineering-tab.test.tsx`（mock）。

**文档**
- 新增 `docs/RELEASE_NOTES_v0.3.1.md`、`docs/ENGINEERING_INTEGRITY_HARDENING_v0.3.1.md`、根 `CHANGELOG.md`。
- 更新 `docs/DATABASE_SCHEMA.md`、`docs/AUDIT_POLICY.md`、`docs/ENGINEERING_DATA_FOUNDATION.md`。
- 版本：`VERSION`、`backend/pyproject.toml`、`frontend/package.json` → `0.3.1`。

## 5. 数据库迁移 0010 与约束变化

- 新增 `(id, project_id, tenant_id)` 唯一键（engineering_systems / equipment / location_points / construction_records / project_tasks）。
- 引用外键从「租户复合」升级为「项目+租户复合」：
  - equipment.system_id、location_points.system_id → engineering_systems(id, project_id, tenant_id)
  - construction_records.point_id/equipment_id/task_id → 对应表(id, project_id, tenant_id)
  - ON DELETE RESTRICT。
- 三表 `status` CHECK 约束（枚举合法值）。
- 新表 `engineering_status_history`：RLS FORCE + 租户不可变触发器 + 父对象一致性触发器 + app_runtime/backup 授权，REVOKE UPDATE/DELETE。
- 迁移前只读预扫描：发现跨项目关联即中止并打印清单（不自动改写）。
- 降级恢复 v0.3.0 租户外键。

## 6. API 变化与兼容性

- 新增：`POST /api/v1/equipment/{id}/transitions`、`/points/{id}/transitions`、`/construction-records/{id}/transitions`。
- 行为变更：PATCH 不再接受 `status`；状态变更须走 `/transitions`（前端已改）。
- 兼容：导入结果在原 `{imported, errors}` 基础上新增字段，向后兼容。
- 前端：完成施工记录由 `updateRecord({progress,status})` 改为 `transitionRecord({to_status:'completed'})`。

## 7. 测试结果（真实执行）

| 套件 | 命令 | 结果 |
|---|---|---|
| 后端全量 | `.venv/bin/python -m pytest tests -q` | **196 passed** (29.26s) |
| 迁移 fresh/upgrade/RLS | `pytest tests/db/test_migration_fresh_install.py test_migration_upgrade.py test_rls_migrations.py -q` | **7 passed** |
| ruff | `ruff check app tests scripts` | **All checks passed!** |
| mypy strict | `mypy app` | **Success: no issues in 82 files** |
| 前端 vitest | `npx vitest run` | **9 files / 24 tests passed** |
| 前端 typecheck/build | `npx tsc -b` / `npm run build` | exit 0 / built 3118 modules |
| 数据扫描 | `scan_data_integrity.py` | **零发现，EXIT=0** |
| 版本一致性 | `check_version_consistency.sh` | **PASS (0.3.1)** |

新增测试 36：跨项目 9、状态机 11、导入 8、审计 8。覆盖任务书 §7.1–§7.4 所列场景（跨项目引用、跨租户 ID、状态合法/非法/未授权/缺原因/前置条件/并发/PATCH 绕过/审计原子、空批/最大/超限/批内重复/DB 重复/无效外键/中途异常/全批回滚/行级错误、审计 diff/脱敏/租户隔离/只读）。

## 8. 批量导入性能与并发 / 审计一致性

- 批量导入：上限 1000 行；去除 100000 全量预加载，改批次编码 `IN` 查询（索引驱动）；全批原子；`IntegrityError` 统一回滚转稳定错误。
- 并发状态：`SELECT FOR UPDATE` 行锁 + 同事务；并发双线程用例证明仅 1 成功、仅 1 条历史/审计。
- 审计：before/after 仅变更字段、敏感脱敏、同事务、非法转换无成功审计、导入含 batch_id/行数/结果。

## 9. CI / PR / Tag / Release 证据

| 项 | 状态 |
|---|---|
| 远程分支推送 | ✅ `origin/fix/v0.3.1-integrity-hardening`（HEAD eb85617） |
| PR → main | ✅ #9 已合并（merge commit a799ff1） |
| CI 最终 SHA（PR #9） | ✅ 18/18 全绿：lint-backend、typecheck-backend、test-unit、test-integration(pg:17)、test-security-rls、test-migrations(fresh+upgrade)、test-multiworker-rate-limit、build-frontend、build-docker、secret-scan、dependency-scan(pip-audit+npm audit)、semgrep、filesystem-scan、sbom |
| Release 工作流（tag v0.3.1） | ✅ 全绿：version consistency gate、CI(full gate)、release SBOM、build and push images、GitHub Release |
| Tag `v0.3.1` | ✅ 已创建并推送 |
| GitHub Release | ✅ 已发布 https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.3.1 |

证据链接（PR #9 CI run）：https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49134278482
Release run（tag v0.3.1）：https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49134713990

## 10. 未解决风险与后续

- 前端 `package-lock.json` 版本号仍为旧值（预存，不在版本一致性脚本校验范围内，不影响构建）；后续统一。
- 设备批量导入仍为 JSON 行导入，文件上传顺延。
- 历史数据：迁移预扫描目前零发现；生产升级前须对真实库执行 `scan_data_integrity.py` 并隔离无法安全修复记录。

## 11. 最终结论

- **P0 = 0**（9/9 关闭，含真实测试证据）
- **无未解释 P1**（5/5 关闭）
- 新增测试全部通过；后端 196、前端 24、迁移/RLS 7、lint/typecheck/build clean；扫描零发现；版本一致。

**结论：PASS**

- **P0 = 0**（9/9 关闭，含真实测试证据）
- **无未解释 P1**（5/5 关闭）
- 新增测试全部通过；后端 196、前端 24、迁移/RLS 7、lint/typecheck/build clean；扫描零发现；版本一致。
- CI 对最终合并 SHA 全绿；PR #9 已合并到 main；Tag `v0.3.1` / Release 与最终提交一致（见 §9）。
- 工作树干净。
