# v0.1.0 发布报告
> 状态：草稿（NOT READY） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[发布检查清单](./V010_RELEASE_CHECKLIST.md)、[V010 基线](../implementation/V010_BASELINE.md)、[验收矩阵](../implementation/V010_ACCEPTANCE_MATRIX.md)、[生产就绪](../quality/PRODUCTION_READINESS.md)

> **当前状态：NOT READY。** 本报告已按真实测试与演练结果回填；age 加密备份已完成真实演练（见 [V010_ENCRYPTED_BACKUP_DRILL](../operations/V010_ENCRYPTED_BACKUP_DRILL.md)）。GitHub Actions、tag/Release 与部分 E2E 仍按"未执行"记录，不得写成"通过"。

## 1. 发布概览

### 1.1 基本信息

| 项 | 值 |
| --- | --- |
| 产品 | 弱电工程管理平台 |
| 版本 | v0.1.0 |
| 主题 | 租户、组织、认证、项目、成员、权限 |
| 计划发布日期 | 待定（不以版本号承诺日期） |
| 基线 commit | `1e23193b90e6bab6bcae26bfe3deaa77981d7b0a` |
| 发布 commit | `ad1dd54`（发布候选；工作树在文档回填前干净） |
| tag | `v0.1.0`（未创建） |
| Alembic head | `0007_session_rotation` |
| 发布状态 | **NOT READY**（可作内部/试点 RC） |
| 适用环境 | 私有化单租户；Docker Compose |
| 数据库 | PostgreSQL 17 |

### 1.2 一句话结论

工作树在 `ad1dd54` 已包含可运行实现：后端 73 passed，ruff 通过，mypy strict 56 files 通过；前端 lint、5 文件/11 测试、build 通过；compose 栈用当前代码重建后 `/healthz`、`/readyz`、`/api/v1/version` 均返回 200；刷新令牌改为 HttpOnly Cookie 轮换并具备复用检测；灾备演练重跑通过；镜像扫描在 `.trivyignore.yaml` 下达标。但仓库无远程，GitHub Actions 从未实跑；未打 tag/Release；真实浏览器 E2E 与 P1-02 未关闭，因此 **v0.1.0 尚不具备正式发布条件**，仅可作为内部/试点 RC。缺口见第 6 节。

### 1.3 发布决策

| 决策项 | 结论 | 依据 |
| --- | --- | --- |
| 是否可正式发布 | 否 | GitHub Actions 未跑、无 tag/Release、P1-02 未关闭 |
| 是否可作内部/试点 RC | 是（受剩余门禁约束） | 本地测试、compose E2E、DR 演练与镜像扫描通过；但未完成 CI 与浏览器 E2E |
| 是否可对外演示 | 否（可内部演示） | 本地 compose 栈可用，但未完成发布证据 |
| 下一次评审条件 | 配置远程并实跑 GitHub Actions、打 tag、关闭 P1-02、补真实浏览器 E2E | 见第 6、7 节 |

## 2. 交付范围与变更

### 2.1 本轮范围

| 能力 | 是否在 v0.1.0 | 当前状态（工作树） |
| --- | --- | --- |
| 用户、认证、会话、登录限流 | 是 | 已实现；刷新轮换 + HttpOnly Cookie + 复用检测；限流为进程内 |
| 租户与租户配置 | 是 | 已实现 |
| 租户成员与邀请 | 是 | 已实现 |
| 组织树 | 是 | 已实现 |
| 项目与租户内编号 | 是 | 已实现 |
| 项目成员与项目角色 | 是 | 已实现 |
| 角色、权限、角色权限、成员角色 | 是 | 已实现（22 权限、5 内置角色） |
| append-only 审计 | 是 | 已实现 |
| 文件元数据、本地存储、安全上传下载 | 是 | 已实现 |
| 迁移、RLS、幂等 seed | 是 | 已实现（head 0007） |
| 健康/就绪、备份恢复、私有化部署 | 是 | 已实现；加密备份已演练 |
| 前端壳应用 | 是 | 已实现（lint/test/build 通过） |

