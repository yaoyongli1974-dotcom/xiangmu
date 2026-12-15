# 更新日志 (CHANGELOG)

本文件记录建筑项目管理平台的重要变更。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本遵循语义化版本。

## [v0.4.1] — 2026-12-15 · 可靠性修复：状态机旁路、权限边界、ORM 漂移与并发完整性

针对 v0.4.0 施工与质量闭环的可靠性专项。**不新增业务模块，保持 API 兼容**；仅收紧非法路径与补齐数据库约束。

### 修复（P1）
- **任务完成旁路（P1-01）**：PATCH 进度到 100% 不再静默完成；与状态转换、审核通过共用同一完成校验（前置依赖全部完成 + 已确认施工记录，持 `construction.task.review` 者可豁免）。不满足返回 422 `task_completion_evidence_required`。
- **质量问题通用接口旁路（P1-02）**：质量类问题禁止通过 `POST /issues/{id}/transition` 直接关闭/解决，必须走指派→整改→复检→验收专用状态机（422 `quality_transition_forbidden`）；风险类问题保留 legacy 流程。
- **任务负责人租户边界（P1-03）**：负责人/复核人/执行人必须是当前租户有效成员且账号启用（422 `assignee_not_in_tenant` / `assignee_inactive`）；重新分配写审计。
- **ORM 与数据库漂移（P1-04）**：修正设备/点位/施工记录/问题的组合外键与 `uq_*_id_project_tenant` 声明，移除 0011 已删除的旧外键；数据库结构无需重复变更。
- **设备-点位绑定项目完整性（P1-05）**：迁移 `0012` 为 `equipment_point_bindings` 增加 `project_id` 并改为 `(equipment_id, project_id, tenant_id)` / `(point_id, project_id, tenant_id)` 组合外键，数据库层阻断同租户跨项目绑定。

### 修复（P2）
- **附件并发重复（P2-02）**：新增部分唯一索引 `uq_entity_attachments_active`（`deleted_at IS NULL`），重复/并发挂接返回稳定 409，不再产生重复 active 链接。
- **提交时间语义（P2-04）**：`submitted_at` 统一为“当前轮次提交时间”；施工记录退回时清空。历史由状态历史表保留。
- **复检轮次绑定（P2-05）**：验收关闭必须绑定当前 `current_reinspection_id` 且属于当前整改轮次，历史通过记录不可复用。
- **依赖图并发（P2-01）**：带依赖建任务使用项目级事务 advisory lock，检查与写入原子化（纵深防御）。
- **状态不变量（P2-06）**：新增施工记录/任务时间-状态 CHECK，并发布 `docs/architecture/DOMAIN_INVARIANTS.md` 统一登记强制层。
- **证据生命周期（P2-03）**：明确软删除/引用/物理回收边界，新增只读巡检脚本 `backend/scripts/scan_evidence_lifecycle.py`；物理 GC 延至 v0.5.0。

### 迁移
- 新增 `0012_v041_integrity_hardening`（down_revision `0011_v040_construction_quality`），含迁移前预检、回填与 downgrade；不改历史迁移。

### 测试
- 后端 239 通过（新增 16：复现/回归/升级演练）；tests/db 29；ruff + mypy --strict 干净；前端 32 通过；E2E 真实栈通过。

## [v0.4.0] — 2026-12-15 · 施工执行与质量管理业务闭环

首期面向弱电/智能化施工企业的执行层闭环：项目 → 系统/点位 → 施工任务 → 施工记录 → 质量检查 → 整改/复检 → 验收关闭，全过程可追溯。

### 新增业务能力
- **施工任务执行闭环**：任务新增 task_type/系统/点位关联、计划与实际时间、审核人、提交审核标记与乐观锁 `version`；新增「提交审核 / 审核通过 / 审核退回」接口（`POST /tasks/{id}/submit`、`/review/approve`、`/review/return`）；完成需有已确认施工记录依据（`task_completion_evidence_required`），取消必须提供原因；任务分页 `GET /projects/{id}/tasks/page`（状态/负责人/逾期筛选）。
- **施工记录工作流**：记录扩展记录编号（项目内唯一）、记录日期、施工位置、工程量与单位、人员/机具摘要、天气、备注；状态机扩展 draft→submitted→confirmed/rejected；新增 `POST /construction-records/{id}/submit|confirm|reject`；提交校验完整性（`record_incomplete`），确认/退回权限分离，自审拦截（`record_self_review_forbidden`）。
- **质量问题闭环**：质量问题新增问题类型（施工/安装/设备/资料/其他）、位置、发现时间、上报人、整改期限、验收结果、关联施工记录；新增整改责任人指派（`POST /issues/{id}/assign`）、开始整改（`/rectify/start`）、提交整改（`POST /issues/{id}/rectifications`，append-only 历史表 `issue_rectifications`）、复检（`POST /issues/{id}/reinspections`，append-only `issue_reinspections`，通过→accepted / 退回→rejected 继续整改）、验收关闭（`/accept`，须有通过复检+验收结果）、授权重新打开（`/reopen`，理由必填）。
- **施工证据管理**：新增 `entity_attachments` 表与 `/projects/{id}/attachments` 接口，将文件对象（文档中心上传）以证据类型（现场/整改前/整改后/复检照片、验收附件）挂接到任务/记录/质量问题/整改/复检对象；上传复用文档中心 MIME/大小校验，访问经租户与项目双重校验，删除留审计。
- **项目执行统计**：`GET /workbench/projects/{id}` 返回任务总量/待执行/进行中/待审核/已完成/逾期、待整改/待复检/已验收/已关闭/逾期整改、记录总数/已确认、最近记录与质量问题（全部真实数据库统计，按租户+项目过滤）。

### 状态机（详见 docs/reviews/v0.4.0/STATE_MACHINE.md）
- 质量问题：open→assigned→rectifying→submitted_for_reinspection→accepted→closed；rejected→rectifying；closed→open（授权）。
- 施工记录新增 draft/submitted/confirmed/rejected 工作流状态；任务保持 todo/in_progress/blocked/completed/cancelled 并叠加 submitted_at 审核标记。
- 所有状态变更 `SELECT ... FOR UPDATE` + `version` 乐观锁双保险；并发冲突返回稳定 `409`（`issue_status_conflict`/`task_already_submitted`/`*_version_conflict` 等）。

### 数据库与隔离
- 迁移 `0011_v040_construction_quality`（down_revision=0010）：3 张新表、既有 3 表扩展列、复合外键（system/point/task/记录/文件）、`record_code` 项目内唯一、状态 CHECK 扩展、9 个查询索引。
- 新表全部 FORCE RLS + 租户隔离策略 + tenant_id 不可变触发器；整改/复检历史表 append-only（app_runtime 仅 SELECT/INSERT）。
- 权限 44→53：新增 construction.task.review、construction.record.confirm、quality.issue.assign/rectify/reinspect/accept/reopen、evidence.read/manage；新增内置角色 `quality_inspector`（复检/验收/证据只读组合）。
- 迁移前检查：对既有数据只读扫描，`record_code` 安全回填（`CR-<id前12位>`）。

### 测试
- 后端 223 项通过（新增质量闭环 25 项、并发 2 项、隔离/约束 9 项、统计 1 项、附件 1 项、v0.3.1→v0.4.0 升级演练 1 项：先建 v0.3.1 数据再升级断言数据保留/默认回填/RLS/权限 53）。
- 前端 32 项通过：新增「施工执行」「质量闭环」标签页测试（统计渲染、创建、权限门控、409 冲突反馈）。
- ruff / mypy --strict / version-consistency 全绿。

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
