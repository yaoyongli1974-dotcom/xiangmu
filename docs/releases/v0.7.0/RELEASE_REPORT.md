# v0.7.0 发布报告（RELEASE_REPORT）

- **版本身份**
  - 版本：**v0.7.0**（项目级角色权限生效 + 设备型号主数据 / 位置层级树）
  - 起点基线：`22fe1ffc4ad0e67660f88eb16b3b976562823d6a`（v0.6.0 发布后的 main）
  - 特性分支：`feature/v0.7.0-permissions-and-masterdata`
  - 最终 main SHA：`f2ddb3cef4cc391ec771d439358024a709134677`（本报告随 PR #27 合并后的 main）
  - tag：`v0.7.0` → `5d4157c`（代码基线 main，早于本报告文档提交）
  - Release：https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.7.0
    （assets：`sbom-v0.7.0.spdx.json`）
  - Release workflow：run `49639561609` — **completed success**（version-gate · CI 全部门禁 · build & push images · release SBOM · GitHub Release）
  - 工作树：clean
- **PR**
  | PR | 内容 | 状态 |
  | --- | --- | --- |
  | #22 | `feature/v0.7.0-permissions-and-masterdata` → main（9 个提交） | MERGED（`b7a8a4b`） |
  | #23 | `docs/v070-release-notes`（发布注记，release.yml 门禁要求） | MERGED（`1faa0ac`） |
  | #24 / #25 | CI 权限尝试（`actions: write`，见下方「CI 基础设施事件」） | MERGED 后被回滚 |
  | #26 | 回滚 #24/#25，恢复 `ci.yml` 至 v0.6.0 状态 | MERGED（`5d4157c`） |
  | #27 | `docs/v070-release-report`（本报告） | MERGED（`f2ddb3c`） |

## 1. 实施成果

### 1.1 业务领域（关闭 v0.6.0 遗留的 P1 / P2）

| GAP | 级别 | 处置 |
| --- | --- | --- |
| GAP-060-001 | P1 | **已关闭**：project-scope 内建角色权限经 `project_access`（路径含 `project_id`，约 45 条）与 `project_access_by_row`（资源 id 型，8 个 router 共 68 处）两层按请求合并生效；修正 `load_permissions` 原有 project 分支 SQL bug。加性合并（租户级权限仍有效）、成员移除即时失效、跨租户/不存在统一 404。 |
| GAP-060-002 | P2 | **已关闭**：新表 `equipment_models`（项目级主数据）+ `equipment.model_id` 可空复合外键；5 个 API 端点；权限 `equipment.model.read/manage`；被引用拒绝删除（409 `equipment_model_in_use`）；可归档/恢复；既有 `model/brand/spec` 自由文本列保留。 |
| GAP-060-003 | P2 | **已关闭**：新表 `locations`（项目级物化路径树，`path` 项目内唯一）+ `location_points.location_id` 可空复合外键；5 个 API 端点；权限 `location.read/manage`；移动节点同事务重算自身与后代 `path`；自为父/后代 422；有子 409 / 被引用 409。 |

新增差距（详见 [DOMAIN_GAP_ANALYSIS.md](./DOMAIN_GAP_ANALYSIS.md)）：GAP-070-001（P2，`documents` 端点仍为租户级权限，v0.8.0）、GAP-070-002/003/004/005（P3）。

### 1.2 复用的既有能力

`Equipment`、`LocationPoint`、`EquipmentPointBinding`、`ConstructionRecord`、`ProjectTask`、`WbsNode`、`QuantityItem`、`issues` / `commissioning` / `acceptance` 模块全部复用，仅新增两列 + 两张主数据表，**未新建模块**；权限解析复用 `tenancy.catalog` 目录。

### 1.3 修改的真实文件

