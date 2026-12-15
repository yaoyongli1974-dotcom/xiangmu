# v0.6.0 领域差距与风险矩阵（DOMAIN_GAP_ANALYSIS）

> 生成时间：2026-12-15 | 基线：main `4933ad99a9c987fa9adb9aa55b1a1b6cb7eb2cfa`
> 方法：**先实查代码再下结论**。表中每个路径都由本版本实施过程真实读写过；状态词只使用 IMPLEMENTED / PARTIAL / PLANNED / MISSING / CONTRADICTORY / DUPLICATED。

## 一、模块映射表（任务2）

| 业务领域 | 文档设计 | DB 模型 | API | Service | 前端 | 测试 | 当前状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 工程系统 | `docs/architecture/SYSTEM_DEVICE_POINT_MODEL.md`（草稿）、`docs/architecture/DOMAIN_MODEL.md` | `backend/app/modules/engineering/models.py`（`EngineeringSystem` 树：code/name/category/path/sort_no/status/parent_id，软删除） | `backend/app/modules/engineering/router.py` | `engineering/service.py` | `frontend/src/pages/ProjectEngineeringTab.tsx`、`frontend/src/api/engineering.ts` | `tests/integration/test_v030_engineering.py`、`test_v031_integrity.py` | **IMPLEMENTED**（v0.3.0 起） |
| 设备模型/实例 | 同上 | `backend/app/modules/equipment/models.py` `Equipment`（`model`/`brand`/`spec` 为**自由文本**，无独立型号主数据表） | `equipment/router.py`（CRUD + transitions + bindings） | `equipment/service.py` | `frontend/src/api/equipment.ts`（列表/详情） | `tests/db/test_v020_constraints.py`、`tests/integration/test_v030_engineering.py` | **PARTIAL**：现场实例完整；**设备型号主数据缺失** → GAP-060-002 |
| 点位管理 | `docs/architecture/SYSTEM_DEVICE_POINT_MODEL.md` | `equipment/models.py` `LocationPoint`（floor/area/room/location 字符串，无楼栋/机房层级）、`EquipmentPointBinding`（`uq_ep_bindings_equip_point`） | `equipment/router.py`（points、bindings） | `equipment/service.py` | `frontend/src/api/equipment.ts` | `tests/db/test_v041_constraints.py`、`test_v031_state_machine.py` | **IMPLEMENTED**（结构化位置层级缺失 → GAP-060-003） |
| 施工任务 | `docs/architecture/LOW_VOLTAGE_LIFECYCLE.md`、`docs/product/FEATURE_CATALOG.md` | `backend/app/modules/tasks/models.py` `ProjectTask`（`wbs_node_id`/`system_id`/`point_id`）+ `docs/architecture/DATA_OWNERSHIP.md` | `tasks/router.py` | `tasks/service.py`（todo→in_progress→blocked→completed/cancelled + review_approve/review_return） | `frontend/src/pages/ProjectExecutionTab.tsx`（施工记录主页面）、`frontend/src/api/tasks.ts` | `tests/integration/test_task_flow.py`、`test_v040_records_tasks.py` | **IMPLEMENTED**（v0.4/v0.5） |
| 工程量 | `docs/product/FEATURE_CATALOG.md` | `backend/app/modules/quantity/models.py`（计划/批准/完成 `Numeric(18,4)`、progress 申报→确认） | `quantity/router.py` | `quantity/service.py` | `frontend/src/pages/ProjectWbsQuantityTab.tsx`、`frontend/src/api/quantity.ts` | `tests/integration/test_v050_project_execution.py`、`tests/db/test_v050_upgrade_drill.py` | **IMPLEMENTED**（v0.5.0） |
| 施工记录 | `docs/architecture/DOMAIN_MODEL.md` | `equipment/models.py` `ConstructionRecord`（draft/submitted/confirmed/rejected 状态机 + `EngineeringStatusHistory`） | `equipment/router.py` `/construction-records` | `equipment/service.py` | `frontend/src/pages/ProjectExecutionTab.tsx` | `tests/integration/test_v040_records_tasks.py`、`test_v040_quality_loop.py` | **IMPLEMENTED**（v0.3/v0.4） |
| 调试测试 | `docs/architecture/COMMISSIONING_AND_ACCEPTANCE.md`（**草稿，规划对象多于实现**） | **本版新增** `backend/app/modules/commissioning/models.py`：`CommissioningTask`/`CommissioningItem`/`CommissioningHistory` | **本版新增** `commissioning/router.py` | **本版新增** `commissioning/service.py` | **本版新增** `frontend/src/api/commissioning.ts`、`ProjectCommissioningTab.tsx` | `tests/integration/test_v060_commissioning_loop.py`、`test_v060_integrity.py`、`tests/db/test_v060_constraints.py`、`tests/unit/test_v060_state_machines.py` | **IMPLEMENTED**（最小可用闭环；与草稿差异见 §三） |
| 整改复测 | `docs/architecture/DOMAIN_INVARIANTS.md` | `backend/app/modules/issues/models.py` `ProjectIssue` + `IssueRectification`/`IssueReinspection`/`IssueStatusHistory`；**本版新增** `system_id`/`point_id`/`equipment_id` 三列 | `issues/router.py`（assign/rectify/rectifications/reinspections/accept） | `issues/service.py`（抽出 `insert_issue_row` 供同事务复用） | `frontend/src/pages/ProjectQualityTab.tsx`、`frontend/src/api/issues.ts` | `tests/integration/test_issue_flow.py`、`test_v040_quality_loop.py`、本版 loop/integrity 测试 | **IMPLEMENTED**（v0.4 起；本版补对象关联） |
| 验收 | `docs/architecture/COMMISSIONING_AND_ACCEPTANCE.md`（草稿含 Handover/Warranty 等更广范围） | **本版新增** `commissioning/models.py` `Acceptance`（恰好一个对象、乐观锁、状态时间戳 CHECK） | **本版新增** `/projects/{id}/acceptances`、`/acceptances/{id}/submit|decide` | **本版新增** `commissioning/service.py`（`_blockers` 前置条件 + 自审限制） | **本版新增** 同上 Tab | `tests/integration/test_v060_commissioning_loop.py`、`tests/db/test_v060_constraints.py` | **IMPLEMENTED**（分项/批次验收；竣工验收/移交不在本版 → §四） |
| 专业履约汇总（新增维度） | `docs/product/FEATURE_CATALOG.md`（工作台指标） | 无新表（实时聚合查询） | **本版新增** `GET /projects/{id}/compliance` | `commissioning/service.py: project_compliance` | **本版新增** Tab 内汇总卡片 | loop 测试断言各指标独立 | **IMPLEMENTED**（与 v0.5 工作台口径区分 → GAP-060-006） |

