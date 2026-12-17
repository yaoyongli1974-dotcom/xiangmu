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

## 4. E2E（真实栈 Playwright）
- 新增 `e2e/v010-cost-loops.spec.ts`（场景 A 全链路 + 浏览器访问 `/projects/{id}/business` 页面）；`e2e` TypeScript `tsc --noEmit` 通过。
- 既有 E2E specs（v0.5–v0.9.1）保留。说明：本轮本地验证未启动 compose 全栈（脚本 `scripts/e2e/run.sh` 需构建 4 个容器镜像），E2E 场景的后端等价流程已由 `tests/integration/test_v010_flows.py`、`test_v010_concurrency.py`、`test_v010_rbac.py` 在真实 PostgreSQL 上验证；浏览器页面渲染由 `vitest` 真实组件测试覆盖。发布前需在 CI/compose 栈执行 `bash scripts/e2e/run.sh` 完成浏览器 E2E 证据。

## 5. 场景对照（任务书 §17.5）
| 场景 | 覆盖方式 | 结果 |
| --- | --- | --- |
| A 采购材料成本闭环 | `test_purchase_material_cost_closed_loop` + `v010-cost-loops.spec.ts` | 通过 |
| B 分包工程成本闭环 | `test_subcontract_and_labor_closed_loop`（分包部分） | 通过 |
| C 劳务成本闭环 | `test_subcontract_and_labor_closed_loop`（劳务部分） | 通过 |
| D 异常及冲销 | 重复验收 409/幂等同单、超额领用 409、重复结算 409、重复支付错冲突/幂等同单、冲销保留原记录、租户 A 读租户 B 404 | 通过 |