- 后端：`app/core/tenant_dependencies.py`；`app/modules/equipment/{models,schemas,integrity,repository,service,router}.py`；`app/modules/tenancy/catalog.py`；`app/db/models.py`；`app/main.py`；`app/modules/{commissioning,engineering,issues,quantity,tasks,wbs}/*/router.py`；`app/modules/attachments/router.py`（路由权限依赖改造）
- 迁移：**`alembic/versions/0015_v070_master_data.py`**（新增）
- 后端测试：`tests/integration/test_v070_{project_roles,master_data}.py`、`tests/db/test_v070_{constraints,upgrade_drill}.py`（新增）；`test_migration_fresh_install.py` / `test_migration_upgrade.py` / `test_v050_upgrade_drill.py` / `test_v060_upgrade_drill.py` / `test_rls_migrations.py` / `test_project_flow.py` / `test_tenant_switch.py`（常量同步）
- 性能脚本：`backend/scripts/perf_v070.py`（新增）
- 前端：`src/api/{masterdata.ts(new),types.ts}`、`src/pages/ProjectEngineeringTab.tsx`、`src/utils/format.ts`、`src/test/{engineering-masterdata.test.tsx(new),engineering-tab.test.tsx}`
- E2E：`e2e/v070-masterdata.spec.ts`（新增）
- 文档：`docs/releases/v0.7.0/*`（本目录）、`docs/RELEASE_NOTES_v0.7.0.md`、`docs/adr/ADR_LOG.md`（ADR-022/023）、`docs/RBAC_MATRIX.md`、`docs/DATABASE_SCHEMA.md`、`docs/API_CONTRACTS.md`、`docs/DOMAIN_MODEL.md`、`docs/architecture/{DOMAIN_MODEL,MODULE_BOUNDARIES,DATA_OWNERSHIP,SYSTEM_DEVICE_POINT_MODEL}.md`、`docs/product/FEATURE_CATALOG.md`、`docs/roadmap/{VERSION_PLAN,RELEASE_ROADMAP,RISK_REGISTER}.md`、`CHANGELOG.md`、`README.md`、`VERSION`、`backend/pyproject.toml`、`frontend/package.json`、`frontend/package-lock.json`

### 1.4 新增 API（10 个）

`GET/POST /projects/{id}/equipment-models`、`GET/PATCH/DELETE /equipment-models/{model_id}`、
`GET/POST /projects/{id}/locations`、`GET/PATCH/DELETE /locations/{location_id}`。
权限矩阵与错误码见 [API_CONTRACTS](../../API_CONTRACTS.md) 第十二节 / [RBAC_MATRIX](../../RBAC_MATRIX.md)。

### 1.5 新增前端

`ProjectEngineeringTab` 新增「设备型号」与「位置层级」两个区块（含新建/编辑/删除二次确认），
设备表单增加型号下拉、点位表单增加位置下拉，设备/点位表格增加型号编码 / 所属位置列；
新增 10 个前端测试。

## 2. 领域模型成果

两张主数据表与既有对象的关系（完整 Mermaid 图见 [DOMAIN_DESIGN.md](./DOMAIN_DESIGN.md)）：

```mermaid
erDiagram
    PROJECTS ||--o{ EQUIPMENT_MODELS : "owns (project level)"
    PROJECTS ||--o{ LOCATIONS : "owns (project level)"
    PROJECTS ||--o{ EQUIPMENT : "owns"
    PROJECTS ||--o{ LOCATION_POINTS : "owns"
    EQUIPMENT_MODELS ||--o{ EQUIPMENT : "model_id (optional, composite FK)"
    LOCATIONS ||--o{ LOCATIONS : "parent_id (composite FK, RESTRICT)"
    LOCATIONS ||--o{ LOCATION_POINTS : "location_id (optional, composite FK)"
    TENANTS ||--o{ PROJECTS : "tenant_id (RLS)"
```

- **设备型号 = 定义**（`equipment_models`：厂商 / 型号 / 规格 / 接口 / 能力 / 规格版本 / 状态 / 软删）
- **设备 = 现场实例**（`equipment.model_id` 可空引用，既有自由文本列保留）
- **位置 = 物理空间树**（`locations` 单表 + 物化路径 `path`，`building/floor/area/room/equipment_room/outdoor/other`）
- **位置树与 WBS 正交**：位置是物理空间归属，WBS 是施工组织分解，两者无外键关联
- 状态机：型号与位置均为 `active ↔ archived`（归档可逆），无引用才可软删

