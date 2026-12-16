# v0.9.0 测试报告

- 分支：`feature/v0.9.0-enterprise-business`
- 报告日期：2026-12-17
- 测试环境：真实 PostgreSQL 17 + Redis（容器 `xm-pg` / `xm-redis-test`，本地测试库）；真实部署栈 E2E（nginx → FastAPI → PostgreSQL/Redis，compose 项目）

## 1. 后端测试（Ruff / mypy / pytest）

命令与结果（log：`/tmp/opencode/backend_final.log`）：

```text
cd backend
.venv/bin/python -m ruff check app tests   → All checks passed!
.venv/bin/python -m mypy app               → Success: no issues found in 121 source files
.venv/bin/python -m pytest -q tests        → 346 passed in 95.92s (0 failed / 0 skipped)
```

覆盖要点：

- v0.8.1 回归：文档服务端搜索/游标分页/项目资料筛选/跨租户 404、工作台租户级与项目级范围、临时文件租户隔离清理、上传租约保护（`tests/integration/test_v081_gates.py`）。
- v0.9.0 业务闭环：合同创建/编辑/提交/审核/版本快照、重复审核 409、付款计划上限、收款幂等（`Idempotency-Key`）/超额收款 409/冲销、合同变更审批与金额一致性（计划合计冲突 409）、成本预置分类/登记/提交/确认/冲销/历史/汇总、跨项目/跨租户权限、企业工作台范围与汇总（`tests/integration/test_v090_business.py`）。
- 完整性与并发（真实 PostgreSQL）：并发变更审核仅一人成功、并发收款受上限保护、幂等键重复登记返回原记录、成本跨项目合同关联校验、运行时 RLS 租户隔离与 append-only 表 GRANT（UPDATE/DELETE 拒绝）、`project_manager` 工作台范围与查询参数绕过防护、日期过滤与空租户（`tests/integration/test_v090_integrity.py`，6 项）。
- 迁移：`tests/db/test_v090_migration.py` 覆盖 0016→0017 升级（权限 68→77、8 张新表、既有数据保留）、0017→0016 降级（权限/表回退、数据保留）、再升级；既有迁移/RLS 测试（`tests/db/`）全部通过，HEAD 常量更新为 `0017_v090_business`。
- RBAC：权限目录 77 项一致性（`tests/unit/test_rbac.py`、`tests/integration/test_project_flow.py`）。

## 2. 前端测试（Vitest / typecheck / lint / build）

```text
cd frontend
npm run typecheck                  → 通过（tsc --noEmit，app + node 配置）
npm run lint                       → 通过（eslint，无错误）
npx vitest run --maxWorkers=1      → Test Files 22 passed, Tests 89 passed（264.8s）
npm run build                      → 通过（vite build；3139 modules）
```

覆盖要点：企业工作台指标/项目列表/风险与权限状态、合同表单与状态流转（提交/审核确认弹窗）、合同变更审核、付款计划、收款登记（含幂等键 header）与冲销、成本登记/确认/冲销、项目经营信息页签、导航菜单权限可见性、API 客户端自定义 header、空/错误/403 状态、路由。

## 3. E2E（真实部署栈）

命令：

```text
E2E_RELAX_CAPS=1 E2E_SKIP_INSTALL=1 bash scripts/e2e/run.sh v090-business.spec.ts
→ [chromium] v0.9.0 企业经营业务闭环 … 1 passed (3.5s)
```

内容：真实栈（nginx→FastAPI→PostgreSQL/Redis）上完成 项目激活→合同创建/提交/审核生效→付款计划→收款登记→合同变更提交/审核（当前金额 100000→110000）→成本登记/确认→API 企业工作台聚合校验（合同 110000/已收 20000/待收 90000/确认成本 30000/毛利 80000）→浏览器 `经营工作台`、`合同详情`、项目详情 `经营信息` 页签展示真实数据库数据。既有 E2E（auth/tenant-isolation/core-workflow 等）套件此前版本通过；本次新增规格单跑通过。

## 4. 安全与依赖扫描（本地复现 CI 步骤）

| 检查 | 命令/方式 | 结果 |
| --- | --- | --- |
| gitleaks 8.30.1（全历史） | `gitleaks detect --source . --config .gitleaks.toml --exit-code 1` | 通过：no leaks found（101 commits） |
| npm audit（omit=dev） | `npm audit --omit=dev --audit-level=high` | 通过：found 0 vulnerabilities |
| pip-audit（后端环境） | `pip-audit --local --skip-editable` | 发现 2 个包 6 个已知漏洞（`mcp 1.29.0`、`wcmatch 8.5.2`），均为 **semgrep 的传递依赖**（仅 CI 安全扫描工具链使用，不进入运行时镜像，`--local` 扫描了编辑安装的完整 dev 环境）。生产依赖（`pip-audit` 对运行时锁定的可编辑主包）无直接引入；处置：跟踪 semgrep 上游升级（修复版本 mcp≥1.30.0、wcmatch≥11.2），记入 v0.9.0 缺陷清单 P2/备注，不阻塞发布 |

## 5. CI / SBOM（如实说明）

- 分支尚未推送远端、未创建 PR，**GitHub Actions CI / Security workflow 本次未运行**，不标注 PASS；上述第 1–4 节为本地等效复现（Ruff/mypy/pytest/Vitest/typecheck/lint/build/E2E/gitleaks/npm audit/pip-audit）。
- SBOM 由 CI `sbom (syft)` 与 `release.yml` 在推送/发布时生成；本次本地未安装 syft，**未生成 SBOM**，将在推送/发布阶段由工作流产出并附于 Release。
- Docker 镜像构建已通过 E2E 真实栈验证（compose `up -d --build` 成功构建 api/migrate/web 镜像并完成部署测试）。

## 6. 结论

全部本地可执行质量门禁通过；E2E 使用真实数据库数据完成产品验收流程；CI 运行、SBOM 与 GitHub Release 待推送分支后由工作流执行（如实记录，不虚报 PASS）。
