# 发布说明 — v0.4.0（施工执行与质量管理业务闭环）

> 版本状态：**已发布（Released）**。基线：v0.3.1（tag `v0.3.1`，合并点 `a112e7d`）。
> 分支：`feature/v0.4.0-construction-quality-loop`（PR #11，merge commit `2fc6ac4`）。
> 迁移 head：`0011_v040_construction_quality`。发布 Tag：`v0.4.0`（指向 `2fc6ac4`）。

## 一、版本定位

v0.4.0 在 v0.3.1 数据完整性加固基线上，交付施工企业核心业务闭环：

**项目 → 系统/点位 → 施工任务 → 施工记录 → 质量检查 → 合格验收 / 不合格整改 → 复检 → 闭环归档**

不引入合同、采购、财务、进度网络计划、BIM 集成等范围外模块（边界见任务书与 `docs/reviews/v0.4.0/IMPLEMENTATION_PLAN.md`）。

## 二、核心能力

1. **施工任务（ConstructionTask 扩展）**
   - 新增任务类型、系统/点位关联（项目级复合外键）、审核人、计划/实际起止时间、提交标记、乐观锁版本号。
   - 执行闭环：`todo → in_progress → 提交审核（submitted_at）→ 审核通过（completed）/ 退回（in_progress）`。
   - 完成（或提交审核）必须具备已确认施工记录作为完成依据，错误码 `task_completion_evidence_required`；持有 `construction.task.review` 权限者可豁免依据并自审（留审计）。
   - 状态变更行锁 + 版本号：并发冲突返回 409 `task_version_conflict`；重复提交 409 `task_already_submitted`；普通 PATCH 不可改状态。

2. **施工记录（ConstructionRecord 扩展）**
   - 新增记录编号（项目内唯一 `uq_construction_records_proj_record_code`，存量回填 `CR-<id前12位>`）、记录日期、施工部位、工程量与单位、人员/机具摘要、天气、备注。
   - 工作流：`draft → submitted → confirmed / rejected → (重提或取消)`；兼容 v0.3.0 记录态（recorded/in_progress/completed/cancelled）。
   - 提交校验编号/日期/内容（`record_incomplete`）；确认人不得为提交人（除非持 `construction.task.review`）；退回原因必填；提交后编辑受限（`record_not_editable`）。

3. **质量问题闭环（ProjectIssue 扩展 + 新表）**
   - 质量状态机：`open → assigned → rectifying → submitted_for_reinspection → accepted → closed`；复检退回 `rejected → rectifying`；授权重开 `closed → open`。
   - 登记支持问题类型（施工/安装/设备/资料/其他）、严重程度、位置、发现时间、整改期限、来源任务与施工记录。
   - 整改与复检历史落 `issue_rectifications` / `issue_reinspections`（append-only，seq 递增，不覆盖历史字段）。
   - 规则：整改必须有责任人；复检人不得为整改责任人（持 `quality.issue.accept` 者除外，留审计）；复检退回必须记录原因；验收关闭必须有通过复检与验收结论（`acceptance_evidence_required`）；重开必须 `quality.issue.reopen` 权限并留原因审计；已关闭问题不可修改（`issue_closed_immutable`）。
   - 旧版 issue/risk 简单状态机保持兼容（kind=risk 不受质量闭环影响）。

4. **施工证据（新表 entity_attachments）**
   - 业务对象级附件：施工任务 / 施工记录 / 质量问题 / 整改记录 / 复检记录；证据类型：现场照片、整改前后照片、复检照片、验收附件等。
   - 复用文件服务（MIME 白名单、大小限制、服务端键名、路径穿越防护）；附件与对象/项目/租户一致性由复合外键 + RLS 双重保证；跨项目文件引用 422 `file_project_mismatch`；重复挂接 409 `attachment_exists`；软删除留审计。

5. **项目施工工作台（真实统计）**
   - `GET /workbench/projects/{id}`：任务总量/待执行/进行中/待审核/已完成/取消/逾期，问题待整改/待复检/已通过/已关闭/逾期整改，记录总数/已确认，最近记录与问题。
   - 全部来自数据库实数，按租户与项目过滤；跨租户 404。

6. **前端业务闭环**
   - 项目详情新增「施工执行」「质量闭环」标签页（权限门控）：统计卡片、分页筛选列表、创建/编辑/提交/确认/退回、指派/整改/复检/验收/重开、闭环时间线、证据上传面板。
   - 状态操作走专用端点而非 PATCH 状态字段；409/422 冲突与校验错误明示；防重复提交；真实服务端结果刷新。

## 三、数据库迁移

- `0011_v040_construction_quality`（down_revision `0010_v031_integrity_hardening`）：
  - 新表 `issue_rectifications`、`issue_reinspections`（append-only：app_runtime 仅 SELECT/INSERT）、`entity_attachments`（CRUD），全部 RLS + FORCE + 租户隔离策略 + tenant_id 不可变触发器 + 角色授权。
  - `project_tasks` / `construction_records` / `project_issues` 列扩展、复合外键升级（项目+租户）、状态 CHECK 扩展、记录编号唯一约束与存量回填。
  - 9 个新权限码（44→53）写入 `permissions` 并授予既有内置角色；为所有租户创建 `quality_inspector` 内置角色（复检/验收/证据读 + 基础读权限）。
  - 9 个查询索引（任务状态/负责人/到期、记录状态/任务/日期、问题状态/负责人/整改期限、附件实体）。
  - 迁移前置检查列存在性守卫，空库与 v0.3.1 升级均通过；提供 downgrade。

## 四、权限新增

| 权限码 | 说明 |
| ---- | ---- |
| construction.task.review | 施工任务审核（通过/退回/豁免完成依据/自审） |
| construction.record.confirm | 施工记录确认/退回 |
| quality.issue.assign | 指派整改责任人 |
| quality.issue.rectify | 开始/提交整改 |
| quality.issue.reinspect | 质量复检 |
| quality.issue.accept | 质量验收关闭 |
| quality.issue.reopen | 重新打开已关闭质量问题 |
| evidence.read / evidence.manage | 施工证据查看 / 管理 |

## 五、质量与测试

- 后端 223 tests（含状态机、逾期、质量闭环、记录与任务工作流、统计、附件、并发 409、约束、v0.3.1→v0.4.0 升级演练）；ruff + mypy --strict 全绿。
- 前端 32 vitest（含执行/质量两个新标签页与只读门控）+ typecheck + lint 全绿。
- E2E Playwright 14/14（真实栈：nginx + FastAPI + PostgreSQL 17 + Redis），核心闭环用例覆盖「登记→指派→整改→复检退回→重新整改→复检通过→验收关闭→重开→归档→审计」。
- 迁移 fresh/upgrade、RLS/FORCE RLS、多租户隔离、并发竞争（[201,409]/[200,409]）测试全绿。
- CI：PR #11 全部 18 项检查通过（run 49350548366）；main 合并后 CI 通过（run 49351808759）；Release 工作流（run 49351943904）发布镜像与 SBOM。

详细验收结论见 `docs/release/V040_ACCEPTANCE_REPORT.md`（CONDITIONAL PASS，遗留项均为非阻断）。