## 3. 数据安全与一致性

| 项 | 保障 |
| --- | --- |
| RLS 覆盖 | 两新表 `ENABLE` + `FORCE ROW LEVEL SECURITY` + 策略 `p_{table}_tenant_isolation` + `forbid_tenant_id_change()` 触发器 |
| 跨租户隔离 | 测试断言跨租户行不可见、跨租户引用被拒；跨租户/不存在统一 404，不泄露存在性 |
| 跨项目隔离 | 3 个复合外键（`equipment.model_id`、`location_points.location_id`、`locations.parent_id`）+ 服务端 422 预检；68 处资源 id 路由按行解析项目并合并权限 |
| 状态机约束 | 型号/位置状态 CHECK（`active|archived`）；位置 `location_type` CHECK；禁自环 CHECK + 后代检测 |
| 事务边界 | 写入与审计同事务；位置移动与子树 `path` 重算同事务 |
| 幂等 / 并发 | 复用仓库既有乐观锁与幂等模式；code/path 唯一约束兜底并发冲突 |
| 历史记录 | 软删除保留行；downgrade 不删除既有业务数据 |
| 审计 | `equipment.model.{create,update,delete}`、`location.{create,update,delete}`（含 `changed_fields`/`before`/`after`）；权限拒绝写 `security.denied` |
| 迁移与回滚 | 0015 向前兼容（存量行新列为 NULL）；downgrade 对称（删权限→删 FK/索引/列→drop 表），`test_v070_upgrade_drill.py` 验证 0014⇄0015 |

详细见 [SECURITY_REPORT.md](./SECURITY_REPORT.md)。

## 4. 测试结果（真实命令与结果）

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 后端（真实 PG17） | `cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 .venv/bin/python -m pytest -q tests` | **313 passed in 72.14s**（基线 297 + 新增 16） |
| Ruff | `cd backend && .venv/bin/python -m ruff check app tests` | All checks passed |
| Mypy | `cd backend && .venv/bin/python -m mypy app` | Success: no issues found in 106 source files |
| 前端 lint | `cd frontend && npm run lint` | exit 0 |
| 前端测试 | `cd frontend && npm run test` | **15 files / 54 tests passed**（基线 44 + 新增 10） |
| 前端类型 | `cd frontend && npm run typecheck` | exit 0 |
| 前端构建 | `cd frontend && npm run build` | ✓ built in 3.44s |
| E2E（真实栈） | `WEB_PORT=18080 E2E_SKIP_INSTALL=1 bash scripts/e2e/run.sh` | **17 passed (51.4s)**（基线 16 + 新增 1） |
| 版本一致性 | `bash scripts/check_version_consistency.sh --tag v0.7.0` | **PASS (0.7.0)** |
| 性能 | `cd backend && TEST_PG_PORT=55432 ... .venv/bin/python scripts/perf_v070.py` | 13 端点 × 30 采样，0 错误；型号 p50 11.67ms / 位置 p50 12.19ms（11 查询/请求）；履约汇总 34 查询 / p50 31.33ms |
| PR CI（#22） | GitHub Actions | 18 jobs 全部 pass |
| Release workflow | run `49639561609` | **completed success**（含 e2e、build-docker、SBOM、GitHub Release） |

未执行项（如实标注）：本地 gitleaks / filesystem-scan / dependency-scan / sbom / semgrep auto（由 CI 取证）；本地 Docker 镜像构建（由 CI `build-docker` 取证）；并发/负载压测、写路径延迟、生产规模数据。

## 5. 性能与安全

