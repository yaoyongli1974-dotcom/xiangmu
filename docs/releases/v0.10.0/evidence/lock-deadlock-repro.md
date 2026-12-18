# v0.9.1 合同/付款锁顺序死锁复现与修复证据

- 审查基线：`main @ b833dff2e2ece322b1c911f14d4f1c64899c09ad`
- 修复分支：`feature/v0.10.0-enterprise-cost`
- 数据库：真实 PostgreSQL 17 容器 `xm-pg-v091`（`127.0.0.1:55440`），应用运行角色 `app_runtime`（非超级用户、`NOBYPASSRLS`）

## 1. 问题代码（v0.9.1 基线）

`backend/app/modules/contracts/service.py`：

| 服务函数 | 原加锁顺序 | 风险 |
| --- | --- | --- |
| `update_payment_plan()` | `payment_plans` → `contracts` | 与 `register_receipt()` 反向 |
| `register_receipt()` | `contracts` → `payment_plans` | 与 `update_payment_plan()` 反向 |
| `reverse_receipt()` | `payment_receipts`（随后无锁读取合同） | 未按父→子顺序 |
| `update_contract_change()` / `submit_contract_change()` / `review_contract_change()` | `contract_changes` → `contracts` | 与创建变更的 `contracts` 优先顺序反向 |

`update_payment_plan()` 原注释明确保留了 `plan -> contract` 顺序，属于确认的隐性反向锁定。

## 2. 修复前真实 PostgreSQL 死锁复现

复现方式：在测试数据库上启动两个独立的 `app_runtime` 会话，分别调用真实服务
`update_payment_plan()` 与 `register_receipt()`，通过代理对象在目标表加锁前使用
`threading.Event` 控制交错：

1. 会话 A（`update_payment_plan`）：先对 `payment_plans` 行执行 `SELECT ... FOR UPDATE`，持有锁后等待会话 B 完成合同行锁定。
2. 会话 B（`register_receipt`）：先对 `contracts` 行执行 `SELECT ... FOR UPDATE`，持有锁后等待会话 A 完成付款计划行锁定。
3. 两会话随后各请求对方持有的锁。

观察结果：

- 会话 A 抛出 `psycopg.errors.DeadlockDetected`（SQLSTATE `40P01`）。
- PostgreSQL 日志/服务端报告等待关系为 `transaction ... waits for ShareLock on tuple ... of relation "contracts"`，与反向锁顺序一致。
- 临时复现测试完成后已删除，未进入提交历史。

## 3. 修复后统一锁顺序

在 `_get_contract_locked()` 文档中固定全局顺序：

```text
contracts -> contract_changes | payment_plans -> payment_receipts
```

实现要点：

- 新增 `_lock_change_in_contract_order()`：无锁读取变更的 `contract_id` → 锁定合同 → 锁定变更并复核存在性。
- `update_contract_change()` / `submit_contract_change()` / `review_contract_change()` 全部改用该 helper。
- `update_payment_plan()`：无锁读取计划 `contract_id` → `_get_contract_locked()` → 项目权限校验 → 锁定付款计划。
- `reverse_receipt()`：无锁读取收款的 `contract_id`、`payment_plan_id` → 锁定合同 → 权限校验 → 如有计划则先锁计划 → 锁定收款记录。
- `register_receipt()` 原已为 `contracts -> payment_plans`，无需调整。

## 4. 修复后测试证据

新增测试：`backend/tests/integration/test_v010_lock_order.py`

- `test_services_lock_contract_before_children`：使用 `_LockRecorder` 代理记录 `SELECT ... FOR UPDATE` 的表顺序，断言：
  - 付款计划修改：`["contracts", "payment_plans"]`
  - 收款登记：`["contracts", "payment_plans"]`
  - 收款冲销：`["contracts", "payment_plans", "payment_receipts"]`
  - 合同变更修改/提交/审批：`["contracts", "contract_changes"]`
- `test_concurrent_plan_updates_receipts_and_reversals_have_no_deadlock`：真实 PostgreSQL 上 3 个线程并发执行 8 次付款计划修改、8 笔收款登记（每笔 100.00）、4 笔收款冲销，断言无死锁/序列化异常、无超额收款、付款计划金额与有效收款一致、冲销保留原记录、汇总接口与数据库事实一致。

执行命令：

```bash
cd backend
TEST_PG_PORT=55440 .venv/bin/python -m pytest -q \
  tests/integration/test_v010_lock_order.py \
  tests/integration/test_v090_business.py \
  tests/integration/test_v091_consistency.py \
  tests/integration/test_v091_idempotency.py
```

真实结果：

```text
......................                                                   [100%]
22 passed in 10.76s
```

## 5. 可重试数据库错误策略

新增 `backend/app/core/db_retry.py`：

- 仅识别并重试 `40P01`（`deadlock_detected`）与 `40001`（`serialization_failure`）；
- `run_with_retry(session_factory, operation)` 每次尝试通过 `session_factory()` 开启**全新** Session/事务；
- 失败事务先 `rollback()` 再 `close()`，绝不在已中止事务中继续执行；
- 指数退避 + 抖动、默认最多 3 次、次数上限可配置；
- 其他异常（约束冲突、权限、校验等）立即原样抛出，不做无差别重试。
- 单元测试 `backend/tests/unit/test_db_retry.py`（5 项）在 `TEST_PG_PORT=55440` 下通过；因现有 `tests/conftest.py` 的自动数据库门禁，无数据库环境下会跳过。