### 2.2 明确不在本轮

合同、成本、采购、库存、计划、质量、安全、调试、设备、筑序同步、BIM、AI、离线、原生应用、Outbox/Celery、Redis、S3。范围外能力不得以"顺手做了"进入发布；如进入，必须重新走范围与门禁评审。

### 2.3 与既有文档的偏差

| 编号 | 偏差 | 处理 | 状态 |
| --- | --- | --- | --- |
| DEV-01 | Python 3.12 → 3.13 | 以本轮决策为准；补 ADR | 待评审 |
| DEV-02 | React 18 → 19 | 以本轮决策为准；补 ADR | 待评审 |
| DEV-03 | PostgreSQL 16 → 17 | 以本轮决策为准 | 待评审 |
| DEV-04 | User 单租户 → 全局 User + TenantMembership | 以本轮决策为准；补 ADR | 待评审 |
| DEV-05 | Membership 单角色 → 多角色关联 | 以本轮决策为准；补 ADR | 待评审 |
| DEV-06 | v0.1 含 Outbox 骨架 → 本轮不做 | 列为 v0.2 前置 | 已知缺口 |
| DEV-07 | Redis/Celery → 本轮不做 | 会话/限流用 PostgreSQL；限流当前为进程内 | 已知限制 |
| DEV-08 | S3 → 本地存储适配器 | 保留 FileStore 接口 | 已知限制 |

## 3. 质量与验收证据

### 3.1 验收矩阵状态

| 表 | 条目数 | 已验证 | 部分已验证 | 未执行 | 备注 |
| --- | --- | --- | --- | --- | --- |
| A 功能 | 7 | 2 | 5 | 0 | — |
| B 隔离与权限 | 8 | 5 | 2 | 1 | B-05 未执行 |
| C 迁移与数据 | 6 | 4 | 0 | 2 | C-03/C-06 未执行 |
| D 安全 | 5 | 3 | 1 | 1 | D-05 未执行 |
| E 部署与恢复 | 8 | 2 | 3 | 3 | E-01/E-04 已验证；E-05/06/07 未执行 |
| F 质量与发布 | 7 | 0 | 1 | 6 | F-03 本地扫描通过；CI/tag 未完成 |
| 合计 | 41 | 16 | 12 | 13 | — |

说明：E/F 项中，凡有本地真实命令或现场证据的条目按"已验证/部分已验证"记录；仍需 GitHub Actions/tag/浏览器证据的条目保留"未执行"。数字来自[验收矩阵](../implementation/V010_ACCEPTANCE_MATRIX.md) 2026-12-12 回填，当前不存在未执行却被写成"通过"的条目。

### 3.2 自动化测试与现场验证

| 类别 | 执行命令 | 结果 |
| --- | --- | --- |
| 后端测试 | `cd backend && .venv/bin/python -m pytest -q` | 73 passed（7.25s）；security 组含 5 个 tenant-switch 测试 |
| 后端静态检查 | `cd backend && ruff check app tests && mypy app` | ruff clean；mypy strict clean（56 files） |
| 前端安装/检查 | `cd frontend && npm run lint && npm test -- --run && npm run build` | lint 通过；5 个测试文件、11 个测试通过；build 成功 |
| 前端构建产物 | `npm run build` | 单 chunk 约 1.5 MB，P2-03 未关闭 |
| compose 栈 | `docker compose -p xme2e up -d --build` | postgres healthy；migrate Exited(0)；api healthy；web up；镜像由当前代码重建 |
| 网关探针 | `curl :8080/healthz`、`/readyz`、`/api/v1/version` | 200；`{"status":"ok"}`、`{"status":"ready"}`、版本 `0.1.0`；`/api/v1/healthz` 为 404 |
| 现场 API E2E | 以 app_runtime 注册、登录、建项目、建组织、查审计 | 真实持久化行，tenant_id 正确 |
| Cookie E2E | curl Cookie jar 注册、刷新、重放旧刷新 Cookie | 写入 `#HttpOnly_xiangmu_refresh`；刷新成功一次；重放 401 `refresh_reuse`；新链随后失效（家族撤销） |
| 跨租户探针 | app_runtime 直连，无/伪造/租户 A/其他租户上下文 | 0/0/1/0 行；`bypassrls=false` |
| 依赖/镜像扫描 | `pip-audit`；`npm audit`；gitleaks；`trivy image` + `.trivyignore.yaml` | pip/npm/gitleaks 本地通过；api 剩余 Python 0 条/Debian 0 行；web 0 CRITICAL/HIGH；11 个唯一 CVE 时间盒豁免 |
| 灾备演练 | `bash scripts/dr_drill.sh` | `DRILL_RESULT=pass`，9 项检查通过，`total_ms=8523` |

