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
| 数据库角色 | 否（集群级） | 由 `00_roles.sql` 重建 |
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

```bash
TS="$(date -u +%Y%m%dT%H%M%SZ)"
BASE="xiangmu-${TS}"
DUMP="${BACKUP_DIR}/${BASE}.dump"
LIST="${BACKUP_DIR}/${BASE}.list"
SHA="${BACKUP_DIR}/${BASE}.enc.sha256"
ENC="${BACKUP_DIR}/${BASE}.dump.gpg"
META="${BACKUP_DIR}/${BASE}.json"

# 1. custom format，压缩级别 9
pg_dump \
  -h "$PGHOST" -p "$PGPORT" -U backup_operator -d "$PGDATABASE" \
  --format=custom \
  --compress=9 \
  --no-owner \
  --no-acl \
  --verbose \
  --file="$DUMP"

# 2. 目录可读性校验（不恢复数据）
pg_restore --list "$DUMP" > "$LIST"
test -s "$LIST"

# 3. 明文哈希（加密前，仅写入元数据，不保留明文文件）
PLAIN_SHA="$(sha256sum "$DUMP" | awk '{print $1}')"

# 4. 加密（公钥；私钥离线保管）
gpg --batch --yes --trust-model always \
  --recipient "$BACKUP_GPG_RECIPIENT" \
  --output "$ENC" \
  --encrypt "$DUMP"

# 5. 加密文件哈希与权限
sha256sum "$ENC" > "$SHA"
chmod 600 "$DUMP" "$LIST" "$SHA" "$ENC"
rm -f "$DUMP"

# 6. 元数据
cat > "$META" <<JSON
{
  "database": "${PGDATABASE}",
  "created_at": "${TS}",
  "dump_file": "${ENC}",
  "dump_sha256": "$(sha256sum "$ENC" | awk '{print $1}')",
  "plain_sha256": "${PLAIN_SHA}",
  "alembic_revision": "$(psql -h "$PGHOST" -p "$PGPORT" -U backup_operator -d "$PGDATABASE" -tAc 'SELECT version_num FROM alembic_version')",
  "encrypted": true,
  "retention": "daily-14"
}
JSON
chmod 600 "$META"
```

说明：

- `--no-owner --no-acl` 让恢复不依赖源集群角色 OID；恢复后由 `apply_grants.sql` 重建授权。
- 不在命令行传密码；使用 `.pgpass`（`0600`）或 `PGPASSFILE`。
- `--verbose` 输出写入运维日志，不写入含敏感路径的公开日志。
- 加密使用公钥，备份机不需要私钥；私钥离线保管，恢复时临时挂载。

## 5. 备份校验

| 校验 | 命令 | 期望 |
| --- | --- | --- |
| 文件存在且非空 | `test -s "$ENC"` | 成功 |
| 目录可读 | `pg_restore --list` | 输出含 TABLE DATA |
| 哈希一致 | `sha256sum -c "$SHA"` | OK |
| 加密可解 | `gpg --decrypt` 到临时文件并 `pg_restore --list` | 成功 |
| revision 记录 | 元数据 JSON | 与源库一致 |
| 文件权限 | `stat -c '%a'` | 600 |
| 文件归档校验 | `sha256sum -c files.sha256` | OK |

校验失败：不得删除失败备份，标记 `.failed`，告警，重新备份。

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
gpg --batch --yes --decrypt --output "$TMP" "$SRC_ENC"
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

# 5. 重建授权与校验（幂等脚本）
psql -h "$PGHOST" -p "$PGPORT" -U migration_owner -d "$TARGET_DB" \
  -f scripts/apply_grants.sql
psql -h "$PGHOST" -p "$PGPORT" -U migration_owner -d "$TARGET_DB" \
  -f scripts/verify_restore.sql
```

若目标集群是全新的，先执行：

```bash
psql -h "$PGHOST" -p "$PGPORT" -U postgres -f deploy/postgres/init/00_roles.sql
```

## 8. 角色与 RLS 重建顺序

| 顺序 | 操作 | 说明 |
| --- | --- | --- |
| 1 | 创建集群角色 | `migration_owner`、`app_runtime`、`backup_operator`、`restore_operator`；角色是集群级，不在 dump 中 |
| 2 | 创建目标库 | 属主 `migration_owner` |
| 3 | `pg_restore --no-owner --no-acl` | 表、数据、索引、约束、策略、触发器随 dump 恢复 |
| 4 | 校验 `alembic_version` | 与备份元数据一致 |
| 5 | 执行 `apply_grants.sql` | 重建 schema USAGE、表级 SELECT/INSERT/UPDATE、审计权限、函数 EXECUTE |
| 6 | 执行 `verify_restore.sql` | 行数、RLS、触发器、权限 |
| 7 | 启动应用（只读或维护模式） | `app_runtime` 连接，readiness 通过 |
| 8 | 抽样业务验证 | 登录、项目列表、跨租户拒绝 |
| 9 | 切换连接/恢复服务 | 记录切换时间 |

RLS 策略属于表对象，随 dump 恢复；但 `--no-acl` 会去掉 GRANT，因此第 5 步不可省略。`FORCE ROW LEVEL SECURITY` 标志随表恢复，仍需第 6 步显式验证。

## 9. 恢复后验证 SQL

```sql
-- 1. 迁移版本
SELECT version_num FROM alembic_version;

