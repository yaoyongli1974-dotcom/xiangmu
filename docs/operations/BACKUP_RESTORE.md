# 备份与恢复
> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[私有化部署](../deployment/PRIVATE_DEPLOYMENT.md)、[演练报告](./V010_DR_DRILL_REPORT.md)、[迁移政策](../database/MIGRATION_POLICY.md)、[RLS 设计](../security/RLS_DESIGN.md)

## 1. 目标与边界

v0.1.0 的备份目标是：**在数据库损坏、误迁移、误删除或主机丢失后，能在可接受时间内恢复到一致状态，并证明恢复后的租户隔离仍然有效。**

范围：

| 对象 | 是否备份 | 方式 |
| --- | --- | --- |
| PostgreSQL 业务库 | 是 | `pg_dump` custom format + 加密 |
| 文件字节（本地存储） | 是 | 文件系统归档 + 校验和 |
| 审计表 | 是 | 随数据库备份 |
| 数据库角色 | 否（集群级） | 由 `00_roles.sh` 重建 |
| 密钥 | 否 | 独立密钥管理，另行备份 |
| 容器镜像 | 否 | 镜像仓库保留 digest |
| 配置 | 是 | 加密的配置快照（不含明文密钥） |

RTO/RPO 在 v0.1.0 未与客户约定，按"单机私有化、当日恢复"设计；正式指标须在合同中确认（待验证）。

## 2. 备份策略

| 类型 | 频率 | 保留 | 说明 |
| --- | --- | --- | --- |
| 每日全量 | 每日 02:00 | 14 天 | 逻辑备份，加密 |
| 每周全量 | 每周日 | 8 周 | 与每日相同的格式 |
| 每月全量 | 每月 1 日 | 12 个月 | 长期归档 |
| 发布前快照 | 每次发布 | 至少 2 个版本 | 升级失败回滚用 |
| 文件归档 | 每日 | 与数据库同周期 | 增量或全量按容量决定 |

采用 3-2-1 原则：至少 3 份副本、2 种介质、1 份异地/离线。私有化单机部署至少保证"本机 + 外置加密存储"。

## 3. 备份前检查

```bash
set -euo pipefail

: "${PGHOST:?}"
: "${PGPORT:=5432}"
: "${PGDATABASE:?}"
: "${BACKUP_DIR:?}"
: "${BACKUP_GPG_RECIPIENT:?}"

test -d "$BACKUP_DIR"
test -w "$BACKUP_DIR"
psql -h "$PGHOST" -p "$PGPORT" -U backup_operator -d "$PGDATABASE" -tAc 'SELECT 1' >/dev/null
```

要求：

- 使用 `backup_operator`，不使用超级用户、不使用 `app_runtime`。
- 备份目录权限 `0700`，备份文件 `0600`。
- 确认磁盘剩余空间大于数据库大小的 3 倍。
- 确认 `pg_dump` 版本与服务器主版本兼容（17）。

## 4. 备份命令

使用仓库脚本，不手写命令。脚本已实际执行并通过校验（含 age 加密路径）。

```bash
# 环境
export DATABASE_URL='postgresql://backup_operator:${BACKUP_OPERATOR_PASSWORD}@db:5432/xiangmu'
export BACKUP_DIR=/backups            # 建议外置加密存储
export BACKUP_RETENTION_DAYS=14
export BACKUP_COMPRESSION_LEVEL=6

# 可选年龄加密：私钥离线/KMS 托管，备份机只需要公钥
export BACKUP_ENCRYPTION=age
export AGE_RECIPIENT='age1...'        # 备份管理员公钥
export BACKUP_KEEP_PLAINTEXT=0

bash scripts/backup/backup.sh
```

脚本行为（见 `scripts/backup/backup.sh`）：

