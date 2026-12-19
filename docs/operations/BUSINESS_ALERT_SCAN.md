# 业务预警自动评估运行手册（R-01，v0.11.1）

> 适用版本：v0.11.1+ | 关联设计：`docs/releases/v0.11.0/COST_VARIANCE_AND_ALERT_DESIGN.md`、`backend/app/modules/workbench/alerts.py`

## 1. 能力边界

v0.11.1 补齐了 v0.11.0 遗留的 R-01：业务预警现在具备**独立 CLI + PostgreSQL 咨询锁 + Docker Compose 定时运行容器**的自动周期评估闭环，不引入 Celery / RabbitMQ / Kafka / 独立调度微服务。

- 评估对象：全部活跃租户（`tenants.status = 'active' AND deleted_at IS NULL`）下的未删除项目；也可指定单个租户。
- 复用既有预警核心：`alerts.evaluate_tenant_projects()` / `evaluate_project()` / 状态机 / 指纹去重，不重写规则计算。
- 不修改 v0.11.0 的 HTTP 主动评估接口：`POST /api/v1/projects/{id}/business/alerts/evaluate`（`business.alert.manage`）。
- 禁用规则 `COST_BURN_EXCEEDS_PROGRESS`、`OPEN_COMMITMENT_GROWTH` 仍按 ADR-004 保持禁用。

## 2. 运行入口

```bash
# 全租户评估（默认）
python -m app.cli.business_alerts evaluate

# 单租户评估（重试失败租户）
python -m app.cli.business_alerts evaluate --tenant-id <tenant_uuid>

# 干跑：在每租户事务中真实计算后回滚，不落库
python -m app.cli.business_alerts evaluate --dry-run
```

环境变量（可替代参数，便于容器/运维配置）：

| 变量 | 说明 | 默认 |
|------|------|------|
| `ALERT_SCAN_TENANT_ID` | 等价于 `--tenant-id` | 空（全租户） |
| `ALERT_SCAN_DRY_RUN` | `1/true/yes/on` 等价于 `--dry-run` | 空（false） |
| `ALERT_SCAN_TRIGGER_TYPE` | 日志中的触发类型 `manual|scheduled|cli` | `manual`（compose 容器设为 `scheduled`） |
| `DATABASE_URL` | 必须为 `app_runtime` 非 owner、NOBYPASSRLS 运行账号 | 由部署环境提供 |

退出码：

| 退出码 | 含义 |
|--------|------|
| `0` | 全部成功 / `dry_run` / `skipped_lock`（已有实例运行中）/ `interrupted`（收到 SIGTERM 后当前租户完成并安全停止）/ 无活跃租户 |
| `1` | 部分成功（`partial_success`）或失败（`failed`），至少一个租户失败或启动读取失败 |
| `2` | 参数/配置错误（非法 `--tenant-id`、未知租户、缺少子命令、无效参数） |

## 3. 多租户遍历与 RLS

- 租户列表由迁移 `0024_v0111_alert_scheduler` 新增、`0025_v0111_alert_sched_sec` 加固的窄函数 `app_list_active_tenants()` 提供，仅返回 `tenant_id, tenant_code`。
- 该函数为 `SECURITY DEFINER`，只对 `app_runtime` 授予 `EXECUTE`；`tenants` 表保持 ENABLE + FORCE RLS，仅新增一条 `FOR SELECT USING (current_user = 'migration_owner')` 的策略供函数所有者读取租户元数据。运行账号本身仍不能无租户上下文查询任何业务表。
- 每个租户单独创建 Session/事务，先 `bind_tenant_tx(session, tenant_id)` 设置 `app.tenant_id`，再执行评估；完成后 commit（或 dry-run rollback）并关闭 Session；`tenant_context` ContextVar 在 finally 中清理。会话归还连接池时由既有的 rollback + `RESET ALL` 监听器兜底，不跨租户复用未清理上下文。
- 单个租户失败仅回滚该租户事务、记录错误并继续其他租户；失败租户可用 `--tenant-id` 单独重试。

## 4. 并发互斥

- 使用 PostgreSQL 会话级咨询锁：`pg_try_advisory_lock(7311246901337001)`（固定键 `ALERT_SCAN_LOCK_KEY`）。
- 锁由独立数据库连接持有，覆盖整轮评估；正常/异常结束在 `finally` 中 `pg_advisory_unlock` 并关闭连接。进程崩溃时 PostgreSQL 在连接断开后自动释放锁，无需人工清理。
- 锁被占用时立即返回 `status=skipped_lock`、`error_code=lock_busy`、退出码 0，不执行评估、不产生重复实例。
- `--dry-run` 不获取锁（不写入任何数据）。

## 5. 结构化 JSON 日志

