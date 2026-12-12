# v0.1.0 验收矩阵
> 状态：已回填（仍有未执行项） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[实施计划](./V010_IMPLEMENTATION_PLAN.md)、[测试策略](../quality/TEST_STRATEGY.md)、[质量门禁](../quality/QUALITY_GATE.md)、[V010 基线](./V010_BASELINE.md)

## 1. 用途与规则

本矩阵把任务书第二十节 A–F 的验收条目逐条落到可执行的测试文件、测试函数、命令、断言与证据类型。矩阵是 v0.1.0 验收的唯一状态台账：**没有本表记录的执行不算验收，没有证据路径的"通过"不算通过。**

- 本表条目按任务书 A–F 的结构与数量（A 7、B 8、C 6、D 5、E 8、F 7，合计 41）转写为可测表述；仓库未保存任务书原文，若条目文字与原文有差异，以任务书原文为准并回填本表。
- 状态只允许下表取值。`已验证` 必须附测试文件::函数或命令；`部分已验证` 必须写明未覆盖的断言；`未执行` 不得写成"通过"。
- 测试函数名是契约：实现时必须创建同名文件与函数，或经评审后同步修改本表，禁止"跑了别的测试也算"。
- 禁止把单元测试结果冒充集成/安全结果；禁止把"手工点过页面"记为自动化通过。

### 1.1 状态图例

| 状态 | 含义 | 允许的下一步 |
| --- | --- | --- |
| 已验证 | 有自动化测试或现场探针证据，且覆盖条目 | 由复核人抽查 |
| 部分已验证 | 条目部分断言有证据，剩余部分未覆盖 | 补齐后转"已验证" |
| 未执行 | 本轮尚未运行；E/F 项的"本地等价已验证"只是备注，不等于 CI/发布证据通过 | 执行并采集证据 |
| 失败 | 命令失败或断言不符 | 修复后重跑，保留失败证据 |
| 阻塞 | 环境/依赖缺失导致无法执行 | 记录阻塞原因与解除条件 |

### 1.2 证据类型

| 证据类型 | 内容要求 |
| --- | --- |
| pytest 日志 | 命令、commit、时间戳、`-q` 输出、失败堆栈 |
| JUnit XML | CI 归档的 `junit.xml`，含用例名与耗时 |
| 覆盖率报告 | `coverage.xml` 与阈值结果 |
| SQL 输出 | `psql` 命令与原始结果，含角色与数据库名 |
| CI 运行 | 工作流名称、run id、commit、结论 |
| 归档报告 | 备份校验、恢复验证、演练记录的文件路径与哈希 |
| 构建产物 | 镜像 digest、前端构建目录哈希 |

## 2. A 表：功能验收（7 项）

| ID | 验收条目 | 测试文件::测试函数 / 命令 | 期望断言 | 证据类型 | 负责人 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| A-01 | 登录、刷新、登出、会话过期与撤销形成完整闭环 | `tests/integration/test_auth_flow.py::test_register_login_me_refresh_logout`；`tests/security/test_session_revocation.py::test_logout_revokes_access_and_refresh_tokens`；`test_refresh_rotation_invalidates_previous_token` | 登录 200；refresh 轮换 200；响应体不含 refresh_token；旧刷新 Cookie 重放 401 `refresh_reuse`；logout 204；登出后 me/refresh 401 | pytest 日志 | 后端 | 已验证 |
| A-02 | 租户创建、当前租户读取、配置修改真实持久化 | `tests/integration/test_project_flow.py::test_create_second_tenant_and_path_tenant_switch` | 创建 201；列表/详情可读；PATCH 成功路径未覆盖 | pytest 日志 | 后端 | 部分已验证 |
| A-03 | 租户成员邀请、接受、停用与角色分配可追溯 | `tests/integration/test_auth_flow.py::test_membership_invite_and_role_update`；`tests/integration/test_tenant_switch.py::test_switch_to_suspended_membership_is_forbidden` | 邀请 201；重复 409；角色更新 200；停用生效；接受/审计追溯未完整覆盖 | pytest 日志 | 后端 | 部分已验证 |
| A-04 | 组织树创建、移动、停用，环路被拒绝 | `tests/integration/test_project_flow.py::test_organization_tree_crud` | 树层级正确；重复 409；父节点不可删；移动/环路未覆盖 | pytest 日志 | 后端 | 部分已验证 |
| A-05 | 项目创建、租户内编号唯一、列表按成员范围过滤 | `tests/integration/test_project_flow.py::test_project_lifecycle` | 创建、列表、重复 409；`PRJ-2026-0001` 编号格式未断言 | pytest 日志 | 后端 | 部分已验证 |
| A-06 | 项目成员添加、项目角色绑定、退出保留历史 | `tests/integration/test_project_flow.py::test_project_members_add_and_remove` | 添加 201、角色 viewer、移除 204；`exit_at` 历史未断言 | pytest 日志 | 后端 | 部分已验证 |
| A-07 | 文件上传、元数据、下载、软删除闭环 | `tests/integration/test_file_access.py::test_upload_download_delete_roundtrip`；`tests/acceptance/test_acceptance_smoke.py::test_acceptance_journey` | 上传 201；SHA-256 匹配；下载字节一致；删除后下载 404 | pytest 日志 | 后端 | 已验证 |

