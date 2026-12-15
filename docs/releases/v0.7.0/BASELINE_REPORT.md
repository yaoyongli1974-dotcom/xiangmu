# v0.7.0 基线核实报告（BASELINE_REPORT）

- **核实时间**：2026-12-16
- **执行工具**：OpenCode（真实检出仓库，非推测）
- **仓库**：https://github.com/yaoyongli1974-dotcom/xiangmu

## 1. 远程与分支

| 项目 | 实测值 |
| ---- | ---- |
| `origin/main` | `22fe1ffc4ad0e67660f88eb16b3b976562823d6a`（与 v0.6.0 发布报告的最终 main 一致，**远程无新提交**） |
| 本工作分支 | `feature/v0.7.0-permissions-and-masterdata` |
| 分支起点 | `22fe1ff`（自 `origin/main` 创建） |
| 分支首个提交 | `ac66bf8 feat(v0.7.0): project-scope roles apply on project and resource-id routes` |
| 工作树 | 起始 clean；实施期间的修改均属本版本（见第 5 节） |
| 已有 v0.7.0 分支/提交/tag | **无**（fetch 后确认） |

## 2. 版本与发布基线

| 项目 | 实测值 |
| ---- | ---- |
| 已知发布版本 | **v0.6.0**（tag → `c0f5870`，Release 已建） |
| 全部 tag | `v0.1.0 v0.2.0 v0.3.0 v0.3.1 v0.4.0 v0.4.1 v0.5.0 v0.6.0` |
| v0.6.0 判定 | CONDITIONAL PASS（P0=0；P1=1 即 GAP-060-001 受控；SBOM asset 上传为 CI 基础设施限制） |
| 版本源（改前） | `VERSION`=0.6.0、`backend/pyproject.toml`=0.6.0、`frontend/package.json`=0.6.0、`backend/app/main.py` FastAPI version=0.6.0 |
| 版本一致性脚本 | `bash scripts/check_version_consistency.sh` → 改后 **PASS (0.7.0)** |

## 3. 基线测试（改造前，真实执行）

```
cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 \
  .venv/bin/python -m pytest -q tests
→ 297 passed in 63.64s
```

- 测试环境：PostgreSQL 17.12 容器 `xm-pg`（host 55432，`postgres/xmdevpw`）+ `xm-redis-test`（56379），均在运行。
- Lint/类型基线：`.venv/bin/python -m ruff check app tests` → All checks passed；
  `.venv/bin/python -m mypy app` → Success: no issues found in 106 source files。

## 4. v0.6.0 遗留 → 本版承接

| 编号 | 内容 | 等级 | v0.7.0 处置 |
| ---- | ---- | ---- | ---- |
| GAP-060-001 | project-scope 内建角色权限不进入权限判定 | P1 受控 | **本版关闭**（两层：`/projects/{id}` 路由 + 资源 id 路由） |
| GAP-060-002 | 缺设备型号（产品定义）主数据 | P2 | **本版关闭**（`equipment_models` + `equipment.model_id`，ADR-022） |
| GAP-060-003 | 位置模型扁平（仅 4 个自由文本列） | P2 | **本版关闭**（`locations` 物化路径树 + `location_points.location_id`，ADR-023） |
| — | CI SBOM asset 上传 token 权限（Release assets=0） | 基础设施 | 非本版范围，仍需仓库管理员调整 workflow permissions |

## 5. 本版改动范围（实施中，随提交更新）

- `backend/app/core/tenant_dependencies.py`：`project_access`（路径 project）+ `project_access_by_row`（按行解析归属项目）+ `row_project_id`。
- 11 个 router：`project`/`workbench`/`attachments`/`commissioning`/`engineering`/`equipment`/`issues`/`quantity`/`tasks`/`wbs`（+ 迁移/模型/目录）。
- `backend/alembic/versions/0015_v070_master_data.py`（新增）、`app/modules/equipment/{models,schemas,integrity,repository,service,router}.py`、`app/modules/tenancy/catalog.py`（权限 64 → 68）、`app/db/models.py`、`app/main.py`。
- 测试：`tests/integration/test_v070_project_roles.py`、`tests/db/test_v070_constraints.py`、`tests/db/test_v070_upgrade_drill.py`、`tests/integration/test_v070_master_data.py`；既有测试仅同步 HEAD/权限数/表集合等期望常量，**未删除或弱化任何断言**。
- 文档：`docs/adr/ADR_LOG.md`（ADR-022/023）、`docs/RBAC_MATRIX.md`、`docs/DATABASE_SCHEMA.md`、`README.md`；其余文档随发布证据一并更新。

## 6. 明确不纳入本版（沿用 v0.6.0 边界）

合同/成本/采购/库存/SaaS 计费/筑序引擎集成/微服务拆分/对象存储迁移/全平台重写；
租户级共享设备型号目录（需先解决 project-scope 角色读取租户主数据的授权路径，见 ADR-022 决策 4）；
设备批次与序列号唯一性策略（无真实业务约束依据，不擅自加全局唯一）。
