# v0.6.0 安全与隔离报告（SECURITY_REPORT）

生成时间：2026-12-16　|　执行者：OpenCode　|　范围：v0.6.0 新增调试验收闭环及其对既有安全模型的触碰

## 1. 方法

- 全部结论来自**真实执行**的测试与真实代码审阅，测试运行在真实 PostgreSQL 17（`localhost:55432`，应用角色 `app_runtime`，RLS FORCE 生效）上。
- 命令：`cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 .venv/bin/python -m pytest -q tests` → **297 passed**（含 `tests/security/` **57 passed**、`tests/db/`、`tests/integration/`）。
- 审阅对象：`backend/app/modules/commissioning/{models,service,router,schemas}.py`、迁移 `0014_v060_commissioning.py`、`app/modules/tenancy/catalog.py`、`app/core/tenant_dependencies.py`。

## 2. 租户与项目隔离

| 控制点 | 实现 | 证据 |
| --- | --- | --- |
| RLS | 4 张新表（`commissioning_tasks`/`commissioning_items`/`commissioning_history`/`acceptances`）`ENABLE + FORCE RLS`，策略按 `tenant_id`，与既有表同构 | `test_v060_constraints.py::test_new_tables_force_rls_and_policy`、`test_rls_migrations.py` |
| 会话上下文 | 沿用既有 `app_current_tenant()` 会话变量机制，新查询全部通过 `tenant_access` 依赖取得会话，不新开连接路径 | `tests/security/test_rls_missing_context.py`、`test_rls_connection_pool.py`（57 套件内） |
| 跨租户引用 | 新表全部带 `tenant_id` 且外键含 tenant 维度；直接跨租户写入被数据库拒绝 | `test_v060_constraints.py::test_cross_tenant_reference_rejected` |
| 跨项目引用 | 调试任务/验收/问题对象引用均为 `(project_id, tenant_id)` 复合外键；服务层 `_require_in_project` 再校验一次 | `test_v060_constraints.py` 复合 FK 用例、`test_v060_integrity.py::test_cross_project_object_reference_rejected`（422 `commissioning_object_mismatch`）、`test_v060_upgrade_drill.py` 升级后 FK 校验 |
| 越权访问 | 外租户任务 GET 返回 404（不泄露存在性），member 无 `commissioning.execute` → 403 `permission_denied`，无 `acceptance.manage` → 403 | `test_v060_integrity.py`（403/404 用例）、`tests/security/test_authz_idor.py` |
| 附件证据 | `entity_attachments.entity_type` CHECK **只放宽**（新增 commissioning_task/commissioning_item/acceptance），不收窄既有值；附件仍走既有按实体归属的访问校验 | 迁移 0014、`test_file_access.py`（57 套件内） |

**结论：P0 隔离缺陷 = 0。** 未发现任何仅靠 API 层过滤、数据库层可绕过的路径。

## 3. 权限模型

- 权限目录 59 → **64**（新增 `commissioning.read/manage/execute`、`acceptance.read/manage`），种子与 `catalog.py` 在迁移与代码两处一致（`test_migration_fresh_install.py`、`test_rls_migrations.py` 断言 64）。
- 端点级依赖：全部 15 个新端点声明 `tenant_access(...)` 权限（`commissioning.read/manage/execute`、`acceptance.read/manage`）；状态动作（execute/cancel/retest/submit/decide）各自要求 manage/execute，**不存在**通用 PATCH status 通道。
- 内置角色分配：owner/admin/project_manager 全 5 项，quality_inspector 4 项，member/viewer 2 项（`catalog.py`）。
- **已知限制（受控，非本版引入的绕过）**：`app/core/tenant_dependencies.py` 的 `load_permissions` 未传 `project_membership_id`，project-scope 内建角色的权限不会进入 `Principal.permissions`；且邀请端点拒绝 project-scope 角色。该方向是**拒绝而非放行**（宁可 403 也不越权），本版未改动既有解析路径（ADR-008 / GAP-060-001），登记 P1 受控项，目标 v0.7.0。
- 自审限制：验收 `submitter ≠ decider`（422 `acceptance_self_review_forbidden`，DB 层无强制，服务层执行）；问题复测沿用既有 `reinspection_self_forbidden` 策略。均被集成测试覆盖。

