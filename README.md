# 建筑项目管理平台（xiangmu）

面向建筑施工企业（首期垂直领域：弱电工程 / 建筑智能化）的多租户项目管理平台。

当前版本：**v0.4.0**（施工执行与质量管理业务闭环）。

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
```

测试与检查：

```bash
cd backend && pytest -q tests            # 223 项（unit/integration/security/db/acceptance）
cd frontend && npm test                  # 32 项 vitest
scripts/check_version_consistency.sh     # 版本一致性
```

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
