# v0.10.0 Compose 真实栈 E2E 报告

- 执行时间：2026-12-18（本地 compose 栈，`scripts/e2e/run.sh`）
- 脚本：`bash scripts/e2e/run.sh`（compose project `xme2e2e`，nginx :8080 → FastAPI → PostgreSQL 17 + Redis）
- 真实结果：
  1. `bash scripts/e2e/run.sh v010-cost-loops.spec.ts` → exit 0，`2 passed (6.4s)`（首次运行发现幂等响应 `returned_quantity` 序列化精度差异，修正断言后通过，不降低业务断言）
  2. `bash scripts/e2e/run.sh`（全量 specs，含既有 v0.5–v0.10 与新增 2 个 spec）→ exit 0，`24 passed (1.3m)`
  3. `E2E_KEEP_UP=1 E2E_SKIP_OVERLAY=1 E2E_SKIP_INSTALL=1 bash scripts/e2e/run.sh v010-pages.spec.ts` → exit 0，栈保留供人工探活（随后清理）

## 1. 容器与健康检查（保留栈时实测）
| 容器 | 镜像 | 状态 |
| --- | --- | --- |
| `xme2e2e-web-1` | `xiangmu-web:local` | Up healthy |
| `xme2e2e-api-1` | `xiangmu-api:local` | Up healthy |
| `xme2e2e-postgres-1` | `postgres:17` | Up healthy |
| `xme2e2e-redis-1` | `redis:7-alpine` | Up healthy |
| `xme2e2e-migrate-1` | 一次性迁移容器 | 退出 0 |

- `GET /healthz` → `{"status":"ok"}`
- `GET /readyz` → `{"status":"ready","db":"ok","redis":"ok"}`
- `GET /api/v1/version` → `{"name":"Xiangmu Backend","version":"0.10.0","api":"/api/v1"}`
- 数据库迁移 head（容器内 psql）：`0020_v010_business_tables`，`public` 表 113 张（含 `alembic_version`）
- API 日志可定位（json 结构化 `app.request` 日志，含 request_id/status/duration_ms）；脚本失败时打印 `api/web` 日志尾部。

## 2. 容器重启数据持久性
- 通过 API 注册用户 `persist-test-1@example.com` → `docker compose -p xme2e2e restart postgres api` → `readyz` ready → 查询 `users` 表该邮箱记录数 = **1**（命名卷 `xme2e2e_pgdata` 持久化正常）。
- 测试结束后 `docker compose ... down -v` 清理容器、网络与卷（脚本输出 `Volume ... Removed`），无残留 xme2e2e 容器。

## 3. 浏览器 E2E 覆盖（`e2e/v010-cost-loops.spec.ts`、`e2e/v010-pages.spec.ts`）
### 场景 A（`场景 A：预算→采购→验收入库→领用→应付→申请→审批→支付→冲销→四区→对账→页面`）
- 预算创建/提交/自审拒绝 409/审批生效；
- 采购需求→审核、订单 100,000→审核；验收 600（60,000）+ 重复验收超量 409 + 幂等键重复提交返回同一验收单；库存 700/70,000；
- 领用 300（30,000）、超额领用 409、退库 50（冲减 5,000）；
- 应付 2 笔（60,000/10,000）；付款申请 40,000、自审 409、审批通过（未增加已支付）；支付 30,000、超额支付 409；
- 四区：预算 120,000、承诺 100,000、履约 70,000、未履约 30,000、实际 25,000、已付 30,000、未付 40,000、已批未付 10,000；
- 对账 `issue_count=0`；冲销 10,000 后已付 20,000/未付 50,000，原支付金额仍 30,000；二次对账 0；
- `business-summary` 实际成本 25,000；
- 浏览器登录后访问 `/projects/{id}/business` 页面，标题与 `120000.00` 可见（真实 API 数据）。

### 场景 B/C/D（`场景 B/C/D：分包与劳务结算→应付→四区；重复结算/超合同拒绝`）
- 未审批分包合同：承诺 0，申报计量 409；审批后承诺生效；
- 计量 60 确认；超合同范围计量（60+50>100）审核 409；超合同必须走变更（拒绝直接超量）；
- 分包结算 60 确认 → 实际成本 30,000 + 应付；重复结算 409；
- 劳务合同（班组关联）审批 → 工作量 40 确认 + 30 确认 → 超确认上限（60? 40+30=70 ≤100 允许）→ 结算 40 确认 → 应付；重复结算 409；超量结算请求 409/422；
- 四区：承诺 70,000、实际 38,000、应付未付 38,000、已付 0；对账 0；
- 付款申请跨往来方混合 422（同项目/往来方/币种限制生效）；租户 B 读取项目四区/预算 403/404。
- 业主收款（`contracts/payment_receipts`）不进入 `supplier_payments`/四区已支付（实现上独立表与独立 API；全量 24 个 E2E 中 v0.9.x 收款用例回归通过）。

### 页面冒烟（`v010-pages.spec.ts`）
登录后依次访问 `/business`、`/budget`、`/procurement/orders`、`/materials/stock`、`/payables`、`/cost/reconciliation`，均可见对应标题；预算页显示真实 88000.00。

## 4. 说明
- 近期的前端修复：生产构建默认空 API base（同源 `/api/v1`，经 Nginx 代理），解决部署构建默认指向 `localhost:8000` 被 CSP 拦截的已知缺陷；开发环境仍默认 `http://localhost:8000`。`api-client.test.tsx` 5 项通过。
- 本地构建 overlay 仍由 `scripts/e2e/run.sh` 执行同源构建（`VITE_API_BASE_URL=""`），保持与之前一致。
