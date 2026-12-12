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
| 发布 commit | `ad1dd54` | `git rev-parse HEAD` | 已记录（发布候选，未打 tag） |
| annotated tag | `v0.1.0` | `git tag -v v0.1.0` | 未创建 |
| 后端镜像 digest | 待回填 | `docker image inspect --format '{{index .RepoDigests 0}}'` | 未执行 |
| 前端镜像 digest | 待回填 | 同上 | 未执行 |
| Alembic revision | `0007_session_rotation` | `cd backend && alembic current` | 本地已验证 |
| 数据库版本 | PostgreSQL 17.x | `select version()` | 本地已验证 |
| 发布分支 | `main` | `git branch --show-current` | 已记录 |
| 工作树 | 干净（发布 commit `ad1dd54`） | `git status --porcelain` | 已满足 |
| 后端测试 | 73 passed（7.25s） | `cd backend && .venv/bin/python -m pytest -q` | 本地已验证 |
| 静态检查 | ruff clean、mypy strict clean（56 files） | `ruff check app tests && mypy app` | 本地已验证 |
| 前端检查 | lint 通过；5 文件/11 测试通过；build 成功（单 chunk 约 1.5 MB） | `cd frontend && npm run lint && npm test -- --run && npm run build` | 本地已验证 |
| 镜像扫描 | trivy 0.77.0 + `.trivyignore.yaml`：api 剩余 Python 0 条/Debian 0 行；web 0 CRITICAL/HIGH | `trivy image ...` | 本地已验证 |
| GitHub Actions | 未实跑（仓库无远程） | `gh run list` | 未执行 |

## 3. A 表：功能验收（7 项）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| A-01 | 登录/刷新/登出闭环 | `tests/integration/test_auth_flow.py`、`tests/security/test_session_revocation.py`（含刷新轮换与复用检测） | 已验证 |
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
| B-07 | 停用/撤销会话 | `tests/security/test_session_revocation.py`（含刷新复用 401 `refresh_reuse`） | 部分已验证 |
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
| E-01 | Compose 服务健康 | `docker compose -p xme2e up -d --build`；`/healthz` 200 | 已验证（本地真实栈） |
| E-02 | readiness 校验 DB/revision | `curl -fsS http://127.0.0.1:8080/readyz`；`/api/v1/version` 200 | 部分已验证（正常路径；503 异常路径未验证） |
| E-03 | 备份校验/哈希/加密 | `artifacts/dr_drill-20261212T155546Z.json`、[V010_ENCRYPTED_BACKUP_DRILL](../operations/V010_ENCRYPTED_BACKUP_DRILL.md) | 已验证（备份/恢复、`.sha256`、age 加密→解密→独立集群恢复通过） |
| E-04 | 恢复到新库并验证 | `artifacts/dr_drill-20261212T155546Z-verify.json` | 已验证（9 项检查通过，迁移 0007） |
| E-05 | 容器非 root | 未执行 | 未执行 |
| E-06 | 密钥缺失即失败 | 未执行 | 未执行 |
| E-07 | 升级与回滚 | 未执行 | 未执行 |
| E-08 | 私有化单租户初始化 | `tests/acceptance/test_acceptance_smoke.py`；compose 手工注册/登录 | 部分已验证（注册/登录通过；演示账号需 SEED_DEMO） |

## 8. F 表：质量与发布证据（7 项）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| F-01 | 后端 CI 全绿 | `ruff check`、`mypy app`（56 files）、`pytest -q`（73 passed，本地） | 未执行（待 CI；本地等价验证通过） |
| F-02 | 覆盖率门槛 | 未执行覆盖率统计 | 未执行 |
| F-03 | 依赖漏洞扫描 | `pip-audit`、`npm audit`、gitleaks、trivy 0.77.0 + `.trivyignore.yaml`（本地） | 部分已验证（本地通过；CI 未实跑） |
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
| 备份恢复记录 | 真实演练 | `docs/operations/V010_DR_DRILL_REPORT.md` | 已执行（最新 2026-12-12T15:55:46Z，9 项通过；加密未演练） |
| 验收矩阵 | 41 条全部有证据 | `docs/implementation/V010_ACCEPTANCE_MATRIX.md` | 部分回填（16 已验证、12 部分、13 未执行） |
| 发布报告 | 七段结构 | `docs/release/V010_RELEASE_REPORT.md` | 草稿（NOT READY） |

## 10. 缺陷与漏洞

