# v0.1.0 发布报告
> 状态：草稿（NOT READY） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[发布检查清单](./V010_RELEASE_CHECKLIST.md)、[V010 基线](../implementation/V010_BASELINE.md)、[验收矩阵](../implementation/V010_ACCEPTANCE_MATRIX.md)、[生产就绪](../quality/PRODUCTION_READINESS.md)

> **当前状态：NOT READY。** 本报告已按真实测试与演练结果回填；未执行的 GitHub Actions、tag/Release、age 加密与部分 E2E 仍按"未执行"记录，不得写成"通过"。

## 1. 发布概览

### 1.1 基本信息

| 项 | 值 |
| --- | --- |
| 产品 | 弱电工程管理平台 |
| 版本 | v0.1.0 |
| 主题 | 租户、组织、认证、项目、成员、权限 |
| 计划发布日期 | 待定（不以版本号承诺日期） |
| 基线 commit | `1e23193b90e6bab6bcae26bfe3deaa77981d7b0a` |
| 发布 commit | 待回填（工作树尚有未提交实现） |
| tag | `v0.1.0`（未创建） |
| Alembic head | `0006_seed_permissions_roles` |
| 发布状态 | **NOT READY** |
| 适用环境 | 私有化单租户；Docker Compose |
| 数据库 | PostgreSQL 17 |

### 1.2 一句话结论

工作树已包含可运行实现：后端 71 passed，ruff/mypy 通过；前端 lint/test/build 通过；compose prod-like 栈的 `/healthz`、`/readyz`、`/api/v1/version` 均返回 200；灾备演练真实执行并通过。但 GitHub Actions 未实跑，未打 tag/Release，E2E、覆盖率、加密备份与 P1 安全 backlog 未关闭，因此 **v0.1.0 尚不具备发布条件**。缺口见第 6 节。

### 1.3 发布决策

| 决策项 | 结论 | 依据 |
| --- | --- | --- |
| 是否可发布 | 否 | GitHub Actions 未跑、无 tag/Release、P1 未关闭 |
| 是否可试点 | 否 | 同上；E/F 证据不完整 |
| 是否可对外演示 | 否（可内部演示） | 本地 compose 栈可用，但未完成发布证据 |
| 下一次评审条件 | GitHub Actions 全绿、tag/Release 产生、P1 关闭、E2E 与加密演练补齐 | 见第 6、7 节 |

## 2. 交付范围与变更

### 2.1 本轮范围

| 能力 | 是否在 v0.1.0 | 当前状态（工作树） |
| --- | --- | --- |
| 用户、认证、会话、登录限流 | 是 | 已实现；限流为进程内 |
| 租户与租户配置 | 是 | 已实现 |
| 租户成员与邀请 | 是 | 已实现 |
| 组织树 | 是 | 已实现 |
| 项目与租户内编号 | 是 | 已实现 |
| 项目成员与项目角色 | 是 | 已实现 |
| 角色、权限、角色权限、成员角色 | 是 | 已实现（22 权限、5 内置角色） |
| append-only 审计 | 是 | 已实现 |
| 文件元数据、本地存储、安全上传下载 | 是 | 已实现 |
| 迁移、RLS、幂等 seed | 是 | 已实现（head 0006） |
| 健康/就绪、备份恢复、私有化部署 | 是 | 已实现；加密备份未演练 |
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
| E 部署与恢复 | 8 | 0 | 0 | 8 | 5 条备注本地等价验证；CI 未实跑 |
| F 质量与发布 | 7 | 0 | 0 | 7 | 3 条备注本地等价验证；待 tag/CI |
| 合计 | 41 | 14 | 8 | 19 | 8 条含本地等价备注 |

说明：E/F 项按验收矩阵规则仍记"未执行"，即使本地等价命令通过；只有 GitHub Actions/tag 证据完成后才转"已验证"。数字来自[验收矩阵](../implementation/V010_ACCEPTANCE_MATRIX.md) 2026-12-12 回填，当前不存在未执行却被写成"通过"的条目。

### 3.2 自动化测试与现场验证

| 类别 | 执行命令 | 结果 |
| --- | --- | --- |
| 后端测试 | `cd backend && .venv/bin/python -m pytest -q` | 71 passed；security 组含 5 个 tenant-switch 测试 |
| 后端静态检查 | `cd backend && ruff check app tests && mypy app` | ruff clean；mypy strict clean（55 files） |
| 前端安装/检查 | `cd frontend && npm ci && npm run lint && npm test && npm run build` | 全部 exit 0；5 个测试文件、11 个测试 |
| 前端构建产物 | `npm run build` | 单 chunk 约 1.5 MB，优化项非阻断 |
| compose 栈 | `docker compose -p xme2e up -d --build` | postgres healthy；migrate Exited(0)；api healthy；web up |
| 网关探针 | `curl :8080/healthz`、`/readyz`、`/api/v1/version` | 200；版本 `0.1.0` |
| 现场 API E2E | 以 app_runtime 注册、登录、建项目、建组织、查审计 | 真实持久化行，tenant_id 正确 |
| 跨租户探针 | app_runtime 直连，无/伪造/租户 A/其他租户上下文 | 0/0/1/0 行；`bypassrls=false` |
| 依赖扫描 | `pip-audit --local --skip-editable`；`npm audit --omit=dev --audit-level=high`；gitleaks | pytest 9.0.3 后无已知漏洞；npm 0；无泄漏 |
| 灾备演练 | `bash scripts/dr_drill.sh` | `DRILL_RESULT=pass`，`total_ms=8206` |