## 二、差距与风险清单

编号规则：`GAP-060-NNN`。严重等级：P0 阻断发布 / P1 必须本版关闭或明确受控 / P2 可延后 / P3 观察项。

### GAP-060-001（P1，已受控，v0.6.0 记录不改）项目级内建角色权限不进入权限判定

- **领域**：权限 / 审核权限可靠性
- **真实代码路径**：`backend/app/core/tenant_dependencies.py`（`_load_principal` → `load_permissions(session, membership.id)` 未传 `project_membership_id`）；`app/modules/tenancy/service.py`（角色目录含 `scope='project'` 的 `quality_inspector`/`project_manager`/`viewer`）；邀请端点拒绝 project-scope 角色（422 `Roles must have scope tenant`）
- **现状证据**：`load_permissions` 支持按 `project_membership_id` 追加权限，但**没有任何调用点传入该参数**；因此 project-scope 内建角色的权限不会出现在 `Principal.permissions` 中
- **业务影响**：以 `quality_inspector` 身份无法执行调试/验收签署；当前只有 tenant-scope 角色（owner/admin/自定义角色）真正生效
- **数据一致性影响**：无（不会造成越权写入，只会造成"应有权限缺失"）
- **安全影响**：**方向是安全的**（宁可拒绝），但会误导"已分配角色即可操作"的运营预期
- **修复方案**：在权限解析中按请求路径携带 project 上下文并合并 project-scope 角色权限（需同时覆盖所有 `tenant_access` 调用点与 RLS 会话变量）
- **是否纳入 v0.6.0**：**否** —— 属既有权限解析架构调整，会影响全部 59→64 权限的判定路径，回归面过大，强行修改违反"不得以重构为名破坏已有能力"
- **缓解（本版已做）**：闭环测试与前端均使用 **tenant-scope 自定义角色**（`tests/integration/test_v060_commissioning_loop.py: _second_human`、`test_v060_integrity.py: _user_with_permission`）走真实授权路径；文档明确该限制
- **延后原因 / 目标版本**：需独立 ADR + 全量权限回归 → **v0.7.0**

