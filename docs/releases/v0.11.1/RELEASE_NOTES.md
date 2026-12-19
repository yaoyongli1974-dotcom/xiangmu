# 建筑项目管理平台 v0.11.1 发布说明

- 版本：v0.11.1
- 发布日期：2026-12-19
- 代码基线：`main`（PR #39 合并后；v0.11.0 正式提交 `b0fe5d54cc571ff236da57f90f079d9adccdaab7` + 发布文档补充）
- 迁移 HEAD：`0025_v0111_alert_sched_sec`（线性新增 0024 → 0025，未修改 0001–0023）
- 版本一致性：VERSION / backend pyproject / frontend package.json = `0.11.1`

> 本版本为可靠性专项版本：只关闭 v0.11.0 已登记的 R-01（预警自动调度）、R-02（前端测试偶发超时）与 R-10（Release Notes 路径契约），不新增经营业务功能，不重做 v0.11.0 已验收模块，不修改 v0.11.0 Tag / Release。

## 1. 版本概述

| 编号 | 级别 | 问题 | 本版结果 |
|------|------|------|----------|
| R-01 | P1 | 业务预警仅有 HTTP 主动触发，无自动周期评估入口 | 已补齐独立 CLI + PostgreSQL 咨询锁 + 多租户安全遍历/失败隔离 + 结构化 JSON 日志 + Docker Compose 定时容器 |
| R-02 | P2 | 前端 `project-quality-tab.test.tsx` 偶发异步断言超时 | 已查明根因并修复测试等待策略；目标文件 20/20 连续通过，全量前端套件 5 次连续通过 |
| R-10 | P2 | Release 工作流仅查找 `docs/RELEASE_NOTES_<tag>.md`，与新发布说明路径不一致 | 已统一兼容解析（版本目录优先 + 根目录兼容）、冲突/缺失明确失败、版本号防注入、Tag 校验与发布幂等 |

## 2. R-01：业务预警自动周期评估

### 2.1 CLI

```bash
python -m app.cli.business_alerts evaluate                 # 全部活跃租户
python -m app.cli.business_alerts evaluate --tenant-id <uuid>   # 单租户重试
python -m app.cli.business_alerts evaluate --dry-run       # 计算后回滚，不落库
```

- 位置：`backend/app/cli/business_alerts.py`（`app/cli` 包）。
- 参数也可通过环境变量配置：`ALERT_SCAN_TENANT_ID`、`ALERT_SCAN_DRY_RUN`、`ALERT_SCAN_TRIGGER_TYPE`。
- 退出码：`0` 成功 / `dry_run` / `skipped_lock`（锁冲突，已有实例运行中）/ `interrupted`（SIGTERM 优雅中断）/ 无活跃租户；`1` 部分成功或失败；`2` 参数/配置错误（非法 UUID、未知租户、用法错误）。
- 复用既有预警规则、状态机、指纹去重与 `evaluate_tenant_projects`，不重写预警核心计算逻辑；v0.11.0 HTTP `POST /api/v1/projects/{id}/business/alerts/evaluate` 保持不变。
- 禁用规则 `COST_BURN_EXCEEDS_PROGRESS`、`OPEN_COMMITMENT_GROWTH`（ADR-004）仍保持禁用，不因调度启用。

### 2.2 多租户安全遍历与 RLS

- 新增迁移 `0024_v0111_alert_scheduler`：
  - `app_list_active_tenants()`：窄 `SECURITY DEFINER` 函数，仅返回 `tenant_id, tenant_code`，仅限 `deleted_at IS NULL AND status = 'active'`；`REVOKE FROM PUBLIC`，仅 `GRANT EXECUTE TO app_runtime`。
  - `tenants` 表新增 `p_tenants_scheduler_lookup`（`FOR SELECT USING (current_user = 'migration_owner')`），只供函数所有者读取租户元数据；`tenants` 保持 ENABLE + FORCE RLS，既有租户隔离策略不变；业务表 RLS 未放宽。