未执行：GitHub Actions 真实运行（仓库无远程，仅 YAML 校验）、Playwright/真实浏览器 E2E、CORS/CSRF 浏览器级测试、多 worker 限流压测、TLS 真实环境、`restore.sh --force` 覆盖路径。

### 3.3 缺陷

| 级别 | 数量 | 说明 |
| --- | --- | --- |
| P0 | 0 | 本地测试与演练未发现 |
| P1 | 1 | P1-02 进程内限流；P1-01/P1-03 已关闭 |
| P2 | 3 | 无导出端点；0006 downgrade 数据破坏性；前端单 chunk 约 1.5 MB；缺真实浏览器 E2E（覆盖 90%、性能基线 8 并发已补） |
| P3 | 0 | age 加密备份已演练（[V010_ENCRYPTED_BACKUP_DRILL](../operations/V010_ENCRYPTED_BACKUP_DRILL.md)） |

发布要求 P0/P1 为 0；当前 P1-02 未关闭，按阻断处理。清单见[发布检查清单](./V010_RELEASE_CHECKLIST.md) 10.1。

### 3.4 未执行说明

本轮已执行本地测试、compose E2E、DR 演练、镜像扫描与 Cookie 轮换验证，但未执行 GitHub Actions、tag/Release、Playwright、CORS/CSRF 浏览器级测试、`restore.sh --force` 覆盖路径、多 worker 限流压测与真实 TLS。age 加密备份已演练。上述未执行项不得以"设计上通过"替代。

### 3.5 P0/P1 问题清单

| 编号 | 级别 | 问题 | 关闭条件 | 状态 |
| --- | --- | --- | --- | --- |
| P1-01 | P1 | refresh token 曾存于浏览器 `sessionStorage`，非 HttpOnly Cookie | 已改 HttpOnly/Secure/SameSite=Strict Cookie；access token 仅存内存 | 已关闭 |
| P1-02 | P1 | 登录限流为进程内内存计数，多 worker 失效 | 引入 Redis 或共享存储并压测 | **开放（阻断）** |
| P1-03 | P1 | refresh token 未轮换；登出撤销共享 jti | 已实现每次刷新轮换、复用检测与家族撤销 | 已关闭 |
| P2-01 | P2 | 无导出端点，无 `audit.export` | 需要导出时补端点与审计 | 开放（非阻断） |
| P2-02 | P2 | `0006` downgrade 数据破坏性 | 生产回滚走备份恢复；文档已标注 | 开放（非阻断） |
| P2-03 | P2 | 前端 bundle 约 1.5 MB 单 chunk | 代码分割/按路由懒加载 | 开放（非阻断） |
| P2-04 | P2 | 无真实浏览器 E2E（Playwright） | 补浏览器级登录/切租户/审批流回归 | 开放（非阻断） |
| P3-01 | P3 | age 加密备份未演练 | 一次性环境完成加密备份/解密/恢复 | **已关闭**：源库停止后由 .dump.age 恢复至独立集群，RESTORE_VERIFY=pass，隔离探针 0 泄漏（[V010_ENCRYPTED_BACKUP_DRILL](../operations/V010_ENCRYPTED_BACKUP_DRILL.md)） |

