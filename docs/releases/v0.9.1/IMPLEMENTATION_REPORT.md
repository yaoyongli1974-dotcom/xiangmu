# v0.9.1 实施报告（IMPLEMENTATION REPORT）

- 版本：`0.9.1`（专项加固，无新业务域）
- 基线：v0.9.0 发布，合并提交 `02ae53284deedaebb547148be392406c1f8472f9`，Tag `v0.9.0`
- 分支：`feature/v0.9.1-integrity-hardening`
- 迁移：`0018_v091_receipt_fingerprint`（前置 `0017_v090_business`）
- 审计基线：`docs/releases/v0.9.1/BASELINE_AUDIT_REPORT.md`

## 1. 范围与原则

本轮只做**可靠性/一致性/权限/证据**加固，不新增成本四区、采购、分包、材料、劳务、应付付款或经营分析能力。
所有修改先基于真实代码定位（Phase 0 审计），再复现、修复、回归；未删除既有测试、未降低断言、未放宽 RLS 或权限。

## 2. 变更清单（按专项）

### 2.1 收款幂等安全（P1，F-091-01..05）

| 文件 | 变更 |
| --- | --- |
| `backend/alembic/versions/0018_v091_receipt_fingerprint.py` | 新增 `payment_receipts.request_fingerprint VARCHAR(64)`；按存储字段 SHA-256 回填历史行；downgrade 仅删除该列（不删除业务数据） |
| `backend/app/modules/contracts/models.py` | `PaymentReceipt.request_fingerprint`（nullable，历史行兼容） |
| `backend/app/modules/contracts/service.py` | 规范化字段指纹 `_receipt_fingerprint()`；`_resolve_idempotent_replay()` 同 Key 同请求返回原记录、不同请求 409 `idempotency_key_conflict`（`details.mismatched_fields`）；唯一约束竞争后重新绑定租户事务并重读；冲销后原 Key 重试返回原已冲销记录 |
| `backend/tests/integration/test_v091_idempotency.py` | 15 个真实 PostgreSQL 测试：字段冲突矩阵、跨租户同 Key、不同 Key 同单号、并发相同/不同请求、冲销后重试、事务失败无残留 |
| `backend/tests/db/test_v091_migration.py` | 0017→0018 升级回填校验（含 NULL 字段行）、降级保留记录、再升级 |

幂等判定口径：

```text
fingerprint = SHA-256( contract_id | payment_plan_id | receipt_no | received_amount
                       | received_at | payment_method | reference_no | description )
lookup: (tenant_id, idempotency_key)  -- 租户作用域唯一约束 uq_payment_receipts_idem
match  -> 返回原收款记录（即使已冲销）
mismatch -> 409 idempotency_key_conflict
```

金额参与指纹前统一 `Decimal` 量化到 `0.01`；空值使用专用占位符，日期统一 `YYYY-MM-DD`。

### 2.2 合同/付款计划/收款一致性（P1，F-091-06..08）

| 文件 | 变更 |
| --- | --- |
| `backend/app/modules/contracts/service.py` | 新增 `_get_contract_locked()`；`update_contract_change`/`submit_contract_change` 锁合同行；提交阶段重算 `proposed_amount` 并校验非负；审批阶段新增“有效收款 ≤ 新合同金额”校验（409 `change_below_received`）；`update_payment_plan` 记录锁顺序 |
| `backend/tests/integration/test_v091_consistency.py` | 4 个测试：提交重算与负向拒绝、审批低于收款拒绝、审批低于计划总额拒绝、冲销恢复待收与计划剩余（同时断言最终数据库状态） |

保持不变的正确约束（审计确认无需重做）：合同 `original_amount` 仅在 draft 可改、变更审批与版本/审计同事务、
计划总额 ≤ 当前合同金额、收款 ≤ 计划剩余与合同累计上限、成本确认后不可覆盖。

### 2.3 财务与经营权限边界（P1，F-091-09）

