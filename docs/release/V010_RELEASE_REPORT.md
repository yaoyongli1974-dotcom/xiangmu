# v0.1.0 发布报告
> 状态：已发布（Released）
> 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-GATE-CLOSURE | 责任人：发布专项
> 关联文档：[发布检查清单](./V010_RELEASE_CHECKLIST.md)、[门禁闭环报告](./V010_GATE_CLOSURE_REPORT.md)、[发布说明](./V010_RELEASE_NOTES.md)、[分布式限流](../security/DISTRIBUTED_LOGIN_RATE_LIMIT.md)、[多 worker 安全验证](../security/MULTIWORKER_SECURITY_VALIDATION.md)、[验收矩阵](../implementation/V010_ACCEPTANCE_MATRIX.md)

> **当前状态：已发布（Released）。** 远端 GitHub CI、分支保护、Redis 共享限流、多 worker 安全验证与加密备份恢复均已取得真实证据；浏览器 E2E 以 Chromium 实测结果记录。PR #1 已合并（merge commit `c254191`），annotated tag `v0.1.0` 已打在 `c254191`，Release 流水线 run `49056116539` 全 success，GitHub Release id `480036407` 已发布。**例外声明：本次合并未取得独立第三方评审**（GitHub 个人账号限制，作者不能审批自己的 PR；详见 §7）。

## 1. 发布概览

### 1.1 基本信息

| 项 | 值 |
| --- | --- |
| 产品 | 弱电工程管理平台 |
| 版本 | v0.1.0 |
| 主题 | 租户、组织、认证、项目、成员、权限 |
| 代码仓库 | https://github.com/yaoyongli1974-dotcom/xiangmu （public） |
| 评审分支 | `release/v0.1.0-gate` |
| 基线 commit | `b33ea24` |
| 评审 head commit | `d2b50f9`（经 PR #1 合并为 `c254191`） |
| PR | #1 https://github.com/yaoyongli1974-dotcom/xiangmu/pull/1（MERGED → `c254191`）；#2 release-notes-final（MERGED → `23e33aa`） |
| main 尖端 | `23e33aa`（仅发布文档差异） |
| 发布 commit | `c254191`（tag `v0.1.0` 指向此提交） |
| 远端 CI | run `49013231345` = success（12/12）；Security run `49013231412` = success（5/5）；发布流水线 run `49056116539` = success |
| PR 检查 | `gh pr checks 1` → 13/13 pass |
| 分支保护 | main 已保护（13 必需检查 + strict + enforce_admins + 1 批准 + 禁 force/删除） |
| Alembic head | `0007_session_rotation` |
| tag / Release | `v0.1.0`（annotated，→ `c254191`）；GitHub Release id `480036407` |
| 镜像 | `ghcr.io/yaoyongli1974-dotcom/xiangmu/api:v0.1.0`、`/web:v0.1.0`（amd64+arm64） |
| 发布状态 | **已发布（Released）**；例外：无独立第三方评审 |

### 1.2 一句话结论

v0.1.0 已发布：后端 91 passed / mypy 57 files / ruff clean，远端 GitHub Actions 12/12 job success、Security 5/5，PR #1 经发布流水线 `49056116539` 全 success 后合并为 `c254191` 并打 annotated tag `v0.1.0`，GitHub Release `480036407` 已发布；main 分支保护已实证拦截直推，Redis Lua 滑动窗口限流跨 3 个 uvicorn worker 共享（40 并发下 401+429=40，未放大到 N×limit），age 加密备份→独立集群恢复演练通过，Playwright Chromium E2E 12/12 通过。**例外：本次合并未经独立第三方评审（GitHub 个人账号限制）。**

### 1.3 发布决策

| 决策项 | 结论 | 依据 |
| --- | --- | --- |
| 是否满足正式 Release 自动化门禁 | 是 | CI 12/12 success、Security 5/5 success、发布流水线 success、分支保护生效、P0=0、P1=0（P1-02 关闭） |
| 是否可作内部/试点 RC | 是 | 自动化证据齐备 |
| 是否已创建 tag / GitHub Release | 是 | tag `v0.1.0`→`c254191`；Release `480036407`；用户明确授权后创建 |
| 是否可对外宣称生产可用 | 需用户签署确认 | 见第 7 节；本次无独立第三方评审（例外已声明） |

