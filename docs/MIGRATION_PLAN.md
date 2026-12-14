# 数据迁移计划 (MIGRATION_PLAN) — v0.2.0

> 本文档与实现一致。迁移沿用 Alembic，权威流程见 `docs/database/MIGRATION_POLICY.md`。

---

## 一、迁移列表

| Revision | 说明 |
|----------|------|
| 0001–0007 | v0.1.0 既有迁移（不变） |
| **0008_v020_core_business** | v0.2.0：新业务表 + 扩展 projects + RLS + 授权 + 权限种子 |

**HEAD = `0011_v040_construction_quality`。**

---

## 二、0008 迁移内容

1. **扩展 `projects`**：新增 project_no、project_type、engineering_category、construction_unit、
   design_unit、supervision_unit、general_contractor、project_manager_id、address、
   contract_amount NUMERIC(18,2)、planned/actual 起止日期、description、creator_user_id。
   新增唯一约束 `uq_projects_tenant_project_no`；`status` 默认值改为 `draft`；
   存量 `paused` 状态迁移为 `suspended`。
2. **创建 12 张新表**：organization_positions、organization_memberships、project_status_history、
   project_participants、project_milestones、project_tasks、task_assignments、task_dependencies、
   task_status_history、project_issues、issue_comments、issue_status_history。
3. **RLS**：全部新表 `FORCE ROW LEVEL SECURITY` + 租户隔离策略 + tenant_id 不可变触发器。
4. **授权**：`GRANT ... ON ALL TABLES` 后**重新撤销 audit_events 的 UPDATE/DELETE/TRUNCATE**（保住 append-only）。
5. **权限种子**：新增 12 个权限码，并授予既有内置角色（tenant_owner/tenant_admin 全部；
   project_manager 协作集）。

---

## 三、升级与回滚验证

- **升级**：`alembic upgrade head`（迁移角色运行，`MIGRATION_DATABASE_URL`）。
- **回滚**：`alembic downgrade`（downgrade 删除新表/列，恢复 `projects` 结构）。
- 自动化测试：
  - `tests/db/test_migration_upgrade.py`：0007→0008 升级后权限计数=34、表存在。
  - `tests/db/test_migration_fresh_install.py`：全新安装 HEAD=0008。
  - `tests/db/test_migration_upgrade.py` / downgrade round-trip 已在真实 PG 验证（dev DB `xiangmu`）。

---

## 四、数据安全

- 不丢失 v0.1.0 已有数据（仅新增列/表，`projects` 仅加可空列 + 状态映射）。
- 存量 `paused`→`suspended` 为幂等映射，其余数据不变。
- 不依赖人工修改数据库。
- **未经授权不得对生产库执行迁移。**

---

## 五、生产迁移纪律

- 分支保护、CI 门禁、review 通过后才可运行生产迁移。
- 备份先行（`backup_operator` 角色）。
- 迁移与回滚均在 PostgreSQL 真实环境验证（非仅 SQL 脚本）。


---

## 六、0011_v040_construction_quality（v0.4.0）

- down_revision = `0010_v031_integrity_hardening`。
- 新表：issue_rectifications、issue_reinspections（append-only，仅 SELECT/INSERT 授权）、entity_attachments；
  全部 FORCE RLS + 租户隔离策略 + tenant_id 不可变触发器 + 复合外键。
- 扩展：project_tasks（任务类型/系统/点位/审核人/计划实际时间/version 等 + 3 索引）、
  construction_records（记录编号/日期/位置/工程量/摘要 + 状态 CHECK 扩展 + 3 索引 + record_code
  项目内唯一，存量回填 `CR-<id前12位>`）、project_issues（问题类型/位置/期限/验收结果 + task 复合外键
  升级 + 3 索引）、file_objects（UNIQUE(id,tenant_id)）。
- 权限种子：新增 9 个权限码并授予既有内置角色；为全部租户创建 `quality_inspector` 角色（幂等）。
- 迁移安全：只读预检查（record_code 回填扫描），无不可逆操作；提供完整 downgrade。
- 测试：`test_v040_upgrade_drill.py`（v0.3.1 数据 → 升级 → 数据保留/默认回填/RLS/权限 53）、
  `test_migration_fresh_install.py`（空库直迁）、`test_migration_upgrade.py`（升级/降级往返）。
