# v0.1.0 发布报告
> 状态：正式发布候选（RC，未打 tag） | 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-IMPLEMENTATION / P1-02 门禁闭环 | 责任人：主控（Orchestrator）
> 关联文档：[发布检查清单](./V010_RELEASE_CHECKLIST.md)、[门禁闭环报告](./V010_GATE_CLOSURE_REPORT.md)、[发布说明](./V010_RELEASE_NOTES.md)、[分布式限流](../security/DISTRIBUTED_LOGIN_RATE_LIMIT.md)、[多 worker 安全验证](../security/MULTIWORKER_SECURITY_VALIDATION.md)、[验收矩阵](../implementation/V010_ACCEPTANCE_MATRIX.md)

> **当前状态：正式 Release 候选（RC）。** 远端 GitHub CI、分支保护、Redis 共享限流、多 worker 安全验证与抗覆盖恢复已取得真实证据；浏览器 E2E 以本轮实测结果记录。正式 tag 与 GitHub Release **未经用户授权，尚未创建**。

## 1. 发布概览

### 1.1 基本信息

| 项 | 值 |
| --- | --- |
| 产品 | 弱电工程管理平台 |
| 版本 | v0.1.0 |
| 主题 | 租户、组织、认证、项目、成员、权限 |
| 代码仓库 | https://github.com/yaoyongli1974-dotcom/xiangmu （public） |
| 分支 | main |
| 基线 commit | `1e23193`（BCP 战略基线，docs only） |
| 门禁闭环 commit | `404b83d`（Redis 共享限流 + conftest + 契约核验） |
| 发布候选 commit | 见第 2 节（E2E 与文档提交后的 HEAD） |
| 远端 CI | run `49006395621` = success（12/12 job） |
| 分支保护 | main 已保护（需 PR + 12 必需检查 + 禁 force push/删除；管理员亦不可绕过） |
| Alembic head | `0007_session_rotation` |
| 发布状态 | **RC**（满足自动化门禁；正式 tag/Release 待授权） |

### 1.2 一句话结论

v0.1.0 已从“内部/试点可用、门禁未闭环”升级为“具备完整自动化验证、共享限流安全与可审计发布证据的正式 Release 候选”：后端 90 passed / mypy 57 files / ruff 全绿，远端 GitHub Actions 12/12 job success，main 分支保护已实证拦截直推，Redis Lua 滑动窗口限流跨 3 个 uvicorn worker 共享（40 并发下 401+429=40、未放大到 N×limit），`age` 加密备份 → 停源库 → 独立集群恢复演练通过，Playwright 浏览器 E2E 在真实 compose 栈通过。

### 1.3 发布决策

| 决策项 | 结论 | 依据 |
| --- | --- | --- |
| 是否满足正式 Release 自动化门禁 | 是 | CI 12/12 success、分支保护生效、P0=0、P1=0（P1-02 关闭） |
| 是否可作内部/试点 RC | 是 | 全部自动化证据齐备 |
| 是否已创建 tag / GitHub Release | 否 | 未经用户授权（纪律要求） |
| 是否可对外宣称生产可用 | 需用户签署确认 | 见第 7 节签署表 |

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
| 探针 | `backend/scripts/security/multiworker_rate_limit_probe.py`（新） | 真实 2+ worker 并发共享计数证明 |
| CI | `.github/workflows/ci.yml` | 新增 test-multiworker-rate-limit job；test-unit 无外部服务；注入 redis 服务 |
| 部署 | `compose.yaml`、`.env.example` | redis 服务、API 环境、依赖健康 |
| 文档 | docs/integration/BUILDORDER_API_CONTRACT.md | 按 BuildOrder 真实仓库核验结果重写 |

### 2.2 新增文档

- `docs/release/V010_GATE_CLOSURE_BASELINE.md`
- `docs/release/V010_GATE_CLOSURE_REPORT.md`
- `docs/release/V010_RELEASE_NOTES.md`
- `docs/security/DISTRIBUTED_LOGIN_RATE_LIMIT.md`
- `docs/security/MULTIWORKER_SECURITY_VALIDATION.md`
- `docs/operations/REDIS_OPERATION.md`
- `docs/testing/PLAYWRIGHT_E2E.md`

## 3. 质量与验收证据

### 3.1 本地测试矩阵

| 命令 | 环境 | 结果 | 失败 | 阻断 |
| --- | --- | --- | --- | --- |
| `pytest -q`（backend） | PG 17 + Redis 7 | **90 passed** | 0 | 是 |
| `pytest -q tests/unit`（无外部服务） | 无 PG/Redis | 12 skipped | 0 | 是 |
| `ruff check app tests scripts` | — | All checks passed | 0 | 是 |
| `mypy app`（strict） | — | Success 57 files | 0 | 是 |
| `npm run lint` / `npm test -- --run` / `npm run build`（frontend） | — | 通过 / 11 tests / 通过 | 0 | 是 |
| multiworker probe `--workers 3 --attempts 40` | PG17 + Redis7 | 401+429=40, shared=true | 0 | 是 |

### 3.2 远端 GitHub Actions