## 4. 状态机、并发与防篡改

- 状态转换全部在 `commissioning/service.py` 服务层完成，非法跳转 409 `commissioning_invalid_transition`；已决策任务/已签署验收不可再写（409），测试断言 history 保持不变。
- `commissioning_history` 对运行时角色仅 `INSERT,SELECT`（迁移 0014 `REVOKE UPDATE, DELETE`），`test_v060_constraints.py` 直接 UPDATE/DELETE 均被数据库拒绝 → **原测试结论不可被复测覆盖**。
- 乐观锁：`Acceptance.version`，冲突 409 `acceptance_version_conflict`；并发 decide 测试断言单一赢家（`[200,409,409,409]`、最终 version=3）。
- 事务边界：执行 + 检查项结果 + issue 登记 + history + 审计在同一事务，issue code 冲突整体回滚（task 仍 planned）——`test_v060_integrity.py`。
- DB CHECK 兜底：status/result 一致性、fail 必须有 issue、验收恰好一个对象、时间戳一致性（`test_v060_constraints.py` 10 项，全部真实 PG 执行）。

## 5. 审计与敏感信息

- 关键动作（create/update/execute/cancel/retest/submit/decide）均调用 `record_audit`，与业务写入同事务（沿用既有机制，`test_audit_transaction.py`）。
- 审计 `metadata` 实查仅含业务字段：`task_code`、`version`、`code`、`status`、`project_id`（`grep metadata= app/modules/commissioning/service.py`）。
- 新代码**无** `password|token|secret|api_key` 字样（grep 全文 0 命中），未向日志/审计写入凭证或个人敏感数据。

## 6. 自动化扫描（本地未执行项，如实标注）

| 扫描 | 本地状态 | 命令 / 结果 |
| --- | --- | --- |
| gitleaks（secret-scan） | **未执行** | 本地无 `gitleaks` 二进制；由 CI `secret-scan` job（gitleaks 8.30.1，fetch-depth 0）执行，需以 PR CI 结果取证 |
| semgrep | **部分执行** | 本地 semgrep 1.189.0：`--config p/python --severity ERROR backend/app` → **Ran 55 rules on 106 files: 0 findings**；官方 CI job 用 `--config auto`（informational，continue-on-error），本地 `--config auto` 因引擎崩溃未出结果，需 CI 取证 |
| pip-audit | **已执行（本地）** | `python -m pip_audit --local --skip-editable --desc` → 6 漏洞 / 2 包：`mcp 1.29.0`（5 条 CVE，修 1.30.0/2.2.0）、`wcmatch 8.5.2`（1 条，修 11.2）。**二者均为本地 .venv 中 `semgrep 1.189.0` 带入的传递依赖，不在 `pyproject.toml` 运行时依赖内**（`importlib.metadata.requires('xiangmu-backend')` 不含 mcp；`mcp` 仅 `Required-by: semgrep`），不进入生产镜像；CI dependency-scan 以干净环境安装 pyproject 依赖审计，须 CI 取证 |
| npm audit | **已执行** | `cd frontend && npm audit --omit=dev` → **found 0 vulnerabilities** |
| filesystem-scan / sbom | **未执行** | 由 CI job 执行 |
| 依赖锁定 | 未新增任何依赖（v0.6.0 后端零新增依赖；前端新增仅使用既有 antd/react-query） | `backend/pyproject.toml`、`frontend/package.json` diff（仅版本号） |

> 上述扫描**必须**在 PR CI 全绿后才可写入发布结论；在此之前本报告不宣称"扫描通过"。

## 7. 结论

- **P0 = 0**：无租户/项目隔离绕过、无权限提升、无历史篡改路径、无敏感信息泄漏。
- **P1 = 1（受控）**：GAP-060-001 项目级内建角色权限不生效——方向为拒绝而非放行，不构成本版新增风险面，已在 `DOMAIN_GAP_ANALYSIS.md`、`RISK_REGISTER.md`、`VERSION_PLAN.md` 登记，目标 v0.7.0。
- 待 CI 完成的证据：gitleaks / semgrep / dependency-scan / filesystem-scan / sbom（§6）。
