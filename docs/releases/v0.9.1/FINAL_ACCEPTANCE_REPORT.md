# v0.9.1 最终验收报告（FINAL ACCEPTANCE REPORT）

- 版本：`0.9.1`（专项加固：收款幂等、合同成本一致性、财务权限边界、RLS 运行时证据、发布治理）
- 开发基线：v0.9.0 发布，合并提交 `02ae53284deedaebb547148be392406c1f8472f9`，Tag `v0.9.0`
- 起始 main：`104eee515f0155d2074c8948d5b74174894727d8`（仅含 v0.9.0 之后的文档回填）
- 分支：`feature/v0.9.1-integrity-hardening`
- 数据库迁移：`0018_v091_receipt_fingerprint`（前置 `0017_v090_business`）
- 报告日期：2026-12-17

## 1. 版本身份（发布后回填）

| 项 | 值 |
| --- | --- |
| 基线 SHA | `02ae53284deedaebb547148be392406c1f8472f9`（v0.9.0 Tag 解引用目标） |
| 起始 main | `104eee515f0155d2074c8948d5b74174894727d8` |
| 分支 | `feature/v0.9.1-integrity-hardening` |
| 分支最终 SHA | `e0e131fab23e6be48ec47827a69f984fd350302e` |
| PR | #35 `feature/v0.9.1-integrity-hardening` → `main`（https://github.com/yaoyongli1974-dotcom/xiangmu/pull/35） |
| Merge SHA | `2d1bffd0177f4297b1362c1c0f3e989b38d65789`（`origin/main`） |
| Tag `v0.9.1` | 对象 `df40ce7d13f7fd1d05db315f3619bd187b42f136` → 解引用提交 `2d1bffd0177f4297b1362c1c0f3e989b38d65789` |
| GitHub Release | https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.9.1 （RELEASE_NOTES + SBOM 附件） |
| CI / Security Run | CI `49992866801` **success**（head `e0e131f`，13/13 jobs）；Security `49992866788` **success**（gitleaks/pip-audit/npm-audit/trivy/semgrep） |
| SBOM | `sbom-source.spdx.json`（CI run `49992866801` 产物）随 Release 发布；SHA-256 `ab0ceeabbe71a26a4846b9a4b63577d87320bb38c2bd0703cb5afd16085ff920` |
| 工作树 | 干净（提交后核验） |

## 2. 交付范围与代码改造

详见 `IMPLEMENTATION_REPORT.md`。摘要：

| 专项 | 改造 | 迁移 |
| --- | --- | --- |
| 收款幂等 | 请求指纹（SHA-256，覆盖 8 个业务字段）、同 Key 不同请求 409 `idempotency_key_conflict`（含 `details.mismatched_fields`）、唯一约束竞争后重读、冲销后原 Key 重试不新增 | `0018` 新增 `payment_receipts.request_fingerprint` 并回填 |
| 合同/付款/收款一致性 | 变更更新/提交锁合同；提交重算并拒绝负向；审批校验收款 ≤ 新金额（409 `change_below_received`）；冲销恢复待收与计划剩余 | 无 |
| 财务权限边界 | 可见项目集合按能力计算；项目级授权不外溢；`business.read` 仅汇总；付款端点独立 `payment.read/manage` | 无 |
| RLS 证据 | `app_runtime` 逐表 98 条运行时证据；历史表 append-only；连接池上下文重置 | 无 |
| 前端/ E2E | 409 专用提示、保留输入、轮换 Key；真实栈重复提交/冲销 E2E | 无 |
| 文档治理 | README、RBAC_MATRIX、VERSION_PLAN、RELEASE_ROADMAP、CHANGELOG、版本号 0.9.1 | 无 |

### 2.1 API 变化

无新增/删除端点。行为变化：

| 端点 | 变化 |
| --- | --- |
| `POST /api/v1/contracts/{id}/receipts` | 同 Key 不同请求由“返回旧记录”改为 **409 `idempotency_key_conflict`**；同 Key 同请求仍 201 返回原记录（含已冲销记录）；并发唯一冲突后返回确定结果 |
| `POST /api/v1/contract-changes/{id}/submit` | 新增 422 `negative_proposed_amount`（重算后为负） |
| `POST /api/v1/contract-changes/{id}/review` | 新增 409 `change_below_received`（有效收款 > 新合同金额，纵深防御） |
| 付款计划/收款读端点 | 行级门槛由 `contract.read` 改为 `payment.read`（写为 `payment.manage`） |
| `GET /api/v1/contracts`、`/contract-changes`、`/workbench/enterprise` | 项目集合按能力计算，授权范围外不返回数据 |

错误格式保持 `{code, message, request_id, details?}`。

### 2.2 权限变化

- 权限目录仍为 77 项，无新增权限码；
- 授权语义收敛：租户级财务权限覆盖本人项目成员关系；项目级仅覆盖被授予项目；裸成员身份不再获得财务明细；
- `business.read` 不授予合同/收款/成本明细；
- 文档权限（v0.8.0）与工作台 `/workbench/summary`（v0.8.1）策略未变。

## 3. 数据库与迁移

