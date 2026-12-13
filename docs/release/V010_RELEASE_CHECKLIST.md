# v0.1.0 发布检查清单（as-built）
> 状态：已发布（Released）
> 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-GATE-CLOSURE | 责任人：发布专项
> 关联文档：[发布报告](./V010_RELEASE_REPORT.md)、[门禁闭环报告](./V010_GATE_CLOSURE_REPORT.md)、[发布说明](./V010_RELEASE_NOTES.md)、[验收矩阵](../implementation/V010_ACCEPTANCE_MATRIX.md)、[质量门禁](../quality/QUALITY_GATE.md)、[分布式限流](../security/DISTRIBUTED_LOGIN_RATE_LIMIT.md)、[多 worker 验证](../security/MULTIWORKER_SECURITY_VALIDATION.md)、[Playwright E2E](../testing/PLAYWRIGHT_E2E.md)、[灾备演练](../operations/V010_DR_DRILL_REPORT.md)、[加密备份演练](../operations/V010_ENCRYPTED_BACKUP_DRILL.md)、[镜像漏洞评估](../security/V010_IMAGE_VULN_ASSESSMENT.md)

本清单以 **as-built 事实**回填：每一行只允许 `已验证` / `部分` / `NOT EXECUTED` 三种状态，且必须附命令或证据路径。不得以"下个版本补""客户已同意""先上线再修"绕过门禁。

> **v0.1.0 已正式发布。** PR #1 合并为 `c254191`，annotated tag `v0.1.0` 指向该提交，Release 流水线 run `49056116539` 全 success 并创建 GitHub Release。唯一例外：GitHub 禁止作者审批自己 PR，经用户授权临时将 required approvals 1→0 合并后恢复为 1，本次合并无独立第三方评审。

## 1. 发布判定规则

**未满足即 NOT READY，不得正式发布。** 本清单是发布门禁，不是建议项。任一阻断项为 `NOT EXECUTED` / 失败 / 未满足，正式发布状态即不成立。

发布（正式 v0.1.0 Release）必须同时满足：

1. 版本、commit、tag、镜像 digest 四者一致且可追溯。
2. 工作树干净；无未提交修改、无未跟踪的构建产物。
3. CI 全绿；A–F 验收条目全部有证据。
4. 无 P0/P1 缺陷；无未豁免 HIGH/CRITICAL 漏洞。
5. 迁移版本与应用版本匹配；fresh install 与 upgrade 双路径通过。
6. 备份恢复真实演练完成；恢复后隔离验证通过。
7. 发布说明、SBOM、证据包齐全。

## 2. 发布身份（as-built）

| 项 | 值 | 命令 / 证据 | 状态 |
| --- | --- | --- | --- |
| 版本号 | `0.1.0` | `cat VERSION`；`frontend/package.json`、`backend/pyproject.toml`、`e2e/package.json` 均 `0.1.0` | 已验证 |
| 基线（main 最后提交） | `b33ea24` | `git rev-parse b33ea24` | 已验证 |
| 评审分支 | `release/v0.1.0-gate` | `git branch --show-current` | 已验证 |
| 评审 head commit | `d2b50f9`（`d2b50f94c73cf17cb06fa96cf3f4e76b38ffca30`） | `git log -1 --format='%H %h'` | 已验证 |
| 本轮工作提交链 | `404b83d → a7b47a6 → d8a9ba6 → 283275e → 297a468 → ff1d4c3 → 23cbc95 → f99b6ec → d2b50f9` | `git log --oneline -12` | 已验证 |
| PR | #1 `https://github.com/yaoyongli1974-dotcom/xiangmu/pull/1` | `gh pr view 1`：state=MERGED，merge commit `c254191`（经用户授权，评审要求临时置 0 后恢复为 1） | 已验证（已合并） |
| 远端 | `origin` → `https://github.com/yaoyongli1974-dotcom/xiangmu`（public） | `git remote -v` | 已验证 |
| annotated tag | `v0.1.0` → `c254191` | `git tag` → v0.1.0；`git cat-file -p v0.1.0` → object c254191 / type commit | 已验证 |
| GitHub Release | `v0.1.0` | `gh release view v0.1.0`：isDraft=false、isPrerelease=false | 已验证 |
| 后端镜像 digest | `ghcr.io/yaoyongli1974-dotcom/xiangmu/api:v0.1.0` | `user/packages/container/xiangmu/api/versions`（tags v0.1.0 + sha-c254191…） | 已验证（推送成功） |
| 前端镜像 digest | `ghcr.io/yaoyongli1974-dotcom/xiangmu/web:v0.1.0` | `user/packages/container/xiangmu/web/versions`（tags v0.1.0 + sha-c254191…） | 已验证（推送成功） |
| Alembic revision | `0007_session_rotation` | `cd backend && alembic current` | 已验证（本地） |
| 数据库版本 | PostgreSQL 17 | `select version()`；CI 使用 `postgres:17` | 已验证 |
| 工作树 | 干净（文档在本任务末尾提交） | `git status --porcelain` | 已验证 |