当前 P0 为 0；P1-02 未关闭，按阻断处理。

## 4. 安全与租户隔离

### 4.1 防线状态

| 防线 | 设计文档 | 实现 | 验证 |
| --- | --- | --- | --- |
| 应用层租户上下文 | [TENANT_ISOLATION](../security/TENANT_ISOLATION.md) | 已实现 | 单元测试 + 集成测试 |
| 数据库 RLS + FORCE | [RLS_DESIGN](../security/RLS_DESIGN.md) | 已实现（8 张租户表 + bootstrap） | 直连测试 + 现场探针 |
| 角色最小权限 | [RBAC](../security/RBAC.md) | 已实现（22 权限、5 内置角色） | 单元测试 + 集成测试 |
| 审计 append-only | [AUDIT_POLICY](../security/AUDIT_POLICY.md) | 已实现 | 权限/触发器测试 |
| 文件访问授权 | [TENANT_ISOLATION](../security/TENANT_ISOLATION.md) 第 7 节 | 已实现 | 上传/下载/跨租户测试 |
| 威胁模型 | [THREAT_MODEL](../security/THREAT_MODEL.md) | 24 条已识别 | 部分验证 |

### 4.2 安全结论

| 项 | 结论 |
| --- | --- |
| 跨租户隔离是否可证明 | 是（测试 + 现场探针） |
| RLS 是否强制 | 是（9 张表 `relforcerowsecurity=true`） |
| 审计是否不可篡改 | 是（仅 SELECT/INSERT；触发器拒绝 UPDATE/DELETE） |
| 文件是否越权可下载 | 否（跨租户 404） |
| 刷新令牌是否可被 JS 读取 | 否（HttpOnly Cookie；access token 仅存内存） |
| 旧刷新令牌重放是否被检测 | 是（401 `refresh_reuse`，家族撤销） |
| 是否存在未修复高危 | trivy 0.77.0 + `.trivyignore.yaml`：api 剩余 Python 0 条/Debian 0 行，web 0 CRITICAL/HIGH；11 个唯一 CVE 时间盒豁免（上游未修复且运行时不可达） |
| 是否满足安全门禁 | 部分：隔离/审计/镜像扫描满足；P1-02 与 CI 扫描未关闭 |

### 4.3 已知安全限制

1. 无 MFA；v0.1.0 仅密码认证。
2. 无 WAF/IPS；依赖 Nginx 限流与网络边界。
3. 本地文件存储无对象级加密；依赖磁盘与目录权限。
4. 备份加密私钥需离线保管；age 加密路径已演练（临时密钥；生产需 KMS 托管）。
5. 无集中日志/SIEM；审计与日志保留依赖单机。
6. 平台管理员授予流程仅 CLI，无界面与审批流。
7. **P1-02**：登录限流为进程内内存计数，多 worker 下失效；需 Redis 或共享存储。
8. 刷新令牌轮换/家族撤销后，已签发 access token 仍存活至 `exp`（≤15 分钟）；这是会话撤销残余窗口。
9. 镜像仍有 11 个唯一 CVE 的 Debian/Alpine 上游未修复项，按时间盒豁免；复核日 2026-03-12，并跟踪 CVE-2026-54369。
10. 未执行浏览器级 CSRF/CORS 测试；当前 CSRF 缓解依赖 `SameSite=Strict` 与 Cookie 路径限定。

## 5. 部署、迁移与灾备

### 5.1 部署

