# 建筑项目管理平台（xiangmu）

面向建筑施工企业（首期垂直领域：弱电工程 / 建筑智能化）的多租户项目管理平台。

当前版本：**v0.6.0**（专业施工履约闭环：调试测试 → 整改复测 → 验收）。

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
cd backend && pytest -q tests            # 297 项（unit/integration/security/db/acceptance）
cd frontend && npm test                  # 38 项 vitest
bash scripts/e2e/run.sh                  # 15 项 Playwright e2e
scripts/check_version_consistency.sh     # 版本一致性
```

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

主要文档：`docs/API_CONTRACTS.md`、`docs/RBAC_MATRIX.md`（64 权限 / 6 角色）、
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
