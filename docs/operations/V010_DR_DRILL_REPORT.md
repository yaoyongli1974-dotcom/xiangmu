# v0.1.0 灾备演练报告
> 状态：已执行（最新一次通过） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[备份恢复](./BACKUP_RESTORE.md)、[私有化部署](../deployment/PRIVATE_DEPLOYMENT.md)、[发布检查清单](../release/V010_RELEASE_CHECKLIST.md)

> **本文件结果字段由主控真实执行后回填。** 最新一次演练：2026-12-12T15:55:46Z，`DRILL_RESULT=pass`，`total_ms=8523`，9 项检查全部通过。

## 1. 报告声明

1. 本报告已由主控使用 `bash scripts/dr_drill.sh` 真实执行并回填；最新一次为 2026-12-12T15:55:46Z，结果 `pass`，`total_ms=8523`，9 项检查通过。此前另有多次演练（14:01:15Z、15:14:43Z、15:34:15Z），用于验证脚本可重复执行。
2. 证据文件：
   - `artifacts/dr_drill-20261212T155546Z.json`
   - `artifacts/dr_drill-20261212T155546Z-verify.json`
   - `artifacts/dr_drill-20261212T155546Z.log`
   - `artifacts/dr_drill-20261212T155546Z-backup/`
3. 未执行项（age/GPG 加密、`restore.sh --force` 覆盖路径、哈希清单校验、恢复库上的应用 readiness/登录）在第 7、9 节单独标记，不得写成"通过"。
4. 本报告只记录演练实际观测；生产 RLS 策略模型以 [RLS_DESIGN](../security/RLS_DESIGN.md) 为准，演练探针表的策略计数不等于生产每表策略数。

## 2. 演练目标

| 目标 | 判定标准 | 结果 |
| --- | --- | --- |
| 备份可用 | 备份可被恢复流程读取并成功恢复 | 通过（未加密路径） |
| 恢复完整 | 恢复到新库后关键表行数与源库一致；无孤儿引用 | 通过（抽样） |
| 隔离有效 | 恢复后 `app_runtime` 仍不能跨租户读写 | 通过（探针） |
| 审计完整 | `audit_events` 行数一致；UPDATE/DELETE/TRUNCATE 被拒 | 未单独记录（由 pytest 覆盖） |
| 应用可用 | 恢复库上 API readiness 返回 200；登录与项目列表可读 | 未执行（在独立 compose 栈验证） |
| 时间可测 | 记录备份耗时、恢复耗时、RTO 实测值 | 通过（见第 8 节） |
| 证据可归档 | 命令日志、SQL 输出、哈希、报告一并归档 | 通过（JSON/verify/log/backup） |

## 3. 演练环境

| 项 | 实际值 | 证据/说明 |
| --- | --- | --- |
| 日期 | 2026-12-12 | `started_at=20261212T155546Z` |
| 执行人 | 主控（自动化脚本 `scripts/dr_drill.sh`） | JSON `kind=disaster-recovery-drill` |
| 复核人 | 待指派 | 未复核 |
| 主机 | `/mnt/data/project/xiangmu` | 仓库工作目录 |
| Docker | 29.10.1 | 基线环境记录；本次 JSON 未记录 |
| Compose | v5.8.0 | 基线环境记录；本次 JSON 未记录 |
| PostgreSQL 镜像 | `postgres:17` | JSON `postgres_image` |
| PostgreSQL 版本 | 17.x | 镜像 `postgres:17`；JSON 未记录具体小版本 |
| 容器 | 演练临时容器 | 由 `scripts/dr_drill.sh` 创建 |
| 端口 | 未记录 | 脚本使用临时端口 |
| 源数据库 | `xiangmu`（迁移后 seed 双租户） | JSON `source_alembic_version=0007_session_rotation` |
| 恢复数据库 | `dr_restore` | JSON `restore_database` |
| 数据量 | 2 个租户、2 条租户探针数据 | JSON `tenant_rows=2`、`tenant_data_rows=2` |
| 备份目录 | `artifacts/dr_drill-20261212T155546Z-backup/` | JSON `backup_file` |
| 备份文件 | `xiangmu-20261212T155549Z-645830.dump` | JSON `backup_file` |
| 加密方式 | 未执行 | age/GPG 路径未演练 |
| 应用镜像 | 未执行 | 本次演练不启动 API 容器 |
| 迁移执行角色 | `migration_owner` | JSON `migration_runner` |

## 4. 前置条件

| 编号 | 条件 | 当前状态 | 说明 |
| --- | --- | --- | --- |
| P-01 | `scripts/backup.sh` 与 `scripts/restore.sh` 存在且可执行 | 已满足 | 演练脚本调用成功 |
| P-02 | `deploy/postgres/init/00_roles.sh` 已创建四个角色 | 已满足 | `migration_runner=migration_owner` |
| P-03 | Alembic 迁移到 `0007` | 已满足 | 源/恢复均为 `0007_session_rotation` |
| P-04 | seed 生成双租户与最小数据 | 已满足 | `tenant_rows=2` |
| P-05 | `scripts/restore/verify_restore.sh` 存在 | 已满足 | `verify_restore_suite=pass` |
| P-06 | 加密密钥对已生成，公钥在演练机、私钥离线 | 未执行 | age/GPG 未演练 |
| P-07 | 备份目录权限 `0700`，剩余空间充足 | 未记录 | JSON 未记录权限与空间 |
| P-08 | 恢复目标库名未被占用 | 已满足 | `dr_restore` 成功创建并恢复 |