- 性能：见 [PERFORMANCE_REPORT.md](./PERFORMANCE_REPORT.md) 与 [perf_raw.json](./perf_raw.json)。新增端点为 11 查询/请求（与既有分页列表一致，无 N+1）；履约汇总 32 → 34 查询（+6.3%），p50 31.33ms。
- 安全：pip-audit 6 漏洞 / 2 包（`mcp 1.29.0`、`wcmatch 8.5.2`，均为本地 venv 中 semgrep 的传递依赖，不在 `pyproject.toml` 运行时依赖内）；`npm audit --omit=dev` 0 vulnerabilities；semgrep `p/python --severity ERROR` 0 findings（55 rules / 106 files）；CI secret-scan / filesystem-scan / dependency-scan / sbom 全部 pass。见 [SECURITY_REPORT.md](./SECURITY_REPORT.md)。

## 6. 遗留风险

| 编号 | 级别 | 内容 | 影响 | 规避 | 阻止发布 | 后续版本 |
| --- | --- | --- | --- | --- | --- | --- |
| GAP-070-001 | P2 | `documents` 等租户级端点未做行级项目权限（`FileObject.project_id` 可空） | 租户内跨项目可见（不跨租户） | 保持 RLS 租户隔离；受控延后 | 否 | v0.8.0 |
| GAP-070-002 | P3 | 无租户级共享型号目录，跨项目需重复录入 | 重复劳动 / 编码不一致风险 | 项目内唯一约束；后续加目录导入 | 否 | v0.8.0+ |
| GAP-070-003 | P3 | 型号无「适用工程系统」关联表 | 无法按系统过滤型号 | 由 `Equipment.system_id` 表达系统归属 | 否 | v0.8.0+ |
| GAP-070-004 | P3 | 位置树与 WBS 双树并存 | 用户可能重复维护同一层级 | ADR-023 + 领域文档说明正交关系 | 否 | v0.8.0+ |
| GAP-070-005 | P3 | 邀请端点不接受 project-scope 角色，需两步授权 | 可用性（非缺陷） | 现有两步路径已测试 | 否 | v0.8.0+ |

**CI 基础设施事件（如实记录，非代码缺陷）**：
- 首次 tag 推送（run `49631644571`，`1faa0ac`）的 Release workflow 中，`sbom (syft)` job 的 `anchore/sbom-action` 上传 artifact 步骤失败：`Resource not accessible by integration`（与 v0.6.0 同样的 token 权限限制），导致 downstream `images`/`sbom`/`publish` 被跳过 → 当时用 `gh release create` 手工建了 Release。
- PR #24/#25 尝试在 `ci.yml` 授予 `actions: write`；工作流级或 job 级写权限使可复用工作流成为「第三方可写依赖」，GitHub 拒绝启动 `release.yml`（tag 推送 `startup_failure`）。
- PR #26 回滚该改动后，在恢复 `ci.yml` 的 main（`5d4157c`）重新打 `v0.7.0` tag → Release workflow run `49639561609` **全部 job 成功**，GitHub Release 由 workflow 自动创建（含 `sbom-v0.7.0.spdx.json` 附件），不再需要手工建 Release。

## 7. 最终判定

### **PASS**

- P0 = 0，P1 = 0（v0.6.0 的 P1 GAP-060-001 与 P2 GAP-060-002/003 均已关闭）。
- 新增业务闭环（型号/位置主数据）与权限改造经真实 PG17 集成测试、DB 约束测试、迁移升级/回滚演练、前端 vitest、真实栈 E2E 验证通过。
- RLS / 跨租户 / 跨项目隔离验证通过（DB 复合外键 + 测试断言）。
- 迁移验证通过（fresh install、增量升级、0014⇄0015 回滚）。
- 后端 313 / 前端 54 / E2E 17 全部通过；lint、typecheck、安全扫描、Docker 构建（CI）全部通过。
- PR #22 CI 18 jobs 全 pass；Release workflow `49639561609` success；版本一致 PASS (0.7.0)；工作树 clean。
- 遗留 P2 = 1（GAP-070-001，不跨租户、受控延后至 v0.8.0）、P3 = 4，均不构成阻断。

**本版本为正式发布**（tag `v0.7.0` + GitHub Release 已由 release workflow 创建并附 SBOM）。