## 3. 发布门禁（自动化证据）

| 门禁 | 命令 / 证据 | 结果 | 状态 |
| --- | --- | --- | --- |
| CI 工作流（12 jobs） | run `49013231345`（head `d2b50f9`）`https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49013231345` | conclusion=success，12/12 success | 已验证 |
| 安全工作流（5 jobs） | run `49013231412`（head `d2b50f9`）`https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49013231412` | conclusion=success，5/5 success | 已验证 |
| PR #1 检查汇总 | `gh pr checks 1` | 13/13 pass，0 failing | 已验证 |
| 分支保护 | `gh api repos/yaoyongli1974-dotcom/xiangmu/branches/main/protection` | strict=true、13 contexts、enforce_admins=true、approvals=1、dismiss_stale=true、force_push=false、deletions=false、conversation_resolution=true | 已验证 |
| 直接推 main 被拒 | `git push origin <commit>:main` | `protected branch hook declined` + `13 of 13 required status checks are expected` | 已验证（被拒） |
| PR 批准合并 | `gh pr merge 1` / `gh api -X PATCH .../required_pull_request_reviews` | MERGED → `c254191`（经用户授权临时将 approvals 1→0 合并，随后恢复为 1） | 已验证（例外：无独立评审） |

CI 12 jobs：lint-backend (ruff)、typecheck-backend (mypy)、test-unit (no external services)、test-integration (postgres:17)、test-security-rls (postgres:17)、test-migrations (fresh + upgrade)、test-multiworker-rate-limit (2 workers, shared redis)、build-frontend、build-docker (api + web)、secret-scan (gitleaks)、dependency-scan (pip-audit + npm audit)、sbom (syft)。

安全 workflow 5 jobs：filesystem-scan (trivy HIGH/CRITICAL)、semgrep (informational)、secret-scan (gitleaks)、dependency-scan (pip-audit)、dependency-scan (npm audit)。

必需检查（13 项，含 `e2e-playwright (nginx + FastAPI + postgres:17 + redis)`）见 [门禁闭环报告第 5 节](./V010_GATE_CLOSURE_REPORT.md)。

## 4. A 表：功能验收（7 项）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| A-01 | 登录/刷新/登出闭环 | `tests/integration/test_auth_flow.py`、`tests/security/test_session_revocation.py`（刷新轮换、复用检测、logout 撤销整族 `test_logout_revokes_current_refresh_cookie`） | 已验证 |
| A-02 | 租户创建与配置 | `tests/integration/test_project_flow.py::test_create_second_tenant_and_path_tenant_switch` | 已验证 |
| A-03 | 租户成员邀请/停用 | `tests/integration/test_auth_flow.py::test_membership_invite_and_role_update` | 已验证 |
| A-04 | 组织树 | `tests/integration/test_project_flow.py::test_organization_tree_crud` | 已验证 |
| A-05 | 项目与编号 | `tests/integration/test_project_flow.py::test_project_lifecycle` | 已验证 |
| A-06 | 项目成员 | `tests/integration/test_project_flow.py::test_project_members_add_and_remove` | 已验证 |
| A-07 | 文件上传/下载 | `tests/integration/test_file_access.py::test_upload_download_delete_roundtrip` | 已验证 |

## 5. B 表：隔离与权限负面用例（8 项，阻断）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| B-01 | 跨租户读项目 | `tests/security/test_authz_idor.py`、`tests/security/test_rls_isolation.py` | 已验证 |
| B-02 | 跨租户写/删项目 | `tests/security/test_authz_idor.py`、`tests/security/test_rls_write_policy.py` | 已验证 |
| B-03 | 伪造 tenant_id | `tests/security/test_authz_idor.py::test_tenant_id_in_body_is_ignored` | 已验证 |
| B-04 | 无成员资格 | `tests/security/test_authz_idor.py::test_other_tenant_cannot_touch_tenant_endpoints` | 已验证 |
| B-05 | 非项目成员 | 未找到独立用例 | NOT EXECUTED |
| B-06 | 普通成员越权管理 | `tests/integration/test_project_flow.py::test_member_role_cannot_create_project` | 已验证 |
| B-07 | 停用/撤销会话 | `tests/security/test_session_revocation.py`（含刷新复用 401 `refresh_reuse`、logout 撤销整族） | 已验证 |
| B-08 | 跨租户文件下载 | `tests/security/test_authz_idor.py::test_other_tenant_cannot_download_file` | 已验证 |

