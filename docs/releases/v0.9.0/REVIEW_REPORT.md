# v0.9.0 代码审查报告

- 分支：`feature/v0.9.0-enterprise-business`（基于 v0.8.1 门禁分支 `fix/v0.8.1-gate`）
- 审查基线：`edd4610b4a6cf4a971c88b827a87fb2ac10bb6ca`（= v0.8.0 Tag 实际指向，经 tag 对象解引用核验）
- 审查日期：2026-12-17

## 1. 审查范围与方式

- 逐 Phase 审查：领域设计（Phase 2）→ 迁移/RLS（Phase 3）→ 合同/收款/成本/工作台服务与路由（Phase 4–7）→ 前端（Phase 8）→ 测试/安全（Phase 9）。
- 每阶段以真实代码与测试证据验收；缺陷分级后修复并回归。
- 设计与边界审查：`docs/releases/v0.9.0/{BASELINE_CAPABILITY_MATRIX,DOMAIN_DESIGN,DATABASE_DESIGN,API_DESIGN}.md`、`docs/architecture/{CONTRACT_DOMAIN,COST_DOMAIN,WORKBENCH_DOMAIN}.md`。

## 2. 设计与边界结论

- 复用既有基础设施：租户/身份/RLS/审计/文档/GC/存储/备份均未复制重建；合同/成本/工作台扩展通过新模块 `contracts`、`cost` 与 `workbench` 扩展实现，边界已登记于 `MODULE_BOUNDARIES.md`。
- 金额全部 `Numeric(18,2)` + `Decimal` 运算（quantize 0.01），无浮点；币种固定展示。
- 事务一致性：合同审核（状态+版本+审计）、变更审批（状态+金额+版本+审计）、收款登记（收款+审计，行锁+幂等键+上限校验）、成本确认/冲销（状态机+历史追加+审计）均在单事务完成；输出在 commit 前构建以适配 RLS。
- 权限：9 个新权限（contract/payment/cost/business 系列）入目录（77 项）并种子到内置角色；路由层 `project_access` / `finance_access`（租户权限或项目角色授权）；非管理员访问未参与项目 404；服务层二次校验 `ensure_project_visible`。
- RLS：8 张新表 `ENABLE`+`FORCE` + `p_<table>_tenant_isolation` 策略 + `forbid_tenant_id_change` 触发器；运行时角色 `app_runtime` 非表 owner 无法绕过（有集成测试）；`contract_versions`、`cost_record_history` GRANT 仅 SELECT/INSERT（append-only）。
- 幂等/并发：数据库唯一约束（contract_no/plan_no/receipt_no/change_no、idempotency_key）、行级锁（合同/计划）、状态机校验；重复审核、重复确认、重复冲销均 409。

## 3. 缺陷清单（处理记录）

### 审查中发现并已修复

| 级别 | 问题 | 修复 |
| --- | --- | --- |
| P1 | 迁移中间态断言错误：`tests/db/test_v080_document_lifecycle_db.py` 在 HEAD 变为 0017 后权限数断言失败 | 中间态（0016）保持 68、HEAD 期望 77；仅测试修正，未降低断言 |
| P2 | 容器构建失败：`vite.config.ts` 读取仓库根 `VERSION`，web 镜像构建上下文无该文件（E2E 栈 `docker build` 实测失败 ENOENT /VERSION） | `deploy/Dockerfile.web` 复制 `VERSION`；vite/vitest 配置按候选路径查找，本地/容器均通过（E2E 复跑通过） |
| P2 | 合同审批通过时若已有付款计划合计超过新当前金额（负向变更），金额一致性可能被破坏 | 变更审批在事务内校验“计划合计 ≤ 新合同金额”，冲突返回 409 `change_conflicts_with_payment_plans`（有测试） |

### 遗留（不阻塞，如实记录）

| 级别 | 事项 | 处置 |
| --- | --- | --- |
| P2 | pip-audit 报告 `mcp 1.29.0` / `wcmatch 8.5.2` 6 个已知漏洞，均为 semgrep（CI 扫描工具）传递依赖，非运行时依赖 | 跟踪 semgrep 上游升级；不影响生产镜像 |
| — | CI（GitHub Actions）与 SBOM（syft）已在推送后运行 | CI run `49941102307` 与 Security run `49941102211`（head `8076732`）均 **success**；SBOM 由 `sbom (syft)` 产物随 Release 发布 |
| P3 | `documents.original_name ILIKE` 关键字搜索未建 pg_trgm 索引（大数据量性能项，v0.8.1 已记录） | 记入后续性能优化 |
| P3 | 前端 Vite bundle >500KB（构建警告，功能不受影响） | 后续按路由代码分割 |

P0 = 0；P1 = 0。

> 发布前 CI 复跑发现的 3 个测试稳定性问题（v0.9 新增标签页后 E2E 标签条溢出点击竞态、jsdom 超时预算、v0.8.1 文档中心 E2E 仍用旧客户端过滤选择器）均已修复并复跑通过，见 `TEST_REPORT.md` §10。

## 4. 安全审查

- 跨租户：所有新表 tenant_id + RLS FORCE；API 层 + 服务层双重校验；集成测试覆盖跨租户 404/空结果、运行时 RLS 直查隔离。
- 跨项目越权：项目级数据必须经 `project_access`/`project_access_by_row`；普通成员访问未参与项目合同/成本/经营数据 404 或 403（有集成测试）。
- 工作台泄露：企业汇总按 `business.read`（租户权限或项目角色）过滤项目集合；普通成员仅聚合所属项目；查询参数绕过有负面测试。
- 未授权操作：合同/变更审核需 `contract.review`，收款登记需 `payment.manage`，成本确认/冲销需 `cost.confirm`；前端菜单隐藏仅作体验，后端独立校验（有 403 测试）。
- 金额一致性：重复审核/重复收款/超额收款/计划超合同/并发收款均有防护与测试。

## 5. 结论

**PASS（代码审查口径）**：无未解决 P0/P1；模块边界、租户隔离、权限、事务一致性、幂等与审计符合任务书要求。远端 CI（`49942402296`）、Security（`49942402236`）、SBOM、Tag `v0.9.0`（`02ae532`）与 GitHub Release 均已完成，最终结论见 `FINAL_ACCEPTANCE_REPORT.md`。