## 5. 演练步骤与命令

### 5.1 流程

```mermaid
flowchart TD
    A[准备双租户数据] --> B[记录源库行数与 revision]
    B --> C[执行备份]
    C --> D[校验备份/恢复可用性]
    D --> E[模拟故障]
    E --> F[恢复到新库]
    F --> G[执行验证 SQL]
    G --> H[记录耗时与结果]
    H --> I[归档证据]
```

### 5.2 实际命令

```bash
cd /mnt/data/project/xiangmu
bash scripts/dr_drill.sh
```

`scripts/dr_drill.sh` 内部完成：创建临时 PostgreSQL 容器、迁移到 head、seed 双租户与探针数据、执行备份、模拟故障、恢复到 `dr_restore`、执行 `scripts/restore/verify_restore.sh`、输出 JSON 与日志。

### 5.3 执行记录

| 步骤 | 完成时间 | 耗时 | 结果 |
| --- | --- | --- | --- |
| 准备数据与 seed | 2026-12-12T15:55:46Z 起 | 2658 ms | 通过 |
| 备份 | 同上 | 334 ms | 通过 |
| 模拟故障与恢复 | 同上 | 3824 ms | 通过 |
| 恢复 | 同上 | 623 ms | 通过 |
| 验证 | 同上 | 1079 ms | 通过 |
| 汇总 | 2026-12-12T15:55:55Z 前后 | 8523 ms | `DRILL_RESULT=pass` |

### 5.4 最新演练块（2026-12-12T15:55:46Z）

```text
started_at        = 2026-12-12T15:55:46Z
artifact          = artifacts/dr_drill-20261212T155546Z.json
verify_artifact   = artifacts/dr_drill-20261212T155546Z-verify.json
migration_runner  = migration_owner
migration_version = 0007_session_rotation
checks            = 9 项全部 pass（failures=0）
total_ms          = 8523
result            = pass
```

## 6. 数据量记录

| 检查项 | 源库/期望 | 恢复库/实际 | 差异 | 结果 |
| --- | --- | --- | --- | --- |
| 公共表恢复 | 存在 | 15 张表 | 0 | 通过 |
| 迁移版本 | `0007_session_rotation` | `0007_session_rotation` | 0 | 通过 |
| `tenants` 行数 | 2 | 2 | 0 | 通过 |
| 租户探针数据行数 | 2 | 2 | 0 | 通过 |
| RLS 策略计数（演练探针表） | 4 | 4 | 0 | 通过 |
| RLS 启用/强制 | true/true | true/true | 0 | 通过 |
| 以租户 A 上下文可见的 B 行 | 0 | 0 | 0 | 通过 |
| 租户 A 自身可见行 | 1 | 1 | 0 | 通过 |
| 恢复验证套件 | pass | pass | 0 | 通过 |

本次 JSON 的 `checks` 共 9 项，全部 `pass`，`failures=0`；`verify` 套件另记录 6 项检查（迁移版本、公共表 15、RLS 启用表 10、强制表 10、策略 15、无 RLS 租户表 0），全部通过。

其他业务表（`users`、`tenant_memberships`、`organizations`、`projects`、`project_memberships`、`roles`、`role_permissions`、`audit_events`、`file_objects`）的逐表行数在本次 JSON 中未记录，标记为"未记录"，不推断为一致。

> 说明：本次 JSON 的 `rls_policy_count=4` 是演练探针表的策略计数；生产 schema 实际为 8 张租户表各 1 条 `p_<table>_tenant_isolation`，加 `tenants`、成员自助、会话自助共 11 条策略，详见 [RLS_DESIGN](../security/RLS_DESIGN.md) 第 10 节。恢复库 verify 另记录 `rls_enabled_tables=10`、`rls_policies=15`，包含演练自建的探针表，不能直接当作生产表数量。

## 7. 验证项

