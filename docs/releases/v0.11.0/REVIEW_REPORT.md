# 专项审查与开发准入报告（REVIEW_REPORT）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 版本：v0.11.0（规划）
> 审查日期：2026-12-19 ｜ 审查分支：`feature/v0.11.0-business-intelligence-plan`
> 基线：`origin/main` = `189d190b3583ae708dc091421c6c4effc24076bb`（v0.10.0 发布合并，无后续提交）
> 交付物目录：`docs/releases/v0.11.0/`（18 篇）
> 纪律：本轮**只做审查、架构裁决与路线规划**，未实施业务代码、未修改 main、未打 Tag/Release。

---

## 0. 最终结论

# CONDITIONAL PASS（有条件通过）

- 代码审查充分、业务边界清晰、架构方案完整、无 P0 阻断性缺陷。
- 但这**3 项有限待确认事项**须在进入对应开发阶段前关闭（见 §9 条件门）：
  1. `VERSION_SCOPE.md` 与 §3 最终范围（尤其 P1-E 是否裁剪、是否分期）由项目负责人确认。
  2. 关键口径裁定：EAC 方法（ADR-002）、计划进度来源（ADR-004）、新增权限最小集（ADR-005）。
  3. 经营驾驶舱口径修正（F-1）与前端权限一致（F-4）纳入 P0/P1-A 实施前置。

**在项目负责人确认 `VERSION_SCOPE.md` 与本报告、并关闭上述条件前，不进入 v0.11.0 业务功能编码。**

---

## 1. 最终交付物（必需 18 篇，均已生成于 `docs/releases/v0.11.0/`）

| # | 文件 | 主题 |
|---|---|---|
| 1 | `BASELINE_AUDIT.md` | main SHA / v0.10.0 Tag / 代码/测试/DB/前端真实状态 |
| 2 | `MODULE_IMPLEMENTATION_MATRIX.md` | 模块/文件/函数/Model/API/页面/测试/完整度/缺口 |
| 3 | `BUSINESS_CAPABILITY_MATRIX.md` | 六领域现状与差距 |
| 4 | `METRIC_DICTIONARY.md` | 指标定义/公式/来源/口径/权限/限制 |
| 5 | `COST_VARIANCE_AND_ALERT_DESIGN.md` | 偏差模型/预警规则/状态机/去重/处理/审计 |
| 6 | `CASH_PLANNING_DESIGN.md` | 账龄/付款计划/资金预测/30-60-90/压力 |
| 7 | `WBS_PROGRESS_COST_LINKAGE.md` | WBS/工程量/进度/成本/归集/历史兼容 |
| 8 | `CONTRACT_CHANGE_IMPACT_DESIGN.md` | 合同/采购/分包/劳务变更与影响 |
| 9 | `RBAC_IMPACT_ANALYSIS.md` | 权限目录/角色/范围/明细权限 |
| 10 | `DATABASE_CHANGE_PLAN.md` | 复用/新表/迁移/RLS/索引/数据迁移风险 |
| 11 | `API_DESIGN.md` | API 清单/参数/返回/权限/错误码/分页/筛选 |
| 12 | `FRONTEND_PAGE_PLAN.md` | 页面/路由/组件/数据来源/操作闭环 |
| 13 | `P2_DISPOSITION_MATRIX.md` | 历史 P2 现状/是否影响/处置 |
| 14 | `VERSION_SCOPE.md` | 最终建议范围/P0-P3/明确不做 |
| 15 | `IMPLEMENTATION_ROADMAP.md` | 开发阶段/依赖/迁移/API/前端/测试/门禁 |
| 16 | `RISK_REGISTER.md` | 技术/业务/数据/权限/性能/迁移风险与缓解 |
| 17 | `ADR_LOG.md` | 关键架构决策/备选/裁决/依据 |
| 18 | `REVIEW_REPORT.md` | 本文件 |

> 无与任务书重复的既有同名文档（`docs/releases/v0.11.0/` 原不存在），无机械重复创建。

---

## 2. 基线审查结论（引用 `BASELINE_AUDIT.md`）

