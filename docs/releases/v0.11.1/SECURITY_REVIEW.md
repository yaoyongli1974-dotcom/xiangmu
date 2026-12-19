# v0.11.1 合并前独立安全复核 (SECURITY_REVIEW)

- 复核日期：2026-12-20
- 目标 PR：#40（`feature/v0.11.1-reliability` → `main`）
- 复核基线：PR HEAD `b9dd270e0e5fb005c15054c18df69623cde40c14`；安全修复提交 `360fe29ed5fdcc9ff91d87aa62fa9ed7db69f458`
- 复核方式：代码走查 + 真实 PostgreSQL 17 实例验证（`xiangmu_test` 及以 `migration_owner` 为 owner 的 `xiangmu_sec`）+ 全量自动化测试；不以文档自述代替 SQL/ACL 证据。

## 1. SECURITY DEFINER 函数定义（复核发现与修复）

### 1.1 0024 版本（复核前）

`backend/alembic/versions/0024_v0111_alert_scheduler.py`：

```sql
CREATE OR REPLACE FUNCTION app_list_active_tenants()
RETURNS TABLE(tenant_id uuid, tenant_code text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $$
    SELECT id, code
    FROM tenants
    WHERE deleted_at IS NULL AND status = 'active'
    ORDER BY code
$$;
REVOKE ALL ON FUNCTION app_list_active_tenants() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app_list_active_tenants() TO app_runtime;
```

复核结论：0024 已是窄接口（仅 id/code、仅 active 未删除租户、固定 `search_path`、PUBLIC 无 EXECUTE、owner-only RLS 策略），但 `search_path` 依赖 `public` schema 相对解析、表名未显式 schema 限定，且函数 owner 依赖执行迁移的连接角色（生产为 `migration_owner`，但在由其它 bootstrap 角色建表的恢复/测试场景可能不是，从而与策略硬编码 `current_user = 'migration_owner'` 失配）。按任务书 B1/B5 做最小加固。

### 1.2 0025 加固迁移（新增，不修改 0024 及 0001–0023）

`backend/alembic/versions/0025_v0111_alert_sched_sec.py`（revision `0025_v0111_alert_sched_sec`，down_revision `0024_v0111_alert_scheduler`）：

```sql
CREATE OR REPLACE FUNCTION public.app_list_active_tenants()
RETURNS TABLE(tenant_id uuid, tenant_code text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog AS $$
    SELECT t.id, t.code
    FROM public.tenants t
    WHERE t.deleted_at IS NULL AND t.status = 'active'
    ORDER BY t.code
$$;
ALTER FUNCTION public.app_list_active_tenants() OWNER TO migration_owner;
GRANT SELECT ON public.tenants TO migration_owner;
REVOKE ALL ON FUNCTION public.app_list_active_tenants() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.app_list_active_tenants() TO app_runtime;
```

- 函数签名/返回列/过滤条件保持不变，不引入动态 SQL 或调用方可变条件，不访问其它业务表，不暴露租户名称/联系人/用户信息。
- downgrade 恢复 0024 函数定义（仍保持 owner=`migration_owner`、PUBLIC 无 EXECUTE、仅 `app_runtime` EXECUTE），不产生权限残留/对 PUBLIC 开放。

### 1.3 真实 PostgreSQL 验证结果

环境：`postgres:17` 容器 `xm-pg-v011`；`xiangmu_sec` 由 `migration_owner` 建库并以 `migration_owner` 执行 `alembic upgrade head`（模拟生产迁移角色）。

| 检查项 | 实际结果 |
|--------|----------|
| 函数 owner | `migration_owner`（`pg_get_userbyid(proowner)`）；`rolsuper=false`、`rolbypassrls=false`、`rolcreaterole=false`、`rolcreatedb=false` |
| SECURITY DEFINER | `prosecdef = true` |
| search_path | `proconfig = {search_path=pg_catalog}` |
| 函数体 | `prosrc` 为 `SELECT t.id, t.code FROM public.tenants t WHERE t.deleted_at IS NULL AND t.status = 'active' ORDER BY t.code`（显式 schema 限定） |
| EXECUTE ACL | `proacl = {migration_owner=X/migration_owner,app_runtime=X/migration_owner}`；`has_function_privilege('public', ..., 'EXECUTE') = false`；`has_function_privilege('app_runtime', ..., 'EXECUTE') = true` |
| PUBLIC 权限 | 无 EXECUTE（REVOKE ALL FROM PUBLIC） |
| app_runtime 其他权限 | `has_schema_privilege('app_runtime','public','CREATE') = false`；`pg_has_role('app_runtime','migration_owner','MEMBER') = false`；无 superuser / BYPASSRLS / CREATEROLE / CREATEDB |
| 篡改防护 | 以 `app_runtime` 执行 `CREATE OR REPLACE FUNCTION public.app_list_active_tenants()...` → `ERROR: permission denied for schema public`；`CREATE TABLE public.acl_probe(...)` → `ERROR: permission denied for schema public` |
| 租户枚举范围 | 以 `app_runtime` 调用 `app_list_active_tenants()` 仅返回 active 且 `deleted_at IS NULL` 的租户 id/code（测试数据中 disabled 与 deleted 租户均被排除） |
| 直接访问 tenants | 以 `app_runtime` 无租户上下文 `SELECT count(*) FROM tenants` = 0（`tenants` 仍 ENABLE + FORCE RLS，既有 `p_tenants_tenant_isolation` 未变） |
| 策略 | `p_tenants_scheduler_lookup` 仍在（`FOR SELECT USING (current_user = 'migration_owner')`）；未放宽任何业务表 RLS |
| 迁移链 | 单一 head `0025_v0111_alert_sched_sec`；0001–0024 文件未修改；新增 0025；fresh install 与 0020→0025、0024→0025→0024→0025 往返测试通过 |

