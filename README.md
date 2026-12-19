# 建筑项目管理平台（xiangmu）

面向建筑施工企业（首期垂直领域：弱电工程 / 建筑智能化）的多租户项目管理平台。

当前版本：**v0.11.1**（可靠性专项：业务预警自动周期评估 CLI/咨询锁/Compose 定时容器、前端测试稳定性治理、Release 工作流发布说明路径兼容；在 v0.11.0 经营驾驶舱、成本预警、资金计划、变更影响与 WBS 成本基础上补齐 R-01/R-02/R-10）。

## 快速开始

```bash
# 后端
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head            # 需 POSTGRES 数据库（compose.yaml 提供 xm-pg / redis）
uvicorn app.main:app --reload   # http://localhost:8000/docs

# 前端
cd frontend
npm install
npm run dev                     # http://localhost:5173

# 整栈（nginx + FastAPI + PG17 + Redis）
docker compose up -d --build    # http://localhost:8080（demo@example.com / Demo12345）
```

测试与检查：

```bash
cd backend && pytest -q                  # 全量后端测试（465 项；unit/integration/security/db/acceptance，真实 PostgreSQL 17）
cd frontend && npm test                  # vitest（24 个测试文件；v0.11.0 全量 100 项）
bash scripts/e2e/run.sh                  # Playwright e2e（需 compose 栈）
scripts/check_version_consistency.sh     # 版本一致性
```

## v0.11.1 可靠性专项

- **R-01 预警自动调度**：`python -m app.cli.business_alerts evaluate [--tenant-id UUID] [--dry-run]`；迁移 `0024_v0111_alert_scheduler` 新增窄函数 `app_list_active_tenants()`，并由 `0025_v0111_alert_sched_sec` 加固（`search_path=pg_catalog`、`public.tenants` 显式限定、owner 为 `migration_owner`、PUBLIC 无 EXECUTE、仅 `app_runtime` 可执行；仅活跃租户 id/code，仍受 FORCE RLS 约束，不引入 BYPASSRLS 连接）；每租户独立事务与 RLS 绑定、单租户失败隔离、PostgreSQL 会话级咨询锁互斥、结构化 JSON 日志、SIGTERM 优雅中断；`compose.yaml` 新增 `ops` profile 下 `alert-scan` 定时容器（`scripts/alert_scan/loop.sh`，默认间隔 3600s，可配置/关闭，不重叠执行）。运行手册见 `docs/operations/BUSINESS_ALERT_SCAN.md`。
- **R-02 前端测试稳定性**：修复 `project-quality-tab.test.tsx` 409 用例在并行负载下超过 Testing Library 默认 1s `asyncUtilTimeout` 的竞态（文件级等待上限 + 明确等待查询/行渲染）；409 业务行为与断言不变。
- **R-10 发布流水线**：`scripts/release_tools.py` 统一发布说明解析（`docs/releases/<tag>/RELEASE_NOTES.md` 优先，兼容 `docs/RELEASE_NOTES_<tag>.md`；双路径冲突/缺失明确失败；版本号防路径注入），Tag 指向校验与 Release 幂等发布；`.github/workflows/release.yml` publish job 已接入。不修改历史 v0.11.0 Tag/Release。
- 详见 `docs/releases/v0.11.1/`（`RELEASE_NOTES.md`、`TEST_EVIDENCE.md`、`RELEASE_READINESS.md`、`FINAL_REPORT.md`）。

## v0.11.0 业务主线

**项目经营决策 + 成本偏差预警 + 资金计划 + 变更影响 + WBS 成本**

- **统一指标服务**（`backend/app/modules/workbench/metrics.py`）：唯一经营指标计算入口；企业经营指标批量 SQL 聚合；实际成本 = 业务实际（`cost_entries`）+ 历史手工实际（已确认 `project_cost_records`）；EAC 承诺法 `max(actual + open_commitment, actual)`，预计毛利为经营预测口径（`basis=commitment`）。
- **经营驾驶舱**：`GET /api/v1/workbench/enterprise/{overview,projects,cost-ranking,risk-ranking}`、`GET /api/v1/projects/{id}/business/{overview,profit-forecast,cost-trend,cost-variance}`；旧接口保留兼容。
- **成本偏差与预警**：`cost-variance`（project/category/wbs/source）、`cost-trend`；持久化预警（规则/实例/事件三表，状态机、指纹去重、并发安全、审计）；`COST_BURN_EXCEEDS_PROGRESS`、`OPEN_COMMITMENT_GROWTH` 默认禁用。
- **资金计划**：`GET /api/v1/projects/{id}/cash-planning/{overview,aging,forecast}`（五档账龄、分组、30/60/90 天预测，同一应付只计一次）。
- **变更影响**：`GET /api/v1/projects/{id}/business/change-impacts`（合同/采购/分包/劳务四域，`effective_at` 迁移回填）。
- **WBS 成本**：`GET /api/v1/projects/{id}/business/wbs-costs` 及明细（未分配/历史手工成本单列，无可靠进度数据时进度返回 null）。
- **权限**：新增 `business.alert.read`、`business.alert.manage`、`business.cashflow.read`（111 → 114）。
- 详见 `docs/releases/v0.11.0/`（规划 18 篇 + 实施交付 7 篇 + 合并前独立验证报告 1 篇）。

