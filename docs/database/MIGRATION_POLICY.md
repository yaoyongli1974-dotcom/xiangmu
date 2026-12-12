# 数据库迁移政策
> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[实施计划](../implementation/V010_IMPLEMENTATION_PLAN.md)、[RLS 设计](../security/RLS_DESIGN.md)、[备份恢复](../operations/BACKUP_RESTORE.md)、[部署架构](../architecture/DEPLOYMENT_ARCHITECTURE.md)

## 1. 原则

1. **迁移是唯一建库手段**：应用启动不建表、不改结构；禁止 `Base.metadata.create_all()`。
2. **线性历史**：单一 head，无分支、无合并 revision；每个 revision 只做一件逻辑事。
3. **成对实现**：每个 `upgrade()` 必须有 `downgrade()`；无法安全回退时显式拒绝并说明，不得静默丢数据。
4. **结构即代码**：表、索引、约束、RLS 策略、触发器、授权全部纳入 Alembic 或受控初始化脚本。
5. **先备份后破坏**：任何删除列/表/类型收窄的变更必须先备份、审批、走扩展-迁移-收缩。
6. **双路径验证**：空库 fresh install 与既有库 upgrade 都必须在 CI 与发布前执行。
7. **迁移角色最小化**：迁移以 `migration_owner` 执行；应用 `app_runtime` 无 DDL 权限。

## 2. 目录与命名

```text
backend/
├── alembic.ini
└── alembic/
    ├── env.py
    ├── script.py.mako
    └── versions/
        ├── 0001_extensions_and_roles.py
        ├── 0002_core_tables.py
        ├── 0003_rls_policies_and_triggers.py
        ├── 0004_audit_append_only.py
        ├── 0005_indexes.py
        └── 0006_seed_permissions_roles.py
```

| 规则 | 要求 |
| --- | --- |
| revision 字符串 | 四位零填充序号，如 `0006` |
| 文件名 | `<revision>_<slug>.py`，slug 小写蛇形 |
| `down_revision` | 指向上一个 revision；首个为 `None` |
| 单 head | `alembic heads` 只能输出一行 |
| 描述 | 一句话说明结构变化，不写"fix"或"update" |
| 时间 | 不使用时间戳 revision，避免排序歧义 |

## 3. Revision 链（v0.1.0）

| revision | 表/对象 | 依赖 | 说明 |
| --- | --- | --- | --- |
| `0001_extensions_and_roles` | 扩展、角色断言、schema 授权 | 无 | 不创建/修改集群角色；断言四个角色存在且属性正确 |
| `0002_core_tables` | `tenants`、`users`、`tenant_memberships`、`sessions`、`roles`、`permissions`、`role_permissions`、`membership_roles`、`organizations`、`projects`、`project_memberships`、`audit_events`、`file_objects` | `0001` | 核心表、约束、复合外键 |
| `0003_rls_policies_and_triggers` | RLS 策略、`app_current_tenant()`、`app_user_tenant_ids()`、`tenant_id` 不可变触发器、运行时授权 | `0002` | 8 张租户表各 1 条 FOR ALL 隔离策略；`tenants`/成员/会话 bootstrap |
| `0004_audit_append_only` | 审计触发器与权限 | `0003` | `trg_audit_append_only`；撤销 `app_runtime` 的 UPDATE/DELETE/TRUNCATE |
| `0005_indexes` | 索引 | `0004` | 查询与唯一性索引 |
| `0006_seed_permissions_roles` | 22 个权限、5 个内置角色及授权 | `0005` | 幂等写入；`downgrade` 为数据破坏性，仅限 dev/test |

链方向：`0001 → 0002 → 0003 → 0004 → 0005 → 0006`，当前 head 为 `0006_seed_permissions_roles`。禁止把 RLS 放到"后续补丁"；每张表在其创建 revision 内立即启用并建策略。

### 3.1 0001 的角色行为（PG17）