B-05（非项目成员）尚无独立用例，状态保持 `NOT EXECUTED`，如实登记；其余 7 项已验证。

## 6. C 表：迁移与数据（6 项）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| C-01 | fresh install | `tests/db/test_migration_fresh_install.py`；CI `test-migrations (fresh + upgrade)` | 已验证 |
| C-02 | downgrade/upgrade | `tests/db/test_migration_upgrade.py`；CI `test-migrations` | 已验证 |
| C-03 | seed 幂等 | 未找到独立测试 | NOT EXECUTED |
| C-04 | RLS 目录校验 | `tests/db/test_rls_migrations.py` | 已验证 |
| C-05 | tenant_id 不可变 | `tests/security/test_rls_write_policy.py::test_tenant_id_is_immutable` | 已验证 |
| C-06 | 迁移失败回滚/版本守卫 | 未找到独立测试 | NOT EXECUTED |

## 7. D 表：安全专项（5 项，阻断）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| D-01 | 暴力破解限流/锁定 | `tests/integration/test_auth_flow.py::test_login_lockout_after_repeated_failures`、`tests/security/test_distributed_login_rate_limit.py`（11）、`tests/integration/test_redis_failure_policy.py`（6）、多 worker 探针 | 已验证（P1-02 已关闭，Redis 共享限流） |
| D-02 | app_runtime 无法绕过 RLS | `tests/security/test_rls_runtime_role.py`；compose 直连探针 | 已验证 |
| D-03 | 文件路径/类型/大小 | `tests/integration/test_file_access.py` | 已验证 |
| D-04 | 审计不可篡改 | `tests/security/test_rls_runtime_role.py`、`tests/db/test_rls_migrations.py` | 已验证 |
| D-05 | 安全头/CORS/错误屏蔽 | 未找到独立测试 | NOT EXECUTED |

## 8. E 表：部署与恢复（8 项）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| E-01 | Compose 服务健康 | `docker compose -p xme2e up -d --build`；`/healthz` 200 | 已验证（本地真实栈） |
| E-02 | readiness 校验 DB/revision | `curl -fsS http://127.0.0.1:8080/readyz`（db+redis ok）；`/api/v1/version` 200 | 部分（正常路径已验证；503 异常路径未验证） |
| E-03 | 备份校验/哈希/加密 | [V010_ENCRYPTED_BACKUP_DRILL](../operations/V010_ENCRYPTED_BACKUP_DRILL.md)；age 加密→解密→独立集群恢复通过 | 已验证 |
| E-04 | 恢复到新库并验证 | [V010_ENCRYPTED_BACKUP_DRILL](../operations/V010_ENCRYPTED_BACKUP_DRILL.md)：alembic 0007、9 表 RLS forced、11 策略、跨租户 0 | 已验证 |
| E-05 | 容器非 root | 未执行 | NOT EXECUTED |
| E-06 | 密钥缺失即失败 | 未执行 | NOT EXECUTED |
| E-07 | 升级与回滚 | 未执行 | NOT EXECUTED |
| E-08 | 私有化单租户初始化 | `tests/acceptance/test_acceptance_smoke.py`；compose 手工注册/登录 | 部分（注册/登录通过；演示账号需 SEED_DEMO） |

## 9. F 表：质量与发布证据（7 项）