| 步骤 | 行为 | 产物 |
| --- | --- | --- |
| 1 | `pg_dump --format=custom --compress=<级别>`，`backup_operator` 连接（需 BYPASSRLS） | `xiangmu-<UTC>-<pid>.dump` |
| 2 | `pg_restore --list` 校验目录可读并记录 TABLE DATA | `.list.txt` |
| 3 | 明文 sha256 写入元数据（不保留明文哈希文件之前的副本） | `.dump.sha256` |
| 4 | `BACKUP_ENCRYPTION=age` 时 `age --encrypt --recipient`，默认删除明文 | `.dump.age` |
| 5 | 加密文件 sha256 | `.dump.age.sha256` |
| 6 | JSON 清单（库名、时间、哈希、alembic revision、加密标志、保留期） | `.dump.age.json` |

脚本输出 `BACKUP_FILE`、`BACKUP_SHA256`、`BACKUP_MANIFEST`、`BACKUP_TOTAL_MS`；任一步失败退出非零并写 `backup.log`。

说明：

- 不在命令行传密码；使用环境变量或 `PGPASSFILE`（`0600`）。
- `backup_operator` 必须 BYPASSRLS，否则 `pg_dump` 在 `FORCE ROW LEVEL SECURITY` 下只能导出当前租户数据。`0001` 迁移会断言该角色属性，初始化脚本 `deploy/postgres/init/00_roles.sh` 负责创建角色。
- age 只使用公钥加密，备份机不需要私钥；私钥离线或 KMS 托管，恢复时临时提供 `AGE_IDENTITY_FILE`。

## 5. 备份校验

```bash
bash scripts/backup/verify_backup.sh /backups/xiangmu-<UTC>-<pid>.dump[.age]
```

| 校验 | 命令/实现 | 期望 |
| --- | --- | --- |
| 文件存在且非空 | `test -s "$BACKUP"` | 成功 |
| 哈希一致 | `sha256sum -c *.sha256` | OK |
| 目录可读 | `pg_restore --list`（age 先解密到 0600 临时文件） | 含 TABLE DATA |
| 元数据 revision | JSON `alembic_revision` | 与源库一致 |
| 文件权限 | `stat -c '%a'` | 600 |

校验失败：不得删除失败备份，标记 `.failed`，告警并重备。

## 6. 恢复原则

1. **只恢复到新库**，禁止覆盖生产库。
2. 恢复前确认目标库不存在或为空；命名 `xiangmu_restore_<timestamp>`。
3. 恢复使用 `restore_operator`；恢复窗口临时授予其 `migration_owner` 的 SET 权限，对象属主设为 `migration_owner`，结束后立即撤销。
4. 恢复后先验证，再切换应用连接；验证未通过不得切流。
5. 恢复过程全程记录命令、时间、操作人、备份哈希。
6. 恢复后重新应用授权与 RLS 校验；不得假设 dump 已包含一切。

## 7. 恢复命令

```bash
set -euo pipefail

: "${PGHOST:?}"
: "${PGPORT:=5432}"
: "${SRC_ENC:?}"
: "${TARGET_DB:?}"

# 0. 恢复窗口临时授予角色切换权限（结束后撤销）
psql -h "$PGHOST" -p "$PGPORT" -U postgres -c \
  "GRANT migration_owner TO restore_operator WITH INHERIT FALSE, SET TRUE;"

# 0.1 解密到临时文件（0600），结束后删除
TMP="$(mktemp /tmp/restore-XXXXXX.dump)"
cleanup() {
  rm -f "$TMP"
  psql -h "$PGHOST" -p "$PGPORT" -U postgres -c \
    "REVOKE migration_owner FROM restore_operator;" || true
}
trap cleanup EXIT
age --decrypt --identity "$AGE_IDENTITY_FILE" --output "$TMP" "$SRC_ENC"
chmod 600 "$TMP"

# 1. 确认目标库不存在
if psql -h "$PGHOST" -p "$PGPORT" -U restore_operator -d postgres -tAc \
  "SELECT 1 FROM pg_database WHERE datname = '${TARGET_DB}'" | grep -q 1; then
  echo "target database already exists: ${TARGET_DB}" >&2
  exit 1
fi

# 2. 建库，属主为 migration_owner
createdb -h "$PGHOST" -p "$PGPORT" -U restore_operator -O migration_owner "$TARGET_DB"

# 3. 恢复（不恢复属主与 ACL）
pg_restore \
  -h "$PGHOST" -p "$PGPORT" -U restore_operator \
  -d "$TARGET_DB" \
  --no-owner --no-acl \
  --role=migration_owner \
  --exit-on-error \
  --verbose \
  "$TMP"

# 4. 确认迁移版本，不自动改结构
psql -h "$PGHOST" -p "$PGPORT" -U migration_owner -d "$TARGET_DB" \
  -tAc "SELECT version_num FROM alembic_version"

# 5. 重放授权（幂等）后执行恢复校验
bash scripts/restore/verify_restore.sh "$TARGET_DB"
```