| 项 | 要求 | 状态 |
| --- | --- | --- |
| 后端镜像 | Python 3.13，多阶段，非 root | 已实现；compose 配置 uid 10001、read_only、cap_drop ALL、no-new-privileges |
| 前端镜像 | Node 22 构建，Nginx unprivileged | 已实现；nginx 1.29-alpine，uid 101，:8080 |
| Compose | db/migrate/api/web + backup(profile ops) | 已实现并启动验证 |
| 迁移服务 | 成功后才启动 API | 已实现；migrate Exited(0) |
| 健康检查 | healthz/readyz | 已实现；200（`/api/v1/healthz` 为 404） |
| 版本端点 | `/api/v1/version` | 已实现；200，name/version/api 正确 |
| TLS | 443 或受控内网 | 未验证 |
| 密钥 | secret 注入，缺失即失败 | 未独立验证；compose 已清空 api 的 admin/migration/backup 密码 |
| 备份 | 加密、校验、可恢复 | 未加密路径与 `.sha256` 已验证；加密未演练 |

### 5.2 迁移

| 项 | 要求 | 状态 |
| --- | --- | --- |
| revision 链 | 0001–0007，单 head | 已实现；head `0007_session_rotation` |
| 角色初始化 | 0001 断言、deploy 脚本创建 | 已实现（PG17 assert-not-create） |
| 0007 会话轮换 | family_id/remember + 回填 + 索引 | 已实现；回填 `family_id = id` |
| fresh install | 空库升级成功 | 已验证 |
| downgrade/upgrade | 成对且可重复 | 已验证；0006 downgrade 数据破坏性；0007 回退丢失家族语义 |
| RLS/触发器/授权 | 纳入迁移 | 已实现 |
| seed | 幂等 | 已实现；独立幂等测试未执行 |
| 版本守卫 | readiness 校验 revision | 已实现；异常路径未独立验证 |

### 5.3 灾备

| 项 | 要求 | 状态 |
| --- | --- | --- |
| 备份 | pg_dump custom + 哈希 + 加密 | custom 与 `.sha256` 已验证；age 加密备份→解密→异库恢复已验证（[V010_ENCRYPTED_BACKUP_DRILL](../operations/V010_ENCRYPTED_BACKUP_DRILL.md)） |
| 恢复 | 新库恢复 + 授权重建 + 验证 | 已验证（`dr_restore`） |
| 隔离验证 | 恢复后跨租户零行 | 已验证（0 行） |
| 演练报告 | 真实命令、时间、数据量 | 已回填，见[演练报告](../operations/V010_DR_DRILL_REPORT.md) |
| 最新演练 | 2026-12-12T15:55:46Z，9 项检查通过 | `total_ms=8523`，迁移 `0007_session_rotation` |
| RTO/RPO | 实测或合同约定 | RTO 约 3.824 s；RPO 未记录 |

## 6. 已知问题、风险与缺口

### 6.1 阻断缺口

| 编号 | 缺口 | 影响 | 关闭条件 | 责任 |
| --- | --- | --- | --- | --- |
| G-01 | 未打 tag，无发布镜像 digest/SBOM | 发布身份不可追溯 | 打 annotated tag、生成 digest 与 SBOM | 发布/运维 |
| G-02 | GitHub Actions 未实跑（仓库无远程） | CI 门禁未证明 | 配置远程、触发并归档全部工作流 | 后端/运维 |
| G-03 | 验收矩阵 13 条未执行、12 条部分 | 发布门禁不成立 | 补齐并复核 | 主控/各负责人 |
| G-04 | 浏览器 E2E、覆盖率、CORS/CSRF 测试未跑 | 前端真实链路与覆盖面未证明 | 执行并归档 | 前端/安全 |
| G-05 | `restore.sh --force` 覆盖恢复未演练 | 覆盖写路径未证明（全新库恢复已验证） | 一次性环境演练 | 运维 |
| G-06 | P1-02 未关闭（其余 P1 已关闭） | 多 worker 限流失效 | 引入共享限流并压测 | 安全/后端 |
| G-07 | Outbox/Celery 未实现 | 与 VERSION_PLAN 有偏差 | 记录为 v0.2 前置 | 架构 |
| G-08 | DEV-01 至 DEV-05 未补 ADR | 文档漂移 | 架构确认并新增 ADR | 架构 |

### 6.2 主要风险