## 3. B 表：租户隔离与权限负面用例（8 项）

| ID | 验收条目 | 测试文件::测试函数 / 命令 | 期望断言 | 证据类型 | 负责人 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| B-01 | 租户 A 用户读取租户 B 项目 ID | `tests/security/test_authz_idor.py::test_other_tenant_cannot_read_or_mutate_project`；`tests/security/test_rls_isolation.py::test_project_rows_are_isolated_by_tenant` | 404；数据库查询零行 | pytest 日志 | 安全 | 已验证 |
| B-02 | 租户 A 用户更新/删除租户 B 项目 | `tests/security/test_authz_idor.py::test_other_tenant_cannot_read_or_mutate_project`；`tests/security/test_rls_write_policy.py::test_cross_tenant_update_and_delete_affect_zero_rows` | 404；目标行未变化；数据库 rowcount=0 | pytest 日志 | 安全 | 已验证 |
| B-03 | 请求体或请求头伪造 `tenant_id` | `tests/security/test_authz_idor.py::test_tenant_id_in_body_is_ignored` | 服务端以 JWT 为准；资源落在当前租户 | pytest 日志 | 安全 | 已验证 |
| B-04 | 无租户成员资格的用户访问租户资源 | `tests/security/test_authz_idor.py::test_other_tenant_cannot_touch_tenant_endpoints`；`tests/integration/test_tenant_switch.py::test_switch_to_foreign_tenant_is_forbidden` | 403；不签发目标租户 token | pytest 日志 | 安全 | 已验证 |
| B-05 | 非项目成员访问项目数据 | 未找到独立自动化用例 | 列表不可见；详情 404；写操作 403 | pytest 日志 | 安全 | 未执行 |
| B-06 | 普通成员调用管理员接口（角色、成员、租户配置） | `tests/integration/test_project_flow.py::test_member_role_cannot_create_project` | 项目创建 403 + `security.denied` 审计；其他管理员端点未逐一覆盖 | pytest 日志 | 安全 | 部分已验证 |
| B-07 | 已停用成员、已撤销会话、已退出项目仍尝试访问 | `tests/security/test_session_revocation.py::test_disabled_membership_invalidates_live_token`；`test_logout_revokes_access_and_refresh_tokens`；`test_refresh_rotation_invalidates_previous_token` | 停用 403；登出后 401；旧刷新令牌重放 401 `refresh_reuse` 并撤销家族；项目退出后访问未覆盖 | pytest 日志 | 安全 | 部分已验证 |
| B-08 | 跨租户或跨项目文件下载 | `tests/security/test_authz_idor.py::test_other_tenant_cannot_download_file` | 404；不返回字节 | pytest 日志 | 安全 | 已验证 |

## 4. C 表：迁移与数据一致性（6 项）