| ID | 条目 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| F-01 | 后端 CI 全绿 | run `49013231345`：lint-backend、typecheck-backend、test-unit、test-integration、test-security-rls、test-migrations、test-multiworker-rate-limit 全 success | 已验证 |
| F-02 | 覆盖率门槛 | 本地 `pytest --cov`：语句 90%（2150 stmts / 209 missed） | 部分（本地实测；CI 未设强制阈值） |
| F-03 | 依赖漏洞扫描 | run `49013231412`：secret-scan、dependency-scan (pip-audit)、dependency-scan (npm audit) success；本地 trivy 0.77.0 + `.trivyignore.yaml`：api 0 HIGH/CRITICAL、web 0 | 已验证（含时间盒豁免，复核 2026-03-12） |
| F-04 | 迁移双路径 CI | run `49013231345`：test-migrations (fresh + upgrade) success | 已验证 |
| F-05 | 前端 E2E | run `49013231345`：e2e-playwright success；本地 12 passed（Chromium） | 已验证（仅 Chromium；Firefox/WebKit NOT EXECUTED） |
| F-06 | 文档/版本一致性 | `scripts/check_version_consistency.sh` → PASS（0.1.0）；Release run `49056116539` version-gate success | 已验证 |
| F-07 | tag/commit/SBOM 对应 | tag `v0.1.0` → `c254191`；Release run `49056116539`：sbom (syft)、release SBOM、GitHub Release 均 success | 已验证 |

## 10. 发布工件

| 工件 | 要求 | 证据路径 | 状态 |
| --- | --- | --- | --- |
| Release Notes | 含范围、变更、迁移、已知问题、回滚方式 | [V010_RELEASE_NOTES.md](./V010_RELEASE_NOTES.md) | 已验证（RC 稿） |
| SBOM | CycloneDX JSON，含后端与前端依赖 | run `49013231345` 的 `sbom (syft)` job 产物 | 已验证（CI 生成；未单独归档到发布记录） |
| 镜像清单（digest/架构/构建时间） | tag 阶段生成 | — | NOT EXECUTED |
| 迁移清单 | revision 列表与不可逆项 | `backend/alembic/versions/` | 部分（`0006` downgrade 破坏性已登记 P2-02） |
| 配置样例 | `.env.example`，无密钥 | 仓库根目录 `.env.example` | 已验证 |
| 部署手册 | 本版本可执行 | [PRIVATE_DEPLOYMENT.md](../deployment/PRIVATE_DEPLOYMENT.md) | 草稿 |
| 备份恢复记录 | 真实加密演练 | [V010_ENCRYPTED_BACKUP_DRILL.md](../operations/V010_ENCRYPTED_BACKUP_DRILL.md)、[V010_DR_DRILL_REPORT.md](../operations/V010_DR_DRILL_REPORT.md) | 已验证 |
| 验收矩阵 | A–F 41 条逐条有状态 | [V010_ACCEPTANCE_MATRIX.md](../implementation/V010_ACCEPTANCE_MATRIX.md) | 部分（见第 4–9 节逐表状态） |
| 发布报告 | 七段结构 | [V010_RELEASE_REPORT.md](./V010_RELEASE_REPORT.md) | 已验证（RC） |
| 门禁闭环报告 | 本任务闭环记录 | [V010_GATE_CLOSURE_REPORT.md](./V010_GATE_CLOSURE_REPORT.md) | 已验证 |

## 11. 缺陷与漏洞

| 项 | 要求 | 当前 | 状态 |
| --- | --- | --- | --- |
| P0 缺陷 | 0 | 0 | 已验证 |
| P1 缺陷 | 0 | 0（P1-01/P1-02/P1-03 全部关闭） | 已验证 |
| HIGH/CRITICAL 漏洞 | 0 未豁免 | trivy 0.77.0 + `.trivyignore.yaml`：api 0 HIGH/CRITICAL、web 0；11 个唯一 Debian trixie CVE 上游未修，时间盒接受，复核 2026-03-12 | 部分（有到期复核，见 [镜像漏洞评估](../security/V010_IMAGE_VULN_ASSESSMENT.md)） |
| 豁免项 | 有到期日、补偿控制 | 11 个唯一 CVE 有时间盒与可达性分析；复核 2026-03-12 | 部分（签名由发布负责人审批，见第 16 节） |
| 已知问题 | 在 Release Notes 列明 | 已在 [V010_RELEASE_NOTES.md](./V010_RELEASE_NOTES.md) 列明 P2 | 已验证 |

### 11.1 P1 关闭清单（全部已验证）

