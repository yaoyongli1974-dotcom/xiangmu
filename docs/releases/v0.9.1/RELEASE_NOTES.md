# v0.9.1 发布说明（Release Notes）

- 版本：`0.9.1`
- 基线：v0.9.0（合并提交 `02ae53284deedaebb547148be392406c1f8472f9`，Tag `v0.9.0`）
- 迁移：`0018_v091_receipt_fingerprint`（前置 `0017_v090_business`）
- 定位：数据完整性、财务权限边界与发布证据加固；不新增 v0.10.0 业务能力

## 本版修复与加固

### 1. 收款幂等安全
- `payment_receipts` 新增 `request_fingerprint`（SHA-256，覆盖合同、付款计划、收据编号、金额、日期、收款方式、参考号、备注）。
- 同一租户同一 `Idempotency-Key`：请求内容完全一致才返回原记录；任一项不同返回 **409 `idempotency_key_conflict`**，并在 `details.mismatched_fields` 指出不一致字段。
- 并发唯一约束冲突后重新读取判定；同 Key 并发相同请求只产生一笔，并发不同请求仅一个成功。
- 冲销保留原记录；冲销后原 Key 重试返回同一条已冲销记录，不新增第二笔。
- 前端在 409 时展示专用提示（含字段中文标签）、保留输入并轮换幂等键后重试。

### 2. 合同 / 付款计划 / 收款一致性
- 合同变更更新/提交锁合同行；提交阶段重算拟议金额并拒绝负值（422 `negative_proposed_amount`）。
- 变更审批新增“有效收款 ≤ 新合同金额”校验（409 `change_below_received`），与“计划合计 ≤ 新合同金额”共同防护。
- 冲销恢复待收款与计划剩余；跨模块测试断言数据库最终状态。

### 3. 财务与经营权限边界
- 可见项目集合按能力计算：租户级财务权限只覆盖本人 active 项目成员关系；项目级授权只覆盖被授予项目；裸项目成员身份不再默认获得财务明细。
- 付款计划/收款使用独立的 `payment.read` / `payment.manage`；成本按 `cost.read/manage/confirm`。
- `business.read` 只提供经营汇总，不授予合同/收款/成本明细。
- 新增 7 组 RBAC 矩阵测试（正向/负向、project_id 篡改、对象 id 猜测、跨租户）。

### 4. RLS 运行时证据
- 以真实 `app_runtime`（非 owner、无 BYPASSRLS）对 8 张业务表逐表验证 RLS/FORCE/策略/触发器、跨租户读写删插、无上下文、连接池复用重置、append-only、TRUNCATE 拒绝。
- 98 条证据随 `RLS_RUNTIME_EVIDENCE.md` 发布，0 FAIL。

### 5. 文档与发布治理
- README、RBAC 矩阵（77 项权限 + §7 财务授权范围）、版本计划与路线图按实际交付校准；成本四区/采购/分包/材料/劳务/应付付款明确顺延 v0.10.0。
- 版本号统一 `0.9.1`；新增本目录基线审计、实施、测试、RLS、安全、数据完整性、RBAC 验证与验收报告。

## 升级说明

1. `alembic upgrade head`（`0017_v090_business` → `0018_v091_receipt_fingerprint`），历史收款行自动回填指纹，业务数据保留。
2. 无需数据修复；无权限码变化。
3. 回滚：`alembic downgrade 0017_v090_business` 仅移除 `request_fingerprint` 列，收款、幂等键与金额保留。

## 测试

- 后端 384 passed（真实 PostgreSQL 17.12；ruff、mypy strict 通过）
- 前端 22 files / 90 tests passed；typecheck、lint、build 通过
- E2E 21 passed（含 v0.9.1 幂等重复提交与冲销流程）
- CI / Security / SBOM 结果见最终验收报告

## 明确不包含

成本四区、采购、分包、材料、劳务、应付付款、完整经营分析、发票/税务、银行自动对账、BuildOrder 集成。