### GAP-060-002（P2）设备型号主数据缺失（型号/厂商为自由文本）

- **领域**：设备模型
- **真实代码路径**：`backend/app/modules/equipment/models.py` `Equipment.model`/`brand`/`spec`（`String(200)` 可空）
- **现状证据**：无 `equipment_models`/`manufacturers` 表；同型号设备无法共享规格与能力定义
- **业务影响**：型号口径靠人工填写，跨项目不可比；不影响施工履约闭环
- **数据一致性影响**：低（字符串不参与外键）
- **安全影响**：无
- **修复方案**：新增 `equipment_models`（厂商/型号/规格/适用系统/规格版本）主数据表 + `Equipment.model_id` 可空外键，存量数据回填策略
- **是否纳入 v0.6.0**：**否** —— 任务书 §10 明确本版不扩主数据范围；强行加入会扩大迁移与回归面
- **延后原因 / 目标版本**：需主数据治理方案 → **v0.7.0**

### GAP-060-003（P2）位置模型为扁平字符串，缺楼栋/机房层级

- **领域**：位置模型
- **真实代码路径**：`backend/app/modules/equipment/models.py` `LocationPoint.floor/area/room/location`
- **现状证据**：点位位置为 4 个自由文本字段，无 `building/floor/room` 树或外键；`engineering_systems` 有树（`path`），但位置没有对应结构
- **业务影响**：按楼栋/机房筛选点位只能 LIKE 匹配；多楼栋项目的调试与验收范围划分靠人工
- **数据一致性影响**：中（同一物理位置可能出现多种写法，统计口径漂移）
- **安全影响**：无
- **修复方案**：二选一并写 ADR —— (a) 通用树形 `locations` 表（复用 `path` 模式）；(b) 在 `location_points` 上加 `building` 结构化列 + 编码规范
- **是否纳入 v0.6.0**：**否** —— 属结构性改造，任务书 §4.5 要求"如现有模型不足，应通过 ADR 说明"，本版先记录
- **延后原因 / 目标版本**：ADR + 迁移评估 → **v0.7.0**

### GAP-060-004（P2）规划文档的对象模型大于实际交付，易被误读为"已落地"

- **领域**：文档一致性
- **真实代码路径**：`docs/architecture/COMMISSIONING_AND_ACCEPTANCE.md`（状态标注"草稿（待评审）"，含 `CommissioningPlan`/`TestScheme`/`TestCase`/`TestExecution`/`TestResult`/`CommissioningReport`/`HandoverList`/`Warranty`、`workflow` 服务、异步 Outbox + Celery）；实际实现见 `backend/app/modules/commissioning/`
- **现状证据**：本版实现为 `CommissioningTask + CommissioningItem + CommissioningHistory + Acceptance`，状态机在模块 service 内，无工作流引擎、无消息队列（符合任务书 §2 约束）
- **业务影响**：若不校准，评审者会把草稿当成交付范围
- **数据一致性影响**：无
- **安全影响**：无
- **修复方案**：在该草稿文档头部补"v0.6.0 实际交付范围"对照表，并在 `docs/releases/v0.6.0/DOMAIN_DESIGN.md` 给出最终模型
- **是否纳入 v0.6.0**：**是**（本版文档工作项）
- **延后原因 / 目标版本**：不延后

