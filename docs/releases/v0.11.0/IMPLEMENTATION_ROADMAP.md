# 实施路线图（IMPLEMENTATION_ROADMAP）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 说明：本文件仅为 v0.11.0 实施阶段的**路线规划**；待负责人确认 `VERSION_SCOPE.md` 与 `REVIEW_REPORT.md` 后另立实施任务书，**本任务不编码**。

---

## 1. 阶段划分与依赖

```
Phase 0 修复与基线          (P0: F-1/F-4 口径与权限修正；测试基线)
   │
   ├──▶ Phase 1 指标服务统一 (指标计算单一来源；复用 quadrants/budget)
   │        │
   │        ├──▶ Phase 2 经营驾驶舱 API+前端 (P1-A)
   │        ├──▶ Phase 3 成本偏差/趋势 API+前端 (P1-B 偏差部分)
   │        └──▶ Phase 4 资金计划/账龄 API+前端 (P1-C)
   │
   ├──▶ Phase 5 迁移: 预警3表+权限seed (P1-B) ──▶ Phase 6 预警服务/扫描/API+前端 (P1-B)
   ├──▶ Phase 7 迁移: effective_at ──▶ Phase 8 统一变更影响 API+前端+P2#8前端 (P1-D)
   └──▶ Phase 9 WBS 成本进度 API+前端 (P1-E，可裁剪)
                │
                ▼
Phase 10 文档治理 + 发布门禁 (版本、RBAC、SCHEMA、API；全量测试/迁移/RLS/E2E)
```

依赖要点：
- 指标服务（Phase 1）是 P1-A/B/C/E 的共同前置。
- 预警表迁移（Phase 5）先于预警服务（Phase 6）。
- `effective_at` 迁移（Phase 7）先于变更影响（Phase 8）。
- P2#8 变更前端（Phase 8）依赖现有后端（已就绪）+ `effective_at`（可选）。
- 文档治理（Phase 10）在实施后同步；部分文档（README/RBAC）可在 Phase 0 先修。

---

## 2. 数据库迁移顺序（建议）

| 顺序 | Revision | 内容 | 前置 |
|---|---|---|---|
| 1 | `0021_v011_alert_tables` | 预警 3 表 + 约束/索引/RLS/触发器 + 规则 seed | — |
| 2 | `0022_v011_permissions` | 新增权限 3 项 + 角色映射（111→114） | — |
| 3 | `0023_v011_change_effective_at` | 三域 `effective_at` 列 + 回填 | — |

> 可合并；顺序只需保证各自可独立升级/回滚。**不得修改 0001–0020**。

---

## 3. API 实施顺序

1. 指标服务层（只读函数，不暴露 API 或同步暴露）：
   - 复用 `cost.quadrants.four_quadrants`、`budget.service.effective_budget_totals`；新增 `workbench/metrics.py`（或等价）做批量项目聚合（避免 N+1）+ 企业聚合。
2. P1-A API：`/workbench/enterprise/{overview,projects,cost-ranking,risk-ranking}`；`/projects/{id}/business/{overview,profit-forecast,cost-trend,cost-variance}`。
3. P1-B API：`/projects/{id}/business/alerts`（list/detail/assign/resolve）+ 评估任务（CLI/定时）+ 规则 seed。
4. P1-C API：`/projects/{id}/cash-planning/{overview,aging,forecast}`。
5. P1-D API：`/projects/{id}/business/change-impacts`（list/detail）+ 变更 `effective_at` 写入。
6. P1-E API：`/projects/{id}/business/wbs-costs`、`/{wbs_id}`（可裁剪）。
7. 修复 F-4：前端与旧后端权限一致；旧接口 deprecated 标注。

---

## 4. 前端实施顺序

1. 修 F-4 权限判定 + 现有 `ProjectBusinessWorkspace` 接入新 overview（替换 `getBusinessSummary` 调用路径，旧保留）。
2. `EnterpriseWorkbenchPage` 扩展（新指标卡 + 排行 + 风险）。
3. `ProjectBusinessWorkspace` 新增 tabs：成本偏差/趋势、成本预警、资金计划、WBS 成本、变更影响、预测；各 tab 组件 lazy。
4. P2#8：采购/分包/劳务变更操作入口（订单/合同/劳务页内抽屉或新区块）+ `api/v010.ts` 补函数。
5. 统一金额/空态/错误态/口径提示。

---

## 5. 测试顺序

1. 后端单测/集成：指标服务（口径断言：四区/偏差/EAC 公式，Decimal）、权限（cost.read vs business.read、accessible_project_ids 收敛）、企业/项目接口。
2. 预警：状态机流转（合法/非法 409）、去重（同 fingerprint 不重复）、升级/恢复/关闭、并发评估、RLS。
3. 资金预测：分桶/去重/口径标签（A 与 B 不重复计）。
4. 变更影响：四域聚合、effective_at、快照、只读预算对比。
5. WBS：递归聚合、未分配、归档 WBS、期间口径。
6. 迁移：fresh + upgrade（0001→最新）+ downgrade + RLS 运行时。
7. 前端：Vitest（各 tab + 权限门禁 + Decimal）。
8. 发布门禁：全量 pytest（含新增）、前端 build/test、版本脚本、Compose E2E（如环境具备）、文档一致性。

---

## 6. 发布门禁（v0.11.0）

- [ ] 基线 `origin/main` 干净、分支合规（feature branch，不直接 main）
- [ ] 数据库迁移 fresh/upgrade/downgrade 通过；RLS 运行时通过；`alembic heads` 单一
- [ ] 后端全量 pytest 通过（真实 PG17），新增测试覆盖
- [ ] 前端 `npm test` + `npm run build` 通过
- [ ] 版本一致性脚本通过（VERSION=0.11.0 等）
- [ ] 文档：README / RBAC_MATRIX(114) / DATABASE_SCHEMA / API_CONTRACTS / v0.11.0 设计文档一致性
- [ ] 性能：项目经营 P95 ≤ 500ms、企业汇总 P95 ≤ 1000ms（真实规模，含 100/500 项目、1 万成本明细场景）
- [ ] 不破坏 v0.10 既有测试与 E2E
- [ ] 负责人确认 VERSION_SCOPE 后另立实施任务书

---

## 7. 工作量预估（粗估，供排期）

| 领域 | 后端 | 前端 | 测试 | 迁移 |
|---|---|---|---|---|
| P0 修复（F-1/F-4） | 中 | 小 | 小 | 无 |
| P1-A 驾驶舱 | 中–大 | 中 | 中 | 无 |
| P1-B 偏差+预警 | 大（含扫描/状态机） | 中 | 大 | 1（3表） |
| P1-C 资金计划 | 中 | 中 | 中 | 无（或 1 选做） |
| P1-D 变更影响+前端补齐 | 中 | 中–大 | 中 | 1（effective_at） |
| P1-E WBS 联动（裁剪） | 中 | 中 | 中 | 无 |
| 文档治理 | 小 | — | — | — |

> 具体人日由实施任务书确认；如 P1-A~E 一次做满风险较高，按 `VERSION_SCOPE §3` 分期（P1-E 降级/延后）。
