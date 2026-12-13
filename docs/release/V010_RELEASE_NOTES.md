# v0.1.0 发布说明（Release Notes）
> 状态：已发布（Released）
> 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-GATE-CLOSURE | 责任人：发布专项
> 关联文档：[发布报告](./V010_RELEASE_REPORT.md)、[发布检查清单](./V010_RELEASE_CHECKLIST.md)、[门禁闭环报告](./V010_GATE_CLOSURE_REPORT.md)

> 本说明对应正式发布 v0.1.0，tag `v0.1.0` 指向 main 合并提交 `c254191`（PR #1）。发布前 CI run 49014709849（12/12）与 Security run 49014709753（5/5）全部通过。

## 发布流程记录（例外声明）

- PR #1 合并时，仓库分支保护要求「至少 1 个批准评审」；GitHub 禁止 PR 作者审批自己的 PR，管理员亦无法绕过该校验。
- 经用户明确授权，临时将 `required_approving_review_count` 由 1 调整为 0 完成合并，随即恢复为 1。
- 因此本次合并**没有独立第三方评审**；代码质量由 13 项 required checks 自动化证据保障。这是如实记录的流程例外，不视为已具备独立评审。

## 概览

v0.1.0 是「弱电工程管理平台」的基础平台版本，交付多租户身份/组织/项目/成员/权限底座、PostgreSQL 行级安全、append-only 审计、文件基础设施与可部署的 SaaS/私有化同源发布基线。本轮（P1-02 闭环）额外交付 Redis 共享登录限流、多 worker 安全验证、远端 CI 与分支保护、浏览器 E2E。

## 亮点

### 多租户与安全
- **共享库共享 schema + `tenant_id` + PostgreSQL RLS（ENABLE + FORCE）**：9 张租户表强制隔离，应用角色 `app_runtime` 无 SUPERUSER/BYPASSRLS，无法绕过。
- **事务级租户上下文**：`set_config(..., is_local=true)` 在事务结束自动清除；连接池 `checkin` 时 rollback + `RESET ALL`，复用无串租。
- **RBAC**：权限点与内置角色，服务端校验链 认证 → 租户成员 → 资源归属 → 权限 → 数据操作。
- **append-only 审计**：关键操作同事务写入；应用角色对审计表仅 INSERT/SELECT；触发器阻止篡改。

### 认证
- 口令哈希（bcrypt，PBKDF2 回退）；登录失败限流。
- **刷新令牌为 HttpOnly + Secure + SameSite=Strict Cookie**，短时轮换 + 复用检测（重放即整族撤销）。
- **租户切换**：重指向会话行，旧 access token 立即失效。

### 分布式登录限流（P1-02 关闭）
- Redis **Lua 滑动窗口**原子计数，维度 IP / 账号 / IP+账号；账号维度以 SHA-256 摘要作 key，不暴露明文。
- 账号规范化（NFKC + strip + casefold）防大小写/全角绕过。
- **fail-closed 受控降级**：Redis 不可用时宽限窗口内受限放行并记录高优先安全事件，超时拒绝，不放任绕过。
- 经真实 `uvicorn --workers 3` + Redis + 40 并发验证：计数跨 worker 共享，未放大到 N×limit（401=11/429=29；2 worker 复测 401=11/429=9）。

### 文件基础设施
- 存储抽象 + 本地适配器（S3 预留）；文件名规范化、路径穿越防护、MIME 白名单、大小上限、SHA-256、下载鉴权与审计。

### 部署与运维
- Docker + Compose 同源部署：postgres 17、redis 7（仅内网、`noeviction`、`requirepass`、`cap_drop ALL`）、migrate、api（非 root、只读 rootfs）、web（nginx）。
- Alembic 迁移 `0001`–`0007`，fresh install 与 upgrade 双路径测试。
- `age` 加密备份 + 独立集群恢复演练；`restore.sh` 默认拒绝覆盖非空库。
- 镜像扫描：Trivy 剩余 0 HIGH/CRITICAL（11 个唯一 Debian 上游未修 CVE 有时间盒豁免与复核日期 2026-03-12）。

### 前端
- React 19 + TS + Vite + Ant Design 5 + Router 7 + TanStack Query。
- 页面：登录、租户切换/创建、仪表盘、组织、项目、项目详情/成员、角色权限、审计。
- access token 仅存内存；刷新走 HttpOnly Cookie；无 mock 数据。

## 已知限制

- v0.1.0 不含异步任务（Outbox/Celery）与对象存储（S3），已登记为 v0.2 前置。
- 无数据导出端点（P2-01，导出审计未实现）。
- 前端单 bundle 约 1.5MB（P2-03）。
- 登录限流时钟依赖应用主机时间，需 NTP（P2-04）。
- Redis 重启清零计数（appendonly no，按设计，P2-05）。
- 多实例 Redis HA 未评估（P2-06）。
- Firefox/WebKit E2E 未执行（仅 Chromium，P2-07）。
- `restore.sh --force` 覆盖恢复仅用于测试环境；生产不走覆盖。

## 升级说明

- 全新部署：`docker compose up -d`（migrate 一次性运行 `alembic upgrade head`）。
- 从 `0006` 升级到 `0007`：新增 `sessions.family_id/remember` 并回填，自动。
- 破坏性 downgrade 仅限 dev/test（P2-02）。

## 验证摘要

| 项 | 结果 |
| --- | --- |
| 后端测试 | 91 passed |
| 静态检查 | ruff clean；mypy strict 57 files |
| 覆盖率 | 语句 90% |
| 远端 CI | run `49014709849` 12/12 success；Security run `49014709753` 5/5 success |
| PR 检查 | `gh pr checks 1` → 13/13 pass |
| 分支保护 | main 保护生效（13 检查 + 禁直推/force/删除） |
| 多 worker 限流 | shared_limit_enforced=true |
| 浏览器 E2E | Playwright Chromium 12 passed（Firefox/WebKit NOT EXECUTED） |
| 灾备 | age 加密备份 + 独立恢复通过 |
| tag / Release | tag `v0.1.0` → `c254191`；GitHub Release 已创建 |

详细证据见[发布报告](./V010_RELEASE_REPORT.md)与[门禁闭环报告](./V010_GATE_CLOSURE_REPORT.md)。