| 风险 | 可能性 | 影响 | 缓解 | 状态 |
| --- | --- | --- | --- | --- |
| RLS 策略遗漏 | 中 | 极高 | 单 FOR ALL + 目录测试 + 直连测试 | 已验证 |
| 连接池串租 | 中 | 极高 | 事务级 set_config + checkin 复位 | 已验证 |
| 备份漏行（RLS） | 中 | 极高 | backup_operator BYPASSRLS + 行数比对 | 部分验证 |
| 迁移不可回滚 | 中 | 高 | 成对实现 + 双路径测试 | 已验证 |
| 前端 mock 混入 | 中 | 高 | 真实 API + 构建检查 | 未发现 |
| 密钥泄露 | 中 | 极高 | secret 注入 + 扫描 | 部分验证 |

### 6.3 工作树实现与文档校正

前期文档中的 revision 链、表名、RLS 策略数已按工作树实现校正：迁移为 `0001_extensions_and_roles` 至 `0007_session_rotation`；表名为复数；RLS 为每张租户表 1 条 FOR ALL 隔离策略 + 3 条 bootstrap 策略（共 11 条）。[RLS_DESIGN](../security/RLS_DESIGN.md)、[MIGRATION_POLICY](../database/MIGRATION_POLICY.md)、[RBAC](../security/RBAC.md) 已同步。历史差异不再作为当前实现描述。

### 6.4 范围偏差

Outbox 骨架、Redis、Celery、S3 未在本轮实现，与 [VERSION_PLAN](../roadmap/VERSION_PLAN.md) 对 v0.1 的描述存在偏差。处理：不擅自扩范围；在 v0.2 前置条件中登记，发布说明明确"v0.1.0 不提供异步与对象存储"。

## 7. 结论与签署

### 7.1 结论

| 维度 | 结论 |
| --- | --- |
| 功能完整性 | 已实现；A 表 2 条已验证、5 条部分 |
| 租户隔离 | 已验证（测试 + 现场探针） |
| 权限与审计 | 权限部分验证；审计已验证；刷新复用检测已实测 |
| 迁移与数据 | 已验证（fresh/upgrade/RLS/不可变；head 0007） |
| 部署与灾备 | compose 与 DR 恢复已验证；加密/覆盖恢复未验证 |
| 质量证据 | 16/41 已验证，12/41 部分，13/41 未执行 |
| 发布判定 | **NOT READY**（可作内部/试点 RC） |

**v0.1.0 不得正式发布、不得对外宣称已完成。** 仅在配置远程并实跑 GitHub Actions、打 tag/Release、关闭 P1-02、补齐浏览器 E2E/覆盖率与加密备份演练后，才可重新评审；当前可作为受控内部/试点 RC。

### 7.2 下一步

1. 配置远程仓库，推送 `ad1dd54` 及其后续文档提交，触发 GitHub Actions 的 CI、security、release 工作流并归档 run 证据。
2. 全部门禁通过后打 annotated tag `v0.1.0`，生成镜像 digest 与 SBOM。
3. 关闭 P1-02：限流改 Redis 或共享存储，并完成多 worker 压测。
4. 执行 Playwright/浏览器 E2E、CORS/CSRF 浏览器级测试、覆盖率门槛与性能基线。
5. 执行 age 加密备份与 `restore.sh --force` 覆盖恢复演练，并复核 11 个 CVE 豁免（2026-03-12，跟踪 CVE-2026-54369）。
6. 由主控回填[发布检查清单](./V010_RELEASE_CHECKLIST.md)与[验收矩阵](../implementation/V010_ACCEPTANCE_MATRIX.md)，非实现者复核 B/C/D。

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

签署完成前，本报告保持"草稿（NOT READY）"。

## 更新记录

- 2026-12-12: 回填发布候选 `ad1dd54`、73 passed、mypy 56 files、迁移 0007、compose/Cookie E2E、镜像扫描与最新 DR 演练；P1 仅 P1-02 开放；结论 NOT READY（可作内部/试点 RC）。