迁移 `0001` **不再创建或修改集群角色**。原因：

- `CREATE ROLE` / `ALTER ROLE` 需要 SUPERUSER；`migration_owner` 按设计是 `NOSUPERUSER`。
- PostgreSQL 17 禁止非超级用户修改 `NOSUPERUSER` 角色的属性；在迁移中 `ALTER ROLE ... NOSUPERUSER` 会失败。

因此角色由部署层 `deploy/postgres/init/00_roles.sh` 在数据库卷首次初始化时创建：

| 角色 | 关键属性 |
| --- | --- |
| `migration_owner` | LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS |
| `app_runtime` | LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS |
| `backup_operator` | LOGIN NOSUPERUSER BYPASSRLS（`pg_dump` 读取 FORCE RLS 表所需） |
| `restore_operator` | LOGIN NOSUPERUSER CREATEDB NOCREATEROLE NOBYPASSRLS |

`0001` 用 `DO $$ ... RAISE EXCEPTION ... $$` 断言四个角色存在且 `rolsuper`/`rolbypassrls`/`rolcreatedb` 与预期一致；任一缺失或属性错误即 fail fast，不会带病继续迁移。

## 4. 迁移文件结构

以下为结构示例，不是 `0001` 的实际内容；`0001_extensions_and_roles` 的实际行为见第 3.1 节。

```python
"""identity and tenancy

Revision ID: 0001
Revises:
Create Date: 2026-12-12
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "tenant",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("code", sa.Text(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
        sa.Column("settings", postgresql.JSONB(), nullable=False,
                  server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )
    # 其余表、索引、RLS 策略在同一 revision 内完成


def downgrade() -> None:
    op.drop_table("tenant")  # 依赖表先删；顺序与 upgrade 相反
```

要求：

1. 文件头 docstring 含 revision、down_revision、日期。
2. `upgrade()` 开头设置 `lock_timeout` 与 `statement_timeout`（如 `5s`/`60s`），避免长锁。
3. 一个 revision 内的 DDL 顺序：表 → 约束 → 索引 → RLS → 触发器 → 授权。
4. `downgrade()` 顺序严格反向；删除表会连带删除策略与触发器。
5. 不使用 `op.execute("COMMIT")` 破坏事务；需要 `CONCURRENTLY` 时单独 revision 并使用 Alembic 的 autocommit 块，v0.1.0 数据量小，统一普通索引。
6. 不在迁移中调用应用 Service 或依赖 ORM 模型；使用 `sa.table()` 轻量定义做数据迁移。

## 5. 禁止事项

| 禁止 | 原因 | 替代 |
| --- | --- | --- |
| `Base.metadata.create_all()` | 绕过版本控制，结构漂移 | Alembic revision |
| 应用启动自动 `upgrade head` | 多副本并发迁移、启动失败不可控 | 独立 `migrate` 服务/Job |
| 修改已发布的 revision | 已应用库校验和不一致 | 新增修复 revision |
| 分支/合并 revision | 升级路径不确定 | 线性链 |
| `downgrade()` 直接 `DROP COLUMN` 丢数据 | 不可恢复 | 显式拒绝或先归档 |
| 迁移中 `DISABLE ROW LEVEL SECURITY` 后忘记恢复 | 隔离失效 | 不在迁移中禁用；确需审批 |
| 用超级用户跑应用迁移 | 绕过 RLS/权限 | `migration_owner` |
| 在迁移中写明文密码/密钥 | 泄露 | 参数化 + 运行时注入 |
| 无 `lock_timeout` 的大表 DDL | 锁表阻塞业务 | 设置超时 + 低峰执行 |

## 6. 回滚政策

### 6.1 可回滚与不可回滚