未执行：GitHub Actions 真实运行（仅 YAML 校验）、覆盖率统计、Playwright E2E、trivy/semgrep、多 worker 限流压测。

### 3.3 缺陷

| 级别 | 数量 | 说明 |
| --- | --- | --- |
| P0 | 0 | 本地测试与演练未发现 |
| P1 | 3 | refresh token 存 sessionStorage；进程内限流；refresh token 未轮换/登出共享 jti |
| P2 | 3 | 无导出端点；0006 downgrade 数据破坏性；前端单 chunk 约 1.5 MB |

发布要求 P0/P1 为 0；当前 P1 未关闭，按阻断处理。清单见[发布检查清单](./V010_RELEASE_CHECKLIST.md) 10.1。

### 3.4 未执行说明

本轮已执行本地命令与演练，但未执行 GitHub Actions、tag/Release、覆盖率、Playwright、trivy/semgrep、age 加密备份、`restore.sh --force` 覆盖路径、多 worker 限流。工作树尚未提交，发布 commit 与镜像 digest 未产生。上述未执行项不得以"设计上通过"替代。

### 3.5 P0/P1 问题清单

| 编号 | 级别 | 问题 | 关闭条件 | 责任 |
| --- | --- | --- | --- | --- |
| P1-01 | P1 | refresh token 存于浏览器 `sessionStorage`，非 HttpOnly Cookie | 改 HttpOnly/Secure/SameSite Cookie 或等价服务端绑定 | 安全/前端 |
| P1-02 | P1 | 登录限流为进程内内存计数，多 worker 失效 | 引入 Redis 或共享存储并压测 | 后端 |
| P1-03 | P1 | refresh token 未轮换；登出撤销共享 jti | 实现 refresh 轮换与 jti 级撤销/家族失效 | 后端/安全 |
| P2-01 | P2 | 无导出端点，无 `audit.export` | 需要导出时补端点与审计 | 产品/后端 |
| P2-02 | P2 | `0006` downgrade 数据破坏性 | 生产回滚走备份恢复；文档已标注 | 数据库 |
| P2-03 | P2 | 前端 bundle 约 1.5 MB 单 chunk | 代码分割/按路由懒加载 | 前端 |

当前 P0 为 0；P1 未关闭，按阻断处理。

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
| 是否存在未修复高危 | 本地 pip-audit/npm audit 无；trivy/semgrep 未跑，不能完全判定 |
| 是否满足安全门禁 | 部分：隔离/审计满足，P1 与容器扫描未关闭 |

### 4.3 已知安全限制

1. 无 MFA；v0.1.0 仅密码认证。
2. 无 WAF/IPS；依赖 Nginx 限流与网络边界。
3. 本地文件存储无对象级加密；依赖磁盘与目录权限。
4. 备份加密私钥需离线保管；age 加密路径未演练。
5. 无集中日志/SIEM；审计与日志保留依赖单机。
6. 平台管理员授予流程仅 CLI，无界面与审批流。
7. **P1**：refresh token 存于浏览器 `sessionStorage`，非 HttpOnly Cookie；XSS 可窃取。
8. **P1**：登录限流为进程内内存计数，多 worker 下失效；需 Redis 或共享存储。
9. **P1**：refresh token 未轮换，登出撤销共享 jti，撤销粒度粗。

## 5. 部署、迁移与灾备

### 5.1 部署

| 项 | 要求 | 状态 |
| --- | --- | --- |
| 后端镜像 | Python 3.13，多阶段，非 root | 已实现；非 root 未独立验证 |
| 前端镜像 | Node 22 构建，Nginx unprivileged | 已实现 |
| Compose | db/migrate/api/web | 已实现并启动验证 |
| 迁移服务 | 成功后才启动 API | 已实现；migrate Exited(0) |
| 健康检查 | healthz/readyz | 已实现；200 |
| 版本端点 | `/api/v1/version` | 已实现；200 |
| TLS | 443 或受控内网 | 未验证 |
| 密钥 | secret 注入，缺失即失败 | 未独立验证 |
| 备份 | 加密、校验、可恢复 | 未加密路径已验证；加密未演练 |