### GAP-060-005（P1，已关闭）调试 FAIL 与整改事项之间缺少强制关联

- **领域**：调试测试 → 整改闭环
- **真实代码路径**：`backend/app/modules/commissioning/models.py`（CHECK `commissioning_tasks_failure_requires_issue`）、`commissioning/service.py`（`_link_issue` 同事务登记）、`issues/service.py`（`insert_issue_row` 不提交、由调用方统一提交）
- **现状证据（修复前）**：v0.5.0 无调试任务概念；本版若无此约束，FAIL 会成为"孤立失败"
- **修复**：`result='fail'` 时 `issue_id` 非空为 DB 级 CHECK；API 层 422 `commissioning_failure_requires_issue`；同事务登记，失败即整体回滚
- **测试证据**：`tests/db/test_v060_constraints.py::test_failure_result_requires_issue`、`tests/integration/test_v060_integrity.py::test_failed_issue_link_rolls_back_the_whole_execution`
- **状态**：**已关闭**

### GAP-060-006（P2，已受控）履约指标与 v0.5 工作台指标口径可能被混用

- **领域**：指标口径 / 跨模块一致性
- **真实代码路径**：`backend/app/modules/workbench/service.py`（`workbench_summary`/`project_summary`：任务、问题、里程碑计数）、**本版新增** `commissioning/service.py: project_compliance`
- **现状证据**：两者都统计 task/issue，但**分母与状态集合不同**（工作台面向项目总体进度；compliance 面向专业履约闭环，且调试/验收指标为本版独有）
- **业务影响**：若前端把两处数字相加或平均，会得出无意义的"总完成率"
- **修复方案（本版已做）**：`ProjectComplianceOut` 把 5 类比率**作为独立字段**输出（`task_completion_rate`/`commissioning_test_pass_rate`/`issue_closure_rate`/`acceptance_pass_rate` + 计数），不提供任何聚合总分；前端卡片逐项展示，分母 0 显示 `—`（GAP-060-006 的前端约束由 `frontend/src/pages/ProjectCommissioningTab.tsx` 测试锁定）
- **是否纳入 v0.6.0**：**是**（本版口径隔离）
- **残留风险**：工作台与 compliance 的口径说明需写入文档 → 本版文档项

### GAP-060-007（P2，已关闭）验收可能被"任务完成/工程量已审核"自动放行

- **领域**：验收语义
- **真实代码路径**：`commissioning/service.py` `_blockers`（验收前置条件）+ `submit`/`decide` 双重校验
- **现状证据（修复前）**：v0.5.0 无验收概念，无前置条件
- **修复**：验收必须显式通过 `point_not_tested`/`points_not_tested`/`devices_not_installed`/`issues_open`/`tests_not_passed` 等前置校验；工程量审核状态与任务完成状态**不参与**验收放行
- **测试证据**：loop 测试 `test_acceptance_blocks_while_preconditions_unmet`
- **状态**：**已关闭**

### GAP-060-008（P1，已关闭）复测可能覆盖原始测试结论

- **领域**：历史追溯 / 状态机
- **真实代码路径**：`commissioning/service.py: create_retest`（**新建**任务行并复制检查项，原任务行与 `commissioning_history` 不被改写）；`commissioning_history` 运行时角色仅 `INSERT,SELECT`（迁移 0014 中 `REVOKE UPDATE, DELETE`）
- **测试证据**：loop 测试断言原任务 `status=failed`、`result=fail` 保持不变；`tests/db/test_v060_constraints.py::test_commissioning_history_is_append_only`；`tests/db/test_v060_upgrade_drill.py` 断言 grants = `[INSERT, SELECT]`
- **状态**：**已关闭**