> 说明：加固后函数由 `migration_owner` 持有并显式授予其对 `public.tenants` 的 SELECT（生产中 `migration_owner` 本就是表 owner；显式 GRANT 使恢复演练/测试中由其它 bootstrap 角色建表的场景也满足同一安全契约）。未赋予任何 BYPASSRLS 或超级用户属性。

## 2. R-01 调度器安全复核

| 检查项 | 结果 | 证据 |
|--------|------|------|
| 多租户独立事务/上下文 | 通过 | `business_alerts.py::_evaluate_one_tenant` 每租户新建 Session，`bind_tenant_tx` 设置 `SET LOCAL app.tenant_id`，commit/rollback 后 close 并 `tenant_context.clear_context()`；测试断言 `current_setting('app.tenant_id') == tenant_id` 与结束后上下文为空 |
| RLS 隔离 | 通过 | 无上下文直接查 `tenants`=0；跨租户 UPDATE 影响 0 行；`test_v011_rls_runtime_evidence.py`（3 项）与 `test_rls_migrations.py` 通过 |
| Advisory Lock | 通过 | 独立连接（`engine.connect()`，非 Session 池）持有会话级 `pg_try_advisory_lock(7311246901337001)` 整轮扫描；`finally` 解锁并关闭连接（连接关闭自动释放）；锁冲突返回 `skipped_lock`/`lock_busy`、exit 0、不写库；测试覆盖冲突、释放后获取、异常释放 |
| 幂等性 | 通过 | 复用 `fingerprint` 部分唯一索引 + `ON CONFLICT DO NOTHING`；重复运行不新增实例/不重复 triggered 事件，仅刷新 `trigger_count`/`last_evaluated_at`；dry-run 事务回滚无持久化 |
| 单租户失败隔离 | 通过 | 故障租户事务回滚（0 实例）、后续租户继续提交、exit 1、失败租户可 `--tenant-id` 单独重试；Session/上下文不泄漏 |
| SIGTERM/SIGINT | 通过 | 完成当前租户事务后停止（未开始租户 0 实例），`status=interrupted`/`error_code=signal` exit 0；loop 脚本转发子进程并 exit 0 |
| Compose 调度容器 | 通过 | `alert-scan`（ops profile）：仅 `app_runtime` 凭据、清空 admin/migration/backup/restore/JWT/Redis、`read_only`、`cap_drop: ALL`、`no-new-privileges`、无端口、依赖 postgres healthy + migrate completed；loop 顺序等待不重叠、`ALERT_SCAN_INTERVAL_SECONDS` 默认 3600、`ALERT_SCAN_ENABLED=false` 禁用；API worker 不启动后台调度 |
| 日志安全 | 通过 | 结构化 JSON：run_id/时间/耗时/trigger_type/tenant_id/各类计数/error_code/status；不输出密码、Token、连接串或敏感业务数据 |

## 3. 风险与结论

- 复核发现 1 项可最小加固项（0024 的 `search_path=public, pg_temp` 与未限定 `tenants`、owner 显式化），已通过新增迁移 `0025_v0111_alert_sched_sec`（提交 `360fe29`）修复并验证；未修改历史迁移 0001–0024、未修改业务表 RLS、未授予 BYPASSRLS、未引入新基础设施。
- R-06（P2，既有）：活跃实例并发刷新 `trigger_count` 读改写可能少计（不产生重复实例/事件，唯一索引保证）；不阻断合并，后续原子递增。
- R-02 前端测试稳定性：根因与修复见 `TEST_EVIDENCE.md` §9（目标文件 20/20、全量 5/5、tsc/build 通过；本轮复核重新执行）。
- R-10 发布流水线：`test_release_tools.py` 24 项通过；未真实创建 Release/Tag；v0.11.0 Tag/Release 未触碰。
- 结论：**无未处理 P0/P1 安全问题，SECURITY DEFINER 权限边界安全，可进入负责人合并审查。**