| 项 | 要求 | 当前 | 状态 |
| --- | --- | --- | --- |
| P0 缺陷 | 0 | 本地测试与演练未发现 P0 | 满足（本地） |
| P1 缺陷 | 0 | 1 项开放（P1-02 进程内限流）；P1-01/P1-03 已关闭 | 未满足 |
| HIGH/CRITICAL 漏洞 | 0 未豁免 | trivy 0.77.0 + `.trivyignore.yaml`：api 剩余 Python 0 条/Debian 0 行；web 0 CRITICAL/HIGH；11 个唯一 CVE 时间盒豁免 | 部分满足（有到期复核） |
| 豁免项 | 有签字、到期日、补偿控制 | 11 个唯一 CVE 已记录可达性分析，复核日 2026-03-12；发布负责人未签署 | 部分满足 |
| 已知问题 | 在 Release Notes 列明 | 尚未编写 Release Notes；10.1 已登记 | 部分满足 |

### 10.1 P0/P1 问题清单

| 编号 | 级别 | 问题 | 影响 | 关闭条件 | 状态 |
| --- | --- | --- | --- | --- | --- |
| P1-01 | P1 | refresh token 曾存储在浏览器 `sessionStorage` | XSS 可窃取 refresh token | 已改为 HttpOnly/Secure/SameSite=Strict Cookie，access token 仅存内存 | 已关闭 |
| P1-02 | P1 | 登录限流为进程内内存计数 | 多 worker 下阈值被分散，限流失效 | 引入 Redis 或数据库共享计数并压测 | **开放（阻断）** |
| P1-03 | P1 | refresh token 曾未轮换、登出撤销共享 jti | 旧 refresh 可重复使用，撤销粒度粗 | 已实现每次刷新轮换、复用检测与 family 撤销 | 已关闭 |
| P2-01 | P2 | 无导出端点，因此无 `audit.export` | 导出审计缺失，但不阻断 v0.1.0 范围 | 需要导出能力时补端点与审计 | 开放（非阻断） |
| P2-02 | P2 | `0006` downgrade 数据破坏性 | 生产不可依赖 downgrade 回滚 | 生产回滚走备份恢复；文档已标注 | 开放（非阻断） |
| P2-03 | P2 | 前端 bundle 约 1.5 MB 单 chunk | 首屏加载偏慢 | 代码分割/按路由懒加载 | 开放（非阻断） |
| P2-04 | P2 | 无负载/性能基线数字 | 容量与退化无法量化 | 建立压测基线并归档 | 开放（非阻断） |
| P2-05 | P2 | 无覆盖率数字 | 无法证明覆盖门槛 | 执行 `pytest --cov` 并归档 | 开放（非阻断） |
| P3-01 | P3 | age 加密备份未演练 | 加密备份生成/解密/恢复未证明 | 一次性环境执行加密备份与恢复 | **已关闭**（[V010_ENCRYPTED_BACKUP_DRILL](../operations/V010_ENCRYPTED_BACKUP_DRILL.md)；RESTORE_VERIFY=pass，隔离探针 0 泄漏） |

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
cd frontend && npm ci && npm run lint && npm test -- --run && npm run build

# 4. 迁移双路径（本地已通过；GitHub Actions 未实跑）
cd backend && alembic heads
alembic upgrade head

# 5. 构建与镜像
docker compose build
docker compose up -d db migrate api web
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

- 发布候选 commit 为 `ad1dd54`，版本 `0.1.0`，工作树干净，未创建 tag；仓库无远程，GitHub Actions 从未实际运行；
- 后端 73 passed，ruff 通过，mypy strict 56 files 通过；前端 lint、5 文件/11 测试、build 通过（单 chunk 约 1.5 MB）；
- 迁移 head `0007_session_rotation`；compose 栈已用当前代码重建，`/healthz`、`/readyz`、`/api/v1/version` 均 200（`/api/v1/healthz` 为 404）；
- 验收矩阵 41 条中 16 条"已验证"、12 条"部分已验证"、13 条"未执行"；
- 灾备演练最新 2026-12-12T15:55:46Z 通过，9 项检查通过，`total_ms=8523`；age 加密备份与 `restore.sh --force` 未演练；
- 镜像扫描 trivy 0.77.0 + `.trivyignore.yaml`：api 剩余 Python 0 条/Debian 0 行，web 0 CRITICAL/HIGH；11 个唯一 CVE 时间盒豁免，复核日 2026-03-12；
- P0 为 0；P1 仅 P1-02（多 worker 共享限流）开放；P2-03 bundle 未拆分，性能基线与覆盖率数字缺失。

因此 v0.1.0 正式发布状态为 **NOT READY**；仅可作为内部/试点 RC，且须完成剩余门禁。GitHub Actions 实跑、tag/Release 产生、P1-02 关闭、浏览器 E2E/覆盖率与加密备份演练完成前，本清单不得作为发布依据。

## 更新记录

- 2026-12-12: 回填发布候选 commit `ad1dd54`、73 passed、mypy 56 files、迁移 0007、镜像扫描与最新 DR 演练；P1 仅 P1-02 开放；结论保持 NOT READY（仅内部/试点 RC）。
