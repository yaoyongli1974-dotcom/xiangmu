# v0.4.0 发布验收报告

> 结论：**CONDITIONAL PASS**（无 P0；下列遗留项均为可控、不阻断上线事项，逐项列明）
> 日期：2026-12-15 ｜ 分支：feature/v0.4.0-construction-quality-loop

## 1. 基线与最终 SHA

| 项 | 值 |
| -- | -- |
| 基线版本 | v0.3.1（tag `v0.3.1` → commit `a799ff1`） |
| 基线审查 HEAD | `a112e7d`（origin/main，PR #10） |
| 分支 | feature/v0.4.0-construction-quality-loop |
| 最终提交 SHA | 见 §9（CI 补录后回填） |
| PR | 见 §9 |
| Tag / Release | v0.4.0（合并后创建） |

## 2. P0 关闭情况

| 编号 | 描述 | 状态 | 证据 |
| ---- | ---- | ---- | ---- |
| — | 本版本未引入 P0 | — | 后端 223 测试全绿；无未验证生产库变更 |

## 3. P1 / 遗留事项（CONDITIONAL PASS 依据）

| 编号 | 描述 | 风险 | 责任 | 期限 |
| ---- | ---- | ---- | ---- | ---- |
| L1 | Playwright e2e 未新增 v0.4 场景（现有 e2e 保持通过；前端以 vitest 组件测试覆盖新标签页） | 低 | 前端 | v0.4.1 |
| L2 | 任务「提交审核」标记用 submitted_at 字段而非独立状态，外部系统读取任务状态时需结合 submitted_at 判断待审核 | 低 | 后端 | v0.5 文档化 |
| L3 | 附件为软删除+审计，不做物理删除；存储空间增长需运维巡检 | 低 | 运维 | 例行 |

## 4. 修改文件清单

- 后端：`app/modules/{tasks,issues,equipment,attachments}/`（schemas/service/router/models）、`app/modules/tenancy/catalog.py`（9 权限+quality_inspector）、`app/main.py`（路由+版本 0.4.0）、迁移 `alembic/versions/0011_v040_construction_quality.py`。
- 前端：`src/pages/ProjectExecutionTab.tsx`、`ProjectQualityTab.tsx`（新增）、`EvidencePanel.tsx`（新增）、`ProjectDetailPage.tsx`、`src/api/*`（tasks/issues/equipment/attachments/documents/workbench/types）、`src/utils/format.ts`。
- 测试：后端 9 个新测试文件 + 既有 6 个测试文件更新；前端 2 个新测试文件。
- 文档：本报告、CHANGELOG、README、DATABASE_SCHEMA、API_CONTRACTS、RBAC_MATRIX、MIGRATION_PLAN、docs/reviews/v0.4.0/*（基线审查/领域映射/实施计划/状态机）、docs/testing/V040_TEST_REPORT.md。

## 5. 数据库与迁移

- 迁移 0011（详见 docs/MIGRATION_PLAN.md §六）：3 新表（FORCE RLS）、3 表扩展、复合外键、唯一键、9 索引、权限种子。
- 验证：空库直迁、升级/降级往返、v0.3.1 数据升级演练（数据保留/默认回填/RLS/权限 53）。

## 6. 隔离 / 并发 / 安全

- RLS+FORCE：3 张新表与既有表一致；跨租户全部 404，跨项目复合外键拒绝（测试覆盖）。
- 并发：行锁+乐观锁；并发复检/提交仅一方成功，另一方稳定 409（`issue_status_conflict`/`task_already_submitted`）。
- 审计：状态变更/证据/整改/复检与业务同事务；审计失败回滚业务。
- 安全扫描（gitleaks/trivy）与 Docker 构建由 CI 执行（见 §9）。

## 7. 产品验收对照

任务书§十九产品验收项逐条落地：任务创建/分配/执行/提交/审核 ✓；记录提交/确认 ✓；问题登记/指派/整改/复检（不通过重整改）/验收关闭 ✓；全过程历史时间线 ✓；证据安全挂接 ✓；项目统计真实数据 ✓；前后端+数据库闭环 ✓。

## 8. 性能

- 分页/筛选全部服务端化；新增 9 个索引覆盖任务/记录/问题高频查询；统计为聚合计数单查询。
- 规模基线验证纳入 CI 常规回归；更大数据量压测列入 v0.4.1（与 L1 同批）。

## 9. CI / PR / Tag / Release 证据（合并后补录）

- CI 运行：待补
- PR：待补
- Tag：待补
- Release：待补
