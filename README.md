# 建筑项目管理平台（xiangmu）

面向建筑施工企业（首期垂直领域：弱电工程 / 建筑智能化）的多租户项目管理平台。

当前版本：**v0.9.1**（数据完整性、财务权限边界与发布证据加固；在 v0.9.0 企业经营工作台、合同/变更、付款计划/收款登记、项目成本基础上做定向加固）。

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
cd backend && pytest -q tests            # 384 个测试函数（unit/integration/security/db/acceptance，真实 PostgreSQL 17）
cd frontend && npm test                  # vitest（22 个测试文件；v0.9.1 全量 90 项）
bash scripts/e2e/run.sh                  # Playwright e2e（需 compose 栈）
scripts/check_version_consistency.sh     # 版本一致性
```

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