| 文件 | 变更 |
| --- | --- |
| `backend/app/modules/contracts/access.py` | `accessible_project_ids(session, principal, permission)` 按能力计算可见项目集合；`ensure_project_visible(..., permission)`；新增 `grants_permission_at_tenant_scope()`；`finance_read_row()` 统一行级依赖；付款/成本使用各自权限码 |
| `backend/app/modules/contracts/service.py` | 所有合同/变更/计划/收款函数按能力传参（read/manage/review） |
| `backend/app/modules/contracts/router.py` | 付款计划/收款端点分别以 `payment.read` / `payment.manage` 作为行级门槛（不再复用 `contract.read`） |
| `backend/app/modules/workbench/service.py` | 企业/项目经营汇总的项目集合改为 `business.read` 能力范围 |
| `backend/tests/integration/test_v091_rbac_matrix.py` | 7 组正向/反向矩阵测试 |

修复的绕过路径：v0.9.0 中 `accessible_project_ids` 仅看 active 项目成员关系，导致“在项目 A 有财务授权的用户”
可凭“项目 B 的成员身份”读取 B 的合同/收款/成本；现项目级授权只覆盖被授予项目，租户级授权只覆盖本人项目成员关系，
裸成员身份不再默认获得财务明细。`business.read` 仅汇总，不含明细。

### 2.4 RLS 运行时证据（P2，F-091-10）

| 文件 | 变更 |
| --- | --- |
| `backend/tests/security/test_v091_rls_runtime_evidence.py` | 11 个测试，以真实 `app_runtime`（非 owner、无 BYPASSRLS）逐表验证：RLS/FORCE/策略/触发器、跨租户读改删插、无上下文、连接池复用重置、append-only、TRUNCATE |
| `backend/tests/security/test_rls_runtime_role.py` | `TENANT_TABLES` 补齐 8 张 v0.9.0 业务表 |
| `scripts/security/render_rls_evidence.py` | 由 JSON 证据渲染 Markdown，任一 FAIL 退出码 1 |
| `docs/releases/v0.9.1/{evidence/rls-runtime-evidence.json,RLS_RUNTIME_EVIDENCE.md}` | 98 条证据，全部以 `app_runtime` 执行，0 FAIL |

### 2.5 前端 409 幂等体验与 E2E（P2，F-091-13）

| 文件 | 变更 |
| --- | --- |
| `frontend/src/api/client.ts` | `ApiError.isConflict` / `isIdempotencyConflict` |
| `frontend/src/pages/ContractDetailPage.tsx` | 409 专用提示（含不一致字段中文标签）、保留表单输入、自动轮换幂等键后重试；刷新合同金额 |
| `frontend/src/test/contracts.test.tsx` | 新增冲突提示与“重试使用新 Key”测试 |
| `e2e/v091-idempotency.spec.ts` | 真实栈全流程：重复提交同 Key 只产生一笔、不同内容 409、冲销后金额恢复且不新增记录 |

### 2.6 文档与发布治理（P2，F-091-11/12）

- `README.md`：版本、测试数量口径、v0.9.1 说明。
- `docs/RBAC_MATRIX.md`：升级 v0.9.1，77 项权限，新增 §7 财务/经营授权范围与角色 × 能力矩阵。
- `docs/roadmap/VERSION_PLAN.md`、`docs/roadmap/RELEASE_ROADMAP.md`：按实际交付校准，成本四区等顺延 v0.10.0。
- `CHANGELOG.md`、`VERSION`、`backend/pyproject.toml`、`backend/app/main.py`、`frontend/package.json`、`frontend/package-lock.json`：统一 `0.9.1`。
- semgrep 传递依赖复核与 SBOM 重生成见 `SECURITY_REPORT.md`。

## 3. 数据库与事务

- 唯一结构变更：`payment_receipts.request_fingerprint`（可空，历史行回填）。无表删除、无历史数据覆盖、无 RLS 放宽。
- 所有写操作保持单事务：状态变更 + 金额更新 + 版本/历史 + 审计；收款与变更审批以合同行锁串行化，
  唯一约束冲突后在同一请求内重新读取判定。
- 金额继续 `Numeric(18,2)` + `Decimal`，指纹计算不使用浮点数。

## 4. 未做/不在范围

成本四区、采购、分包、材料、劳务、应付付款、完整经营分析、发票/税务、银行自动对账、BuildOrder 集成：均不在 v0.9.1。
`pip-audit` 报告的 semgrep 传递依赖漏洞为非运行时依赖，见安全报告的风险接受记录。