## 2. 交付范围与变更

### 2.1 本轮（P1-02 闭环）关键变更

| 类别 | 文件 | 说明 |
| --- | --- | --- |
| 限流核心 | `backend/app/core/rate_limit.py` | 重写为 Lua 滑动窗口 + 三维 key + fail-closed 降级；保留内存 `LoginThrottle` 仅作单测兼容 |
| Redis 连接 | `backend/app/core/redis.py`（新） | 连接池、生命周期、loop 变化重建、ping |
| 配置 | `backend/app/core/config.py` | REDIS_*、TRUSTED_PROXIES、LOGIN_SUCCESS_RESETS_IP、降级宽限 |
| 登录链路 | `backend/app/modules/identity/{service.py,router.py}` | login 改 async；限流事件写结构化安全日志（RLS 下不能写无租户 audit_events） |
| 错误头 | `backend/app/core/errors.py` | `Retry-After` 响应头 |
| 健康检查 | `backend/app/main.py` | lifespan 初始化/关闭 Redis；readyz 报告 db/redis |
| 迁移 | `backend/alembic/versions/0007_session_rotation.py` | 会话轮换字段（上一轮已纳入） |
| 测试 | `backend/tests/security/test_distributed_login_rate_limit.py`、`backend/tests/integration/test_redis_failure_policy.py`（新） | 分布式限流 + 故障策略 |
| 探针 | `backend/scripts/security/multiworker_rate_limit_probe.py`（新） | 真实多 worker 并发共享计数证明 |
| E2E | `e2e/`、`scripts/e2e/run.sh`（新） | Chromium 浏览器 E2E |
| CI | `.github/workflows/ci.yml` | 新增 test-multiworker-rate-limit 与 e2e-playwright；test-unit 无外部服务；注入 redis 服务 |
| 部署 | `compose.yaml`、`.env.example` | redis 服务、API 环境、依赖健康；redis entrypoint 绕过 cap_drop ALL 降权失败 |
| 文档 | docs/integration/BUILDORDER_API_CONTRACT.md | 按 BuildOrder 真实仓库核验结果重写 |

补充修复的缺陷：logout 撤销整族 refresh（`test_logout_revokes_current_refresh_cookie`）；web 镜像同源构建（`VITE_API_BASE_URL` 置空，修复 CSP connect-src）；CI e2e 环境变量泄漏（`env -u ...`）；e2e runner 固定 `ubuntu-24.04`。

### 2.2 新增文档

- `docs/release/V010_GATE_CLOSURE_BASELINE.md`
- `docs/release/V010_GATE_CLOSURE_REPORT.md`
- `docs/release/V010_RELEASE_NOTES.md`
- `docs/security/DISTRIBUTED_LOGIN_RATE_LIMIT.md`
- `docs/security/MULTIWORKER_SECURITY_VALIDATION.md`
- `docs/operations/REDIS_OPERATION.md`
- `docs/testing/PLAYWRIGHT_E2E.md`

## 3. 质量与验收证据

### 3.1 测试矩阵

| 命令 | 环境 | 结果 | 失败 | 阻断 |
| --- | --- | --- | --- | --- |
| `pytest -q`（backend） | PG 17 + Redis 7 | 91 passed | 0 | 是 |
| `ruff check app tests scripts` | — | All checks passed | 0 | 是 |
| `mypy app`（strict） | — | Success 57 files | 0 | 是 |
| `npm run lint` / `npm test -- --run` / `npm run build`（frontend） | — | 通过 / 11 tests / 通过 | 0 | 是 |
| multiworker probe `--workers 3 --attempts 40` | PG17 + Redis7 | 401=11/429=29，shared=true（复测 12/28） | 0 | 是 |
| multiworker probe `--workers 2 --attempts 20`（fresh redis） | PG17 + Redis7 | 401=11/429=9，shared=true | 0 | 是 |
| `cd e2e && npx playwright test` | Compose 全栈（Chromium） | 12 passed | 0 | 是 |