## v0.10.0 业务主线

**预算 / 采购 / 分包 / 材料 / 劳务 / 应付 + 成本四区与对账**

- 项目预算版本与调整审批、往来方主数据；采购需求/订单/验收/退货；分包合同/计量/结算；材料目录/仓库/库存/领用/退库/调整；劳务合同/工作量/计量/结算；统一应付/付款申请/支付登记/冲销；成本四区与对账；详见 `docs/releases/v0.10.0/`。

## v0.9.0 业务主线

**企业经营工作台 + 合同管理 + 付款计划与收款 + 项目成本基础**

- **企业经营工作台**：`GET /api/v1/workbench/enterprise`（项目总数/在建/完工/暂停、合同原始/变更/当前金额、计划收款/已收款/待收款、确认/未确认成本、登记口径毛利、经营风险）与 `GET /api/v1/workbench/projects/{id}/business`；按租户管理员/项目成员范围过滤，无 Mock 数据。前端 `/enterprise-workbench` 页面支持项目/日期筛选与风险跳转。
- **合同管理**：合同创建/草稿编辑/提交/审核生效与版本快照；合同变更 draft→submitted→approved/rejected，审核通过才更新当前合同金额（行锁 + 版本 + 审计同事务）；防止重复审批与重复累计，金额全部 Decimal `NUMERIC(18,2)`。
- **付款计划与收款**：付款计划总额约束、逾期/部分收款派生状态；收款登记支持 `Idempotency-Key`、跨计划/合同超额拦截、冲销保留原记录；待收款=当前合同金额-有效收款。
- **项目成本基础**：租户成本分类（7 个默认分类，可维护）、成本记录 draft→submitted→confirmed→reversed、确认后不可覆盖、追加式历史、项目成本汇总（确认/未确认/冲销/按分类）。
- **权限与审计**：新增 `contract.*`、`payment.*`、`cost.*`、`business.read` 共 9 项权限（目录 77 项）；沿用项目成员权限与租户隔离 RLS；合同/变更/计划/收款/成本关键操作写审计。
- **迁移与前端**：迁移 `0017_v090_business`（8 张新表，RLS ENABLE+FORCE、不可变租户触发器、复合外键、append-only 历史）；前端新增经营工作台、合同、收款、成本页面与项目经营信息。
- **明确不包含**：财务总账、银行自动对账、发票/税务、采购/库存/劳务工资、完整 ERP、可配置 BPM、BuildOrder 合并或集成实现。
- 详见 `docs/releases/v0.9.0/`（能力矩阵、领域/API/数据库设计、测试与验收报告）。

## v0.8.x 业务主线

**文档生命周期、项目级数据权限、工程证据完整性与存储可靠性（v0.8.0）+ 前置质量门禁（v0.8.1）**

- **文档项目级授权**：公共文件仅需租户 `document.*` 权限；项目文件需 active 项目成员 + 合并权限（跨租户/无权统一 404 并审计）。
- **文件生命周期与证据**：文件状态 `active/pending/deleting/deleted/failed/orphaned`；被有效证据引用时拒绝删除（409 `file_in_use`）；
  9 类工程证据 `entity_type`；上传 Magic/内容/MIME/扩展名一致性校验；GC 引用保护、逐 job 事务与运行统计；
  数据库↔存储对账（默认只读、修复需显式开启）。
- **v0.8.1 门禁修复**：文档列表服务端 `keyword`/`status`/`content_type` 筛选与稳定游标分页（`created_at + id`），
  前端传递真实查询参数并重置分页；工作台汇总按租户管理员/普通项目成员分隔数据范围（普通成员仅聚合 active 项目成员范围）；
  LocalStorage 暂存目录按租户隔离并带上传租约，租户对账只清理本租户超时暂存文件；前端版本号由 `VERSION` 构建注入。
  详见 `docs/releases/v0.8.1/REVIEW_REPORT.md`。