> 实际执行请调用脚本 `bash scripts/restore/restore.sh <new_db> --from <dump>`，它内部完成解密、建库、`pg_restore`、授权重放与 `scripts/restore/verify_restore.sh` 校验；上面的分步命令仅用于排障。

若目标集群是全新的，先执行：

```bash
MIGRATION_OWNER_PASSWORD=... APP_RUNTIME_PASSWORD=... BACKUP_OPERATOR_PASSWORD=... RESTORE_OPERATOR_PASSWORD=... \
POSTGRES_USER=postgres POSTGRES_DB=postgres bash deploy/postgres/init/00_roles.sh
```

## 8. 角色与 RLS 重建顺序

恢复目标集群若为全新实例，先用 `deploy/postgres/init/00_roles.sh` 创建四个角色（角色是集群级对象，不在 dump 中）：

```bash
MIGRATION_OWNER_PASSWORD=... APP_RUNTIME_PASSWORD=... \
BACKUP_OPERATOR_PASSWORD=... RESTORE_OPERATOR_PASSWORD=... \
POSTGRES_USER=postgres POSTGRES_DB=postgres \
  bash deploy/postgres/init/00_roles.sh
```

| 顺序 | 操作 | 说明 |
| --- | --- | --- |
| 1 | 创建集群角色 | `migration_owner`、`app_runtime`、`backup_operator`(BYPASSRLS)、`restore_operator`(CREATEDB) |
| 2 | 建目标库，属主 `migration_owner` | `restore_operator` 建库并用 `--role=migration_owner` 恢复 |
| 3 | `pg_restore --no-owner --no-acl` | 表、数据、索引、约束、RLS 策略、触发器随 dump 恢复 |
| 4 | 校验 `alembic_version` | 应为 `0007_session_rotation`（当前 head） |
| 5 | `GRANT`/默认权限 | 恢复后重放 `deploy/postgres/init/00_roles.sh` 的 GRANT 段（幂等 `DO $$`），恢复表/序列权限 |
| 6 | 执行恢复校验 | `scripts/restore/restore.sh` 自动运行 `verify_restore.sh` |
| 7 | 启动应用（维护模式） | `app_runtime` 连接，`/readyz` 通过 |
| 8 | 抽样业务验证 | 登录、项目列表、跨租户拒绝 |
| 9 | 切换连接/恢复服务 | 记录切换时间 |

RLS 策略与 `FORCE` 标志随表恢复，但 `--no-acl` 会去掉 GRANT，因此第 5 步不可省略；第 6 步显式验证策略数、`relrowsecurity`/`relforcerowsecurity` 与跨租户 0 行。

## 9. 恢复后验证

`scripts/restore/restore.sh <new_db> --from <dump[.age]>` 内嵌调用 `scripts/restore/verify_restore.sh`，实际检查项：

| 检查 | 期望 | 实测（2026-12-12） |
| --- | --- | --- |
| checksum | 匹配 | `RESTORE_SHA256_OK=true` |
| alembic_version | present | `0007_session_rotation` |
| public_tables | >=1 | 13 |
| rls_enabled_tables | >=1 | 9 |
| rls_forced_tables | info | 9 |
| rls_policies | >=1 | 11 |
| tenant_tables_without_rls | 0 | 0 |
| 租户 A 可见自身项目 | 1 | 1 |
| 以租户 A 看到租户 B 记录 | 0 | 0 |

手工复核（可选）：