| ID | 验收条目 | 测试文件::测试函数 / 命令 | 期望断言 | 证据类型 | 负责人 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| C-01 | 空库 fresh install 升级到 head | `tests/db/test_migration_fresh_install.py::test_fresh_install_upgrade_head` | `alembic upgrade head` 成功；表、权限、策略、触发器存在 | pytest 日志 | 数据库 | 已验证 |
| C-02 | 降级到 base 后重新升级 | `tests/db/test_migration_upgrade.py::test_upgrade_from_0003_to_head_then_downgrade` | downgrade 全部成功；再 upgrade 成功；head=`0007_session_rotation` | pytest 日志 | 数据库 | 已验证 |
| C-03 | seed 幂等（权限、内置角色、首个租户） | 未找到独立幂等测试 | 连续两次执行行数不变；无重复角色/权限 | pytest 日志 | 数据库 | 未执行 |
| C-04 | 每张租户表存在隔离策略且强制 RLS | `tests/db/test_rls_migrations.py::test_every_tenant_table_has_forced_rls_and_policy`；`test_tenants_and_membership_bootstrap_policies` | 8 张租户表各有 1 条 FOR ALL 隔离策略；`tenants`/成员/会话 bootstrap；`relforcerowsecurity=true` | SQL 输出 | 数据库 | 已验证 |
| C-05 | `tenant_id` 不可被 UPDATE 改写 | `tests/security/test_rls_write_policy.py::test_tenant_id_is_immutable`；`tests/db/test_rls_migrations.py::test_tenant_immutability_and_audit_triggers` | 触发器抛错；行 tenant_id 不变；`sessions` 按设计排除 | pytest 日志 | 数据库 | 已验证 |
| C-06 | 迁移失败回滚与应用版本/迁移版本守卫 | 未找到独立测试 | 失败迁移不留下半成品；revision 不匹配时 readiness 503 | pytest 日志 | 数据库 | 未执行 |

## 5. D 表：安全专项（5 项）

| ID | 验收条目 | 测试文件::测试函数 / 命令 | 期望断言 | 证据类型 | 负责人 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| D-01 | 暴力破解限流、账户锁定、统一错误防枚举 | `tests/integration/test_auth_flow.py::test_login_lockout_after_repeated_failures`；`test_failed_login_is_audited` | 连续失败后 429；恢复后 200；失败审计；未知用户/错误密码一致性未独立断言 | pytest 日志 | 安全 | 部分已验证 |
| D-02 | `app_runtime` 无法绕过 RLS 直连读写他租户 | `tests/security/test_rls_runtime_role.py::test_runtime_role_is_not_superuser_or_bypassrls`；`tests/security/test_rls_isolation.py`；`tests/security/test_rls_missing_context.py` | 无上下文零行；他租户零行；`rolsuper=false`、`rolbypassrls=false` | SQL 输出 | 安全 | 已验证 |
| D-03 | 路径穿越、类型伪造、超大文件、双扩展名 | `tests/integration/test_file_access.py::test_filename_traversal_is_neutralized`；`test_disallowed_mime_and_empty_file`；`test_size_limit_is_enforced` | `../` 被中和；MIME 415；空文件 422；超大 413 | pytest 日志 | 安全 | 已验证 |
| D-04 | 审计不可更新、不可删除 | `tests/security/test_rls_runtime_role.py::test_runtime_role_cannot_update_or_delete_audit`；`tests/db/test_rls_migrations.py::test_runtime_grants_and_audit_append_only` | UPDATE/DELETE/TRUNCATE 42501；审计仅 SELECT/INSERT | SQL 输出 | 安全 | 已验证 |
| D-05 | 安全响应头、CORS 白名单、错误不泄漏堆栈 | 未找到独立测试 | 含 `nosniff`、`DENY`、CSP；非白名单 Origin 无 CORS 头；500 无堆栈 | pytest 日志 | 安全 | 未执行 |

## 6. E 表：部署、备份与恢复（8 项）