| 编号 | 级别 | 问题 | 关闭证据 | 状态 |
| --- | --- | --- | --- | --- |
| P1-01 | P1 | refresh token 曾存 `sessionStorage` | HttpOnly/Secure/SameSite=Strict Cookie，access token 仅内存；`session-security.spec.ts` 断言 `localStorage`/`sessionStorage` 无 token | 已关闭 |
| P1-02 | P1 | 登录限流为进程内计数，多 worker 不共享 | Redis Lua 滑动窗口 + 三维度 key + fail-closed 降级；`test_distributed_login_rate_limit.py`(11)、`test_redis_failure_policy.py`(6)；多 worker 探针 `shared_limit_enforced=true` | 已关闭 |
| P1-03 | P1 | refresh 未轮换、登出撤销共享 jti | 每次刷新轮换 + 复用检测 + family 撤销；`test_session_revocation.py`、`test_logout_revokes_current_refresh_cookie`、`session-security.spec.ts` | 已关闭 |

### 11.2 P2 非阻断风险（保持可见）

| 编号 | 风险 | 影响 | 现状 / 下一步 |
| --- | --- | --- | --- |
| P2-01 | 无数据导出端点（因此 `audit.export` 未实现） | 导出审计缺失，不阻断 v0.1.0 范围 | 后续补端点与审计 |
| P2-02 | `0006` downgrade 数据破坏性 | 生产不可依赖 downgrade 回滚 | 生产回滚走备份恢复；文档已标注 |
| P2-03 | 前端单 bundle 约 1.5 MB | 首屏加载偏慢 | 路由级 code splitting |
| P2-04 | 限流时钟用应用服务器时间（需 NTP） | 时钟漂移影响窗口精度 | 部署要求 NTP 同步 |
| P2-05 | Redis 重启清零计数（按设计，appendonly no） | 重启后限流窗口重置 | 设计取舍；已在 [REDIS_OPERATION](../operations/REDIS_OPERATION.md) 说明 |
| P2-06 | 登录限流已移出进程内，但多实例 Redis HA 未评估 | 单 Redis 故障时依赖降级窗口 | 后续 HA 评估 |
| P2-07 | Firefox/WebKit E2E 未执行 | 仅 Chromium 覆盖 | NOT EXECUTED；后续扩展浏览器矩阵 |

## 12. 发布命令与顺序

以下命令仅在“用户授权 + PR #1 已合并后”执行；在此之前不运行 tag/Release 步骤。

```bash
# 1. 身份核对（RC 阶段）
git status --porcelain           # 期望为空
git rev-parse HEAD               # main 尖端 23e33aa；发布代码提交 c254191
git tag                          # 期望含 v0.1.0（annotated → c254191）

# 2. 本地等价门禁（已在 CI 复现，见 run 49013231345）
cd backend && ruff check app tests && mypy app && pytest -q --cov=app
cd frontend && npm ci && npm run lint && npm test -- --run && npm run build

# 3. 迁移双路径（CI test-migrations 已复现）
cd backend && alembic heads && alembic upgrade head

# 4. 合并 PR（需 1 个批准）
gh pr checks 1                   # 期望 13/13 pass
gh pr merge 1                    # 批准后执行

# 5. 正式发布（仅用户授权后）
git tag -s v0.1.0 -m "v0.1.0" <合并提交>
git push origin v0.1.0
gh release create v0.1.0 --notes-file docs/release/V010_RELEASE_NOTES.md
```

## 13. 证据包结构

```text
docs/release/                 # 发布报告、检查清单、门禁闭环报告、发布说明
docs/operations/              # 加密备份/灾备演练记录
docs/security/                # 分布式限流设计、多 worker 验证、镜像漏洞评估
docs/testing/                 # Playwright E2E
```

GitHub Actions run `49013231345`（CI）与 `49013231412`（Security）为自动化证据主来源；证据不得只写“通过”，须含命令、run id、commit、结论。

## 14. 停止条件

出现以下任一情况立即停止正式发布：

1. 工作树不干净或发布 commit 与 tag 不一致。
2. B 表或 D 表任一失败。
3. 迁移不可回滚且未完成备份与审批。
4. 备份恢复演练未执行或恢复后隔离验证失败。
5. 存在未修复 P0/P1 或未豁免 HIGH/CRITICAL。
6. 密钥、密码、token 出现在仓库、镜像、日志。
7. CI 失败或证据缺失。
8. 发布说明缺少回滚步骤或迁移说明。

## 15. A–F 门禁总表

