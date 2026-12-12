# v0.1.0 发布检查清单
> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[验收矩阵](../implementation/V010_ACCEPTANCE_MATRIX.md)、[质量门禁](../quality/QUALITY_GATE.md)、[灾备演练](../operations/V010_DR_DRILL_REPORT.md)、[生产安全](../deployment/PRODUCTION_SECURITY.md)、[发布报告](./V010_RELEASE_REPORT.md)

## 1. 发布判定规则

**未满足即 NOT READY，不得发布。** 本清单不是"尽量完成"的建议项，而是发布门禁。任一阻断项为"未执行/失败/未满足"，发布状态即为 NOT READY；不得用"下个版本补""客户已同意""先上线再修"绕过。

发布必须同时满足：

1. 版本、commit、tag、镜像 digest 四者一致且可追溯。
2. 工作树干净；无未提交修改、无未跟踪的构建产物。
3. CI 全绿；A–F 验收 41 条全部有证据。
4. 无 P0/P1 缺陷；无未豁免 HIGH/CRITICAL 漏洞。
5. 迁移版本与应用版本匹配；fresh install 与 upgrade 双路径通过。
6. 备份恢复真实演练完成；恢复后隔离验证通过。
7. 发布说明、SBOM、证据包齐全。

## 2. 发布身份

| 项 | 值 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| 版本号 | `0.1.0` | `backend/app/__init__.py`、`frontend/package.json` | 已记录 |
| 基线 commit | `1e23193b90e6bab6bcae26bfe3deaa77981d7b0a` | `git rev-parse HEAD` | 已记录（基线） |
| 发布 commit | 待回填 | `git rev-parse v0.1.0^{commit}` | 未执行 |
| annotated tag | `v0.1.0` | `git tag -v v0.1.0` | 未执行 |
| 后端镜像 digest | 待回填 | `docker image inspect --format '{{index .RepoDigests 0}}'` | 未执行 |
| 前端镜像 digest | 待回填 | 同上 | 未执行 |
| Alembic revision | `0006_seed_permissions_roles` | `cd backend && alembic current` | 本地已验证 |
| 数据库版本 | PostgreSQL 17.x | `select version()` | 本地已验证 |
| 发布分支 | `main` | `git branch --show-current` | 未执行 |
| 工作树 | 含未提交实现 | `git status --porcelain` 非空 | 未满足 |
| 后端测试 | 71 passed | `cd backend && .venv/bin/python -m pytest -q` | 本地已验证 |
| 静态检查 | ruff clean、mypy strict clean | `ruff check app tests && mypy app` | 本地已验证 |
| GitHub Actions | 未实跑 | `gh run list` | 未执行 |

## 3. A 表：功能验收（7 项）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| A-01 | 登录/刷新/登出闭环 | `tests/integration/test_auth_flow.py`、`tests/security/test_session_revocation.py` | 已验证 |
| A-02 | 租户创建与配置 | `tests/integration/test_project_flow.py::test_create_second_tenant_and_path_tenant_switch` | 部分已验证 |
| A-03 | 租户成员邀请/停用 | `tests/integration/test_auth_flow.py::test_membership_invite_and_role_update` | 部分已验证 |
| A-04 | 组织树 | `tests/integration/test_project_flow.py::test_organization_tree_crud` | 部分已验证 |
| A-05 | 项目与编号 | `tests/integration/test_project_flow.py::test_project_lifecycle` | 部分已验证 |
| A-06 | 项目成员 | `tests/integration/test_project_flow.py::test_project_members_add_and_remove` | 部分已验证 |
| A-07 | 文件上传/下载 | `tests/integration/test_file_access.py::test_upload_download_delete_roundtrip` | 已验证 |