| ID | 验收条目 | 测试文件::测试函数 / 命令 | 期望断言 | 证据类型 | 负责人 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| E-01 | Compose 构建并启动 db/migrate/api/frontend | `docker compose -p xme2e up -d --build`；`docker compose -p xme2e ps`；`curl -fsS http://127.0.0.1:8080/healthz` | postgres healthy；migrate Exited(0)；api healthy；web up；nginx :8080 返回 200 `{"status":"ok"}` | 命令输出 | 运维 | 已验证（当前代码重建的 compose 栈实测） |
| E-02 | readiness 同时校验数据库与迁移版本 | `curl -fsS http://127.0.0.1:8080/readyz`；`curl -fsS http://127.0.0.1:8080/api/v1/version` | 正常 200 `{"status":"ready"}`；version 200 `0.1.0`；DB 断开/版本落后 503 未验证；`/api/v1/healthz` 为 404 | 命令输出 | 运维 | 部分已验证（正常路径通过，异常路径未验证） |
| E-03 | 备份为 custom format、校验和、哈希、加密 | `bash scripts/dr_drill.sh`；`artifacts/dr_drill-20261212T155546Z.json` | custom 备份可恢复；同目录生成 `.sha256`；age 加密未执行 | 归档报告 | 运维 | 部分已验证（备份/恢复通过，加密未执行） |
| E-04 | 恢复到新库并验证数据、RLS、角色 | `bash scripts/dr_drill.sh`；`artifacts/dr_drill-20261212T155546Z-verify.json` | 恢复到 `dr_restore`；迁移版本 `0007_session_rotation` 一致；9 项检查通过；跨租户 0 行；verify suite pass | SQL 输出 | 运维 | 已验证（最新演练） |
| E-05 | 容器非 root、无特权、根文件系统只读（可行处） | 未执行 | UID 非 0；无 privileged；无 docker.sock 挂载 | CI 运行 | 运维 | 未执行 |
| E-06 | 密钥运行时注入，缺失即失败 | 未执行 | 缺 `JWT_SECRET` 启动失败且不打印值 | pytest 日志 | 安全 | 未执行 |
| E-07 | 镜像升级与回滚（含迁移） | 未执行 | 新镜像 readiness 通过；回滚可用；数据未丢 | CI 运行 | 运维 | 未执行 |
| E-08 | 私有化单租户初始化与首次登录 | `tests/acceptance/test_acceptance_smoke.py::test_acceptance_journey`；compose 手工注册/登录 | 注册建租户 201；首次登录成功；单租户专属流程未独立覆盖；compose 默认未 seed 演示账号 | pytest 日志 | 运维 | 部分已验证（注册/登录通过；演示账号需 SEED_DEMO） |

## 7. F 表：质量与发布证据（7 项）

| ID | 验收条目 | 测试文件::测试函数 / 命令 | 期望断言 | 证据类型 | 负责人 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| F-01 | 后端 lint、类型、单测在 CI 全绿 | `cd backend && ruff check app tests && mypy app && .venv/bin/python -m pytest -q` | ruff clean；mypy strict clean（56 files）；73 passed；CI 未实跑 | pytest 日志 | 后端 | 未执行（待 CI；本地 ruff/mypy/pytest 通过） |
| F-02 | 覆盖率门槛（后端语句 ≥80%，核心权限/隔离 ≥90%） | `pytest --cov=app --cov-fail-under=80` | 总覆盖率达标；核心模块分支覆盖达标 | 覆盖率报告 | 后端 | 未执行 |
| F-03 | 依赖漏洞扫描无未豁免高危 | `pip-audit --local --skip-editable`；`npm audit --omit=dev --audit-level=high`；gitleaks；`trivy image` + `.trivyignore.yaml` | pip/npm/gitleaks 本地通过；trivy 0.77.0 下 api 剩余 Python 0 条/Debian 0 行、web 0 CRITICAL/HIGH；11 个唯一 CVE 时间盒豁免；CI 未实跑 | 命令输出 | 安全 | 部分已验证（本地扫描通过；CI 未实跑） |
| F-04 | 迁移 fresh install 与 upgrade 双路径在 CI 执行 | `tests/db/test_migration_fresh_install.py`；`tests/db/test_migration_upgrade.py` | 两条路径本地通过；`alembic heads` 单 head；CI 未实跑 | pytest 日志 | 数据库 | 未执行（待 CI；本地迁移测试通过） |
| F-05 | 前端真实壳 E2E：登录→项目→成员 | `cd frontend && npx playwright test e2e/shell.spec.ts` | 登录成功；项目列表来自 API；添加成员成功；无 mock 路由 | 归档报告 | 前端 | 未执行 |
| F-06 | 文档与版本一致性：基线、矩阵、发布清单引用一致 | `bash scripts/check_version_consistency.sh` | 基线 commit 一致；版本号一致；41 条验收无缺失；链接可解析 | 命令输出 | 文档 | 未执行 |
| F-07 | tag、commit、镜像 digest、SBOM 与发布证据对应 | `bash scripts/collect_release_evidence.sh` | tag 指向发布 commit；镜像 digest 匹配；SBOM 生成 | 归档报告 | 发布 | 未执行 |