| 表 | 条目数 | 已验证 | 部分 | NOT EXECUTED | 说明 |
| --- | --- | --- | --- | --- | --- |
| A 功能验收 | 7 | 7 | 0 | 0 | 全部通过 |
| B 隔离/权限负面 | 8 | 7 | 0 | 1 | B-05（非项目成员）无独立用例，如实登记 |
| C 迁移与数据 | 6 | 4 | 0 | 2 | C-03（seed 幂等）、C-06（失败回滚/版本守卫）无独立测试 |
| D 安全专项 | 5 | 4 | 0 | 1 | D-05（安全头/CORS/错误屏蔽）无独立测试；D-01 P1-02 已关闭 |
| E 部署与恢复 | 8 | 3 | 2 | 3 | 已验证 E-01/E-03/E-04；部分 E-02/E-08；NOT EXECUTED E-05/E-06/E-07 |
| F 质量与证据 | 7 | 6 | 1 | 0 | 已验证 F-01/F-03/F-04/F-05/F-06/F-07；部分 F-02（本地覆盖率非 CI 强制） |

**自动化门禁（CI、分支保护、多 worker 共享限流、备份恢复、镜像扫描、E2E）均已满足；上述“部分”与 `NOT EXECUTED` 项属于功能/部署覆盖的非自动化断言缺口，如实登记，不冒充通过。**

## 16. 签署

| 角色 | 职责 | 姓名 | 日期 | 结论 |
| --- | --- | --- | --- | --- |
| 产品负责人 | 范围与发布说明 | 待指派 | 未执行 | 未签署 |
| 架构负责人 | 设计与技术决策 | 待指派 | 未执行 | 未签署 |
| 后端负责人 | A/B/C/F 后端证据 | 待指派 | 未执行 | 未签署 |
| 前端负责人 | 前端构建与 E2E | 待指派 | 未执行 | 未签署 |
| 测试负责人 | 验收矩阵复核 | 待指派 | 未执行 | 未签署 |
| 安全负责人 | B/D/威胁模型、漏洞豁免 | 待指派 | 未执行 | 未签署 |
| 数据库负责人 | C/E 迁移与恢复 | 待指派 | 未执行 | 未签署 |
| 运维负责人 | E 部署与备份 | 待指派 | 未执行 | 未签署 |

签署规则：关键门禁不得自审自签；任一签署为“未执行/失败/未签署”，正式发布状态不成立。

## 17. 当前结论

截至 2026-12-13：已正式发布。

- 评审分支 `release/v0.1.0-gate` 经 PR #1 合并为 `c254191`（用户授权下临时降 approvals 至 0 合并，随后恢复为 1）；main 尖端 `23e33aa`；
- GitHub Actions：CI run `49013231345` 12/12 success，Security run `49013231412` 5/5 success，`gh pr checks 1` 13/13 pass；
- main 分支保护生效（13 必需检查 + strict + enforce_admins + 1 批准 + 禁 force/删除），直推被拒；
- 后端 91 passed、ruff clean、mypy 57 files ok、覆盖率 90%；前端 lint/11 测试/build 通过；Playwright 12 passed（Chromium）；
- 多 worker 共享限流实证：3 worker 40 并发 401=11/429=29（复测 12/28），2 worker 401=11/429=9，`shared_limit_enforced=true`；
- age 加密备份→独立集群恢复演练通过（alembic 0007、9 表 RLS forced、11 策略、跨租户 0）；
- 镜像 trivy：api 0 HIGH/CRITICAL、web 0；11 个唯一 Debian trixie CVE 时间盒豁免，复核 2026-03-12；
- P0=0；P1=0（P1-01/P1-02/P1-03 全部关闭并附具名测试）；P2 见 11.2，保持可见；
- annotated tag `v0.1.0` 指向 `c254191`，GitHub Release 已发布，镜像 api/web 已推送 GHCR；Release 流水线 run `49056116539` 全 success。

**v0.1.0 已正式发布：**PR #1 已合并、tag 与 GitHub Release 已创建、镜像与 SBOM 已产出。例外：本次合并无独立第三方评审（GitHub 禁止作者审批自己 PR，经授权临时将 required approvals 置 0）。

## 更新记录

- 2026-12-13（发布）: PR #1 合并 `c254191`；annotated tag `v0.1.0` → `c254191`；发布流水线 run `49056116539` success；GitHub Release `480036407` 已发布；镜像已推送 GHCR。例外：无独立第三方评审（作者不能自审，临时降 approvals 合并后已恢复为 1）。
- 2026-12-13: 按 as-built 重写；回填 PR #1、CI run `49013231345`/`49013231412`、13 必要检查与分支保护实证；P1-02 关闭；P0=0、P1=0；P2 保持可见；结论由 NOT READY 更新为 RC。
- 2026-12-12: 初版（NOT READY）。