-- 2. 关键表行数（与备份元数据对比）
SELECT 'tenant' AS t, count(*) FROM tenant
UNION ALL SELECT 'app_user', count(*) FROM app_user
UNION ALL SELECT 'tenant_membership', count(*) FROM tenant_membership
UNION ALL SELECT 'organization', count(*) FROM organization
UNION ALL SELECT 'project', count(*) FROM project
UNION ALL SELECT 'project_membership', count(*) FROM project_membership
UNION ALL SELECT 'audit_event', count(*) FROM audit_event;

-- 3. 租户列无空值
SELECT count(*) FROM project WHERE tenant_id IS NULL;
SELECT count(*) FROM organization WHERE tenant_id IS NULL;

-- 4. 孤儿引用（应为 0）
SELECT count(*) FROM project p
LEFT JOIN tenant t ON t.id = p.tenant_id
WHERE t.id IS NULL;

-- 5. 每张租户表策略数与 FORCE
SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity, count(p.polname)
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_policy p ON p.polrelid = c.oid
WHERE n.nspname = 'public'
  AND c.relname IN ('tenant_membership','invitation','role','role_permission',
                    'membership_role','organization','project','project_membership',
                    'project_membership_role','business_sequence','file_object','audit_event')
GROUP BY 1,2,3
ORDER BY 1;

-- 6. 审计保护触发器
SELECT tgname FROM pg_trigger
WHERE tgrelid = 'audit_event'::regclass AND NOT tgisinternal;

-- 7. app_runtime 权限（应无 DELETE/TRUNCATE）
SELECT has_table_privilege('app_runtime','audit_event','UPDATE') AS can_update_audit,
       has_table_privilege('app_runtime','audit_event','DELETE') AS can_delete_audit,
       has_table_privilege('app_runtime','project','DELETE') AS can_delete_project;

-- 8. 角色属性
SELECT rolname, rolsuper, rolbypassrls
FROM pg_roles
WHERE rolname IN ('app_runtime','migration_owner','backup_operator','restore_operator');
```

应用级验证：

```bash
# 使用恢复库启动 API，验证 readiness
DATABASE_URL=postgresql+psycopg://app_runtime@db/xiangmu_restore_... \
  curl -fsS http://localhost:8080/readyz

# 双租户断言：租户 A 上下文不得读到租户 B 项目
psql "$RESTORE_URL" -c "BEGIN; SELECT set_config('app.tenant_id','<A>',true);
SELECT count(*) FROM project WHERE tenant_id = '<B>'; ROLLBACK;"
```

最后一条期望为 0；同时用 `app_runtime` 执行，确认不是超级用户绕过。

## 10. 文件字节恢复

```bash
# 备份
tar --numeric-owner --acls --xattrs -C /srv/xiangmu -czf - uploads \
  | gpg --encrypt --recipient "$BACKUP_GPG_RECIPIENT" \
  > "${BACKUP_DIR}/uploads-${TS}.tar.gz.gpg"
sha256sum "${BACKUP_DIR}/uploads-${TS}.tar.gz.gpg" >> "$SHA"

# 恢复
gpg --decrypt "${BACKUP_DIR}/uploads-${TS}.tar.gz.gpg" \
  | tar --numeric-owner --acls --xattrs -C /srv/xiangmu -xzf -
```

恢复后校验：

1. 文件数量与元数据 `file_object` 的 `status='available'` 数量一致。
2. 抽样 `sha256` 与 `file_object.sha256` 一致。
3. 目录属主为应用用户，权限不含 world-write。
4. 不把上传目录放到 Nginx 静态根目录。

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
{"ts":"2026-12-12T02:00:03Z","op":"backup","db":"xiangmu","file":"xiangmu-....dump.gpg","bytes":123456789,"sha256":"...","revision":"0007","result":"success","operator":"ops01"}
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