| 变更 | downgrade 行为 |
| --- | --- |
| 新增表 | 删除表（数据丢失需确认；空表可逆） |
| 新增可空列 | 删除列 |
| 新增非空列（有默认） | 删除列；默认值不保留业务语义 |
| 新增索引 | 删除索引 |
| 新增约束 | 删除约束 |
| 收窄类型/删除列/删除表 | **默认拒绝**：`raise RuntimeError("irreversible: ...")` |
| 数据回填 | 提供反向脚本或拒绝；不得假装可逆 |

`0006_seed_permissions_roles` 的 `downgrade()` 会删除权限目录、授权与内置角色，属于数据破坏性操作，仅用于一次性 dev/test 数据库；生产回滚不得依赖该 downgrade。

不可逆迁移必须在文件头与发布说明中标注，并要求发布前备份。`alembic downgrade` 不是发布回滚的默认手段；生产回滚优先"回滚应用镜像 + 恢复备份"，数据库降级仅在明确验证过时执行。

### 6.2 成对性检查

CI 对每个 revision 静态检查：

```bash
# 每个文件必须同时定义 upgrade 与 downgrade
python scripts/check_migrations.py

# 单一 head
cd backend && alembic heads

# 空库升级与降级
cd backend && alembic upgrade head
cd backend && alembic downgrade base
cd backend && alembic upgrade head
```

`check_migrations.py` 最低要求：函数存在、revision 唯一、down_revision 可解析、链无环、单 head。

## 7. 破坏性变更流程

1. **评估**：说明影响表、行数、锁时长、回滚方式。
2. **备份**：执行 [BACKUP_RESTORE](../operations/BACKUP_RESTORE.md) 的全量备份并校验。
3. **审批**：数据库负责人 + 发布负责人双签；记录在发布检查清单。
4. **扩展**：新增列/表/双写，不删除旧结构。
5. **迁移**：分批回填，批次大小与休眠可配置；幂等。
6. **切换**：应用切换到新结构，旧结构保留至少一个版本。
7. **收缩**：确认无引用后，下个版本删除旧结构。
8. **验证**：行数、约束、RLS、审计、关键查询。

禁止在同一个发布中"加列 + 回填 + 删除旧列"一步完成。

## 8. 幂等 seed

seed 与迁移分离：

| 内容 | 位置 | 幂等策略 |
| --- | --- | --- |
| 权限目录 | `0006_seed_permissions_roles` 迁移内 | `INSERT ... ON CONFLICT (code) DO UPDATE`（仅更新名称/描述） |
| 内置角色模板 | 应用 `bootstrap_tenant()` | `ON CONFLICT (tenant_id, code) DO NOTHING` |
| 首个租户 | `python -m app.cli bootstrap` | 按 `tenant.code` 冲突则复用，不重复创建 |
| 管理员 | 同上 | 按 `login_name` 冲突则拒绝覆盖，提示已存在 |
| 演示数据 | 可选 CLI，默认关闭 | 固定业务键 + 存在即跳过 |

seed 要求：

1. 可重复执行，结果一致；不产生重复角色、权限、成员。
2. 不覆盖人工修改；`DO NOTHING` 优先，必要时 `DO UPDATE` 仅限明确字段。
3. 不写明文密码；初始密码从环境变量或一次性输出获取，首次登录强制修改。
4. 所有 seed 操作记录运维日志；租户级 seed 设置 `app.tenant_id`。
5. seed 失败整体回滚，不留半初始化租户。

## 9. 版本兼容矩阵

| 应用版本 | 必需 revision | 兼容范围 | 启动行为 |
| --- | --- | --- | --- |
| `0.1.0` | `0006` | 仅 `0006` | 不等于则 readiness 503，拒绝提供业务 |
| `0.1.x`（补丁） | `0006` | 仅 `0006` | 同上 |
| `0.2.0`（规划） | `0007+` | 按其发布说明 | 未实现 |
| 回滚镜像 `0.1.0` | `0006` | 仅 `0006` | 数据库若已升级到 `0007`，必须先恢复备份 |

实现方式：

