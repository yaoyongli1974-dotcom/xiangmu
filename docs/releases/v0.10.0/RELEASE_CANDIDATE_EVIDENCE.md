# v0.10.0 Release Candidate 证据汇总

## 1. Git 基线
```text
分支            feature/v0.10.0-enterprise-cost
最终发布基线     2b163034ba21151dce70d96efb487b5a0f08bc67
远程分支 SHA      2b163034ba21151dce70d96efb487b5a0f08bc67
origin/main      b833dff2e2ece322b1c911f14d4f1c64899c09ad（未修改）
阶段0/1提交      2388b77
阶段2提交        05003de
E2E/修复提交     372cb79, 7e1100a, 19f609b, 92f1bc8
工作区            干净（git status --short 无输出）
Tag / Release     未创建（无 v0.10.0 tag）
```
提交历史：
```text
92f1bc8 test(v0.10.0): independent SQL cost reconciliation check script
19f609b fix(web): default same-origin API base in production build; test: add v0.10.0 real-stack page smoke E2E
7e1100a ci: run CI on feature/v0.* branch pushes and allow manual dispatch
372cb79 test(v0.10.0): compose real-stack Playwright coverage for cost four-quadrant loops
05003de feat(v0.10.0): enterprise cost four-quadrant loops, backend domains, migrations, frontend pages, tests and release docs
2388b77 fix(contracts): unify lock order; docs: v0.10.0 phase 0/1 audit and architecture
```

## 2. 版本一致性
`bash scripts/check_version_consistency.sh` → PASS (0.10.0)：VERSION / backend/pyproject.toml / frontend/package.json 一致；无 Tag。

## 3. Compose 真实栈 E2E
- `bash scripts/e2e/run.sh v010-cost-loops.spec.ts` → 2 passed
- `bash scripts/e2e/run.sh`（全量）→ **24 passed (1.3m)**
- 容器健康（实测）：web/api/postgres/redis 均 healthy；`/healthz` ok；`/readyz` ready(db ok, redis ok)；`/api/v1/version` 0.10.0
- 迁移 head：`0020_v010_business_tables`（113 public 表）
- 容器重启后数据仍在（`persist-test-1@example.com` count=1）；结束后 `down -v` 清理

## 4. 后端/前端验证
- 后端全量（本地真实 PG17+Redis）：`404 passed in 143.60s`（包含既有 384 + 新增 20）
- 前端：`npx tsc --noEmit` 0；`npx eslint` 0；`vitest` 23 文件 93 passed；`npm run build` 成功
- Ruff：All checks passed；Mypy：157 files OK
- 远程 CI #50210769389：13/13 success（https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/50210769389）（https://github.com/yaoyongli1974-dotcom/xiangmu/actions/runs/50205306669）

## 5. 独立 SQL 成本对账（direct PostgreSQL）
运行 `backend/.venv/bin/python scripts/v010_reconciliation_check.py`（直接查询 PostgreSQL，输出每项目一行；exit 0 表示无异常）：
```
code | budget | commitment | actual | paid | unpaid | stock | open_commitment | settled_unpaid | anomalies
P-PROC | 120000.00 | 100000.00 | 25000.00 | 20000.00 | 50000.00 | 45000.00 | 30000.00 | 0 | 0
```
（项目 P-PROC 为 flows 测试场景 A 冲销后状态：预算 120,000、承诺 100,000、实际 25,000、净已付 20,000、未付 50,000、库存价值 45,000（700-300+50=450 单位×100）、未履约承诺 30,000、异常 0。P-ISO/其它项目为 0 行无异常。）

## 6. RLS / RBAC / 并发复核
- RLS 运行时（app_runtime 非超级/非 owner/无 BYPASSRLS）：`tests/security/test_v010_rls_runtime_evidence.py` 4 passed；CI `test-security-rls` success。
- RBAC：`test_v010_rbac.py` 2 passed；跨项目 403/404；payables.pay 与 manage 分离；business.read 不含明细；
- 并发：`test_v010_concurrency.py` 3 passed + `test_v010_lock_order.py` 2 passed（并发领用/验收/支付/合同付款计划收款）；无死锁；40P01/40001 新事务重试测试通过。

## 7. P0 / P1 清单
### P0（全部通过）
| 项 | 结果 |
| --- | --- |
| Compose 真实栈启动 | PASS（4 容器 healthy，脚本退出 0） |
| 浏览器 E2E 核心闭环 | PASS（v010-cost-loops 2 + 全量 24 passed） |
| 数据库迁移成功 | PASS（head 0020，本地+CI 迁移测试通过） |
| 租户与项目隔离 | PASS（RLS/app_runtime 4 测试 + HTTP 401/403/404） |
| 财务权限隔离 | PASS（RBAC 测试 + project_data_access） |
| 成本四区对账 | PASS（场景断言 + 对账 issue_count=0 + 独立 SQL 异常 0） |
| 库存与实际成本一致 | PASS（并发领用/退库冲减/对账） |
| 应付与支付一致 | PASS（并发支付/幂等/冲销原记录保留） |
| 支付幂等与冲销 | PASS |
| 核心并发安全 | PASS（并发测试无死锁） |
| RLS 真实运行角色验证 | PASS |
| 远程 CI 全部通过 | PASS（13/13 success） |
| 数据备份恢复验证 | PASS（pg_dump/pg_restore 演练） |

### P1
- 无未关闭 P1。已记录 P2 后续项见 FINAL_ACCEPTANCE_REPORT（供应商评分、多仓调拨、工资薪酬、银行/总账、跨项目资金池、payables.summary 字段命名统一、材料退货/分包劳务变更等独立前端页面完善）。

## 8. 结论
**PASS**：所有 P0 发布门禁通过，远程 CI 与 Compose 真实栈 E2E 均成功，工作区干净，差异仅位于特性分支。
允许（建议）项目负责人确认后合并 main、创建 v0.10.0 Tag 与 GitHub Release；本轮**暂停，不自动执行合并/Tag/Release**。