## 4. B 表：隔离与权限负面用例（8 项，阻断）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| B-01 | 跨租户读项目 | `tests/security/test_authz_idor.py`、`tests/security/test_rls_isolation.py` | 已验证 |
| B-02 | 跨租户写/删项目 | `tests/security/test_authz_idor.py`、`tests/security/test_rls_write_policy.py` | 已验证 |
| B-03 | 伪造 tenant_id | `tests/security/test_authz_idor.py::test_tenant_id_in_body_is_ignored` | 已验证 |
| B-04 | 无成员资格 | `tests/security/test_authz_idor.py::test_other_tenant_cannot_touch_tenant_endpoints` | 已验证 |
| B-05 | 非项目成员 | 未找到独立用例 | 未执行 |
| B-06 | 普通成员越权管理 | `tests/integration/test_project_flow.py::test_member_role_cannot_create_project` | 部分已验证 |
| B-07 | 停用/撤销会话 | `tests/security/test_session_revocation.py` | 部分已验证 |
| B-08 | 跨租户文件下载 | `tests/security/test_authz_idor.py::test_other_tenant_cannot_download_file` | 已验证 |

B 表仍有 B-05 未执行、B-06/B-07 部分覆盖；按门禁规则，B 表未全绿即阻断发布。不得以"其他都过了"放行。

## 5. C 表：迁移与数据（6 项）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| C-01 | fresh install | `tests/db/test_migration_fresh_install.py` | 已验证 |
| C-02 | downgrade/upgrade | `tests/db/test_migration_upgrade.py` | 已验证 |
| C-03 | seed 幂等 | 未找到独立测试 | 未执行 |
| C-04 | RLS 目录校验 | `tests/db/test_rls_migrations.py` | 已验证 |
| C-05 | tenant_id 不可变 | `tests/security/test_rls_write_policy.py::test_tenant_id_is_immutable` | 已验证 |
| C-06 | 迁移失败回滚/版本守卫 | 未找到独立测试 | 未执行 |

## 6. D 表：安全专项（5 项，阻断）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| D-01 | 暴力破解限流/锁定 | `tests/integration/test_auth_flow.py::test_login_lockout_after_repeated_failures` | 部分已验证（进程内限流） |
| D-02 | app_runtime 无法绕过 RLS | `tests/security/test_rls_runtime_role.py`；compose 直连探针 | 已验证 |
| D-03 | 文件路径/类型/大小 | `tests/integration/test_file_access.py` | 已验证 |
| D-04 | 审计不可篡改 | `tests/security/test_rls_runtime_role.py`、`tests/db/test_rls_migrations.py` | 已验证 |
| D-05 | 安全头/CORS/错误屏蔽 | 未找到独立测试 | 未执行 |

## 7. E 表：部署与恢复（8 项）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| E-01 | Compose 服务健康 | `docker compose -p xme2e up -d --build` 输出 | 未执行（GitHub Actions 未实跑；本地 compose 等价验证通过） |
| E-02 | readiness 校验 DB/revision | `curl -fsS http://127.0.0.1:8080/readyz` | 未执行（GitHub Actions 未实跑；本地 200，异常路径未验证） |
| E-03 | 备份校验/哈希/加密 | `artifacts/dr_drill-20261212T151443Z.json` | 未执行（GitHub Actions 未实跑；本地备份/恢复通过，加密未执行） |
| E-04 | 恢复到新库并验证 | `artifacts/dr_drill-20261212T151443Z-verify.json` | 未执行（GitHub Actions 未实跑；本地 DR 恢复验证通过） |
| E-05 | 容器非 root | 未执行 | 未执行 |
| E-06 | 密钥缺失即失败 | 未执行 | 未执行 |
| E-07 | 升级与回滚 | 未执行 | 未执行 |
| E-08 | 私有化单租户初始化 | `tests/acceptance/test_acceptance_smoke.py`；compose 手工注册/登录 | 未执行（GitHub Actions 未实跑；本地注册/登录通过） |