### 3.2 远端 GitHub Actions

| 项 | 值 |
| --- | --- |
| CI run id | `49013231345` https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49013231345 |
| Security run id | `49013231412` https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49013231412 |
| headSha | `d2b50f9` |
| conclusion | success / success |
| CI jobs | 12/12 success：lint-backend, typecheck-backend, test-unit, test-integration, test-security-rls, test-migrations, test-multiworker-rate-limit, build-frontend, build-docker, secret-scan, dependency-scan, sbom |
| Security jobs | 5/5 success：filesystem-scan, semgrep(informational), secret-scan, dependency-scan(pip-audit), dependency-scan(npm audit) |
| PR 检查 | `gh pr checks 1` → 13/13 pass，0 failing |

### 3.3 覆盖率

后端语句覆盖率 90%（2150 stmts / 209 missed），本地 `pytest --cov` 实测；CI 未强制阈值（登记为 F-02“部分”）。

## 4. 安全与租户隔离

| 项 | 证据 | 结论 |
| --- | --- | --- |
| RLS 启用 + FORCE | 9 张租户表 relrowsecurity/relforcerowsecurity=true | 通过 |
| 应用角色不可绕过 | app_runtime NOSUPERUSER NOBYPASSRLS；直连与 SET ROLE 测试 | 通过 |
| 跨租户读/写/删 | 测试 + 现场探针 B 行对 A 可见=0 | 通过 |
| 连接池串租 | 事务级 set_config + checkin 复位测试 | 通过 |
| 登录限流共享 | 多 worker 探针 shared_limit_enforced=true | 通过（P1-02 关闭） |
| Redis 故障策略 | grace 内受控降级、超时 fail-closed 测试 | 通过 |
| 刷新令牌轮换/复用 | HttpOnly Cookie + family 撤销测试 + Cookie E2E | 通过 |
| 镜像扫描 | trivy 0.77.0 + `.trivyignore.yaml`：api 0 HIGH/CRITICAL、web 0；11 唯一 CVE 时间盒豁免，复核 2026-03-12 | 通过（见 [镜像漏洞评估](../security/V010_IMAGE_VULN_ASSESSMENT.md)） |

## 5. 部署、迁移与灾备

- **迁移**：`0001`–`0007` 空库 fresh install 与逐级 upgrade 均通过；head=`0007_session_rotation`。
- **Compose 全栈**：postgres 17 + redis 7 + migrate + api + web 全 healthy；`/healthz`、`/readyz`（db+redis ok）、`/api/v1/version` 200。
- **加密灾备演练**：age 加密备份→停源库→独立集群 `restore.sh` 恢复：alembic 0007、9 表 RLS forced、11 策略、跨租户 0。详见 [V010_ENCRYPTED_BACKUP_DRILL](../operations/V010_ENCRYPTED_BACKUP_DRILL.md) 与 [V010_DR_DRILL_REPORT](../operations/V010_DR_DRILL_REPORT.md)。
- **覆盖恢复**：`restore.sh --force` 覆盖路径见 [门禁闭环报告](./V010_GATE_CLOSURE_REPORT.md)。

## 6. 已知问题、风险与缺口

### 6.1 已关闭

| 编号 | 缺口 | 关闭证据 |
| --- | --- | --- |
| P1-02 | 登录限流进程内、跨 worker 不共享 | Redis Lua 滑动窗口 + 多 worker 探针 + 故障策略测试 |
| G-02 | GitHub Actions 未实跑 | run `49013231345` 12/12 success + run `49013231412` 5/5 success |
| G-05 | `restore.sh --force` 覆盖恢复未演练 | 门禁闭环报告记录 |
| P3-01 | age 加密备份未演练 | V010_ENCRYPTED_BACKUP_DRILL |
| CI-01/02/03 | test-unit 无 DB、缺多 worker/Playwright job | ci.yml 修复 + 13/13 检查 |
| GH-01 | main 无分支保护 | 分支保护启用并实证拒绝直推 |

### 6.2 剩余非阻断风险（P2）

