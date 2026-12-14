# v0.4.0 发布验收报告

> 结论：**CONDITIONAL PASS**（无 P0；下列遗留项均为可控、不阻断上线事项，逐项列明）
> 日期：2026-12-15 ｜ 分支：feature/v0.4.0-construction-quality-loop

## 1. 基线与最终 SHA

| 项 | 值 |
| -- | -- |
| 基线版本 | v0.3.1（tag `v0.3.1` → commit `a799ff1`） |
| 基线审查 HEAD | `a112e7d`（origin/main，PR #10） |
| 分支 | feature/v0.4.0-construction-quality-loop |
| 最终提交 SHA | `8b6c51f`（main HEAD，含验收报告回填前的发布说明 PR #12） |
| 业务闭环最终提交 | `81cebff`（fix(v0.4.0): task submit/review flow，PR #11 尾提交） |
| PR | [#11](https://github.com/yaoyongli1974-dotcom/xiangmu/pull/11)（已合并，merge `2fc6ac4`）；[#12](https://github.com/yaoyongli1974-dotcom/xiangmu/pull/12)（发布说明，merge `8b6c51f`） |
| Tag / Release | [v0.4.0](https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.4.0)（tag 指向 main `8b6c51f`，含发布说明） |

## 2. P0 关闭情况

| 编号 | 描述 | 状态 | 证据 |
| ---- | ---- | ---- | ---- |
| — | 本版本未引入 P0 | — | 后端 223 测试全绿；无未验证生产库变更 |

## 3. P1 / 遗留事项（CONDITIONAL PASS 依据）

| 编号 | 描述 | 风险 | 责任 | 期限 |
| ---- | ---- | ---- | ---- | ---- |
| L1 | e2e 仅改造既有核心闭环用例走 v0.4 提交审核流程（14/14 通过），未新增独立 v0.4 全场景 e2e（前端以 vitest 组件测试覆盖新标签页） | 低 | 前端 | v0.4.1 |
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

## 9. CI / PR / Tag / Release 证据（已补录）

- **PR #11**（业务闭环）：18/18 检查通过 — CI run [49350548366](https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49350548366)；合并 merge commit `2fc6ac4`（2026-12-14T17:46:04Z）。
- **PR #12**（发布说明）：18/18 检查通过 — CI run [49353179226](https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49353179226)；合并 merge commit `8b6c51f`。
- **main 合并后 CI**：run [49351808759](https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49351808759)（success，`2fc6ac4`）；run [49354078081](https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49354078081)（success，`8b6c51f`）。
- **Release 工作流**：run [49354189254](https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/49354189254)（success）— 版本门禁、镜像（GHCR api/web）、SBOM、GitHub Release 均完成。首次 run 49351943904 失败于「缺少 docs/RELEASE_NOTES_v0.4.0.md」门禁，经 PR #12 补齐后重打 tag 通过。
- **Tag**：`v0.4.0` → main `8b6c51f`（annotated）。
- **Release**：https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.4.0（含完整发布说明）。
- **e2e**：CI e2e-playwright 通过；本地完整栈 `scripts/e2e/run.sh` 14/14（log /tmp/opencode/e2e-run6.log，2026-12-15）。
- **升级演练**：tests/db/test_v040_upgrade_drill.py（v0.3.1 `0010` 种子数据 → `0011`，存量保留、回填与 RLS 断言）通过，纳入 test-migrations CI 项。