## 8. F 表：质量与发布证据（7 项）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| F-01 | 后端 CI 全绿 | `ruff check`、`mypy app`、`pytest -q`（本地） | 未执行（待 CI；本地等价验证通过） |
| F-02 | 覆盖率门槛 | 未执行覆盖率统计 | 未执行 |
| F-03 | 依赖漏洞扫描 | `pip-audit`、`npm audit`、gitleaks（本地） | 未执行（待 CI；本地依赖扫描通过） |
| F-04 | 迁移双路径 CI | `tests/db/test_migration_*.py`（本地） | 未执行（待 CI；本地迁移测试通过） |
| F-05 | 前端 E2E | 未执行 Playwright | 未执行 |
| F-06 | 文档/版本一致性 | `scripts/check_version_consistency.sh` | 未执行 |
| F-07 | tag/commit/SBOM 对应 | 未打 tag、未生成 SBOM | 未执行 |

## 9. 发布工件

| 工件 | 要求 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| Release Notes | 含范围、变更、迁移、已知问题、回滚方式 | `docs/release/notes/v0.1.0.md` | 未执行 |
| SBOM | CycloneDX JSON，含后端与前端依赖 | `evidence/sbom/backend.cdx.json`、`frontend.cdx.json` | 未执行 |
| 镜像清单 | digest、架构、构建时间 | `evidence/f/F-07-manifest.json` | 未执行 |
| 迁移清单 | revision 列表与不可逆项 | `evidence/c/migrations.txt` | 未执行 |
| 配置样例 | `.env.example`，无密钥 | 仓库根目录 | 未执行 |
| 部署手册 | 本版本可执行 | `docs/deployment/PRIVATE_DEPLOYMENT.md` | 草稿 |
| 备份恢复记录 | 真实演练 | `docs/operations/V010_DR_DRILL_REPORT.md` | 已执行（最新 pass，加密未演练） |
| 验收矩阵 | 41 条全部有证据 | `docs/implementation/V010_ACCEPTANCE_MATRIX.md` | 部分回填（14 已验证、8 部分、11 未执行） |
| 发布报告 | 七段结构 | `docs/release/V010_RELEASE_REPORT.md` | 草稿（NOT READY） |

## 10. 缺陷与漏洞

| 项 | 要求 | 当前 | 状态 |
| --- | --- | --- | --- |
| P0 缺陷 | 0 | 本地测试与演练未发现 P0 | 满足（本地） |
| P1 缺陷 | 0 | 3 项待整改，见 10.1 | 未满足 |
| HIGH/CRITICAL 漏洞 | 0 未豁免 | `pip-audit`/`npm audit` 本地无；trivy/semgrep 未跑 | 部分满足 |
| 豁免项 | 有签字、到期日、补偿控制 | 无 | 未执行 |
| 已知问题 | 在 Release Notes 列明 | 尚未编写 Release Notes；10.1 已登记 | 部分满足 |

### 10.1 P0/P1 问题清单

| 编号 | 级别 | 问题 | 影响 | 关闭条件 | 责任 |
| --- | --- | --- | --- | --- | --- |
| P1-01 | P1 | refresh token 存储在浏览器 `sessionStorage`，非 HttpOnly Cookie | XSS 可窃取 refresh token | 改为 HttpOnly/Secure/SameSite Cookie，或提供等价的服务端绑定方案 | 安全/前端 |
| P1-02 | P1 | 登录限流为进程内内存计数 | 多 worker 下阈值被分散，限流失效 | 引入 Redis 或数据库共享计数并压测 | 后端 |
| P1-03 | P1 | refresh token 未轮换；登出撤销共享 jti | 旧 refresh 在有效期内可重复使用，撤销粒度粗 | 实现 refresh 轮换与 jti 级撤销/家族失效 | 后端/安全 |
| P2-01 | P2 | 无导出端点，因此无 `audit.export` | 导出审计缺失，但不阻断 v0.1.0 范围 | 需要导出能力时补端点与审计 | 产品/后端 |
| P2-02 | P2 | `0006` downgrade 数据破坏性 | 生产不可依赖 downgrade 回滚 | 生产回滚走备份恢复；文档已标注 | 数据库 |
| P2-03 | P2 | 前端 bundle 约 1.5 MB 单 chunk | 首屏加载偏慢 | 代码分割/按路由懒加载 | 前端 |

## 11. 发布命令与顺序

