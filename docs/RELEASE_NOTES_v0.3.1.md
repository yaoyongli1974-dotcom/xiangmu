# 发布说明 — v0.3.1（跨项目完整性 · 工程对象状态机 · 导入事务安全 · 审计追溯）

> 版本状态：**待发布（Pending Release）**。基线：v0.3.0（tag `v0.3.0`，main `ce487c2`）。
> 分支：`fix/v0.3.1-integrity-hardening`。迁移 head：`0010_v031_integrity_hardening`。
> 本文档以分支内真实实现、真实测试、真实迁移为据；CI/Tag/Release 证据须合并后补齐（见验收报告）。

## 一、版本定位

v0.3.1 是 **v0.3.0 能力的安全与可靠性加固版本**，不新增合同/采购/财务/进度计划/BI 等业务模块。
目标：消除同租户跨项目关联漏洞、建立可验证的工程对象状态机、保证批量导入事务原子性与并发安全、完善审计变更追溯。

## 二、核心修复与新增能力

1. **跨项目关联完整性（P0）**
   - 设备、点位引用工程系统时，服务层强制校验 `system.project_id == object.project_id`（同租户同项目）。
   - 施工记录引用任务时，强制校验 `task.project_id == record.project_id`、任务存在、租户一致。
   - 记忆点/设备/任务三者的项目归属一致性校验。
   - 数据库层由「仅租户复合外键」升级为「项目+租户复合外键」，DB 与服务层双层保证。
   - 禁止通过同租户跨项目 ID 构造非法关联；PATCH 与导入路径同样受校验。

2. **工程对象状态机（P0）**
   - Equipment / Point / ConstructionRecord 三个状态转换矩阵集中定义（`equipment/schemas.py`）。
   - 专用转换入口 `POST /equipment/{id}/transitions`、`/points/{id}/transitions`、`/construction-records/{id}/transitions`。
   - 普通 PATCH 不再接受 `status`，无法绕过状态机。
   - 并发安全：状态检查与更新在同一事务内并对目标行 `SELECT ... FOR UPDATE`，非法/并发冲突返回稳定错误。
   - 状态历史表 `engineering_status_history`（同事务写入，含租户隔离 RLS 与不可变触发器）。

3. **批量导入事务与并发安全（P1）**
   - 单次导入上限 `MAX_IMPORT_ROWS = 1000`，超限拒绝。
   - 全批原子提交：任何阻断性校验错误整批不落库。
   - 去除 `limit=100000` 全量预加载，改为按批次编码 `IN` 查询（索引驱动）。
   - 批内重复 / DB 已存在 / 无效关联外键 均返回结构化行级错误。
   - 捕获 `IntegrityError` 统一回滚并转为稳定业务错误（`*_import_conflict`），不泄露 SQL/堆栈。
   - 结果结构化：`imported / failed / rolled_back / batch_id / errors / error_details[{row,field,type,message}]`（向后兼容原 `{imported, errors}`）。

4. **审计追溯（P1）**
   - 更新操作记录 before/after 实际变更字段（`changed_fields`），无变更不写空值。
   - 敏感字段（密码/令牌/密钥/签名等）统一脱敏为 `***redacted***`。
   - 状态转换、批量导入（含批次 ID/行数/结果）纳入审计。
   - 审计与业务变更同事务；审计写失败则业务不得静默成功。
   - 审计表延续 append-only（REVOKE UPDATE/DELETE）。

## 三、数据库迁移

- `0010_v031_integrity_hardening`（down_revision `0009_v030_engineering_equipment`）：
  - 迁移前只读扫描，若存在跨项目关联则中止（打印清单，不自动改写）。
  - 新增 `(id, project_id, tenant_id)` 唯一键；将 system/point/equipment/task 引用外键升级为项目+租户复合外键（ON DELETE RESTRICT）。
  - 三表 status 增加 CHECK 约束。
  - 新建 `engineering_status_history`（RLS FORCE + 租户不可变 + 父对象一致性触发器 + 授权）。
  - 支持空库迁移、v0.3.0→v0.3.1 升级、降级恢复。

## 四、API 变化与兼容性

- **新增**：3 个 `/transitions` 端点（分别需 `equipment.manage` / `equipment.point.manage` / `construction.record.manage`）。
- **行为变更**：PATCH 更新不再接受 `status`；状态变更必须走 `/transitions`（前端已同步）。
- **兼容**：导入结果在原字段基础上新增 `failed/rolled_back/batch_id/error_details`，旧客户端不受影响。

## 五、测试与质量

- 后端：196 通过（新增 v0.3.1 共 36：integrity 9 / state_machine 11 / import 8 / audit 8）。
- ruff clean；mypy strict 82 文件 clean；迁移 fresh/upgrade/RLS 7 通过。
- 前端：vitest 24 通过；tsc + build clean。
- 数据完整性扫描工具 `backend/scripts/scan_data_integrity.py`（只读）零发现。

## 六、文档

新增 `docs/ENGINEERING_INTEGRITY_HARDENING_v0.3.1.md`；更新 `docs/DATABASE_SCHEMA.md`、`docs/AUDIT_POLICY.md`、`docs/ENGINEERING_DATA_FOUNDATION.md`；新增根 `CHANGELOG.md`。

## 七、后续

- 设备批量导入文件上传（当前 JSON 行导入）。
- WBS/甘特图、BuildOrder 正式集成、商业计费（顺延主题，未在本次引入）。