### 5.2 迁移

| 项 | 要求 | 状态 |
| --- | --- | --- |
| revision 链 | 0001–0006，单 head | 已实现；head `0006_seed_permissions_roles` |
| 角色初始化 | 0001 断言、deploy 脚本创建 | 已实现（PG17 assert-not-create） |
| fresh install | 空库升级成功 | 已验证 |
| downgrade/upgrade | 成对且可重复 | 已验证；0006 downgrade 数据破坏性 |
| RLS/触发器/授权 | 纳入迁移 | 已实现 |
| seed | 幂等 | 已实现；独立幂等测试未执行 |
| 版本守卫 | readiness 校验 revision | 已实现；异常路径未独立验证 |

### 5.3 灾备

| 项 | 要求 | 状态 |
| --- | --- | --- |
| 备份 | pg_dump custom + 哈希 + 加密 | custom 备份/恢复已验证；哈希未记录；加密未执行 |
| 恢复 | 新库恢复 + 授权重建 + 验证 | 已验证（`dr_restore`） |
| 隔离验证 | 恢复后跨租户零行 | 已验证（0 行） |
| 演练报告 | 真实命令、时间、数据量 | 已回填，见[演练报告](../operations/V010_DR_DRILL_REPORT.md) |
| RTO/RPO | 实测或合同约定 | RTO 约 3.802 s；RPO 未记录 |

## 6. 已知问题、风险与缺口

### 6.1 阻断缺口

| 编号 | 缺口 | 影响 | 关闭条件 | 责任 |
| --- | --- | --- | --- | --- |
| G-01 | 工作树未提交，无发布 commit/tag | 无法追溯发布身份 | 提交、打 annotated tag、生成 digest | 发布/运维 |
| G-02 | GitHub Actions 未实跑 | CI 门禁未证明 | 触发并归档全部工作流 | 后端/运维 |
| G-03 | 验收矩阵 19 条未执行（8 条含本地等价备注）、8 条部分 | 发布门禁不成立 | 补齐并复核 | 主控/各负责人 |
| G-04 | E2E、覆盖率、trivy/semgrep 未跑 | 前端真实链路与漏洞面未证明 | 执行并归档 | 前端/安全 |
| G-05 | age 加密备份、`restore.sh --force` 未演练 | 加密与覆盖恢复未证明 | 一次性环境演练 | 运维 |
| G-06 | P1 安全 backlog 未关闭 | 会话与限流风险 | 修复并复测 | 安全/后端/前端 |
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

前期文档中的 revision 链、表名、RLS 策略数已按工作树实现校正：迁移为 `0001_extensions_and_roles` 至 `0006_seed_permissions_roles`；表名为复数；RLS 为每张租户表 1 条 FOR ALL 隔离策略 + 3 条 bootstrap 策略（共 11 条）。[RLS_DESIGN](../security/RLS_DESIGN.md)、[MIGRATION_POLICY](../database/MIGRATION_POLICY.md)、[RBAC](../security/RBAC.md) 已同步。历史差异不再作为当前实现描述。

### 6.4 范围偏差

Outbox 骨架、Redis、Celery、S3 未在本轮实现，与 [VERSION_PLAN](../roadmap/VERSION_PLAN.md) 对 v0.1 的描述存在偏差。处理：不擅自扩范围；在 v0.2 前置条件中登记，发布说明明确"v0.1.0 不提供异步与对象存储"。

## 7. 结论与签署

### 7.1 结论

| 维度 | 结论 |
| --- | --- |
| 功能完整性 | 已实现；A 表 2 条已验证、5 条部分 |
| 租户隔离 | 已验证（测试 + 现场探针） |
| 权限与审计 | 权限部分验证；审计已验证 |
| 迁移与数据 | 已验证（fresh/upgrade/RLS/不可变） |
| 部署与灾备 | compose 与恢复已验证；加密/覆盖恢复未验证 |
| 质量证据 | 14/41 已验证，8/41 部分，19/41 未执行（8 条含本地等价备注） |
| 发布判定 | **NOT READY** |

**v0.1.0 不得发布、不得试点、不得对外宣称已完成。** 只有在 GitHub Actions 全绿、tag/Release 产生、P1 关闭、E2E 与加密演练补齐后，才可重新评审。

### 7.2 下一步

1. 提交工作树，打 annotated tag `v0.1.0`，生成镜像 digest 与 SBOM。
2. 触发 GitHub Actions 的 CI、security、release 工作流并归档 run 证据。
3. 关闭 P1：refresh token 改 HttpOnly Cookie、限流改共享存储、refresh 轮换与 jti 级撤销。
4. 执行 Playwright E2E、覆盖率门槛、trivy/semgrep。
5. 执行 age 加密备份与 `restore.sh --force` 覆盖恢复演练。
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

- 2026-12-12: 按真实测试与演练结果回填。