### GAP-060-009（P1，已关闭）跨项目/跨租户对象引用仅靠 API 过滤

- **领域**：租户与项目隔离
- **真实代码路径**：迁移 `backend/alembic/versions/0014_v060_commissioning.py`（4 张新表复合外键 `(object_id, project_id, tenant_id)`、`ENABLE + FORCE RLS`、tenant-immutable 触发器）；`commissioning/service.py: _require_in_project`（服务端复合归属校验）
- **测试证据**：`tests/db/test_v060_constraints.py`（跨项目 FK 拒绝、跨租户不可见、跨租户 FK 拒绝）、`tests/db/test_v060_upgrade_drill.py::test_v060_upgrade_rejects_cross_project_issue_link`、integrity 测试 404/422 路径
- **状态**：**已关闭**

### GAP-060-010（P2，已受控）状态可被前端任意指定

- **领域**：状态机与事务
- **真实代码路径**：`commissioning/router.py`（仅 `execute`/`cancel`/`retest`/`submit`/`decide` 五个动作端点，无"PATCH status"）；`AcceptanceUpdate`/`CommissioningTaskUpdate` 不含 `status`/`result` 字段（与 `ConstructionRecordUpdate`、`PointUpdate` 同一约定）
- **测试证据**：integrity 测试非法状态跳转 409 `commissioning_invalid_transition`、重复执行 409、已签署验收锁定 409、乐观锁 409 `acceptance_version_conflict`、并发 decide 单一赢家
- **状态**：**已关闭**

## 三、文档与代码的偏差（必须记录，不得粉饰）

1. `docs/architecture/COMMISSIONING_AND_ACCEPTANCE.md`：草稿规划含调试计划/测试方案/用例/报告/移交/保修与 `workflow` 服务、Outbox + Celery；**实际 v0.6.0 交付为最小闭环**（任务 + 检查项 + 历史 + 验收），且**刻意不引入**工作流引擎与消息队列（任务书 §2.3/§10）。文档状态本就标注"草稿（待评审）"，本版在 `DOMAIN_DESIGN.md` 给出真实模型对照。
2. `docs/architecture/SYSTEM_DEVICE_POINT_MODEL.md` 与 `docs/DOMAIN_MODEL.md` 描述的"设备型号/批次"维度，代码中仅 `Equipment.model/brand/spec` 字符串 → GAP-060-002。
3. `docs/roadmap/VERSION_PLAN.md`、`docs/product/FEATURE_CATALOG.md` 中的版本主题需按本版实际交付校准（文档阶段执行）。
4. **未发现"文档声称已实现但代码缺失"的 CONTRADICTORY 项**：上述文档均为"草稿/规划"状态，未声称已落地。

## 四、明确不纳入 v0.6.0（对应任务书第十阶段）

合同/变更、预算成本结算回款、采购库存供应商、财务 ERP、SaaS 计费、S3 对象存储迁移、筑序 BuildOrder 资料引擎集成、竣工验收与政府报送、微服务拆分、技术栈替换、全平台重写。上述方向的规划仍保留在 `docs/roadmap/` 中，本版**不删除、也不冒充已交付**。

## 五、遗留风险（发布判定输入）

| 编号 | 等级 | 内容 | 是否阻止发布 |
| --- | --- | --- | --- |
| GAP-060-001 | P1 | project-scope 内建角色权限不生效（既有架构限制，本版受控绕过） | 否（受控，已在测试与文档中限定用法）；**须在 RELEASE_REPORT 明示** |
| GAP-060-002 | P2 | 设备型号主数据缺失 | 否 |
| GAP-060-003 | P2 | 位置层级扁平 | 否 |
| GAP-060-006 | P2 | 双指标体系并存，需持续口径纪律 | 否 |
| GAP-060-004 | P2 | 草稿规划文档与交付范围差异 | 否（本版文档校准） |

> P0：**0 项**。
