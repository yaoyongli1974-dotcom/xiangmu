# v0.10.0 测试报告

## 1. 后端全量（真实 PostgreSQL 17 + Redis）
```bash
cd backend
TEST_PG_PORT=55440 .venv/bin/python -m pytest -q \
  tests/unit tests/integration tests/security tests/db tests/acceptance
```
真实结果：
```
404 passed in 143.60s (0:02:23)
```
（含既有 v0.1–v0.9.1 全部 384 项与 v0.10.0 新增 20 项，无跳过/失败。）

静态检查：
```bash
.venv/bin/ruff check app tests   # All checks passed!
.venv/bin/mypy app              # Success: no issues found in 157 source files
```

## 2. v0.10.0 新增后端测试明细
| 文件 | 数量 | 覆盖 |
| --- | --- | --- |
| `tests/integration/test_v010_lock_order.py` | 2 | 锁顺序代理记录（计划修改/收款登记/冲销/合同变更）；真实 PG 三线程并发无死锁、无超额收款 |
| `tests/unit/test_db_retry.py` | 5 | 40P01/40001 重试开启新事务、有界重试、非重试错误不重试 |
| `tests/integration/test_v010_flows.py` | 4 | 预算生命周期（单一生效版本/调整/版本对比）；采购—库存—成本—应付—付款—冲销—四区—对账完整闭环；分包/劳务闭环与重复结算拒绝；跨租户/权限隔离 |
| `tests/integration/test_v010_concurrency.py` | 3 | 并发领用防超发；并发验收防超收；并发支付防超付 + 幂等重复支付同单 |
| `tests/integration/test_v010_rbac.py` | 2 | 项目级授权不跨项目、pay/manage 分离、viewer/PM 边界、自审禁止 |
| `tests/security/test_v010_rls_runtime_evidence.py` | 4 | app_runtime 下新表 RLS/FORCE/策略、无上下文零行、跨租户写拒绝、tenant_id 不可改、追加表/业务表 DELETE/TRUNCATE 拒绝、连接池复位 |

## 3. 前端测试/构建
```bash
cd frontend
npx tsc --noEmit -p tsconfig.json     # exit 0
npx eslint src/...                    # exit 0（新文件）
npx vitest run                        # 23 files / 93 tests passed（原 22 文件 90 项 + v010-flows.test.tsx 3 项）
npm run build                         # 成功（vite build；新页面经 React.lazy 路由级分包）
```
新增 `src/test/v010-flows.test.tsx`：四区字符串金额渲染、预算页渲染、应付款与支付登记页渲染（全部 mock 真实 API 客户端函数，不用静态数据冒充业务）。

## 4. E2E（Compose 真实栈 Playwright）
- `bash scripts/e2e/run.sh v010-cost-loops.spec.ts` → **2 passed (6.4s)**（场景 A 与场景 B/C/D，真实 nginx+FastAPI+PG17+Redis）。
- `bash scripts/e2e/run.sh`（全量）→ **24 passed (1.3m)**。
- `e2e/v010-pages.spec.ts`：6 个新经营页面真实数据渲染通过（含在保留栈中执行）。
- `e2e` `npx tsc --noEmit` 通过。
- 远程 CI `e2e-playwright` job（#50205306669）→ success。详见 `COMPOSE_E2E_REPORT.md`。

## 5. 场景对照（任务书 §17.5）
| 场景 | 覆盖方式 | 结果 |
| --- | --- | --- |
| A 采购材料成本闭环 | `test_purchase_material_cost_closed_loop` + `v010-cost-loops.spec.ts`（Compose 栈） | 通过 |
| B 分包工程成本闭环 | `test_subcontract_and_labor_closed_loop` + `v010-cost-loops.spec.ts`（分包部分） | 通过 |
| C 劳务成本闭环 | `test_subcontract_and_labor_closed_loop` + `v010-cost-loops.spec.ts`（劳务部分） | 通过 |
| D 异常及冲销 | 重复验收 409/幂等同单、超额领用 409、重复结算 409、重复支付冲突/幂等同单、冲销保留原记录、租户 A 读租户 B 404/403（两套测试） | 通过 |


## 6. 本轮验收新增测试
- `e2e/v010-cost-loops.spec.ts`：2 个 Playwright 用例（场景 A、场景 B/C/D）。
- `e2e/v010-pages.spec.ts`：1 个页面冒烟用例。
- `scripts/v010_reconciliation_check.py`：独立 SQL 对账脚本（直接查 PostgreSQL，输出每项目四区+库存+异常数）。
- CI 触发调整：`.github/workflows/ci.yml` push branches 增加 `feature/v0.**` + `workflow_dispatch`。
- 前端修复：`src/api/client.ts` 生产构建默认同源 API base（`import.meta.env.PROD ? '' : 'http://localhost:8000'`），修复已知部署 CSP 缺陷。
