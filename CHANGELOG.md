# 更新日志 (CHANGELOG)

本文件记录建筑项目管理平台的重要变更。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本遵循语义化版本。

## [v0.3.1] — 2026-12-14 · 工程数据完整性与可靠性加固

专项技术改造：跨项目数据完整性、工程对象状态机、批量导入事务安全、审计追溯。**不新增业务模块，保持 API 兼容**（状态写入方式改经专用转换端点，见下）。

### 安全 / 数据完整性
- 修复同租户**跨项目**关联漏洞：设备/点位的 `system_id`、施工记录的 `point_id`/`equipment_id`/`task_id`
  在服务层强制同项目归属校验（`app/modules/equipment/integrity.py`），并由数据库复合外键 `(fk_id, project_id, tenant_id)`
  双重保证；跨租户引用仍由 RLS + 外键拒绝。
- 施工记录关联任务新增完整校验：任务必须存在、属当前租户、属当前项目、状态允许。
- 状态写入统一下沉到领域状态机，普通 PATCH 不再接受 `status`。

### 状态机
- 为 Equipment / Point / ConstructionRecord 建立显式转换矩阵与专用转换端点 `POST /.../{id}/transitions`。
- 转换在单事务内 `SELECT ... FOR UPDATE` 行锁执行，防并发非法迁移与丢失更新。
- 新增 `engineering_status_history` 状态历史表（与状态变更同事务、append-only、RLS 隔离）。
- 稳定错误：`illegal_transition`(422)、`status_noop`(409)。

### 批量导入
- 新增单批上限 `MAX_IMPORT_ROWS=1000`；批次内/库内重复检测、外键与项目归属校验、行级结构化诊断。
- 保持「全有或全无」原子性；并发重复导入由唯一约束兜底并转为稳定 409，不泄露 SQL/原始异常。
- 移除无界全量预加载（`limit=100000`），改为按唯一索引 `IN` 查询。

### 审计
- 更新操作记录 `changed_fields` 与变更前后实际值（仅变更字段），敏感字段脱敏。
- 状态转换、批量导入成功/失败均落审计（含 `batch_id`），与业务同事务提交。

### 迁移与工具
- 新增 Alembic 迁移 `0010_v031_integrity_hardening`（复合外键、状态 CHECK、状态历史表），提供 `downgrade`，迁移前只读扫描跨项目历史数据，发现即中止。
- 新增只读数据完整性扫描工具 `backend/scripts/scan_data_integrity.py`。

### 测试
- 新增后端测试 36 项（完整性 9 / 状态机 11 / 导入 8 / 审计 8）；后端全量 196 通过；前端 24 通过；迁移 fresh/upgrade、RLS 全绿。

## [v0.3.0] — 2026-12-13
- 工程数据底座：工程系统树、设备台账、点位、设备-点位绑定、施工记录。详见 `docs/RELEASE_NOTES_v0.3.0.md`。

## [v0.2.0] — 2026-12-12
- 施工企业核心业务闭环：组织/项目/任务/问题、状态机与历史、审计。详见 `docs/RELEASE_NOTES_v0.2.0.md`。

## [v0.1.0] — 2026-12-12
- 多租户基础平台：租户/组织/身份、RLS 隔离、RBAC、审计底座。
