# 加密备份恢复演练记录（age）

> 状态：已执行（真实环境） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：运维/安全
> 关联文档：[V010_DR_DRILL_REPORT.md](V010_DR_DRILL_REPORT.md)、[BACKUP_RESTORE.md](BACKUP_RESTORE.md)

## 1. 目的

验证 [BACKUP_RESTORE.md](BACKUP_RESTORE.md) 中的 **age 加密备份 → 源库不可用 → 恢复到独立 PostgreSQL 集群** 全链路真实可执行，用于关闭此前「age 加密备份路径未演练」的缺口。

## 2. 环境

| 项目 | 值 |
| --- | --- |
| 源数据库 | Docker 容器 `xm-age-drill`，镜像 `postgres:17`，host 端口 55444，库 `drsrc` |
| 恢复目标 | 独立 Docker 容器 `xm-age-restore`，镜像 `postgres:17`，host 端口 55445，库 `dr_restored` |
| 数据库版本 | PostgreSQL 17.12 |
| age 版本 | age v1.2.1（官方 release linux-amd64） |
| 迁移版本 | 0007_session_rotation |
| 角色 | migration_owner / app_runtime / backup_operator(BYPASSRLS) / restore_operator(CREATEDB) |
| 源库初始化 | `deploy/postgres/init/00_roles.sh` + `alembic upgrade head`（as migration_owner） |
| 数据量 | 2 租户、2 项目（含 1 条用于隔离探针的「Beta Secret Project」） |
| 加密身份 | 临时 age keypair，演练后已删除私钥 |

## 3. 实际命令（按执行顺序，时间戳为 UTC）

1. 在源库写入两租户与项目数据（`psql` INSERT，tenant alpha/beta）。
2. 加密备份：
```bash
export PATH=/tmp/opencode/age:$PATH
export DATABASE_URL='postgresql://backup_operator:***@127.0.0.1:55444/drsrc'
export BACKUP_DIR=/tmp/opencode/age-backups \
       BACKUP_ENCRYPTION=age \
       AGE_RECIPIENT='age1h882v9z...qq42cxc'
bash scripts/backup/backup.sh
```
   输出：`BACKUP_FILE=...dump.age`、`BACKUP_SHA256=f1824a96e83b79e2aa930d82c58fe3f829aa1e2a94d6214357cbe47c6bc3177d`、`BACKUP_TOTAL_MS=306`。产物：`.dump.age`（62,004 字节）、`.dump.age.sha256`、`.dump.age.json` 清单、`.list.txt`。
3. 模拟源库不可用：`docker stop xm-age-drill`，确认容器状态为空（已停止）。
4. 新建独立恢复集群 `xm-age-restore`，仅执行角色初始化；**不迁移 schema**（由备份恢复带入）。
5. 解密并恢复：
```bash
export AGE_IDENTITY_FILE=/tmp/opencode/drill.key
export RESTORE_ADMIN_URL='postgresql://postgres:***@127.0.0.1:55445/postgres'
export RESTORE_DATABASE_URL='postgresql://restore_operator:***@127.0.0.1:55445/dr_restored'
bash scripts/restore/restore.sh dr_restored --from /tmp/opencode/age-backups/xiangmu-20261212T155900Z-649202.dump.age
```

## 4. 结果

`restore.sh` 自动校验输出（2026-12-12T15:59:26Z）：

| 检查 | 期望 | 实际 | 结果 |
| --- | --- | --- | --- |
| checksum | 匹配 | 匹配（`RESTORE_SHA256_OK=true`） | pass |
| alembic_version | present | `0007_session_rotation` | pass |
| public_tables | >=1 | 13（业务表，不含 alembic_version） | pass |
| rls_enabled_tables | >=1 | 9 | pass |
| rls_forced_tables | info | 9 | pass |
| rls_policies | >=1 | 11 | pass |
| tenant_tables_without_rls | 0 | 0 | pass |

隔离探针（`tenant alpha` 上下文）：

| 探针 | 实际 | 结果 |
| --- | --- | --- |
| 租户 A 可见自身项目数 | 1 | pass |
| 以租户 A 看到 Beta 记录数 | 0 | pass |

补充手工验证（`psql`，SET ROLE app_runtime）：

| 检查 | 实际 |
| --- | --- |
| 无 tenant 上下文 `select count(*) from projects` | 0（默认拒绝，不报错不漏数） |
| 设置 alpha 上下文后自身项目 | 1 |
| alpha 上下文下匹配 Beta 项目名 | 0 |

`RESTORE_VERIFY=pass`，`failures=0`，`duration_ms=916`，`RESTORE_TOTAL_MS=1402`。

## 5. 说明与限制

- 备份额外路径：恢复期间源库已停止，恢复完全基于备份文件，证明不依赖源库。
- 本演练使用临时密钥，私钥在演练后删除；生产需将 age 私钥纳入密钥管理系统（KMS/密钥托管），不得入库。
- 备份文件的完整性依赖 sha256 sidecar；生产应将 sidecar 与备份分离存放，并定期抽样恢复。
- **RPO/RTO 不构成承诺**：本演练为小数据量（2 租户）单机验证，实际 RTO 受数据量、磁盘、网络和恢复目标环境影响，须在生产规模下重新测量。
- 未覆盖：定时备份调度、备份异地复制、真实 KMS 托管、恢复后经由应用 API 的功能回归（由 compose E2E 覆盖应用可用性）。

## 6. 复现

```bash
# 1) 起源库与恢复库两个 postgres:17
# 2) 源库执行 deploy/postgres/init/00_roles.sh 并 alembic upgrade head
# 3) 写入测试数据后执行 scripts/backup/backup.sh (BACKUP_ENCRYPTION=age)
# 4) docker stop 源库；在恢复库仅执行角色初始化
# 5) scripts/restore/restore.sh <newdb> --from <backup>.dump.age，检查 RESTORE_VERIFY=pass
```