| ID | 验证项 | 期望 | 实际 | 结果 | 证据路径 |
| --- | --- | --- | --- | --- | --- |
| V-01 | 备份文件可读 | 恢复流程可读取 | 备份成功并恢复到 `dr_restore` | 通过（恢复成功隐含） | `dr_drill-...json` |
| V-02 | 哈希一致 | `sha256sum -c` 成功 | 未单独执行 | 未执行 | — |
| V-03 | 加密可解 | age/GPG 解密成功 | 未执行加密路径 | 未执行 | — |
| V-04 | 迁移版本一致 | 源/恢复均为 `0007` | 均为 `0007_session_rotation` | 通过 | `dr_drill-...json` |
| V-05 | 关键表行数一致 | 差异为 0 | `tenants` 2/2、探针数据 2/2；其他表未记录 | 部分通过 | `dr_drill-...json` |
| V-06 | 无孤儿引用 | 查询结果为 0 | 未单独记录 | 未单独记录 | — |
| V-07 | RLS 策略计数 | 演练探针表 4 条 | 4 条 | 通过（仅探针表） | `dr_drill-...json` |
| V-08 | RLS FORCE | 探针表均为 true | true/true | 通过 | `dr_drill-...json` |
| V-09 | `app_runtime` 无 DELETE | 布尔为 false | 未在演练中检查 | 未执行 | — |
| V-10 | 审计触发器存在 | 触发器存在 | 未单独记录 | 未单独记录 | — |
| V-11 | 跨租户查询零行 | `count(*) = 0` | `cross_tenant_b_visible_as_a=0` | 通过 | `dr_drill-...json` |
| V-12 | 应用 readiness | HTTP 200 | 未在恢复库执行 | 未执行 | — |
| V-13 | 抽样登录 | 登录成功且租户正确 | 未执行 | 未执行 | — |
| V-14 | 文件抽样校验 | SHA-256 与元数据一致 | 未执行 | 未执行 | — |
| V-15 | RTO 实测 | 记录秒数 | `outage_and_recovery=3824 ms`；总演练 8523 ms | 通过 | `dr_drill-...json` |

## 8. 时间与容量

| 指标 | 实际 | 说明 |
| --- | --- | --- |
| 准备与 seed | 2658 ms | `setup_and_seed` |
| 备份 | 334 ms | `backup` |
| 故障与恢复 | 3824 ms | `outage_and_recovery` |
| 恢复 | 623 ms | `restore` |
| 验证 | 1079 ms | `verify` |
| 总耗时 | 8523 ms | `total` |
| 数据库大小 | 未记录 | `pg_database_size` 未采集 |
| 备份文件大小 | 未记录 | 未采集 |
| RTO 实测 | 约 3.824 s | 从模拟故障到恢复完成，不含人工审批 |
| RPO 实测 | 未记录 | 依赖备份时点 |

## 9. 未执行项与残余缺口

以下项目在本次演练中**未执行**，发布评审时必须单独确认：

| 编号 | 缺口 | 影响 | 关闭条件 | 责任 |
| --- | --- | --- | --- | --- |
| G-01 | age/GPG 加密备份路径未演练 | 加密文件的生成、解密、恢复未证明 | 生成密钥对，执行加密备份并解密恢复 | 运维/安全 |
| G-02 | `restore.sh --force` 覆盖已有库路径未演练 | 灾难场景下覆盖恢复能力未证明 | 在一次性环境执行 `--force` 并验证 | 运维 |
| G-03 | 备份哈希清单未记录 | 无法证明备份字节未损坏 | 备份后执行 `sha256sum` 并归档 | 运维 |
| G-04 | 恢复库上的应用 readiness/登录未执行 | 应用与恢复库联调未证明 | 以恢复库启动 API 并执行 `/readyz` 与登录 | 运维/后端 |
| G-05 | 文件字节与元数据 SHA-256 未抽样 | 文件恢复完整性未证明 | 恢复后抽样下载并比对 | 后端 |
| G-06 | 其他业务表逐表行数未记录 | 只能证明探针表与租户表 | 扩展 `count_rows` 并重跑 | 运维/数据库 |

正式演练未出现失败项；`failures=0`。上述缺口不等于演练失败，但在发布门禁中按"未验证"处理。

## 10. 结论

| 项 | 结论 |
| --- | --- |
| 演练是否执行 | 是（2026-12-12T15:55:46Z，最新一次；9 项检查通过） |
| 备份是否可用 | 是（未加密路径） |
| 恢复是否完整 | 是（关键租户数据与探针表抽样一致） |
| 隔离是否保持 | 是（跨租户探针 0 行，租户 A 自身 1 行） |
| 是否满足发布门禁 | 部分：演练项满足；CI、tag、P1 整改仍未满足 |
| v0.1.0 发布状态 | NOT READY |

## 11. 回填规则

1. 主控执行后，逐项填写"实际值""结果""证据路径""时间"。
2. 结果只允许：`通过`、`失败`、`阻塞`、`未执行`、`未记录`。填"通过"必须同时有证据路径与原始输出。
3. 失败项必须写原因、修复 commit、重跑结果；不得删行。
4. 证据文件命名：`dr-<YYYYMMDD>-<step>-<artifact>`，存放于发布证据目录并计算哈希。
5. 回填完成后更新[发布检查清单](../release/V010_RELEASE_CHECKLIST.md)对应项，仍不得由文档车道代签。
6. 若演练环境与生产差异大，必须在报告中注明，不能把开发机结果等同于生产可用性。

## 12. 签字

| 角色 | 姓名 | 日期 | 结论 |
| --- | --- | --- | --- |
| 执行人 | 主控（自动化脚本） | 2026-12-12 | 通过 |
| 复核人 | 待指派 | 未执行 | 待复核 |
| 发布负责人 | 待指派 | 未执行 | 未签署 |

## 更新记录

- 2026-12-12: 追加最新一次演练（2026-12-12T15:55:46Z，`total_ms=8523`，9 项检查通过，迁移版本 `0007_session_rotation`）；此前演练记录保留。