## 8. 与质量门禁的映射

| 质量门禁 | 覆盖的验收表 | 阻断规则 |
| --- | --- | --- |
| 设计门禁 | 本矩阵结构、RLS 设计、威胁模型 | 缺 RLS 或审计设计即否决 |
| 编码门禁 | A 表、F-01 | lint/type 失败即否决 |
| 测试门禁 | A、B、C、D、F-02、F-05 | B 表任一失败即否决 |
| 安全门禁 | B、D、E-06、F-03 | 跨租户或文件越权即否决 |
| 数据门禁 | C、E-03、E-04 | 迁移不可回滚或恢复失败即否决 |
| 发布门禁 | E、F、[发布检查清单](../release/V010_RELEASE_CHECKLIST.md) | 任一项未执行即 NOT READY |

## 9. 执行与回填规则

1. 执行人先在本表将状态改为"执行中"，执行后附证据路径；复核人抽查原始输出。
2. 证据必须包含：commit、命令、时间戳、环境（容器镜像/DB 版本）、原始结果。缺一项视为证据不完整。
3. 失败不得改为"通过"；修复后保留失败与通过两份证据，并在备注列写明修复 commit。
4. 环境阻塞时标记"阻塞"，写明缺失依赖与解除条件；不得以"环境问题"长期挂起。
5. 发布前由非实现者复核 B、C、D 三表；复核人签字记录在[发布检查清单](../release/V010_RELEASE_CHECKLIST.md)。
6. 当前回填结果：16 条"已验证"、12 条"部分已验证"、13 条"未执行"（其中 E/F 若干条备注了本地等价验证，但 GitHub Actions/浏览器 E2E/覆盖率等发布证据未完成）。未执行项不得对外宣称通过。

## 10. 数量校验

| 表 | 条目数 | 本文件实际行数 | 结论 |
| --- | --- | --- | --- |
| A 功能 | 7 | 7 | 一致 |
| B 隔离与权限 | 8 | 8 | 一致 |
| C 迁移与数据 | 6 | 6 | 一致 |
| D 安全 | 5 | 5 | 一致 |
| E 部署与恢复 | 8 | 8 | 一致 |
| F 质量与发布 | 7 | 7 | 一致 |
| 合计 | 41 | 41 | 一致 |

复核命令：

```bash
# 统计各表条目数（读取本文件）
grep -c '^| A-' docs/implementation/V010_ACCEPTANCE_MATRIX.md
grep -c '^| B-' docs/implementation/V010_ACCEPTANCE_MATRIX.md
grep -c '^| C-' docs/implementation/V010_ACCEPTANCE_MATRIX.md
grep -c '^| D-' docs/implementation/V010_ACCEPTANCE_MATRIX.md
grep -c '^| E-' docs/implementation/V010_ACCEPTANCE_MATRIX.md
grep -c '^| F-' docs/implementation/V010_ACCEPTANCE_MATRIX.md

# 查看已回填状态
grep -n '已验证\|部分已验证\|未执行' docs/implementation/V010_ACCEPTANCE_MATRIX.md
```

## 11. 当前结论

截至 2026-12-12，本矩阵 41 条中 16 条"已验证"、12 条"部分已验证"、13 条"未执行"。新增验证包括：认证刷新 Cookie 轮换与复用检测（A-01/B-07）、compose 真实栈健康与版本端点（E-01/E-02）、灾备演练重跑（E-04）、镜像扫描（F-03）。仍缺 GitHub Actions 实跑、Playwright 浏览器 E2E、覆盖率数字、加密备份演练，以及 P1-02 多 worker 限流，因此 v0.1.0 的验收状态仍为 **NOT READY**。该结论与[发布报告](../release/V010_RELEASE_REPORT.md)一致；未执行项不得对外声明已通过。

## 更新记录

- 2026-12-12: 回填刷新轮换/复用检测、compose 健康与版本端点、最新 DR 演练、镜像扫描；状态更新为 16 已验证、12 部分、13 未执行。