| 项 | 内容 |
| --- | --- |
| 新增字段 | `payment_receipts.request_fingerprint VARCHAR(64) NULL` |
| 回填 | 历史行按 `contract_id / payment_plan_id / receipt_no / received_amount / received_at / payment_method / reference_no / description` 计算 SHA-256 |
| 约束/索引 | 复用 `uq_payment_receipts_idem (tenant_id, idempotency_key)`；未新建冗余索引 |
| RLS | 未放宽；8 张业务表策略/触发器/FORCE 经 `app_runtime` 逐表验证 |
| 升级 | `0017 → 0018` 通过（`tests/db/test_v091_migration.py`） |
| 降级 | `0018 → 0017` 通过：仅删除该列，收款行/幂等键/金额保留 |
| 空库升级 | `0001 → 0018` 通过（`tests/db/test_migration_fresh_install.py`） |

## 4. 测试证据

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 后端 lint | `ruff check app tests` | All checks passed |
| 后端类型 | `mypy app`（strict） | Success, 121 source files |
| 后端测试 | `TEST_PG_PORT=55440 pytest -q tests` | **384 passed**（真实 PostgreSQL 17.12 + Redis） |
| 收款幂等 | `pytest tests/integration/test_v091_idempotency.py` | 15 passed |
| 一致性 | `pytest tests/integration/test_v091_consistency.py` | 4 passed |
| 权限矩阵 | `pytest tests/integration/test_v091_rbac_matrix.py` | 7 passed |
| RLS 运行时 | `pytest tests/security/test_v091_rls_runtime_evidence.py` | 11 passed，98 条证据 0 FAIL |
| 迁移 | `pytest tests/db/test_v091_migration.py` | passed（升级/回填/降级/再升级） |
| 前端类型/规范 | `npm run typecheck && npm run lint` | 通过 |
| 前端测试 | `npx vitest run --maxWorkers=1` | 22 files / **90 tests passed** |
| 前端构建 | `npm run build` | 通过（仅既有 chunk 体积提示） |
| E2E | `bash scripts/e2e/run.sh` | **21 passed**（含 `v091-idempotency.spec.ts`） |
| 版本一致性 | `scripts/check_version_consistency.sh` | PASS (0.9.1) |
| 密钥扫描 | gitleaks（全历史） | no leaks found |
| 运行时依赖 | `pip-audit`（仅 `pip install .` 环境） | 0 vulnerabilities |
| 前端依赖 | `npm audit --omit=dev` | 0 vulnerabilities |
| CI | GitHub Actions run `49992866801`（head `e0e131f`） | **success**（13/13：unit/integration/migrations/security-rls/multiworker/lint/mypy/build-frontend/build-docker/e2e-playwright/sbom/secret-scan/dependency-scan） |
| Security | GitHub Actions run `49992866788`（head `e0e131f`） | **success** |
| SBOM | syft（CI `sbom` job） | 已生成并随 Release 发布（SHA-256 见 §1） |

## 5. RLS 运行时证据摘要

- 角色：`app_runtime`（`current_user = session_user`，非 superuser、非表 owner、无 `BYPASSRLS`），`row_security=on`；
- 8 张表逐表：RLS/FORCE、策略 `p_<t>_tenant_isolation`、`tenant_id` 不可变触发器；
- 跨租户：SELECT/UPDATE/DELETE 影响 0 行，INSERT 42501；无上下文 0 行；
- 连接池：同 pid 复用，归还后所有表 0 行，切换租户仅见本租户行；
- 历史表：UPDATE/DELETE/TRUNCATE 42501，INSERT 允许；
- 全部检查 `TRUNCATE` 拒绝。

详见 `RLS_RUNTIME_EVIDENCE.md`。

## 6. 缺陷分级

- **P0：0**
- **P1：0**（F-091-01..04、F-091-06..09 全部修复并回归）
- **P2：1（已接受）**：semgrep 工具链传递依赖 `mcp 1.29.0` / `wcmatch 8.5.2`（6 个 CVE），
  非运行时依赖；semgrep 上游精确固定版本，不能兼容升级；控制与复评见 `SECURITY_REPORT.md`。
- **P3：3**
  1. 前端单入口 bundle 1.8 MB（gzip ≈ 533 KB），建议 v0.10.0 路由级代码分割；
  2. `documents.original_name ILIKE` 未建 pg_trgm 索引（v0.8.1 起记录）；
  3. 未授权同租户项目在行级依赖返回 403、服务层返回 404，两者均为拒绝但不泄露数据；口径已写入文档与测试。

## 7. 发布执行与结论

发布执行记录：

1. PR #35 在 head `e0e131f` 全部必需检查（CI `49992866801` 13/13、Security `49992866788` 5/5）通过后合并，merge commit `2d1bffd0177f4297b1362c1c0f3e989b38d65789`；
2. annotated Tag `v0.9.1`（对象 `df40ce7d13f7fd1d05db315f3619bd187b42f136`）创建并推送，指向 `2d1bffd`；
3. GitHub Release 创建：https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.9.1 ，正文为 RELEASE_NOTES，附件 `sbom-source.spdx.json`；
4. 本报告回填发布事实后作为发布后文档提交（main 分支保护下经 docs PR 落盘）。

**结论：PASS**（P0=0、P1=0；全部门禁与真实栈流程通过；P2 已记录接受、不影响核心安全与金额正确性）。