- 新增迁移 `0025_v0111_alert_sched_sec`（合并前独立安全复核加固）：函数改为 `SET search_path = pg_catalog` 且 `FROM public.tenants` 全限定，owner 显式 `migration_owner`，`GRANT SELECT ON public.tenants TO migration_owner`，保持 `REVOKE ALL FROM PUBLIC` 与仅 `app_runtime` EXECUTE；`app_runtime` 无 `public` CREATE 权限、非 superuser/无 BYPASSRLS，无法替换函数或在 `public` 建对象。001–0024 未修改。
- 每个租户：独立 `Session` + 独立事务，先 `bind_tenant_tx(session, tenant_id)`（`SET LOCAL app.tenant_id`）再查询/评估；commit 或 rollback 后关闭会话并清理 `tenant_context`；不使用 BYPASSRLS 连接，不跨租户复用未清理上下文。
- 不新增业务表/列/索引；回滚 0025 恢复 0024 函数定义并保持最小权限，回滚 0024 仅删除函数与策略。备份/恢复兼容（随 schema DDL 备份/重放）。

### 2.3 并发互斥与幂等

- 会话级 PostgreSQL 咨询锁（固定键 `ALERT_SCAN_LOCK_KEY = 7311246901337001`）由独立连接持有整轮评估；正常/异常结束 `finally` 中解锁并关闭连接；进程异常退出由连接断开自动释放。
- 锁冲突立即返回 `status=skipped_lock` / `error_code=lock_busy`，退出码 0，不评估、不写库。
- 重复评估依赖既有活跃指纹部分唯一索引 + `ON CONFLICT DO NOTHING`：刷新既有活跃实例（`trigger_count` / `last_evaluated_at` / `last_value`），不产生重复实例或重复 triggered 事件；条件消失自动 `RECOVERED`；单租户事务失败整体回滚后重试安全。

### 2.4 失败隔离与日志

- 单租户异常仅回滚该租户事务并记录，继续评估其他租户；失败租户可用 `--tenant-id` 单独重试；Session/事务/`tenant_context` 不泄漏到下一租户。
- 结构化 JSON 日志（`app.core.logging`）：每租户 `business_alert_scan_tenant` + 每轮 `business_alert_scan_summary`，包含 `run_id`、`started_at`、`finished_at`、`duration_ms`、`trigger_type`、`tenant_id`、`scanned_projects`、`evaluated_projects`、`generated_alerts`、`updated_alerts`、`recovered_alerts`、`skipped_alerts`、`failed_projects`、`error_code`、`status`（摘要含 `failed_tenants`、`dry_run`）；不输出密码/Token/完整业务数据。
- SIGTERM/SIGINT：完成当前租户事务后停止后续租户，状态 `interrupted`、`error_code=signal`、退出码 0。

### 2.5 Docker Compose 定时运行

- `compose.yaml` 新增 `alert-scan` 服务（`profiles: ["ops"]`，默认不启动；`restart: unless-stopped`），使用 API 镜像、只注入 `app_runtime` 数据库凭据（清空 migration/backup/restore/JWT/Redis）、只读根文件系统、`cap_drop: ALL`、`no-new-privileges`、无对外端口；不修改 API worker 启动逻辑。
- 循环脚本 `scripts/alert_scan/loop.sh`：立即执行一轮后等待 `ALERT_SCAN_INTERVAL_SECONDS`（默认 3600，必须为 >=1 整数，非法值明确退出 1）；`ALERT_SCAN_ENABLED=false` 时跳过执行（记录 `business_alert_scan_disabled`）；等待当前 CLI 进程结束后才进入 sleep（不重叠）；SIGTERM/SIGINT 转发并优雅退出；异常退出后容器重启恢复。
- 配置示例：`.env.example` 新增 `ALERT_SCAN_ENABLED`、`ALERT_SCAN_INTERVAL_SECONDS`。
- 运维手册：`docs/operations/BUSINESS_ALERT_SCAN.md`；部署说明：`docs/deployment/PRIVATE_DEPLOYMENT.md` §16。

## 3. R-02：前端测试稳定性

