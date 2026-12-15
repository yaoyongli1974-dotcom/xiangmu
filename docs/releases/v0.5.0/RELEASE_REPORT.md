# v0.5.0 发布报告（RELEASE_REPORT）

## 1. 版本与基线

| 项 | 值 |
|---|---|
| 目标版本 | 0.5.0 |
| 起始基线 | `main` @ `c25497c`（v0.4.1 发布证据回填提交） |
| v0.4.1 Release 提交 | `8208882`（tag `v0.4.1`） |
| 专项分支 | `feature/v0.5.0-project-execution` |
| 数据库迁移 | `0013_v050_project_execution`（向前，不修改历史迁移） |
| PR | #17 已合并（merge commit `4d7f4a5`） |
| Tag / Release | tag `v0.5.0` → `4d7f4a5`；Release：https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.5.0 |
| 最终 main SHA | `4d7f4a5`（发布 tag 指向该提交） |
| Release commit | `4d7f4a5` |

## 2. 交付范围（任务书 P0）

| P0 项 | 状态 | 证据 |
|---|---|---|
| 现有领域模型审计 | 完成 | `docs/releases/v0.5.0/DOMAIN_GAP_ANALYSIS.md`、`ARCHITECTURE_DECISIONS.md` |
| WBS 工程分解 | 完成 | `wbs` 模块 + 12 项集成测试 + e2e |
| 工程量基础管理 | 完成 | `quantity` 模块 + 单位/精度/基线/版本测试 |
| WBS / 工程量 / 任务关联与完成量闭环 | 完成 | 申报→确认→累计，竞争/超量/跨项目测试 |
| 项目进度与偏差统计 | 完成 | `GET /workbench/projects/{id}/execution` + 真实聚合测试 |
| 项目执行工作台 | 完成 | 前端标签页 + 38 项前端测试 + e2e |
| 附件生命周期与安全 GC | 完成 | `file_gc_jobs` + `/gc/*` 管理接口 + 7 项 GC 测试 + e2e |
| 数据库 / API / 权限 / 租户隔离 | 完成 | 59 权限、RLS 测试、跨租户 404/403 测试 |
| 数据迁移与兼容 | 完成 | `0013` + 升级演练测试（v0.4.1 数据无损） |
| 自动化测试与发布证据 | 完成 | 本报告 + `TEST_REPORT.md` + `PERFORMANCE_REPORT.md` |

P1 项：WBS/工程量变更历史（完成）、任务计划/实际偏差与延期天数（完成）、项目风险聚合（完成）、
GC dry-run/批次/重试/恢复保护（完成）、关键操作审计（完成）。

## 3. 主要变更

- 新增 `wbs`、`quantity`、`gc` 三个后端模块；`tasks` 增加 WBS 关联与筛选；
  `workbench` 增加执行工作台读模型；`documents` 删除改为元数据删除（ADR-004）。
- 前端新增 `ProjectWbsQuantityTab`、`ProjectWorkbenchTab` 与 WBS/工程量 API 客户端；
  修复重复标签页 key 导致的切换失败，节点类型与后端枚举对齐。
- `gc.admin` 权限仅授予 tenant_owner / tenant_admin；业务角色访问 `/gc/*` 一律 403。

## 4. 迁移

| Revision | 说明 |
|---|---|
| `0013_v050_project_execution` | WBS / 工程量 / 完成量 / GC 8 张新表 + `project_tasks.wbs_node_id`；RLS/FORCE + 复合外键 + CHECK + 权限 53→59；含预检与 downgrade |

## 5. 测试与验证

| 项 | 结果 |
|---|---|
| 后端全量 | 259 passed |
| 前端 | 38 passed（13 文件），typecheck + lint 干净 |
| e2e | 15 passed（真实栈） |
| ruff / mypy --strict | 全绿（101 文件） |
| 版本一致性 | PASS（0.5.0） |
| 迁移 | 空库直迁 + v0.4.1 数据升级演练通过 |
| RLS / 租户隔离 | 通过（含跨租户 404、非授权 GC 403、匿名 401） |
| 并发 | 工程量确认竞争、超量防护、WBS 重复编码与并发移动均单写入者胜出 |
| 性能 | `artifacts/perf-v050-baseline.json`：0 业务错误，p95 ≤ 254 ms |

## 6. CI / PR / Tag / Release 证据

| 项 | 结果 |
|---|---|
| PR | #17 https://github.com/yaoyongli1974-dotcom/xiangmu/pull/17 → merge commit `4d7f4a5` |
| PR CI（pull_request） | run `49512748962`：**18/18 jobs 通过**（lint-backend、typecheck-backend、test-unit、test-integration、test-security-rls、test-migrations、test-multiworker-rate-limit、e2e-playwright、build-frontend、build-docker、secret-scan ×2、semgrep、dependency-scan ×3、filesystem-scan、sbom） |
| main CI（push） | run `49513366497`：success |
| Release 工作流（tag `v0.5.0`） | run `49513462932`：**success**（version consistency gate、full CI、release SBOM、build and push images、GitHub Release） |
| Tag | `v0.5.0`（annotated，指向 `4d7f4a5`） |
| Release | https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.5.0（标题 Xiangmu v0.5.0） |
| 版本一致性 | `scripts/check_version_consistency.sh` → 0.5.0 PASS |
| 工作树 | 干净 |

## 7. 已知限制与延期项

- S3/兼容对象存储适配器本轮未实现（仅本地存储后端通过全部安全与契约测试）；接入 S3 时需补充
  bucket/key 服务端生成、幂等删除与版本化语义的 adapter 契约测试。
- GC 物理回收依赖运维显式授权执行（scan → dry-run → 授权 → 分批 execute），不提供默认全量删除命令。
- 性能基线为任务书下限规模；更大规模需独立压测环境。

## 8. 发布判定

**PASS**（P0/P1 全部交付，未发现阻断性问题；详见 `TEST_REPORT.md` 与 CI 证据）。