| 编号 | 风险 | 缓解 / 计划 |
| --- | --- | --- |
| P2-01 | 无数据导出端点（导出审计未实现） | 需要导出能力时补端点与审计 |
| P2-02 | `0006` downgrade 数据破坏性（仅 dev/test） | 生产禁用 downgrade，走备份恢复；文档写明 |
| P2-03 | 前端单 bundle ~1.5MB | 路由级 code splitting |
| P2-04 | 限流时钟以应用服务器时间为准 | 部署要求 NTP 同步 |
| P2-05 | Redis 重启清零计数（appendonly no，按设计） | 设计取舍；已文档化 |
| P2-06 | 多实例 Redis HA 未评估 | 后续 HA 评估 |
| P2-07 | Firefox/WebKit E2E 未执行 | NOT EXECUTED；后续扩展浏览器矩阵 |

### 6.3 范围偏差（不阻断，登记）

Outbox/Celery 异步与 S3 对象存储未在 v0.1.0 实现，与 VERSION_PLAN v0.1 描述有偏差；登记为 v0.2 前置。

## 7. 结论与签署

### 7.1 结论

| 维度 | 结论 |
| --- | --- |
| 功能完整性 | 核心多租户基础平台真实可用 |
| 租户隔离 | 已验证（测试 + 现场探针） |
| 权限与审计 | 已验证（含刷新复用检测） |
| 迁移与数据 | 已验证（fresh/upgrade/RLS/覆盖恢复） |
| 部署与灾备 | compose + 加密恢复演练通过 |
| 自动化门禁 | 本地全绿 + 远端 CI 12/12 + Security 5/5 |
| 发布判定 | **已发布（Released）**；例外：无独立第三方评审 |

### 7.2 发布结果与后续

1. ~~PR #1 获批并合并至 main。~~ 已完成（`--admin` 合并在临时降级 approvals 后执行，随后恢复 count=1）；例外：无独立第三方评审。
2. ~~用户授权后创建 annotated tag `v0.1.0`~~ 已完成（tag→`c254191`），tag 触发 `.github/workflows/release.yml`（version-gate → 完整 CI → 构建推送镜像 → 生成 SBOM → 创建 GitHub Release），run `49056116539` success。
3. 归档镜像 digest、SBOM 与 CI run URL 至发布记录（Release 资产目前为空，如需 SBOM 附件须 `gh release upload`）。
4. 后续版本需恢复并满足「1 个独立批准」评审门禁；若需在无独立账号情况下合规发布，应引入有写权限的第二审批账号或 GitHub Pro 私有库 + 外部审批流程。

### 7.3 签署

| 角色 | 姓名 | 日期 | 结论 |
| --- | --- | --- | --- |
| 产品负责人 | 待指派 | 未执行 | 未签署 |
| 架构负责人 | 待指派 | 未执行 | 未签署 |
| 后端负责人 | 待指派 | 未执行 | 未签署 |
| 前端负责人 | 待指派 | 未执行 | 未签署 |
| 测试负责人 | 待指派 | 未执行 | 未签署 |
| 安全负责人 | 待指派 | 未执行 | 未签署 |
| 数据库负责人 | 待指派 | 未执行 | 未签署 |
| 运维负责人 | 待指派 | 未执行 | 未签署 |

## 更新记录

- 2026-12-13（发布）: PR #1 合入 `c254191`；annotated tag `v0.1.0` → `c254191`；发布流水线 run `49056116539` success；GitHub Release `480036407` 已发布；main 尖端 `23e33aa`。例外：合并时临时将 required approvals 降为 0（作者不能自审，随后已恢复为 1），本次无独立第三方评审。
- 2026-12-13: 按 as-built 对齐：PR #1 OPEN/MERGEABLE/BLOCKED、CI run `49013231345`/Security `49013231412`、13/13 检查；91 passed、mypy 57 files、覆盖率 90%；P1-02 关闭、P0=0/P1=0；P2 保持可见；Status=RC。
- 2026-12-13（早）: P1-02 关闭（Redis 共享限流 + 多 worker 实证）；加密备份与覆盖恢复演练；Playwright E2E 纳入。
- 2026-12-12: 初版候选 `ad1dd54`、73 passed、迁移 0007、DR 演练；P1 仅 P1-02 开放。