## v0.6.0 业务主线

**专业施工履约闭环（调试测试 → 整改复测 → 验收）**

- **专业施工履约闭环（调试测试→整改复测→验收）**：调试任务 + 检查项执行与结果（`planned → passed/failed/blocked/cancelled`）、
  FAIL 同事务关联质量问题（DB CHECK）、复测新建任务行不覆盖原结论、分项验收
  （`draft → submitted → accepted/rejected`，提交人不能签署自己的验收）、五类履约指标独立输出（无总分）。
  详见 `docs/architecture/COMMISSIONING_AND_ACCEPTANCE.md` 与 `docs/releases/v0.6.0/`。

## v0.5.0 业务主线

**项目 → WBS 工程分解 → 工程量 → 施工任务 → 现场执行 → 质量整改 → 进度统计 → 证据归档**

- **WBS 工程分解**：树形分解（阶段/单体/楼层/区域/工作包/施工单元），同项目编码唯一，
  移动/归档带事务与变更历史，被引用节点受保护。
- **工程量管理**：计划/批准/完成量 Decimal 基准，批准后基线锁定；完成量申报 → 他人确认 → 完成量累计，
  超量拒绝（409 `quantity_overrun`），全程版本与审计。
- **执行工作台**：服务端真实聚合（任务完成率、工程量完成率、偏差天数、待办、风险），权限与租户过滤。
- **附件 GC**：业务删除只做软删除；物理回收经 `gc.admin` 受控执行（默认 dry-run、引用核验、
  租约并发领取、幂等删除、失败重试、逐条审计）。运维命令见 `docs/releases/v0.5.0/GC_LIFECYCLE_DESIGN.md`。

主要文档：`docs/API_CONTRACTS.md`、`docs/RBAC_MATRIX.md`（77 权限 / 6 角色）、
`docs/DATABASE_SCHEMA.md`、`docs/releases/v0.5.0/`（差距分析 / 架构决策 / GC 设计 / 迁移报告 /
测试报告 / 性能报告 / 发布报告）、`docs/architecture/{MODULE_BOUNDARIES,DOMAIN_INVARIANTS}.md`。

## v0.4.0 业务闭环

**项目 → 系统/点位 → 施工任务 → 施工记录 → 质量问题 → 整改/复检 → 验收关闭**

- 施工任务：执行/提交审核/审核通过退回（construction.task.review），完成需已确认施工记录依据。
- 施工记录：草稿→提交→确认/退回工作流，记录编号/日期/位置/工程量，现场证据上传。
- 质量问题：指派整改责任人→开始整改→提交整改→复检（通过/退回）→验收关闭→授权重开；
  整改与复检历史 append-only，全过程时间线可追溯。
- 证据：文件上传（文档中心校验）后以证据类型挂接任务/记录/问题/整改/复检对象。
- 统计：`GET /workbench/projects/{id}` 项目执行真实计数（逾期任务、待整改、待复检、逾期整改）。

## 文档导航

- 架构与领域：[docs/README.md](docs/README.md)、[docs/DOMAIN_MODEL.md](docs/architecture/DOMAIN_MODEL.md)
- 数据库：[docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md)、[docs/MIGRATION_PLAN.md](docs/MIGRATION_PLAN.md)
- API：[docs/API_CONTRACTS.md](docs/API_CONTRACTS.md)（OpenAPI：`/openapi.json`）
- 权限：[docs/RBAC_MATRIX.md](docs/RBAC_MATRIX.md)
- v0.4.0 状态机：[docs/reviews/v0.4.0/STATE_MACHINE.md](docs/reviews/v0.4.0/STATE_MACHINE.md)
- 变更记录：[CHANGELOG.md](CHANGELOG.md)；验收报告：[docs/release/V040_ACCEPTANCE_REPORT.md](docs/release/V040_ACCEPTANCE_REPORT.md)

## 部署

Docker Compose：[compose.yaml](compose.yaml)；部署指南：[docs/deployment/PRIVATE_DEPLOYMENT.md](docs/deployment/PRIVATE_DEPLOYMENT.md)；
备份恢复：[docs/operations/BACKUP_RESTORE.md](docs/operations/BACKUP_RESTORE.md)。