- 根因：`ProjectQualityTab` 的 antd Table/Form 首次渲染在并行 Vitest 负载下偶发超过 Testing Library 默认 1s `asyncUtilTimeout`（测试显式 timeout 30s 尚未到期，findByRole 1s 先超时）；并非 409 业务请求或 UI 状态逻辑错误，mock 均立即 resolve。
- 修复：`frontend/src/test/project-quality-tab.test.tsx`
  - 仅该文件 `configure({ asyncUtilTimeout: 10000 })`（未改全局 `testTimeout: 40000`）；
  - 409 用例先 `waitFor(() => expect(listIssuesPage).toHaveBeenCalled())` 并 `findByText('桥架接地缺失')` 确认问题行已渲染，再点击复检、提交；保留并增强断言 `submitReinspection` 被调用且错误信息“质量问题状态已变更”展示。
  - 不删除断言、不跳过测试、不使用 sleep、不改变 409 业务行为。
- 验证：目标文件连续 20 次全部通过；前端全量 `npm test` 连续 5 次全部通过；`npx tsc --noEmit` 通过；`npm run build` 通过（见 `TEST_EVIDENCE.md`）。

## 4. R-10：Release 工作流可靠性

- 新增 `scripts/release_tools.py`（仅标准库，git/gh 可注入）：
  - `require-notes`：校验 tag `^vX.Y.Z...$`（拒绝路径分隔符与 `..`）；优先 `docs/releases/<tag>/RELEASE_NOTES.md`，兼容 `docs/RELEASE_NOTES_<tag>.md`；两份都存在且内容不一致时明确失败；均缺失或内容为空明确失败并输出期望路径。
  - `verify-tag`：校验 Tag 存在且指向期望提交 SHA，不存在或指向错误提交时停止。
  - `publish`：先校验 Tag；已存在非草稿 Release 时幂等跳过、不重复创建；草稿 Release 拒绝自动覆盖/发布；`gh release create` 失败返回非零且不误标成功；重试安全；不移动/删除 Tag、不覆盖资产。
- `.github/workflows/release.yml` publish job 改为：`verify-tag` → `require-notes` → `publish`；保留 `needs: [version-gate, images, sbom]`，前序任一失败不会标记发布成功；不修改历史 v0.11.0 Tag/Release/Release 记录。
- 自动化测试：`backend/tests/integration/test_release_tools.py` 覆盖版本目录、根目录兼容、双路径一致/冲突、缺失/空文件、非法版本、Tag 缺失/错误、已有 Release、草稿、创建失败与重试、CLI 与工作流约束；全部通过且不创建真实 GitHub Release。

## 5. 兼容性与边界

- 未改变任何 v0.11.0 HTTP API 路径/契约；未修改 RBAC 权限目录（仍 114 项）；未修改预警模型/资金计划/变更影响/WBS 成本/经营驾驶舱逻辑。
- 未修改历史迁移 `0001–0023`；新增迁移 `0024_v0111_alert_scheduler` 与 `0025_v0111_alert_sched_sec`（安全加固）。
- 未修改 v0.11.0 Tag（仍指向 `b0fe5d54cc571ff236da57f90f079d9adccdaab7`）与 GitHub Release；未创建 v0.11.1 Tag/Release（本 PR 保持 OPEN 等待负责人审查/合并授权）。
- 未引入 Celery/RabbitMQ/Kafka/独立调度微服务/新依赖；未合并 BuildOrder。

## 6. 已知限制与后续

- R-06 等既有 P2 风险（并发刷新同一活跃实例 `trigger_count` 读改写）未在 v0.11.1 修改核心计算，唯一索引仍保证不重复实例；建议后续原子递增。
- R-03 架构草案文档（`MODULE_BOUNDARIES.md` / `DOMAIN_MODEL.md`）仍未重写，按范围不扩大本轮。
- v0.11.0 既有规则阈值固定、`CATEGORY_PERSISTENT_OVERSPEND` 首次即触发等既有行为保持不变（详见 v0.11.0 `合并前独立验证报告.md` 风险清单 R-03–R-09）。
- 详细证据、测试命令与结果见 `docs/releases/v0.11.1/TEST_EVIDENCE.md`、`RELEASE_READINESS.md`、`FINAL_REPORT.md`。