```python
def assert_schema_version(conn) -> None:
    current = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    if current != EXPECTED_REVISION:
        raise RuntimeError(f"schema mismatch: expected {EXPECTED_REVISION}, got {current}")
```

readiness 端点调用该检查；不匹配返回 503，不自动迁移。

## 10. 失败迁移处理

```mermaid
flowchart TD
    A[迁移失败] --> B{事务是否已回滚?}
    B -->|是| C[记录 revision 与错误]
    B -->|否| D[停止应用写入, 保留现场]
    C --> E[在克隆库复现]
    D --> E
    E --> F{已应用部分?}
    F -->|否| G[修复迁移, 新增 revision 或修正未发布脚本]
    F -->|是| H[从备份恢复或执行受控补偿]
    H --> I[验证结构/数据/RLS]
    G --> I
    I --> J[重新执行 upgrade head]
    J --> K[记录事故与修复 commit]
```

规则：

1. 不编辑已在任何环境应用的 revision；新增修复 revision。
2. 未发布的 revision 可在评审后修正，但必须重跑 fresh install 与 upgrade 双路径。
3. 迁移失败时应用保持只读或停机，不得继续写。
4. 恢复备份前确认备份可用与恢复目标；恢复后重跑迁移与验证。
5. 事故记录包含：revision、错误、影响、恢复方式、数据损失、预防措施。

## 11. fresh install 与 upgrade 双路径

### 11.1 Fresh install

```bash
# 1. 初始化角色（超级用户，仅首次；compose 首次启动自动执行）
bash deploy/postgres/init/00_roles.sh

# 2. 创建数据库与属主
createdb -O migration_owner xiangmu

# 3. 迁移
cd backend && DATABASE_URL=postgresql+psycopg://migration_owner@db/xiangmu alembic upgrade head

# 4. seed
DATABASE_URL=... python -m app.cli bootstrap --tenant-code demo --admin-login admin

# 5. 校验
psql "$DATABASE_URL" -f scripts/verify_rls.sql
```

### 11.2 Upgrade

```bash
./scripts/backup.sh
cd backend && alembic current
alembic upgrade head
psql "$DATABASE_URL" -f scripts/verify_rls.sql
curl -fsS http://localhost:8080/readyz
```

要求：升级前记录 `alembic current` 与备份哈希；升级后记录 `alembic current`、readiness、关键表行数。两条路径都必须在 CI 的独立 PostgreSQL 17 服务上执行。

## 12. CI 与发布门禁

| 检查 | 命令 | 阻断 |
| --- | --- | --- |
| 静态成对性 | `python scripts/check_migrations.py` | 是 |
| 单 head | `alembic heads` | 是 |
| fresh install | `alembic upgrade head`（空库） | 是 |
| downgrade/upgrade | `alembic downgrade base && alembic upgrade head` | 是 |
| autogenerate 漂移 | `alembic check` | 是（有差异需说明） |
| RLS 目录 | `pytest tests/db/test_rls_migrations.py` | 是 |
| seed 幂等 | `pytest tests/db/test_seed.py`（规划，当前以 `0006` 幂等 SQL 评审替代） | 是 |

## 13. 运维约定

1. 迁移由 `migrate` 一次性服务执行，成功退出后 API 才启动；不放在 API 启动钩子。
2. 多副本部署时只允许一个迁移实例；使用数据库 advisory lock 防止并发。
3. 迁移日志保留至少 90 天；包含 revision、耗时、执行人、结果。
4. 生产迁移在低峰窗口执行，提前通知；设置 `lock_timeout`，失败即停。
5. 迁移账号凭据只在迁移环境注入；API 容器不挂载该 secret。
6. 任何手工 SQL 变更视为事故；必须补迁移并记录。
7. 结构变更后更新 [ERD](../architecture/ERD.md) 与数据字典，保持文档与实现一致。

## 更新记录

- 2026-12-12: 按真实测试与演练结果回填。
