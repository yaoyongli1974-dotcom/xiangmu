# v0.6.0 发布报告（RELEASE_REPORT）

生成时间：2026-12-16　|　执行者：OpenCode

## 1. 版本身份

| 项 | 值 |
| --- | --- |
| 目标版本 | 0.6.0 |
| 起始基线 | `4933ad99a9c987fa9adb9aa55b1a1b6cb7eb2cfa`（v0.5.0 发布提交） |
| 专项分支 | `feature/v0.6.0-professional-workflow` |
| PR #19 | 已合并（merge commit `3ad40d3`，2026-12-15T16:37:46Z） |
| PR #20（release notes） | 已合并（merge commit `c0f5870`，2026-12-15T16:43:33Z） |
| 最终 main SHA | `c0f5870796532284457961cc61fe77b69d6eb7bd` |
| Tag | `v0.6.0` → `c0f5870` |
| Release | https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.6.0 |
| 工作树 | clean（0 modified） |
| 数据库迁移 | `0014_v060_commissioning`（向前，对称 downgrade） |
| 权限总数 | 59 → 64（+5：`commissioning.read/manage/execute`、`acceptance.read/manage`） |

## 2. 交付范围

### 核心闭环（任务书 §一 最终成功标准）

专业系统定义 → 设备与点位管理 → WBS 任务关联 → 施工记录 → 工程量申报审核 → 调试测试 → 问题整改 → 复测通过 → 验收记录 → 业务追溯

**全部在 v0.6.0 中实现并有测试证据。**

### 新增能力

| 能力 | 实现 | 测试证据 |
| --- | --- | --- |
| 调试任务（含检查项、执行结果） | `commissioning` 模块 4 表 + 15 端点 | 2 项集成 + 10 项 DB 约束 + 11 项单元 |
| FAIL 同事务关联质量问题 | DB CHECK + 服务层 `_link_issue` | `test_v060_constraints.py::test_failure_result_requires_issue`、`test_v060_integrity.py` |
| 复测（原结论不覆盖） | `create_retest` 新建行 + append-only history | `test_v060_commissioning_loop.py`、`test_v060_constraints.py::test_history_append_only` |
| 分项验收（前置条件 + 自审限制） | `Acceptance` + `_blockers` + `submitter ≠ decider` | 2 项集成 + 10 项 DB 约束 |
| 履约汇总独立指标 | `GET /projects/{id}/compliance`（5 类指标，无总分） | `test_v060_commissioning_loop.py` 断言独立口径 |
| 专业履约前端 Tab | `ProjectCommissioningTab.tsx` + `api/commissioning.ts` | 6 项 vitest + E2E UI 冒烟 |
| 迁移 0014 | 4 新表 + RLS + 复合 FK + entity CHECK 放宽 + 权限 59→64 | 3 项升级演练 + 10 项约束测试 |
| 性能优化 | 履约汇总 N+1 修复（158→32 查询，p50 -80%） | `PERFORMANCE_REPORT.md` + `perf_raw.json` |

### 复用的 v0.5 能力（未重复建设）

- 设备 `Equipment`、点位 `LocationPoint`、绑定 `EquipmentPointBinding`
- 施工记录 `ConstructionRecord`、施工任务 `ProjectTask`
- WBS `WbsNode`、工程量 `QuantityItem`
- 问题整改复测 `issues` 模块（`IssueRectification`/`IssueReinspection`/`IssueStatusHistory`）
- 权限体系、RLS、审计、附件生命周期

## 3. 领域模型成果

### 实体关系（Mermaid）

```mermaid
erDiagram
    EngineeringSystem ||--o{ LocationPoint : has
    EngineeringSystem ||--o{ CommissioningTask : tests
    LocationPoint ||--o{ EquipmentPointBinding : binds
    Equipment ||--o{ EquipmentPointBinding : binds
    LocationPoint ||--o{ CommissioningTask : tests
    Equipment ||--o{ CommissioningTask : tests
    CommissioningTask ||--|{ CommissioningItem : contains
    CommissioningTask ||--o{ CommissioningHistory : records
    CommissioningTask }o--|| ProjectIssue : fail_links
    ProjectIssue ||--o{ IssueRectification : rectifies
    ProjectIssue ||--o{ IssueReinspection : reinspects
    LocationPoint ||--o{ Acceptance : accepts
    WbsNode ||--o{ ProjectTask : organizes
    ProjectTask ||--o{ ConstructionRecord : executes
    QuantityItem ||--o{ ProjectTask : measures
```

### 状态机（Mermaid）

```mermaid
stateDiagram-v2
    [*] --> planned: create
    planned --> executed: execute (pass)
    planned --> executed: execute (fail + issue)
    planned --> executed: execute (blocked)
    planned --> cancelled: cancel
    executed --> passed: all items pass
    executed --> failed: any item fail (issue required)
    executed --> blocked: cannot proceed
    failed --> [*]: retest creates NEW task
    passed --> [*]: terminal
    cancelled --> [*]: terminal
```

```mermaid
stateDiagram-v2
    [*] --> draft: create
    draft --> submitted: submit (preconditions checked)
    submitted --> accepted: decide (preconditions re-checked, submitter != decider)
    submitted --> rejected: decide (with reason)
    accepted --> [*]: terminal
    rejected --> [*]: terminal
```