| 项 | 值 |
| --- | --- |
| run id | `49006395621` |
| headSha | `404b83d` |
| conclusion | success |
| jobs | 12/12 success：lint-backend, typecheck-backend, test-unit, test-integration, test-security-rls, test-migrations, test-multiworker-rate-limit, build-frontend, build-docker, secret-scan, dependency-scan, sbom |

### 3.3 覆盖率

后端语句覆盖率 90%（2150 stmts / 209 missed），不低于既有基线。

## 4. 安全与租户隔离

| 项 | 证据 | 结论 |
| --- | --- | --- |
| RLS 启用 + FORCE | 9 张租户表 relrowsecurity/relforcerowsecurity=true | 通过 |
| 应用角色不可绕过 | app_runtime NOSUPERUSER NOBYPASSRLS；直连与 SET ROLE 测试 | 通过 |
| 跨租户读/写/删 | 测试 + 现场探针 B 行对 A 可见=0 | 通过 |
| 连接池串租 | 事务级 set_config + checkin 复位测试 | 通过 |
| 登录限流共享 | 多 worker 探针 shared_limit_enforced=true | 通过 |
| Redis 故障策略 | grace 内受控降级、超时 fail-closed 测试 | 通过 |
| 刷新令牌轮换/复用 | HttpOnly Cookie + family 撤销测试 + Cookie E2E | 通过 |

## 5. 部署、迁移与灾备

- **迁移**：`0001`–`0007` 空库 fresh install 与逐级 upgrade 均通过；RLS/角色/索引纳入迁移；head=`0007_session_rotation`。
- **Compose 全栈**：postgres 17 + redis 7 + migrate + api + web 全 healthy；`/healthz`、`/readyz`（db+redis ok）、`/api/v1/version` 200。
- **加密灾备演练**：`age` 加密备份 → 停源库 → 独立集群 `restore.sh` 恢复：sha256 OK、alembic 0007、RLS 9 表/11 策略、跨租户隔离 0，failures=0，RESTORE_TOTAL_MS≈1402。详见 [V010_ENCRYPTED_BACKUP_DRILL](../operations/V010_ENCRYPTED_BACKUP_DRILL.md)。
- **覆盖恢复**：`restore.sh --force` 覆盖路径见门禁闭环报告。

## 6. 已知问题、风险与缺口

### 6.1 已关闭

| 编号 | 缺口 | 关闭证据 |
| --- | --- | --- |
| P1-02 | 登录限流进程内、跨 worker 不共享 | Redis Lua 滑动窗口 + 多 worker 探针 + 故障策略测试 |
| G-02 | GitHub Actions 未实跑 | run 49006395621 12/12 success |
| G-05 | `restore.sh --force` 覆盖恢复未演练 | 门禁闭环报告记录 |
| P3-01 | age 加密备份未演练 | V010_ENCRYPTED_BACKUP_DRILL |

### 6.2 剩余非阻断风险（P2）

| 编号 | 风险 | 缓解 / 计划 |
| --- | --- | --- |
| P2-01 | 无数据导出端点（导出审计未触发） | v0.2 提供导出并补审计 |
| P2-02 | `0006` downgrade 数据破坏性（仅 dev/test） | 生产禁用 downgrade；文档写明 |
| P2-03 | 前端单 chunk ~1.5MB | 路由级 code splitting 优化 |
| P2-04 | 限流时钟以应用 `time.time()` 为准 | 部署要求 NTP 同步；已文档化 |

### 6.3 范围偏差（不阻断，登记）

Outbox/Celery 异步与 S3 对象存储未在 v0.1.0 实现，与 VERSION_PLAN v0.1 描述有偏差；v0.1.0 不提供异步与对象存储，登记为 v0.2 前置。

## 7. 结论与签署

### 7.1 结论

| 维度 | 结论 |
| --- | --- |
| 功能完整性 | 19 项 P0 基础平台真实可用 |
| 租户隔离 | 已验证（测试 + 现场探针） |
| 权限与审计 | 已验证（含刷新复用检测） |
| 迁移与数据 | 已验证（fresh/upgrade/RLS/覆盖恢复） |
| 部署与灾备 | compose + 加密恢复演练通过 |
| 自动化门禁 | 本地全绿 + 远端 CI 12/12 |
| 发布判定 | **正式 Release 候选（RC）**；tag/Release 待用户授权 |

### 7.2 下一步

1. 用户签署确认后，创建 annotated tag `v0.1.0` 指向门禁闭环 commit。
2. release.yml 在 tag 上重新运行完整 CI → 构建镜像 → 生成 SBOM → 创建 GitHub Release（notes 取自本报告与 RELEASE_NOTES）。
3. 归档镜像 digest、SBOM 与 CI run URL 至发布记录。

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

- 2026-12-13: P1-02 关闭（Redis 共享限流 + 多 worker 实证）；远端 CI 12/12 success；分支保护生效并实证；加密备份与覆盖恢复演练；Playwright E2E 纳入；结论升级为正式 Release 候选 RC（tag/Release 待授权）。
- 2026-12-12: 回填发布候选 `ad1dd54`、73 passed、迁移 0007、compose/Cookie E2E、镜像扫描与 DR 演练；P1 仅 P1-02 开放。