```bash
# 1. 确认身份
git status --porcelain
git rev-parse HEAD
git tag -v v0.1.0

# 2. 后端
cd backend && ruff check app tests && mypy app
pytest -q --junitxml=../evidence/f/junit.xml --cov=app --cov-report=xml:../evidence/f/F-02-coverage.xml

# 3. 前端
cd frontend && npm ci && npm run lint && npm run typecheck && npm run build

# 4. 迁移双路径（CI 已完成，发布前复核）
cd backend && alembic heads
alembic upgrade head

# 5. 构建与镜像
docker compose build
docker compose up -d db migrate api frontend
curl -fsS http://127.0.0.1:8080/readyz

# 6. 证据归档
bash scripts/collect_release_evidence.sh
```

## 12. 证据包结构

```text
evidence/
├── a/                 # A 表 7 项
├── b/                 # B 表 8 项
├── c/                 # C 表 6 项
├── d/                 # D 表 5 项
├── e/                 # E 表 8 项
├── f/                 # F 表 7 项、JUnit、覆盖率、CI
├── sbom/              # CycloneDX
├── manifest.json      # commit、tag、digest、时间
└── SHA256SUMS         # 证据包校验
```

要求：证据文件不可只写"通过"；必须含命令、时间、环境、原始输出。证据包生成后计算 `SHA256SUMS` 并归档到发布记录。

## 13. 停止条件

出现以下任一情况立即停止发布：

1. 工作树不干净或发布 commit 与 tag 不一致。
2. B 表任一失败，或 D 表任一失败。
3. 迁移不可回滚且未完成备份与审批。
4. 备份恢复演练未执行或恢复后隔离验证失败。
5. 存在未修复 P0/P1 或未豁免 HIGH/CRITICAL。
6. 密钥、密码、token 出现在仓库、镜像、日志。
7. CI 失败或证据缺失。
8. 发布说明缺少回滚步骤或迁移说明。

## 14. 签署

| 角色 | 职责 | 姓名 | 日期 | 结论 |
| --- | --- | --- | --- | --- |
| 产品负责人 | 范围与发布说明 | 待指派 | 未执行 | 未执行 |
| 架构负责人 | 设计与技术决策 | 待指派 | 未执行 | 未执行 |
| 后端负责人 | A/B/C/F 后端证据 | 待指派 | 未执行 | 未执行 |
| 前端负责人 | 前端构建与 E2E | 待指派 | 未执行 | 未执行 |
| 测试负责人 | 验收矩阵复核 | 待指派 | 未执行 | 未执行 |
| 安全负责人 | B/D/威胁模型 | 待指派 | 未执行 | 未执行 |
| 数据库负责人 | C/E 迁移与恢复 | 待指派 | 未执行 | 未执行 |
| 运维负责人 | E 部署与备份 | 待指派 | 未执行 | 未执行 |

签署规则：关键门禁不得自审自签；任一签署为"未执行/失败"，发布状态保持 NOT READY。

## 15. 当前结论

截至 2026-12-12：

- 工作树已有后端、前端、迁移、测试、部署与脚本实现；后端 71 passed，ruff/mypy 通过；compose prod-like 栈已验证；
- 验收矩阵 41 条中 14 条"已验证"、8 条"部分已验证"、19 条"未执行"（其中 8 条 E/F 项备注了本地等价验证，但 GitHub Actions/tag 证据未完成）；
- 灾备演练已真实执行并通过（最新 2026-12-12T15:14:43Z，`total_ms=8206`），但 age/GPG 加密与 `restore.sh --force` 未演练；
- GitHub Actions 未实跑；tag、Release、镜像 digest、SBOM 均未产生；
- P1 backlog 未关闭：refresh token 存 sessionStorage、进程内限流、refresh token 未轮换。

因此 v0.1.0 发布状态为 **NOT READY**。本清单在 GitHub Actions 实跑、tag/Release 产生、P1 关闭并有证据前，不得作为发布依据。

## 更新记录

- 2026-12-12: 按真实测试与演练结果回填。