## 4. 数据安全与一致性

| 控制点 | 实现 | 证据 |
| --- | --- | --- |
| RLS | 4 新表 ENABLE + FORCE RLS | `test_v060_constraints.py`、`test_rls_migrations.py` |
| 跨租户隔离 | 复合外键含 tenant_id，跨租户 FK 拒绝 | `test_v060_constraints.py::test_cross_tenant_reference_rejected` |
| 跨项目隔离 | 复合外键含 project_id，服务层 `_require_in_project` | `test_v060_integrity.py::test_cross_project_object_reference_rejected` |
| 状态机约束 | DB CHECK（status/result 一致性、fail 必须 issue、验收恰好一个对象） | `test_v060_constraints.py` 10 项 |
| 事务边界 | 执行 + 检查项 + issue 登记 + history + 审计同一事务 | `test_v060_integrity.py::test_issue_code_conflict_rolls_back` |
| 幂等 | 重复执行 409、重复签署 409 | `test_v060_integrity.py` |
| 并发控制 | version 乐观锁，并发 decide 单一赢家 | `test_v060_integrity.py::test_concurrent_decide_single_winner` |
| 历史记录 | `commissioning_history` append-only（REVOKE UPDATE/DELETE） | `test_v060_constraints.py::test_history_append_only` |
| 审计 | `record_audit` 同事务，metadata 仅含业务字段 | `test_audit_transaction.py`、grep 确认无敏感信息 |

## 5. 测试结果

| 套件 | 命令 | 结果 |
| --- | --- | --- |
| 后端全量 | `pytest -q tests`（真实 PG 17） | **297 passed in 64.52s**（基线 259 + 新增 38） |
| 前端 | `npm run lint / test / typecheck / build` | **0 err / 44 tests / 0 err / built** |
| E2E | `scripts/e2e/run.sh`（真实栈） | **16 passed (50.5s)**（基线 15 + 新增 1） |
| Ruff | `ruff check app tests` | **All checks passed** |
| mypy strict | `mypy app` | **no issues (106 files)** |
| 版本一致性 | `check_version_consistency.sh` | **PASS (0.6.0)** |
| npm audit | `npm audit --omit=dev` | **0 vulnerabilities** |
| semgrep | `--config p/python --severity ERROR` | **0 findings (106 files)** |
| CI PR #19 | 18 jobs | **All pass** |
| CI PR #20 | 18 jobs | **All pass** |

## 6. CI / PR / Tag / Release 证据

| 项 | 值 |
| --- | --- |
| PR #19 CI run | https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49591042561（18/18 pass） |
| PR #20 CI run | https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49592089071（18/18 pass） |
| Release workflow | 触发于 tag push，version-gate + CI + images + sbom 通过；**SBOM asset 上传因 GitHub token 权限失败**（`Resource not accessible by integration`，CI 基础设施问题，非代码问题；v0.5.0 同样存在） |
| Release | https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.6.0（notes 已发布，无 SBOM asset） |

## 7. 已知限制与延期项

| 编号 | 等级 | 内容 | 目标版本 |
| --- | --- | --- | --- |
| GAP-060-001 | P1（受控） | project-scope 内建角色权限不进入 principal（`load_permissions` 未传 `project_membership_id`）；方向为拒绝而非放行 | v0.7.0 |
| GAP-060-002 | P2 | 设备型号主数据缺失（`Equipment.model/brand/spec` 为自由文本） | v0.7.0 |
| GAP-060-003 | P2 | 位置模型扁平（`LocationPoint` 无楼栋/机房层级） | v0.7.0 |
| GAP-060-004 | P2 | 草稿文档 `COMMISSIONING_AND_ACCEPTANCE.md` 对象集大于实际交付（已在顶部登记对照） | 已受控 |
| GAP-060-006 | P2 | 双指标口径（workbench vs compliance）需纪律（已用独立字段隔离 + 文档明确） | 已受控 |
| R-060-01 | P1 | 项目级角色权限不生效（同 GAP-060-001） | v0.7.0 |
| R-060-04 | P2 | 双指标口径被混用（无总分输出 + 前端分项展示锁定） | 已受控 |
| CI SBOM | 基础设施 | Release workflow SBOM asset 上传因 token 权限失败（v0.5.0 同样存在） | 需仓库管理员调整 workflow permissions |

**P0 = 0。P1 = 1（GAP-060-001，受控，方向为拒绝而非放行）。**

## 8. 最终判定

### **CONDITIONAL PASS**

**理由：**

- 核心闭环全部实现并有真实测试证据（后端 297、前端 44、E2E 16、安全 57，全部通过）。
- P0 = 0，无阻断缺陷。
- P1 = 1（GAP-060-001 项目级角色权限），已受控（方向为拒绝而非放行），不构成本版新增风险面，目标 v0.7.0。
- CI 18 jobs 全部通过（PR #19 + PR #20）。
- Release 已创建，notes 已发布。
- **SBOM asset 上传因 CI 基础设施 token 权限失败**（v0.5.0 同样存在），不影响代码质量与安全，需仓库管理员调整 workflow permissions。

**本版本为正式发布**（v0.6.0 tag + GitHub Release），但 SBOM asset 附加上限于基础设施限制。