```sql
-- 无租户上下文时应为 0，而不是报错或全表
SET ROLE app_runtime;
SELECT count(*) FROM projects;                    -- 期望 0
SELECT set_config('app.tenant_id', '<A>', true);
SELECT count(*) FROM projects WHERE tenant_id='<A>';  -- 期望 1
SELECT count(*) FROM projects WHERE tenant_id='<B>';  -- 期望 0
RESET ROLE;
```

应用可用性：`curl -fsS http://localhost:8080/healthz`、`/readyz`，以及 `/api/v1/version` 返回 `0.1.0`。

完整真实演练记录见 [V010_ENCRYPTED_BACKUP_DRILL.md](V010_ENCRYPTED_BACKUP_DRILL.md) 与 [V010_DR_DRILL_REPORT.md](V010_DR_DRILL_REPORT.md)。

## 10. 文件字节恢复

对象存储桶使用版本化与生命周期规则（见 [FILE_STORAGE](../architecture/FILE_STORAGE.md)）；本地适配器目录（`STORAGE_DIR`）按下列方式冷备：

```bash
# 备份（age 加密）
tar --numeric-owner -C /srv/xiangmu -czf - uploads \
  | age --encrypt --recipient "$AGE_RECIPIENT" \
  > "${BACKUP_DIR}/uploads-${TS}.tar.gz.age"
sha256sum "${BACKUP_DIR}/uploads-${TS}.tar.gz.age" >> "$SHA"

# 恢复（恢复到空的 STORAGE_DIR，不覆盖在线目录）
age --decrypt --identity "$AGE_IDENTITY_FILE" "${BACKUP_DIR}/uploads-${TS}.tar.gz.age" \
  | tar --numeric-owner -C /srv/xiangmu-restore -xz
```

恢复后校验 `file_objects` 元数据与字节对象的 `sha256` 一致性，抽样断言下载授权（无权限用户 403/404）。

## 11. 权限控制

| 对象 | 权限 |
| --- | --- |
| 备份目录 | `0700`，属主运维账号 |
| 备份文件 | `0600` |
| GPG 公钥 | 备份机可读 |
| GPG 私钥 | 离线/硬件介质，双人保管 |
| `.pgpass` | `0600`，仅备份账号 |
| `backup_operator` 密码 | secret 管理，不进仓库 |
| `restore_operator` 密码 | 仅演练/事故时启用；恢复窗口临时 SET 到 `migration_owner` |
| 备份访问 | 最小人员；读取需审批与记录 |

## 12. 日志与审计

每次备份/恢复写一行 JSON 日志：

```json
{"ts":"2026-12-12T02:00:03Z","op":"backup","db":"xiangmu","file":"xiangmu-....dump.age","bytes":123456789,"sha256":"...","revision":"0007","result":"success","operator":"ops01"}
```

日志保留 1 年；不得记录数据库密码、GPG 私钥、明文连接串。恢复操作额外记录目标库、源备份、验证结果、切换时间。

## 13. 演练

| 项 | 要求 |
| --- | --- |
| 频率 | 每季度至少一次；发布前一次 |
| 内容 | 备份 → 校验 → 解密 → 恢复到新库 → 验证 SQL → 应用 readiness → 抽样登录 |
| 记录 | 使用 [V010_DR_DRILL_REPORT](./V010_DR_DRILL_REPORT.md) 模板 |
| 指标 | 备份耗时、恢复耗时、数据量、RTO 实测、失败项 |
| 诚实性 | 未实际执行必须写"未执行"，不得写"通过" |
| 改进 | 失败项必须有责任人与截止日期 |

## 14. 禁止项

1. 禁止恢复到生产库或覆盖现有库。
2. 禁止明文备份落盘或通过聊天工具传输。
3. 禁止把备份放在 Web 根目录、对象存储公开桶。
4. 禁止使用超级用户或 `app_runtime` 执行备份。
5. 禁止跳过 `pg_restore --list` 与哈希校验。
6. 禁止把 GPG 私钥与备份放在同一主机。
7. 禁止在未验证恢复的情况下宣称"备份可用"。
8. 禁止删除失败备份而不记录原因。
9. 禁止在业务高峰执行全量恢复演练。
10. 禁止将生产备份直接恢复到开发环境而不脱敏。