日志通过 `app.core.logging`（`JsonFormatter`）输出到 stdout，不包含密码/Token/完整敏感业务数据。每租户一行 `message=business_alert_scan_tenant`，每轮一行 `message=business_alert_scan_summary`，字段包含：

`run_id`、`started_at`、`finished_at`、`duration_ms`、`trigger_type`、`tenant_id`、`scanned_projects`、`evaluated_projects`、`generated_alerts`、`updated_alerts`、`recovered_alerts`、`skipped_alerts`、`failed_projects`、`error_code`、`status`（摘要额外包含 `failed_tenants`、`dry_run`）。

状态值：`success`（全部成功）、`partial_success`（部分租户失败）、`failed`（全部失败/启动失败）、`skipped_lock`（锁冲突跳过）、`dry_run`、`interrupted`（SIGTERM 优雅中断）。

## 6. Docker Compose 定时容器

`compose.yaml` 新增 `alert-scan` 服务（`profiles: ["ops"]`，默认 `docker compose up` 不启动，需显式启用）：

```bash
# 启动定时评估容器（与 api 共用镜像，仅持有 app_runtime 运行凭据）
docker compose --profile ops up -d alert-scan

# 关闭自动调度（二选一）
# 1) 不启用 ops profile（默认即关闭）
# 2) 在 .env 设置 ALERT_SCAN_ENABLED=false 后重启 alert-scan
docker compose --profile ops up -d --force-recreate alert-scan
```

`.env` 配置：

| 变量 | 默认 | 说明 |
|------|------|------|
| `ALERT_SCAN_ENABLED` | `true` | `false/0` 时容器仅记录 `business_alert_scan_disabled` 并空转，不执行评估 |
| `ALERT_SCAN_INTERVAL_SECONDS` | `3600` | 两轮之间的等待秒数（整数 >= 1）；非法配置容器启动即以明确错误退出 |

容器行为（`scripts/alert_scan/loop.sh`）：

- 启动后立即执行一轮，完成后等待 `ALERT_SCAN_INTERVAL_SECONDS` 再执行下一轮；**循环等待当前 CLI 进程结束后才 sleep，绝不重叠执行**。
- 收到 `SIGTERM` / `SIGINT` 时转发信号给当前子进程（CLI 完成当前租户事务后安全退出），随后容器以 `stop_grace_period: 60s` 正常退出；容器重启后自动恢复调度。
- 仅使用 `app_runtime` 数据库连接，清空 admin/migration/backup/restore 密码、JWT 与 Redis 等无关密钥；`read_only` 文件系统、`cap_drop: ALL`、`no-new-privileges`，无对外端口。
- 调度容器异常/退出不影响 `api` 服务；`restart: unless-stopped` 负责异常退出后的重启。
- 不在 API worker 启动钩子中启动任何调度线程/进程。

## 7. 幂等与失败恢复

- 活跃预警唯一性由 `uq_business_alert_instances_active_fingerprint`（`fingerprint` 部分唯一索引，状态 `OPEN/ASSIGNED/ESCALATED`）与 `INSERT ... ON CONFLICT DO NOTHING` 保证；重复执行只刷新 `trigger_count/last_evaluated_at/last_value`，不新增实例、不重复写 triggered 事件。
- 条件消失的活动实例自动转为 `RECOVERED` 并写事件。
- 每个租户一个事务：中途异常整体回滚，不留半完成状态；回滚后可安全重跑。
- `alerts.py` 的 `trigger_count += 1` 原子化改造保留在后续风险评估中（v0.11.1 未修改核心计算逻辑；唯一索引仍保证不重复实例）。

## 8. 故障排查

| 现象 | 排查 |
|------|------|
| `status=skipped_lock` | 另一实例正在评估；确认是否有其他 pod/容器/手工执行持有咨询锁 `SELECT * FROM pg_locks WHERE locktype='advisory'` |
| `status=failed` + `tenant_not_found` | `--tenant-id` 对应租户不存在、已删除或非 active |
| `status=failed` + 异常类名 | 查看同 `run_id` 的租户日志与数据库连接/权限；修复后用 `--tenant-id` 单独重试 |
| `partial_success` | 仅失败租户被回滚，其他租户已提交；按日志失败租户逐个重试 |
| 容器立即退出 | 检查 `ALERT_SCAN_INTERVAL_SECONDS` 是否为 >=1 的整数；检查数据库连接与迁移是否已到 head（含 `app_list_active_tenants()`） |
| 迁移/权限 | `backend/alembic/versions/0024_v0111_alert_scheduler.py`：`app_list_active_tenants()` + `p_tenants_scheduler_lookup` 策略 + `app_runtime` EXECUTE 授权；回滚会恢复原状 |