- `origin/main` = `189d190b3583ae708dc091421c6c4effc24076bb`；`v0.10.0` Tag 指向同一提交；`git diff v0.10.0..origin/main` 为空；工作区干净。
- PR #37 MERGED；GitHub Release `v0.10.0` 存在；release 流水线 `50237645902` success；CI main `50237572954` success。
- 版本一致性脚本 PASS（0.10.0）；Alembic HEAD `0020_v010_business_tables`。
- **文档一致性缺陷**（记录，建议随 v0.11.0 治理，未擅自改业务代码）：
  - `README.md` 仍写 **v0.9.1**；
  - `docs/DATABASE_SCHEMA.md` 仍 **v0.2.0**（迁移至 0008）；
  - `docs/API_CONTRACTS.md` 仍 **v0.2.0**；
  - `docs/RBAC_MATRIX.md` 写 **77** 项权限（实际 **111**）；
  - `docs/architecture/MODULE_BOUNDARIES.md`、`docs/architecture/DOMAIN_MODEL.md` 仍为 BCP-STRATEGY-001 **草稿**。

---

## 3. 本轮实际验证证据（2026-12-19）

| 检查 | 命令 | 结果 |
|---|---|---|
| 版本一致性 | `bash scripts/check_version_consistency.sh` | PASS (0.10.0)，exit 0 |
| 后端全量（真实 PG17） | `pytest -q`（临时 PG 容器 `xm-pg-v011-review` 端口 55432，库 `xiangmu_test`，redis `:56379`） | **404 passed in 164.90s**，exit 0 |
| 前端单测 | `cd frontend && npm test` | **23 files / 93 tests passed**，exit 0 |
| 前端构建 | `cd frontend && npm run build` | ✓ built（chunk >500kB 警告），exit 0 |
| Compose E2E | `bash scripts/e2e/run.sh` | **本轮未执行**（历史：v0.10.0 发布时 Playwright 24 passed，属历史证据） |
| GitHub Actions | `gh run list` / `gh release view v0.10.0` | 历史：release `50237645902` success、CI main `50237572954` success、PR CI `50236891482` success、Security `50236891469` success |

> 注明：以上“历史”结果不是本轮重新执行；本轮仅本地执行了上表 1–4 项。

---

## 4. 本轮发现的问题（按严重度）

| ID | 严重度 | 问题 | 证据（代码定位） | 影响 | 处置 |
|---|---|---|---|---|---|
| F-1 | **高（口径）** | `/workbench/enterprise` 与 `/workbench/projects/{id}/business` 仅聚合 legacy `project_cost_records`，未接 v0.10 四区（`cost_commitments`/`cost_entries`/`accounts_payable`/`project_budgets`）；`registered_gross_margin` 用 legacy confirmed cost | `backend/app/modules/workbench/service.py:753-1146`（imports 仅 `ProjectCostRecord`） | 企业经营驾驶舱若直接扩展将展示错误“实际成本/毛利” | 列 **P0/P1-A 前置修复**（ADR-001） |
| F-2 | 中 | 采购/分包/劳务变更缺 `effective_at`（仅 `reviewed_at`） | `procurement/models.py:176-212`、`subcontract/models.py:107-143`、`labor/models.py:136-172` | 统一变更生效时间口径缺失 | P1-D 小迁移补列 + 回填 |
| F-3 | 中 | WBS/工程量/进度与成本未联动（仅分散字段与 `group_by='wbs'`） | `cost/quadrants.py:266-281`；`quantity/models.py`；`wbs/models.py` | 无法回答“进度滞后是否导致成本增加” | P1-E（可裁剪：只做 WBS 成本汇总，进度偏差延后） |
| F-4 | 中 | 前后端权限码不一致：`cost.read`/`workbench.read`/`business.read` 交叉；`ProjectBusinessWorkspace` 以 `business.read\|\|cost.read` 触发 `business-summary`（后端 `business.read`），仅 `cost.read` 用户 403 | `frontend/src/pages/ProjectBusinessWorkspace.tsx`；`workbench/cost_summary_router.py:16`；`viewer/member/quality_inspector` 无 `business.read` | 用户可见 403、入口不一致 | P1-A/RBAC 修复（ADR-005） |
| F-5 | 中 | 项目经营摘要双接口口径不一（`/workbench/projects/{id}/business` 用 `workbench.read`+legacy；`/projects/{id}/business-summary` 用 `business.read`+四区） | `workbench/router.py:111`、`cost_summary_router.py:16` | 口径分离、维护重复 | P1-A 收敛为 `/business/overview` 主接口，旧兼容 |
| F-6 | 中 | 无应付侧“付款计划”模型（`payment_plans` 是收入侧收款计划） | `contracts/models.py:165` | 资金预测“计划付款/预计付款”来源受限 | ADR-003：不建表，参数化预测 + basis 标注 |
| F-7 | 中 | 无统一变更影响分析模型/接口 | 四域 `*_changes` 分散 | P1-D 缺口 | 设计统一只读视图（查询时聚合） |
| 文档-1..5 | 低（文档） | README v0.9.1 / DATABASE_SCHEMA v0.2.0 / API_CONTRACTS v0.2.0 / RBAC_MATRIX 77≠111 / architecture 草稿 | 见 §2 | 文档与代码不一致 | 随 v0.11.0 治理（建议；本轮未改业务代码） |
| P2#6 | 低 | `payables.summary.applied_amount` 语义为“未付应付余额”，命名歧义 | `payables/service.py:676-706` | API 契约歧义 | 兼容新增字段 + 旧字段 deprecated |
| P2#8 | 中（前端） | 采购/分包/劳务变更、材料调整、劳务计量单后端已存在但前端缺 | `api/v010.ts` 无变更函数；`ProjectEnterprisePages.tsx` 无变更 UI | 业务闭环缺口 | P1-D 前端补齐（至少采购/分包/劳务变更） |

