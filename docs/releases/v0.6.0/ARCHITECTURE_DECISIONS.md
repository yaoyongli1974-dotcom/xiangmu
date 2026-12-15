# v0.6.0 架构决策记录（ARCHITECTURE_DECISIONS）

> 与 `docs/releases/v0.6.0/DOMAIN_DESIGN.md` 配套。仅记录本版本发生的、影响模块边界或数据所有权的决策。编号为 v0.6.0 版本内编号（全局 ADR 见 `docs/adr/ADR_LOG.md`）。

## ADR-001：复用既有对象，只补"调试测试 + 验收"两个缺口

- **背景**：任务书要求形成 `专业系统 → 设备点位 → WBS → 施工记录 → 工程量 → 调试测试 → 整改复测 → 验收 → 追溯` 的闭环，同时禁止重复建设平行模型。
- **决策**：设备（`Equipment`）、点位（`LocationPoint`）、绑定（`EquipmentPointBinding`）、施工记录（`ConstructionRecord`）、施工任务（`ProjectTask`）、WBS、工程量、问题整改与复测（`issues` 模块）**全部复用**；仅新增 `commissioning` 模块（`CommissioningTask`/`CommissioningItem`/`CommissioningHistory`/`Acceptance`）与 `project_issues` 的三个对象关联列。
- **后果**：无平行模型、无数据双写；新指标与既有工作台指标必须分口径展示。
- **备选**：为调试单独建设备/点位镜像表 —— 否决，制造双份真相与跨模块一致性风险。

## ADR-002：调试任务"至少一个对象"，验收"恰好一个对象"

- **背景**：真实调试既可能是系统级（整系统联调），也可能是点位级且同时标注所属系统；而验收必须指向一个明确的被验收对象。
- **决策**：`CommissioningTaskCreate` 校验 `system_id/point_id/equipment_id` **至少一个**（可组合）；`AcceptanceCreate` 与 DB CHECK `acceptances_exactly_one_object` 强制**恰好一个**。
- **后果**：点位调试可同时带系统，便于按系统聚合通过率；验收对象唯一，前置条件校验与签署责任明确。
- **备选**：两者都强制恰好一个 —— 否决，无法表达"点位 + 所属系统"的常见调试工单。

## ADR-003：复测 = 新建任务行，原结论永不覆盖

- **背景**：整改后的复测若直接改写原任务的 `result`，会破坏"原测试结果不得被后续复测覆盖"与追溯要求。
- **决策**：`create_retest` 复制检查项、继承 `issue_id`，生成新的 `CommissioningTask`（`status=planned`）；原任务行保持 `failed/fail`；`commissioning_history` 对运行时角色仅 `INSERT,SELECT`（迁移 0014 `REVOKE UPDATE, DELETE`）。
- **后果**：通过率统计可区分"首检"与"复测"；审计链完整。
- **备选**：在原任务上追加复测字段 —— 否决，同一行承载两次结论会使状态机与 CHECK 复杂化且易被覆盖。

## ADR-004：FAIL 必须在同一事务内关联质量问题

- **背景**：调试失败若允许"先失败、后补录问题"，会出现孤立失败或半提交状态。
- **决策**：任务级 `result='fail'` 时 `issue_id` 非空为 **DB CHECK**；API 层 422 `commissioning_failure_requires_issue`；问题可在同一事务内通过 `issues/service.py: insert_issue_row` 登记（该函数不自行 commit），任何一步失败整体回滚。
- **证据**：`tests/db/test_v060_constraints.py::test_failure_result_requires_issue`、`tests/integration/test_v060_integrity.py::test_failed_issue_link_rolls_back_the_whole_execution`。
- **备选**：仅在 API 层校验 —— 否决，绕过服务层的直接写入会破坏闭环。

## ADR-005：验收前置条件在提交与签署各校验一次，且提交人不得自签

- **背景**：任务完成或工程量已审核**不等于**工程验收通过；签署权若与提交权重合会失去复核意义。
- **决策**：`submit` 与 `decide` 各调用 `_blockers`（点位/设备状态、未关闭问题、未通过测试）；`submitter ≠ decider`，违者 422 `acceptance_self_review_forbidden`；已签署验收不可再提交/签署/编辑（409）。
- **后果**：验收是独立结论，不能被进度指标"顺带"通过。
- **备选**：只在提交时校验 —— 否决，签署前状态可能已变化（并发）。

## ADR-006：不引入工作流引擎与消息中间件

- **背景**：`docs/architecture/COMMISSIONING_AND_ACCEPTANCE.md`（草稿）规划了 `workflow` 服务与 Outbox + Celery。
- **决策**：v0.6.0 的调试/验收状态机在 `commissioning/service.py` 内以同步事务实现，动作端点唯一（无通用 PATCH status），历史与审计同事务写入。
- **理由**：任务书明确禁止无业务必要性的微服务/消息队列/工作流引擎；当前状态复杂度不足以证明其价值。
- **后果**：若未来出现跨系统异步审批，再以新 ADR 评估 Outbox，而非本版预置。

## ADR-007：五类履约指标独立输出，不提供总分

- **背景**：任务/工程量/施工记录/调试/验收的分母与语义各不相同，混算会产生误导性"总完成率"。
- **决策**：`GET /projects/{id}/compliance` 输出 `task_completion_rate`、`commissioning_test_pass_rate`、`issue_closure_rate`、`acceptance_pass_rate` 与各自计数（含 `construction_records_confirmed`），**无聚合字段**；前端分项展示，分母 0 显示 `—`。
- **后果**：与 v0.5.0 `workbench.project_summary` 并存，文档明确两者口径不通用（GAP-060-006）。

## ADR-008：本版不修改既有权限解析（受控绕过 GAP-060-001）

- **背景**：`load_permissions` 支持 `project_membership_id`，但没有任何调用点传入，导致 project-scope 内建角色（`quality_inspector` 等）权限不进入 `Principal.permissions`；且邀请端点拒绝 project-scope 角色。
- **决策**：v0.6.0 **不改动** `tenant_access`/`_load_principal` 的权限解析路径（改动会波及全部 64 个权限判定与 RLS 会话绑定，回归面过大）；闭环测试与前端权限门控使用 **tenant-scope 自定义角色**（真实授权路径）承载 inspector 语义，并在 `DOMAIN_GAP_ANALYSIS.md` 记录为 P1 受控项，目标 v0.7.0。
- **理由**：方向安全（宁可拒绝也不越权）；任务书要求"不得以重构为名破坏已有能力"。
- **风险**：运营侧若按内建角色分配预期操作会受阻 —— 已在发布报告中明示。

## ADR-009：位置模型与设备型号本版不扩

- **背景**：`LocationPoint` 位置为扁平字符串（GAP-060-003），`Equipment.model/brand/spec` 为自由文本、无型号主数据（GAP-060-002）。
- **决策**：本版不新增 `locations` 树或 `equipment_models` 表，避免扩大迁移与回归面；两者登记为 P2，v0.7.0 以独立 ADR 决定结构（树形位置 vs 结构化列）。
- **理由**：任务书 §4.5 要求"如现有模型不足，应通过 ADR 说明"，本记录即为该说明的立项依据。
