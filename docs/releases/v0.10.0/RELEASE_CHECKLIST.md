# v0.10.0 发布检查清单

- [x] 版本文件统一 0.10.0：`VERSION`、`backend/pyproject.toml`、`frontend/package.json`、`frontend/package-lock.json`、`backend/app/main.py`、`scripts/check_version_consistency.sh` PASS（未打 Tag）。
- [x] 分支：`feature/v0.10.0-enterprise-cost`，从 `main @ b833dff` 派生；main 未被直接修改。
- [x] 历史迁移 0001–0018 未修改；新增 0019/0020；Alembic head `0020_v010_business_tables`。
- [x] 空库迁移通过（`test_migration_fresh_install.py`）；v0.9.1 升级演练通过（`test_v091_migration.py` 等）；旧数据保持。
- [x] 备份恢复演练执行：`pg_dump -F c` 735KB → `pg_restore` 至 `xm_v010_restore_check` → 表 113/权限 111/head 0020 验证通过。
- [x] 后端全量测试：404 passed。
- [x] 前端：tsc/eslint 通过；vitest 23 文件 93 passed；`npm run build` 成功。
- [x] Ruff / mypy 通过。
- [x] RLS 运行时证据（app_runtime，非超级非 owner 无 BYPASSRLS）：`RLS_RUNTIME_EVIDENCE.md`。
- [x] RBAC 正反向矩阵：`RBAC_VERIFICATION_REPORT.md` + `test_v010_rbac.py` + `test_v091_rbac_matrix.py`。
- [x] 并发测试（任务书 §17.3）：采购并发验收、库存并发领用/不足、重复/并发结算、并发申请/支付、重复提交幂等、支付冲销保留原记录、合同付款计划/收款并发（`test_v010_concurrency.py`、`test_v010_flows.py`、`test_v010_lock_order.py`）。
- [x] 对账 10 类检查实现并被场景测试覆盖（issue_count=0）。
- [x] 性能基准（20 项目/10 万成本流水/1 万库存流水/1 万应付明细）：`PERFORMANCE_REPORT.md`。
- [x] 安全专项：`SECURITY_REPORT.md`。
- [x] 交付文档（27 份，含 COMPOSE_E2E_REPORT / GITHUB_CI_REPORT / RELEASE_CANDIDATE_EVIDENCE）。
- [x] 浏览器 E2E 在真实 compose 栈执行：`bash scripts/e2e/run.sh` → 24 passed；`v010-cost-loops.spec.ts` → 2 passed（见 `COMPOSE_E2E_REPORT.md`）。
- [x] GitHub Actions 远程 CI 全绿：发布基线 `2b16303` CI #50210769389 success；历史运行 #50210091351、#50209355547、#50207293963、#50206635555、#50205306669 均 13/13 success（见 `GITHUB_CI_REPORT.md`）。
- [x] 项目负责人已授权正式发布；合并/Pull Request/Tag/Release 按发布流程执行（记录见最终发布报告）。

## 发布前待执行命令（由 CI/发布人完成）
```bash
bash scripts/check_version_consistency.sh
TEST_PG_PORT=55440 bash -lc 'cd backend && .venv/bin/python -m pytest -q tests/unit tests/integration tests/security tests/db tests/acceptance'
cd frontend && npm test -- --run && npm run build
bash scripts/e2e/run.sh
```