**无 P0 级安全/数据损坏缺陷**；F-1 是最高业务口径风险但可通过统一指标服务修复（不改原始数据）。RLS（v0.10 新表 ENABLE+FORCE）、幂等、锁顺序、自审禁止均已核实存在且有测试覆盖。

---

## 5. P0/P1/P2/P3 统计

| 分类 | 条目数（建议） | 内容 |
|---|---|---|
| **P0** | 2（+沿用基线纪律） | F-1 口径修复；F-4 权限一致修复（另：不得破坏 RLS/权限/幂等/既有 404 测试） |
| **P1** | 5 主线 | P1-A 经营驾驶舱；P1-B 成本偏差+预警；P1-C 资金计划+账龄；P1-D 变更影响+前端补齐（8a/b/c）+effective_at；P1-E WBS（可裁剪） |
| **P2** | ~6 | 8d 材料调整前端；8e 劳务计量单前端；applied_amount 进一步清理/重命名；部分批准付款申请（需业务评审）；趋势快照/预聚合；报表导出 |
| **P3（不做）** | 5 类 | 供应商评分/招投标/询价；多仓调拨/盘点/批次序列号/辅助单位；工资个税社保代发；银行直连/核算凭证/总账/发票核验；跨项目资金池/合并付款 |

---

## 6. 已实现能力清单（v0.10.0，真实可用）

- 项目/成员/权限、RLS、审计、幂等、锁顺序。
- WBS/工程量/进度确认、施工任务、工程系统、调试验收、质量整改。
- 合同（收入侧）/版本/变更/收款计划/收款/冲销；往来方主数据；预算版本/调整/审批。
- 采购需求/订单/变更/验收/退货；分包合同/变更/计量/结算；材料主数据/仓库/流水/入库/领用/退库/调整；劳务班组/合同/变更/工作量/计量/结算。
- 统一应付/付款申请/审批（禁自审）/支付登记（幂等）/冲销/账龄/往来汇总。
- **成本四区**（预算/承诺/实际/已支付）+ 成本对账（10 类）。
- 四区项目经营页（`ProjectBusinessWorkspace`）+ 企业经营工作台（但企业口径为旧数据 F-1）。

## 7. 部分实现能力清单

- 企业经营工作台（未接 v0.10 四区，F-1）。
- 项目经营摘要双接口并存（F-5）。
- 应付账龄（仅项目级、5 桶）。
- 变更后端完整但缺前端；WBS 成本汇总有数据但无联合接口/进度联动；前后端权限不一致（F-4）。

## 8. 缺失能力清单

企业/项目经营驾驶舱新接口、成本偏差/趋势、持久化预警（规则/实例/状态机/处理）、资金 30/60/90 预测与维度账龄、统一变更影响、WBS 成本进度联动、经营预测（EAC/毛利管理口径）。

---

## 9. 开发准入条件（CONDITIONAL PASS 关闭条件）

进入 v0.11.0 实施前需在**实施任务书**中确认/关闭：

1. **范围确认**：负责人审阅并确认 `VERSION_SCOPE.md`（v0.11.0 必做 P1-A/B/C/D + P0；P1-E 是否裁剪/延后；是否分期）。责任：项目负责人。关闭条件：书面确认。
2. **口径裁定**：EAC 默认承诺法（ADR-002）、计划进度来源（ADR-004）、新增权限最小集 3 项（ADR-005）、前端 tab 方案（ADR-006）——裁定结果写入实施任务书。
3. **F-1/F-4 作为第一批**：实施第一提交必须修复 `/workbench/enterprise` 口径接入四区 + 前端权限一致；测试锁定。
4. **文档治理**：README/RBAC_MATRIX(111→114)/DATABASE_SCHEMA/API_CONTRACTS 在实施阶段更新（可与代码同 PR 或独立 docs PR）。
5. **P2 处置**：`applied_amount` 兼容方案、部分批准业务评审列入实施任务书。

如上述不满足，则不进入开发。

---

## 10. 关键数字回答（任务书要求）

1. **最新 main SHA**：`189d190b3583ae708dc091421c6c4effc24076bb`（origin/main）。
2. **v0.10.0 Tag 指向 SHA**：`189d190b3583ae708dc091421c6c4effc24076bb`。
3. **当前工作区状态**：干净；审查在 `feature/v0.11.0-business-intelligence-plan`（自 origin/main）。
4. **当前测试与 CI**：本地后端 404 passed、前端 93 passed / 23 文件、前端 build 通过、版本脚本 PASS（本轮实测 2026-12-19）；Compose E2E 本轮未执行；GitHub Actions 历史成功（release 50237645902 / CI 50237572954 / PR CI 50236891482 / Security 50236891469）。
5. **P0/P1/P2/P3 统计**：P0=2，P1=5 主线，P2≈6，P3=5 类不做（见 §5）。
6. **已实现能力清单**：见 §6。
7. **部分实现能力清单**：见 §7。
8. **缺失能力清单**：见 §8。
9. **v0.11.0 最终建议范围**：`VERSION_SCOPE.md` —— P0 + P1-A/B/C/D 必做，P1-E 可裁剪/延后，P2 后续，P3 不做。
10. **数据库变更规模预估**：新增 1 个迁移组（建议 3 个 revision：0021 预警 3 表 + RLS/seed；0022 权限 3 项 seed；0023 三域 `effective_at` 列 + 回填）。新表 **3 张**、新列 **3 列**、权限 111→114。**不改 0001–0020**。
11. **后端工作量预估**：中–大（指标统一服务、经营 API、预警（扫描/状态机）、资金预测、变更影响、WBS、迁移）；见 `IMPLEMENTATION_ROADMAP §7`。
12. **前端工作量预估**：中（现有页面扩展 + 6 tabs + P2#8 变更入口 + 权限修复）；见 §7。
13. **测试工作量预估**：中–大（后端新测试 + 前端 Vitest + 迁移/RLS + 性能场景）。
14. **主要风险**：经营口径重复/漂移（T-1）；企业汇总性能（T-2，目标 P95 ≤1000ms）；预警并发/去重（T-4）；资金预测口径混加（B-2）；权限越权（P-1/P-3/P-4）；无应付付款计划（F-6/B-6）；进度数据可信度（B-4）。
15. **是否允许进入下一阶段开发**：**CONDITIONAL PASS —— 必须先关闭 §9 条件后，由负责人** 审阅本报告与 `VERSION_SCOPE.md`，再生成 v0.11.0 正式实施任务书；**本任务不得自行开始业务编码**。

---

## 11. 是否准入开发

**CONDITIONAL PASS**：核心方案成立，存在有限待确认事项（§9）。未关闭前**不进入** v0.11.0 业务功能开发。

**下一动作（等待项目负责人）**：
1. 审阅 `REVIEW_REPORT.md` 与 `VERSION_SCOPE.md`；
2. 确认范围/口径/权限/前端方案；
3. 生成 v0.11.0 正式实施任务书后启动实施。

本报告完成于开发准入门禁，未生成 v0.11.0 业务代码、未合并 main、未打 Tag、未创建 Release。
