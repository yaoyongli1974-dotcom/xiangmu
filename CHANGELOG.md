# 更新日志 (CHANGELOG)

本文件记录建筑项目管理平台的重要变更。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本遵循语义化版本。

## [v0.11.1] — 2026-12-19 · 可靠性专项：预警自动调度、前端测试稳定性与发布流水线

### R-01 预警自动周期评估闭环
- 新增 CLI：`python -m app.cli.business_alerts evaluate [--tenant-id UUID] [--dry-run]`（`backend/app/cli/business_alerts.py`）；支持全租户 / 单租户重试 / dry-run（事务回滚不落库）、环境变量 `ALERT_SCAN_TENANT_ID`、`ALERT_SCAN_DRY_RUN`、`ALERT_SCAN_TRIGGER_TYPE`；退出码 0/1/2。
- 迁移 `0024_v0111_alert_scheduler` + `0025_v0111_alert_sched_sec`（安全加固：函数 `search_path=pg_catalog`、`public.tenants` 显式限定、owner 显式为 `migration_owner`、保持 PUBLIC 无 EXECUTE 且仅 `app_runtime` 可执行）：窄 SECURITY DEFINER 函数 `app_list_active_tenants()`（仅返回活跃未删除租户 id/code，仅 `app_runtime` 可 EXECUTE）+ `tenants` 上 `p_tenants_scheduler_lookup` 只读策略（`current_user = 'migration_owner'`）；业务表 RLS 不放宽，不引入 BYPASSRLS 连接。
- 每租户独立 Session/事务，`bind_tenant_tx` 绑定 RLS，成功 commit、失败仅回滚该租户并继续其他租户；事务/上下文清理可靠。
- PostgreSQL 会话级咨询锁（固定键）互斥并发扫描：锁冲突返回 `status=skipped_lock` / `error_code=lock_busy`（退出码 0）；连接关闭/进程崩溃自动释放。
- 结构化 JSON 日志：每租户与汇总均含 run_id/started_at/finished_at/duration_ms/trigger_type/tenant_id/scanned_projects/evaluated_projects/generated_alerts/updated_alerts/skipped_alerts/failed_projects/error_code/status 等；SIGTERM/SIGINT 完成当前租户后安全中断（`status=interrupted`）。
- Docker Compose 新增 `alert-scan` 服务（`profiles: ["ops"]`，`scripts/alert_scan/loop.sh`）：默认不启动、可配置间隔（默认 3600s，非法值明确失败）、`ALERT_SCAN_ENABLED=false` 可关闭、不重叠执行、SIGTERM 转发并优雅退出、仅持 `app_runtime` 凭据、只读容器与 `cap_drop: ALL`；不修改 API worker 启动行为，不引入 Celery/MQ。
- 复用既有预警核心与幂等机制（部分唯一索引 + `ON CONFLICT DO NOTHING`），不重写规则计算；v0.11.0 HTTP 主动评估接口保持不变。运行手册：`docs/operations/BUSINESS_ALERT_SCAN.md`。

### R-02 前端测试稳定性
- 根因：`ProjectQualityTab` 的 antd Table/Form 首次渲染在并行 Vitest 负载下偶发超过 Testing Library 默认 1s 的 `asyncUtilTimeout`，并非 409 业务请求或 UI 逻辑竞态。
- 修复（`frontend/src/test/project-quality-tab.test.tsx`）：该文件显式 `configure({ asyncUtilTimeout: 10000 })`；409 用例先 `waitFor` 列表查询完成并等待问题行渲染后再点击复检，同时断言 `submitReinspection` 调用；不修改全局 testTimeout，不删除断言，不跳过测试，不改变 409 业务行为。

### R-10 发布流水线 Release Notes 路径契约
- 新增 `scripts/release_tools.py`：`require-notes`（优先 `docs/releases/<tag>/RELEASE_NOTES.md`，兼容 `docs/RELEASE_NOTES_<tag>.md`；双路径内容冲突明确失败，均缺失/为空明确失败，版本字符串严格校验防路径注入）、`verify-tag`（Tag 不存在或指向错误提交时停止）、`publish`（已存在非草稿 Release 幂等跳过不重复创建、草稿拒绝、创建失败返回失败且可安全重试、不移动/不覆盖 Tag）。
- `.github/workflows/release.yml`：publish job 改用上述脚本：先校验 Tag 指向本次提交，再解析发布说明，最后幂等发布；`needs: [version-gate, images, sbom]` 保持完整门禁，任一前序失败不会标记发布成功；不改动历史 v0.11.0 Tag/Release。
- 新增单元测试 `backend/tests/integration/test_release_tools.py`（覆盖双路径、冲突、缺失、非法版本、Tag 异常、已有 Release、草稿、失败重试等）与 `backend/tests/integration/test_alert_scan_loop.py`（调度循环非重叠、关闭、非法间隔、SIGTERM、失败后继续）。

### 版本与文档
- 版本统一升级 `0.11.1`（`VERSION`、`backend/pyproject.toml`、`frontend/package.json`、`app.main` 版本），`scripts/check_version_consistency.sh` PASS。
- 新增 `docs/releases/v0.11.1/{RELEASE_NOTES,TEST_EVIDENCE,RELEASE_READINESS,FINAL_REPORT}.md`；更新 README、DATABASE_SCHEMA、运维手册与部署文档。

## [v0.11.0] — 2026-12-19 · 施工企业项目经营决策、成本风险预警、资金计划与合同变更影响

### 统一经营指标服务 (ADR-001/002)
- 新增 `app/modules/workbench/metrics.py` 作为唯一经营指标计算入口；企业经营指标采用批量 SQL 聚合，避免 N+1。
- **P0 F-1 修复**：`/workbench/enterprise` 接入 v0.10 成本四区（预算/承诺/实际/支付）与有效预算版本；实际成本 = 业务实际 + 历史手工实际；未履约承诺不计入实际成本；`confirmed_cost_amount`/`registered_gross_margin` 口径统一。
- **P0 F-4 修复**：前端 `ProjectBusinessWorkspace` 经营接口仅由 `business.read` 控制，四区仍由 `cost.read` 控制；移除 `business.read || cost.read` 错误判定。
- EAC 承诺法：`EAC = max(actual + open_commitment, actual)`；预计毛利 = 当前有效合同额 - EAC（`basis=commitment` 管理预测口径，非会计利润），返回 `assumptions` 与 `data_completeness`。
- 成本四区 `cost_quadrants` 承诺统计包含已完全履约（closed）的承诺，使其仍计入承诺总额（open=0），不破坏 v0.10 口径。

### 经营驾驶舱 (P1-A)
- 新增 `GET /workbench/enterprise/{overview,projects,cost-ranking,risk-ranking}` 与 `GET /projects/{id}/business/{overview,profit-forecast,cost-trend,cost-variance}`。
- 旧接口 `/workbench/enterprise`、`/workbench/projects/{id}/business`、`/projects/{id}/business-summary` 保留兼容（deprecated）。

### 成本偏差与持久化预警 (P1-B)
- 新增 `cost-variance`（project/category/wbs/source 维度）与 `cost-trend`（按 `cost_entries.occurred_at` 月度/周度）。
- 迁移 `0021_v011_alert_tables`：新增 `business_alert_rules` / `business_alert_instances` / `business_alert_events`（RLS ENABLE+FORCE、租户不可变触发器、events append-only、部分唯一索引去重活跃预警），内置 11 条规则种子（`COST_BURN_EXCEEDS_PROGRESS`、`OPEN_COMMITMENT_GROWTH` 默认禁用）。
- 状态机 `OPEN/ASSIGNED/ESCALATED/RESOLVED/RECOVERED/CLOSED`，非法流转 409 `invalid_state`；每次变更写事件并审计；并发评估依赖唯一索引 `ON CONFLICT DO NOTHING`。
- 新增 `GET/POST /projects/{id}/business/alerts...`（查看 `business.alert.read`，处理 `business.alert.manage`）。

### 资金计划与应付账龄 (P1-C, ADR-003)
- 新增 `GET /projects/{id}/cash-planning/{overview,aging,forecast}`：五档账龄、`group_by=partner|cost_type|source_domain`、30/60/90 天资金预测。
- 不新增应付付款计划表；同一应付仅计一次（已批准仅决定时间分布，申请中仅展示，未履约承诺仅针对尚未形成应付部分，标注 `basis=forecast_payment` 与假设/完整度）。

### 合同/采购/分包/劳务变更影响 (P1-D, ADR-008)
- 迁移 `0023_v011_change_effective_at`：为 `purchase_order_changes` / `subcontract_changes` / `labor_contract_changes` 新增 `effective_at`，回填历史已批准记录为 `reviewed_at`；审批通过时写入 `effective_at`。
- 新增 `GET /projects/{id}/business/change-impacts` 与 `.../{domain}/{change_id}`：四域聚合、只读预算影响、合同收款计划对比、采购/分包/劳务 `payment_plan_impact.applicable=false`。
- 前端在采购订单、分包合同、劳务合同页面补齐变更列表/新建/提交/审批/驳回/快照/生效时间。

### WBS 成本最小范围 (P1-E, ADR-009)
- 新增 `GET /projects/{id}/business/wbs-costs` 与 `.../wbs-costs/{wbs_id}`：基于 `four_quadrants(group_by='wbs')` 内存树汇总，包含未分配与历史手工成本；无可靠进度数据时进度字段返回 null（ADR-004 保留）。

### 权限 (ADR-005)
- 迁移 `0022_v011_permissions`：新增 `business.alert.read`、`business.alert.manage`、`business.cashflow.read`，权限总数 111 → 114；内置角色 tenant_owner/tenant_admin 全量、project_manager 新增三项，viewer/member/quality_inspector 不自动授予。

### 前端与文档
- 项目经营工作区新增经营总览/成本偏差/成本预警/资金计划/WBS 成本/变更影响/经营预测 Tab（`?tab=` 深链）；企业工作台新增预算/承诺/实际/已支付/应付未付指标卡与成本偏差、资金压力排行。
- 更新 README、RBAC_MATRIX（114 项）、DATABASE_SCHEMA（迁移 head 0023）、API_CONTRACTS（v0.11 接口与权限）。
- 新增 `docs/releases/v0.11.0/` 实施交付报告 7 篇。

### 测试
- 后端新增 `tests/integration/test_v011_business.py`（12 项）及迁移/RLS/权限期望更新；前端新增 `src/test/v011-business.test.tsx`。

## [v0.9.1] — 2026-12-17 · 数据完整性、财务权限边界与发布证据加固

以 v0.9.0 发布版本（合并提交 `02ae532`）为基线的定向可靠性加固，不新增 v0.10.0 业务能力。

### 收款幂等安全（迁移 `0018_v091_receipt_fingerprint`）
- `payment_receipts` 新增 `request_fingerprint`（SHA-256，覆盖合同/付款计划/收据编号/金额/日期/方式/参考号/备注），迁移回填历史行。
- 同租户同 `Idempotency-Key` 仅在**完整请求内容一致**时返回原收款记录；合同、付款计划、金额、日期、收据编号或其他字段不同一律 409 `idempotency_key_conflict`，并在 `details.mismatched_fields` 指出不一致字段。
- 并发唯一约束冲突后重新读取并按指纹判定（不再返回笼统 `receipt_exists`）；同 Key 并发相同请求只产生一笔收款，并发不同请求仅一个成功。
- 冲销保留原记录；冲销后原 Key 重试返回同一条已冲销记录（不再新增），冲销重复提交 409。
- 前端收款登记在 409 时展示专用冲突提示（含不一致字段）、保留用户输入并自动轮换幂等键。

### 合同/付款计划/收款一致性
- 合同变更更新与提交均对合同行加锁；提交阶段重新计算并校验 `proposed_amount >= 0`（422 `negative_proposed_amount`），不再信任草稿期数值。
- 变更审批在计划总额校验之外增加“有效收款 ≤ 新合同金额”直接校验（409 `change_below_received`，纵深防御）。
- 补充付款计划修改的 `plan -> contract` 锁顺序说明，与收款登记 `contract -> plan` 共用合同行串行化。
- 新增跨模块一致性测试：变更提交/审批与最终数据库状态、冲销恢复待收款与计划剩余、计划超合同拦截。

### 财务与经营权限边界（F-091-09）
- 财务/经营可见项目集合按**能力**计算：租户级授权仅覆盖本人 active 项目成员关系；项目级授权仅覆盖被授予项目；裸项目成员身份不再默认获得财务明细。
- 付款计划与收款读/写分别要求 `payment.read` / `payment.manage`（原先复用 `contract.read` 作为读门槛），成本按 `cost.read/manage/confirm`。
- `business.read` 仅提供经营汇总，不授予合同/收款/成本明细（403/404）。
- 新增 7 组 RBAC 矩阵测试（6 类角色 × 9 项能力、project_id 篡改、对象 id 猜测、跨租户）。

### RLS 运行时证据
- 新增 `tests/security/test_v091_rls_runtime_evidence.py`：以真实 `app_runtime`（非 owner、无 BYPASSRLS）对 8 张 v0.9.0 业务表逐表验证 RLS/FORCE/策略、跨租户读写删、无上下文、连接池复用重置、租户不可变触发器、append-only 历史与 TRUNCATE 拒绝，证据落 `docs/releases/v0.9.1/evidence/rls-runtime-evidence.json` 并渲染 `RLS_RUNTIME_EVIDENCE.md`。
- `tests/security/test_rls_runtime_role.py` 的 `TENANT_TABLES` 补齐 8 张新表。

### 文档与发布治理
- README 测试统计与版本统一；`docs/RBAC_MATRIX.md` 升级到 v0.9.1（77 项权限、新增 §7 财务/经营授权范围）；`docs/roadmap/{VERSION_PLAN,RELEASE_ROADMAP}.md` 按实际交付校准，明确成本四区/采购/分包/材料/劳务/应付付款顺延 v0.10.0。
- 版本号统一 `0.9.1`（VERSION / backend pyproject / 后端版本元数据 / 前端 package.json + lock）。
- 新增 `docs/releases/v0.9.1/` 基线审计、实施、测试、RLS 证据、安全、数据完整性、RBAC 验证与最终验收报告。

## [v0.9.0] — 2026-12-16 · 企业经营工作台、合同/收款闭环与项目成本基础

### v0.8.1 前置门禁（已先行交付）
- 文档服务端搜索/筛选与 `created_at+id` 游标分页；工作台租户管理员/项目成员数据范围；LocalStorage 暂存租户隔离与上传租约；版本一致性与发布文档修正。详见 `docs/releases/v0.8.1/REVIEW_REPORT.md`。

### 合同管理（contracts）
- 迁移 `0017_v090_business` 新增 `contracts`、`contract_versions`、`contract_changes`、`payment_plans`、`payment_receipts`、`cost_categories`、`project_cost_records`、`cost_record_history`，全部 RLS ENABLE+FORCE、复合外键、CHECK、索引、不可变租户触发器；历史表 append-only GRANT。
- 合同创建/草稿编辑/提交/审核生效；仅 draft 可编辑；审核通过写 v1 版本快照；重复审核 409。
- 合同变更 draft→submitted→approved/rejected；仅 active 合同可变更；变更审批通过同事务锁合同、更新 `current_amount`、追加版本、写审计；变更金额可正负，`proposed_amount>=0`；计划总额超过新合同金额时拒绝变更。
- 权限新增 `contract.read/manage/review`、`payment.read/manage`、`cost.read/manage/confirm`、`business.read`（共 9 项，目录 77 项），迁移 0017 授予内置角色。

### 付款计划与收款
- 付款计划总额受当前合同金额约束；状态按日期与剩余金额派生（pending/partially_received/received/overdue/cancelled）。
- 收款登记行锁合同、支持 `Idempotency-Key`（租户唯一）、计划/合同上限校验、`receipt_no` 唯一；冲销保留原记录并记录原因；禁止超额/重复收款。
- 待收款 = 当前合同金额 - active 收款合计；人工登记不宣称为银行确认流水。

### 项目成本基础
- 租户成本分类（默认 7 类惰性预置，可新增/修改/归档）；成本记录 draft→submitted→confirmed→reversed；仅 draft 可编辑；确认后不可覆盖，冲销保留历史；`cost_record_history` 追加式快照。
- 项目成本汇总输出 confirmed/unconfirmed/reversed/total 及按分类统计。
- 项目经营指标：当前合同金额、累计有效收款、待收款、累计确认成本、未确认成本、登记口径毛利（明确不等同财务利润）。

### 企业经营工作台
- 新增 `GET /api/v1/workbench/enterprise` 与 `GET /api/v1/workbench/projects/{id}/business`：真实合同/计划/收款/成本/项目数据聚合，按租户管理员/项目成员过滤，空数据返回 0。
- 经营风险：合同缺失/信息不完整、付款计划逾期、应收逾期、待确认变更、成本超合同额、项目状态异常。
- 项目详情新增经营信息，前端新增经营工作台、合同列表/详情、收款管理、成本管理页面与权限感知菜单。

### 测试与文档
- 新增 `backend/tests/integration/test_v090_business.py`、`test_v090_integrity.py`（并发审批、并发收款、幂等、成本分类/历史、RLS 直连与 append-only）、`tests/db/test_v090_migration.py`（v0.8.0→v0.9.0 升降级保留数据）。
- 更新能力矩阵、领域/API/数据库设计、模块边界/数据所有权/文件存储等架构文档；版本号统一 `0.9.0`。

## [v0.8.1] — 2026-12-16 · v0.9.0 前置质量门禁

### 文档服务端搜索与稳定游标分页（GATE-081-01）
- `GET /api/v1/documents` 新增服务端筛选：`keyword`（文件名 ILIKE，转义通配符）、`status`、`content_type`、`scope=all|public`；
  排序固定为 `created_at DESC, id DESC`；新增游标参数 `cursor`（base64url JSON 含 `created_at` + `id`），返回 `next_cursor`；
  保留 `page/page_size`（上限 `MAX_PAGE_SIZE=100`）兼容 offset 分页。非法游标返回 422 `invalid_cursor`。
- 授权范围继续由 `documents/access.py` 决定：项目资料需 active 项目成员 + 合并权限，跨租户/越权仍 404；`scope=public` 只返回公共文件。
- 前端 `DocumentCenterPage` 移除浏览器内过滤：搜索词、项目、scope 均传入后端；游标前后翻页并重置分页状态；
  “项目资料”未选项目时显示提示且不发起查询，避免误展示全部可见项目资料。

### 工作台租户级 / 项目级数据范围（GATE-081-02）
- `GET /api/v1/workbench/summary` 新增门禁：租户级 `workbench.read` 或 active 项目角色授予 `workbench.read` 均可访问。
- 聚合服务改为按主体过滤：`tenant_owner`/`tenant_admin` 查看租户级汇总（`scope=tenant`）；
  普通用户仅聚合其 active `ProjectMembership` 项目（`scope=projects`），项目数量、名称、逾期任务、问题、里程碑、最近项目均按同一范围过滤，
  无项目成员关系时为 0，不因总量/筛选参数泄露无权项目数据。响应新增 `scope` 字段。

### LocalStorage 临时文件隔离与上传租约（GATE-081-03）
- 暂存文件改为 `.tmp/<tenant_scope>/<uuid>.part`，与上传键首段租户绑定；写入期间维护 `.lease` 租约（分块刷新 mtime）并登记进程内活跃集合。
- 清理仅删除超时且无活跃租约/进程内活跃标记的 `.part` 及其租约；租户对账 `POST /gc/reconcile` 只扫描/清理本租户目录（`cleanup_tmp(tenant_id=...)`），
  不再误删其他租户临时文件；`cleanup_tmp(tenant_id=None)` 保留为全局运维清理入口。重复执行幂等，正式对象不受影响，对账操作继续写审计。

### 版本信息与发布文档一致性（GATE-081-04）
- 版本号统一为 `0.8.1`：`VERSION`、`backend/pyproject.toml`、`backend/app/main.py`、`frontend/package.json`、`frontend/package-lock.json`。
- `frontend/src/components/AppShell.tsx` 页脚不再硬编码版本，改为构建注入 `__APP_VERSION__`（`vite.config.ts` / `vitest.config.ts` 从根 `VERSION` 读取）。
- 修正 `README.md` 当前版本与能力说明、`docs/roadmap/VERSION_PLAN.md` 交付校准；修正 `docs/releases/v0.8.0/REVIEW_REPORT.md` 与
  `docs/RELEASE_NOTES_v0.8.0.md` 中与实际 Git 不符的 Tag/基线 SHA（实际 `v0.8.0` annotated tag 对象 `4d4fb3a5` → `edd4610`）。

### 测试
- 新增 `backend/tests/integration/test_v081_gates.py`（3 用例：文档搜索/游标/范围/跨租户、工作台管理员/项目成员/无权范围、租户暂存清理与租约保护）。
- 前端 `document-center.test.tsx` 补齐服务端搜索、游标翻页、未选项目提示用例。
- 后端 338 passed（真实 PostgreSQL 17）；ruff / mypy strict 通过；前端 typecheck / lint / vitest 通过；版本一致性脚本通过。

## [v0.8.0] — 2026-12-16 · 文档生命周期、项目级数据权限、工程证据完整性与存储可靠性

### 文档项目级授权（V080-01）
- 新增 `backend/app/modules/documents/access.py`：公共文件（`project_id IS NULL`）仅租户权限；项目文件需 active 项目成员 + 合并权限；跨租户/同租户无权统一 404 并审计 `security.denied`。
- `documents/router.py` 新增 `document_access` 端点门（允许租户权限或项目角色权限通过，再由行级判定）。
- `GET /documents` 不带项目只返回公共文件 + 可访问项目文件（`total` 同口径）；下载/删除/上传均按文件/项目行级授权；移除项目成员后立即失效。

### 文件生命周期与引用保护（V080-02）
- `FileObject.status`（迁移 0016）：`active/pending/deleting/deleted/failed/orphaned`。
- `delete_document`：`FileObject FOR UPDATE` + 有效 `EntityAttachment` 计数；有引用 → 409 `file_in_use`（`details.reference_count`）。
- `create_attachment`：同锁序加行锁，要求项目文件（公共文件不可作证据）。
- `list_attachments` 返回 `file_status/file_accessible`；下载要求 `status='active'` 与列表一致。
- 证据 `entity_type` 扩展为 9 类（含 `project`、`commissioning_task/item`、`acceptance`），并删除 0014 遗留的旧 5 类约束。

### GC 并发安全与可观测性（V080-03）
- `gc.execute` 逐 job 独立事务 + 行锁；有引用标记 `protected`（`protected_at/reason`）永不删除；返回 `protected/missing/retried/duration_ms/worker`。
- 新增 `gc.run` 审计统计与 `GET /gc/runs`；`scan` 返回 `protected`。

### 上传内容校验与存储可靠性（V080-04 / V080-05）
- 新增 `documents/content_check.py`：Magic/内容特征 + MIME + 扩展名一致性；拒绝 SVG/HTML/脚本/可执行/宏文档；OOXML 校验 zip 入口与宏。
- `LocalStorage`：`fsync`、`hash_file`、`list_keys`、`cleanup_tmp`；存储键禁止 `.tmp` 前缀。
- 新增 `documents/reconcile.py` 与 `POST /gc/reconcile`（默认只读；修复仅安全动作；孤儿删除需显式 `allow_orphan_delete` 且限本租户前缀）；新增只读脚本 `backend/scripts/scan_document_integrity.py`。

### 前端（V080-07）
- 新增“文档中心”页面（`frontend/src/pages/DocumentCenterPage.tsx`）：公共/项目资料视图、搜索、上传、下载、删除确认与 409 引用保护提示、403/404 提示、文件状态展示。
- `api/documents.ts` 新增 `listDocuments/deleteDocument` 与错误分类；`EvidencePanel` 展示文件异常状态并禁用异常文件下载；导航与路由注册 `/documents`。

### 数据库与测试（V080-08 / V080-09）
- 迁移 `0016_v080_document_lifecycle`（加法式，可降级）。
- 新增测试：`test_v080_document_permissions.py`(4)、`test_v080_document_lifecycle.py`(4)、`test_v080_gc_storage.py`(6)、`test_v080_content_security.py`(5)、`test_v080_evidence_chain.py`(1)、`test_v080_document_lifecycle_db.py`(2) 及前端 `document-center.test.tsx`(5)、E2E `v080-document-lifecycle.spec.ts`(2)。
- 版本号统一 0.8.0。

## [v0.7.0] — 2026-12-16 · 项目级角色权限生效 + 设备型号 / 位置层级主数据

在 v0.6.0 履约闭环之上，修复 GAP-060-001 使项目级角色权限真实生效，并落地 ADR-022 设备型号主数据
与 ADR-023 位置层级两张**项目级**主数据表。不新建模块，全部落在既有 `equipment` 模块与权限判定层。

### 新增：项目级角色权限生效（GAP-060-001，两层机制，已修复）
- 实现在 `backend/app/core/tenant_dependencies.py`：
  - `project_access(permission)`：路径含 `{project_id}` 的路由用。先 `ensure_project_in_tenant`
    （跨租户/不存在 → 404），再把该用户在该项目上 active 的 project-scope 角色权限**合并**进 principal
    （`project_roles_permissions`），最后 `_check_permission`；拒绝审计 resource 为 `project:{project_id}`。
  - `project_access_by_row(path_param=…, resource_type=…, label=…, permission=…, resolve=…)`：
    资源 id 型路由（无 project_id 路径参数）用。从 `Request.path_params` 取 id → 按 `(id, tenant_id)`
    查行的 project_id → 查不到 = 404 `{label} not found`（跨租户与不存在统一 404，不泄露存在性）
    → 合并项目权限 → `_check_permission`。
- **权限是加性的**：租户级权限仍然有效（tenant `member` 在非自己项目上仍可 read，但不能 execute/manage）；
  移除项目成员（status=removed / deleted_at）后项目权限**即时失效**。
- `load_permissions` 原有 project 分支 SQL bug（`project_membership_id` 与 `membership_id` 同时 AND，
  永远查空）已修正。
- 已改造路由：8 个 router 共 68 处资源 id 路由（equipment 14、commissioning 10、engineering 2、
  issues 13、quantity 13、tasks 8、wbs 7、attachments 1）+ 所有带 `/projects/{project_id}` 的路由（第一层）。
- 测试证据：`backend/tests/integration/test_v070_project_roles.py` 4 个用例（project_manager 只在自己项目
  拿到 wbs.manage；quality_inspector 项目成员可读可提交验收但**不能自签**；移除成员后立即 403；
  资源 id 路由行级权限 + 跨租户 404 + 加性不回退）。

### 新增：设备型号主数据（GAP-060-002 / ADR-022）
- 新表 `equipment_models`（**项目级**主数据，非租户级）：code(64，项目内唯一)/name/manufacturer/model_code/
  category/spec/interfaces/capabilities/spec_version/status(active|archived)/remark/creator_user_id/deleted_at
  （软删除）；复合外键 `(project_id,tenant_id)→projects`；RLS ENABLE+FORCE + 策略
  `p_equipment_models_tenant_isolation` + tenant-immutable 触发器。
- `equipment.model_id` 可空列 + 单列索引 + **复合外键 `(model_id,tenant_id)→equipment_models(id,tenant_id)`**
  （跨项目引用被 DB 拒绝）。
- 既有自由文本列 `Equipment.model/brand/spec` **保留不删**（兼容存量数据与导入），`model_id` 可选。
- 权限 2 个：`equipment.model.read`、`equipment.model.manage`；API 5 个：
  `GET/POST /projects/{id}/equipment-models`、`GET/PATCH/DELETE /equipment-models/{model_id}`。
- `PATCH` 可改 `status`（archive/restore），code 不可变；被 equipment 引用时拒绝删除。
- 错误码：`equipment_model_code_exists`(409)、`equipment_model_in_use`(409，details 含 equipment_count)、
  `model_not_found`(422)、`model_project_mismatch`(422)。
- 不建「适用工程系统」关联表（YAGNI，记为后续版本候选）；租户级共享型号目录**延后**
  （项目级是刻意决策，理由见 ADR-022）。

### 新增：位置层级（GAP-060-003 / ADR-023）
- 新表 `locations`（**项目级**树）：code(64，项目内唯一)/name/parent_id/location_type
  （building|floor|area|room|equipment_room|outdoor|other，默认 room）/path（物化路径，形如 `B1/F1/R101`，
  项目内唯一）/sort_no/status(active|archived)/remark/deleted_at。
- **复合父外键 `(parent_id,project_id,tenant_id)→locations(id,project_id,tenant_id)` ON DELETE RESTRICT**
  （比 engineering_systems 的 `(parent_id,tenant_id)` 更强：跨项目父子直接被 DB 拒绝）；CHECK 禁自环；
  索引 `(project_id,parent_id)`、`(project_id,location_type)`。
- `location_points.location_id` 可空列 + 复合外键 `(location_id,project_id,tenant_id)→locations(...)`；
  既有自由文本列 `LocationPoint.floor/area/room/location` **保留**。
- 移动节点（改 parent_id）会**同步重算自身与全部后代的 path**；移动到自己后代 → 422 `location_parent_invalid`。
- 删除三重保护：有子节点 → 409 `location_has_children`；被点位引用 → 409 `location_in_use`；否则软删除。
- 权限 2 个：`location.read`、`location.manage`；API 5 个：
  `GET/POST /projects/{id}/locations`、`GET/PATCH/DELETE /locations/{location_id}`。
- 错误码：`location_code_exists`(409)、`location_parent_invalid`(422)、`location_has_children`(409)、
  `location_in_use`(409)、`location_not_found`(422)、`location_project_mismatch`(422)。

### 变更
- 权限目录 64 → **68**：新增上述 4 个权限码，**只授予** `tenant_owner`/`tenant_admin`/`project_manager`
  （内建）；`quality_inspector`/`member`/`viewer` **不授予**（与它们本就不含 equipment.* 一致）；
  `tests/unit/test_rbac.py` 校验目录一致性。
- 版本号全部 0.7.0：`VERSION`、`backend/pyproject.toml`、`frontend/package.json`、
  `frontend/package-lock.json`（顶层 version）、`backend/app/main.py` FastAPI version、`README.md` 第 5 行；
  `bash scripts/check_version_consistency.sh` → PASS (0.7.0)。

### 数据库（迁移 `0015_v070_master_data`，revision `0015_v070_master_data`，down `0014_v060_commissioning`）
- 新表 2 张（`equipment_models`、`locations`）：全部 ENABLE+FORCE RLS、租户隔离策略、tenant_id 不可变
  触发器；downgrade 对称（删权限 → 删 FK/索引/列 → drop 表）。
- 迁移测试常量已同步：fresh_install / upgrade / v050_upgrade_drill / v060_upgrade_drill / rls_migrations /
  test_project_flow 的 HEAD=0015、tables+2、policy_tables+2、permission_count=68、TENANT_TABLES+2。

### 已知限制（如实登记）
- 行级项目权限**未覆盖**：`documents`（`FileObject.project_id` 可为空，按行判项目会把租户级文件误判 404）、
  `audit`、`gc`、`organization`、`tenancy`、`identity`、`workbench` 汇总类端点——这些本就是租户级主数据/
  管理操作，保持 `tenant_access`，登记为后续版本项。
- 租户级共享型号目录延后（项目级是刻意决策）；设备型号不建「适用工程系统」关联表（后续版本候选）。
- 固定 2 个低优先级后续项：行级项目权限未覆盖 `documents`（GAP-070-001）、邀请端点不接受 project-scope 角色（GAP-070-005）。

### 测试
- 后端 **313 passed in 72.14s**（基线 297 + 新增 16：`tests/integration/test_v070_project_roles.py` 4、
  `tests/integration/test_v070_master_data.py` 3、`tests/db/test_v070_constraints.py` 8、
  `tests/db/test_v070_upgrade_drill.py` 1）。
- `.venv/bin/python -m ruff check app tests` → All checks passed；
  `.venv/bin/python -m mypy app` → Success: no issues found in 106 source files。
- 命令：`cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 .venv/bin/python -m pytest -q tests`。
- 前端：`npm run lint` exit 0；`npm run test` **54 passed（15 文件）**（基线 44 + 新增 10：
  `src/test/engineering-masterdata.test.tsx`）；`npm run typecheck` exit 0；`npm run build` ✓ 3.44s。
- E2E（真实栈 `WEB_PORT=18080`）：**17 passed（51.4s）**（基线 16 + 新增 1：`e2e/v070-masterdata.spec.ts`）。
- 性能（`backend/scripts/perf_v070.py`）：13 端点 × 30 次采样，0 错误；型号列表 p50 11.67ms、位置列表
  p50 12.19ms（均 11 查询/请求）；履约汇总 34 查询/请求、p50 31.33ms（v0.6.0 修复 N+1 后 32）。
- 安全：pip-audit 6 漏洞 / 2 包（`mcp`、`wcmatch`，均为本地 venv 中 semgrep 的传递依赖，不在
  `pyproject.toml` 运行时依赖内）；`npm audit --omit=dev` 0 vulnerabilities；semgrep `p/python`
  ERROR 规则 0 findings（106 文件）；gitleaks/filesystem-scan/sbom 由 CI 取证。

## [v0.6.0] — 2026-12-16 · 专业施工履约闭环（调试测试 / 整改复测 / 验收）

在 v0.5.0 工程分解与执行工作台之上，交付弱电智能化专业履约闭环：**调试测试 → 整改复测 → 验收**，
全部复用既有设备/点位/WBS/施工记录/问题整改对象，不建平行模型。

### 新增：调试测试（commissioning 模块）
- 新模块 `backend/app/modules/commissioning/`（models/schemas/service/router），挂载于 `app/main.py`。
- 新表 `commissioning_tasks`（任务编码项目内唯一、对象复合外键、`version` 乐观锁、
  status/result 一致性 CHECK）、`commissioning_items`（检查项，`(task_id, seq)` 唯一、`required` 必检项）、
  append-only `commissioning_history`（运行时角色仅 INSERT/SELECT）。
- 状态机：调试任务 `planned → passed/failed/blocked/cancelled`（执行中转 `executed` 后解析结论）。
- 关键规则：任务级 FAIL 必须同事务关联质量问题（DB CHECK `commissioning_tasks_failure_requires_issue`）；
  复测 `POST /commissioning/tasks/{id}/retest` 新建任务行，原行结论永不改写。

### 新增：分项验收与履约汇总
- 新表 `acceptances`：`draft → submitted → accepted/rejected`，恰好一个被验收对象
  （系统/点位/设备三选一，DB CHECK）；验收前置条件在 `submit` 与 `decide` 各校验一次；
  提交人不能签署自己的验收（422 `acceptance_self_review_forbidden`）；`version` 乐观锁。
- `GET /projects/{id}/compliance`：五类履约指标（任务完成、调试验收、问题关闭、验收等分项比率与
  各自计数）**独立输出，无总分**，与 v0.5.0 工作台指标口径分离。
- 证据挂接：`entity_attachments` 的 entity_type CHECK 扩展至
  `commissioning_task`/`commissioning_item`/`acceptance`（只放宽不收紧）。

### 数据库（迁移 `0014_v060_commissioning`，revision `0014_v060_commissioning`）
- 新表 4 张（`commissioning_tasks`、`commissioning_items`、`commissioning_history`、`acceptances`）：
  全部 ENABLE+FORCE RLS、租户隔离策略、tenant_id 不可变触发器；`commissioning_history` 为 append-only
  （app_runtime 仅 SELECT/INSERT，REVOKE UPDATE/DELETE/TRUNCATE）；downgrade 对称。
- `project_issues` 新增 3 列 `system_id`/`point_id`/`equipment_id`（可空，复合外键同 project+tenant，
  带索引），问题可直接挂到被验收对象。
- 权限种子 59 → **64**，新增 `commissioning.read`、`commissioning.manage`、`commissioning.execute`、
  `acceptance.read`、`acceptance.manage`；owner/admin/project_manager 全部 5 个，
  `quality_inspector` = commissioning.read+execute+acceptance.read+manage，member/viewer = 两项 read。

### 新增 API（前缀 `/api/v1`，`app/modules/commissioning/router.py`）
- `GET/POST /projects/{id}/commissioning/tasks`、`GET/PATCH /commissioning/tasks/{id}`、
  `POST /commissioning/tasks/{id}/execute|cancel|retest`、`GET /commissioning/tasks/{id}/history`、
  `GET /projects/{id}/compliance`、`GET/POST /projects/{id}/acceptances`、
  `GET/PATCH /acceptances/{id}`、`POST /acceptances/{id}/submit|decide`。
- 稳定错误码：`commissioning_invalid_transition`、`commissioning_failure_requires_issue`、
  `commissioning_required_item_missing`、`commissioning_duplicate_item`、`commissioning_item_mismatch`、
  `commissioning_object_mismatch`、`acceptance_preconditions_unmet`、`acceptance_self_review_forbidden`、
  `acceptance_status_conflict`、`acceptance_version_conflict`。

### 变更
- 版本号 0.5.0 → **0.6.0**（`VERSION`、`backend/pyproject.toml`、`frontend/package.json`、
  `backend/app/main.py` FastAPI version）。

### 已知限制（如实登记）
- project-scope 内建角色（如 `quality_inspector`）的权限当前不进入权限判定
  （`app/core/tenant_dependencies.py` 的 `load_permissions` 未传 `project_membership_id`），
  本版受控绕过（使用 tenant-scope 自定义角色），登记为 GAP-060-001，目标 v0.7.0。

### 测试
- 后端 **297 passed**（基线 259 + 新增 38）；ruff / mypy --strict 全绿。

## [v0.5.0] — 2026-12-15 · 工程分解 / 工程量 / 执行工作台 / 附件生命周期 GC

在 v0.4.1 可靠基线之上，补齐施工企业核心业务主线：**项目 → WBS 工程分解 → 工程量 → 施工任务 →
现场执行 → 质量整改 → 进度统计 → 证据归档**，并落地受控、可审计的附件物理回收。

### 新增：工程分解（WBS）
- 新表 `wbs_nodes`（同项目 code 唯一、parent 复合外键同项目同租户、status/version、CHECK 类型集合）
  与 append-only `wbs_node_history`（before/after JSONB）。
- 节点类型：`phase|building|floor|area|work_package|other`；树查询 / 子树 / 父路径 / 移动 / 归档 / 变更历史。
- 移动与创建使用项目级事务 advisory lock：拒绝移动到自身或自身后代、拒绝挂接跨项目父节点、
  被工程量或施工任务引用的节点不可归档（422 `wbs_node_in_use`），树深度上限 50。
- 施工任务新增 `wbs_node_id`（复合外键，可空）与筛选参数。

### 新增：工程量管理
- 新表 `quantity_items`（计划/批准/完成量 `Numeric(18,4)`，`completed ≤ approved` CHECK、`version` 乐观锁、
  单位字典校验、无浮点）、`quantity_revisions`（append-only 变更历史）、
  `quantity_progress_entries`（完成量申报，状态 declared/confirmed/rejected/cancelled，entry_no 唯一）、
  `quantity_progress_history`、`task_quantity_links`。
- 流程：申报 → 确认（他人复核，422 `quantity_self_review_forbidden`）→ 完成量累计 + 版本递增；
  超量确认返回 409 `quantity_overrun`；基准已批准不可直接覆盖（409 `quantity_baseline_locked`）。
- 任务完成率与工程量完成率分别统计，互不推导。

### 新增：项目执行工作台
- `GET /workbench/projects/{id}/execution`（`workbench.read`）：项目偏差天数（自然日）、WBS/任务/工程量/
  施工记录/质量问题真实聚合、我的待办、风险提示；全部服务端聚合、租户与项目过滤。
- 前端「执行工作台」「工程分解」标签页（真实数据、权限门控、分页与空/错/载入态）。

### 新增：附件生命周期与安全 GC（v0.4.1 P2-03 落地）
- 新表 `file_gc_jobs`：candidate → pending → leased → deleting → deleted，
  异常态 failed_retryable / failed_terminal / cancelled / protected；`SKIP LOCKED` 原子领取 + 租约 +
  有上限指数退避重试 + 幂等删除 + 逐条审计。
- 业务 `DELETE /documents/{id}` 改为**仅元数据**软删除（`physical_reclaim=deferred_to_gc`，ADR-004）；
  物理回收只能经 `gc.admin` 端点或 `backend/scripts/gc_admin.py`（`execute` 必须 `--confirm`）执行。
- 候选发现基于数据库事实（无 active 引用、软删除且宽限期已过、未被保留、路径与租户一致）；
  默认 dry-run，删除前二次核验，本地存储删除拒绝 symlink 与路径穿越。
- 新增权限 `gc.admin`（仅 tenant_owner / tenant_admin），普通项目角色访问 `/gc/*` 一律 403。

### 数据库（迁移 `0013_v050_project_execution`）
- 新表 8 张 + `project_tasks.wbs_node_id`；全部 ENABLE+FORCE RLS、租户隔离策略、tenant_id 不可变触发器、
  复合外键与必要索引；权限种子 53 → **59**（wbs.read/manage、quantity.read/manage/approve、gc.admin）。
- 空库直迁与 v0.4.1 数据升级演练均通过，既有数据无损，GC 不产生任何自动删除任务。

### 测试
- 后端 **259** 项（含 GC 权限门/回收链路、工程量并发竞争/超量、WBS 并发移动/重复编码、跨项目绑定）；
  前端 **38** 项；e2e **15/15**（新增 `v050-execution.spec.ts` 全链路）；ruff / mypy --strict 全绿。
- 性能基线 `artifacts/perf-v050-baseline.json`（1900 WBS 节点、5000 工程量、5000 任务）：
  全部探针 0 业务错误，p95 ≤ 254 ms。

## [v0.4.1] — 2026-12-15 · 可靠性修复：状态机旁路、权限边界、ORM 漂移与并发完整性

针对 v0.4.0 施工与质量闭环的可靠性专项。**不新增业务模块，保持 API 兼容**；仅收紧非法路径与补齐数据库约束。

### 修复（P1）
- **任务完成旁路（P1-01）**：PATCH 进度到 100% 不再静默完成；与状态转换、审核通过共用同一完成校验（前置依赖全部完成 + 已确认施工记录，持 `construction.task.review` 者可豁免）。不满足返回 422 `task_completion_evidence_required`。
- **质量问题通用接口旁路（P1-02）**：质量类问题禁止通过 `POST /issues/{id}/transition` 直接关闭/解决，必须走指派→整改→复检→验收专用状态机（422 `quality_transition_forbidden`）；风险类问题保留 legacy 流程。
- **任务负责人租户边界（P1-03）**：负责人/复核人/执行人必须是当前租户有效成员且账号启用（422 `assignee_not_in_tenant` / `assignee_inactive`）；重新分配写审计。
- **ORM 与数据库漂移（P1-04）**：修正设备/点位/施工记录/问题的组合外键与 `uq_*_id_project_tenant` 声明，移除 0011 已删除的旧外键；数据库结构无需重复变更。
- **设备-点位绑定项目完整性（P1-05）**：迁移 `0012` 为 `equipment_point_bindings` 增加 `project_id` 并改为 `(equipment_id, project_id, tenant_id)` / `(point_id, project_id, tenant_id)` 组合外键，数据库层阻断同租户跨项目绑定。

### 修复（P2）
- **附件并发重复（P2-02）**：新增部分唯一索引 `uq_entity_attachments_active`（`deleted_at IS NULL`），重复/并发挂接返回稳定 409，不再产生重复 active 链接。
- **提交时间语义（P2-04）**：`submitted_at` 统一为“当前轮次提交时间”；施工记录退回时清空。历史由状态历史表保留。
- **复检轮次绑定（P2-05）**：验收关闭必须绑定当前 `current_reinspection_id` 且属于当前整改轮次，历史通过记录不可复用。
- **依赖图并发（P2-01）**：带依赖建任务使用项目级事务 advisory lock，检查与写入原子化（纵深防御）。
- **状态不变量（P2-06）**：新增施工记录/任务时间-状态 CHECK，并发布 `docs/architecture/DOMAIN_INVARIANTS.md` 统一登记强制层。
- **证据生命周期（P2-03）**：明确软删除/引用/物理回收边界，新增只读巡检脚本 `backend/scripts/scan_evidence_lifecycle.py`；物理 GC 延至 v0.5.0。

### 迁移
- 新增 `0012_v041_integrity_hardening`（down_revision `0011_v040_construction_quality`），含迁移前预检、回填与 downgrade；不改历史迁移。

### 测试
- 后端 239 通过（新增 16：复现/回归/升级演练）；tests/db 29；ruff + mypy --strict 干净；前端 32 通过；E2E 真实栈通过。

## [v0.4.0] — 2026-12-15 · 施工执行与质量管理业务闭环

首期面向弱电/智能化施工企业的执行层闭环：项目 → 系统/点位 → 施工任务 → 施工记录 → 质量检查 → 整改/复检 → 验收关闭，全过程可追溯。

### 新增业务能力
- **施工任务执行闭环**：任务新增 task_type/系统/点位关联、计划与实际时间、审核人、提交审核标记与乐观锁 `version`；新增「提交审核 / 审核通过 / 审核退回」接口（`POST /tasks/{id}/submit`、`/review/approve`、`/review/return`）；完成需有已确认施工记录依据（`task_completion_evidence_required`），取消必须提供原因；任务分页 `GET /projects/{id}/tasks/page`（状态/负责人/逾期筛选）。
- **施工记录工作流**：记录扩展记录编号（项目内唯一）、记录日期、施工位置、工程量与单位、人员/机具摘要、天气、备注；状态机扩展 draft→submitted→confirmed/rejected；新增 `POST /construction-records/{id}/submit|confirm|reject`；提交校验完整性（`record_incomplete`），确认/退回权限分离，自审拦截（`record_self_review_forbidden`）。
- **质量问题闭环**：质量问题新增问题类型（施工/安装/设备/资料/其他）、位置、发现时间、上报人、整改期限、验收结果、关联施工记录；新增整改责任人指派（`POST /issues/{id}/assign`）、开始整改（`/rectify/start`）、提交整改（`POST /issues/{id}/rectifications`，append-only 历史表 `issue_rectifications`）、复检（`POST /issues/{id}/reinspections`，append-only `issue_reinspections`，通过→accepted / 退回→rejected 继续整改）、验收关闭（`/accept`，须有通过复检+验收结果）、授权重新打开（`/reopen`，理由必填）。
- **施工证据管理**：新增 `entity_attachments` 表与 `/projects/{id}/attachments` 接口，将文件对象（文档中心上传）以证据类型（现场/整改前/整改后/复检照片、验收附件）挂接到任务/记录/质量问题/整改/复检对象；上传复用文档中心 MIME/大小校验，访问经租户与项目双重校验，删除留审计。
- **项目执行统计**：`GET /workbench/projects/{id}` 返回任务总量/待执行/进行中/待审核/已完成/逾期、待整改/待复检/已验收/已关闭/逾期整改、记录总数/已确认、最近记录与质量问题（全部真实数据库统计，按租户+项目过滤）。

### 状态机（详见 docs/reviews/v0.4.0/STATE_MACHINE.md）
- 质量问题：open→assigned→rectifying→submitted_for_reinspection→accepted→closed；rejected→rectifying；closed→open（授权）。
- 施工记录新增 draft/submitted/confirmed/rejected 工作流状态；任务保持 todo/in_progress/blocked/completed/cancelled 并叠加 submitted_at 审核标记。
- 所有状态变更 `SELECT ... FOR UPDATE` + `version` 乐观锁双保险；并发冲突返回稳定 `409`（`issue_status_conflict`/`task_already_submitted`/`*_version_conflict` 等）。

### 数据库与隔离
- 迁移 `0011_v040_construction_quality`（down_revision=0010）：3 张新表、既有 3 表扩展列、复合外键（system/point/task/记录/文件）、`record_code` 项目内唯一、状态 CHECK 扩展、9 个查询索引。
- 新表全部 FORCE RLS + 租户隔离策略 + tenant_id 不可变触发器；整改/复检历史表 append-only（app_runtime 仅 SELECT/INSERT）。
- 权限 44→53：新增 construction.task.review、construction.record.confirm、quality.issue.assign/rectify/reinspect/accept/reopen、evidence.read/manage；新增内置角色 `quality_inspector`（复检/验收/证据只读组合）。
- 迁移前检查：对既有数据只读扫描，`record_code` 安全回填（`CR-<id前12位>`）。

### 测试
- 后端 223 项通过（新增质量闭环 25 项、并发 2 项、隔离/约束 9 项、统计 1 项、附件 1 项、v0.3.1→v0.4.0 升级演练 1 项：先建 v0.3.1 数据再升级断言数据保留/默认回填/RLS/权限 53）。
- 前端 32 项通过：新增「施工执行」「质量闭环」标签页测试（统计渲染、创建、权限门控、409 冲突反馈）。
- ruff / mypy --strict / version-consistency 全绿。

## [v0.3.1] — 2026-12-14 · 工程数据完整性与可靠性加固

专项技术改造：跨项目数据完整性、工程对象状态机、批量导入事务安全、审计追溯。**不新增业务模块，保持 API 兼容**（状态写入方式改经专用转换端点，见下）。

### 安全 / 数据完整性
- 修复同租户**跨项目**关联漏洞：设备/点位的 `system_id`、施工记录的 `point_id`/`equipment_id`/`task_id`
  在服务层强制同项目归属校验（`app/modules/equipment/integrity.py`），并由数据库复合外键 `(fk_id, project_id, tenant_id)`
  双重保证；跨租户引用仍由 RLS + 外键拒绝。
- 施工记录关联任务新增完整校验：任务必须存在、属当前租户、属当前项目、状态允许。
- 状态写入统一下沉到领域状态机，普通 PATCH 不再接受 `status`。

### 状态机
- 为 Equipment / Point / ConstructionRecord 建立显式转换矩阵与专用转换端点 `POST /.../{id}/transitions`。
- 转换在单事务内 `SELECT ... FOR UPDATE` 行锁执行，防并发非法迁移与丢失更新。
- 新增 `engineering_status_history` 状态历史表（与状态变更同事务、append-only、RLS 隔离）。
- 稳定错误：`illegal_transition`(422)、`status_noop`(409)。

### 批量导入
- 新增单批上限 `MAX_IMPORT_ROWS=1000`；批次内/库内重复检测、外键与项目归属校验、行级结构化诊断。
- 保持「全有或全无」原子性；并发重复导入由唯一约束兜底并转为稳定 409，不泄露 SQL/原始异常。
- 移除无界全量预加载（`limit=100000`），改为按唯一索引 `IN` 查询。

### 审计
- 更新操作记录 `changed_fields` 与变更前后实际值（仅变更字段），敏感字段脱敏。
- 状态转换、批量导入成功/失败均落审计（含 `batch_id`），与业务同事务提交。

### 迁移与工具
- 新增 Alembic 迁移 `0010_v031_integrity_hardening`（复合外键、状态 CHECK、状态历史表），提供 `downgrade`，迁移前只读扫描跨项目历史数据，发现即中止。
- 新增只读数据完整性扫描工具 `backend/scripts/scan_data_integrity.py`。

### 测试
- 新增后端测试 36 项（完整性 9 / 状态机 11 / 导入 8 / 审计 8）；后端全量 196 通过；前端 24 通过；迁移 fresh/upgrade、RLS 全绿。

## [v0.3.0] — 2026-12-13
- 工程数据底座：工程系统树、设备台账、点位、设备-点位绑定、施工记录。详见 `docs/RELEASE_NOTES_v0.3.0.md`。

## [v0.2.0] — 2026-12-12
- 施工企业核心业务闭环：组织/项目/任务/问题、状态机与历史、审计。详见 `docs/RELEASE_NOTES_v0.2.0.md`。

## [v0.1.0] — 2026-12-12
- 多租户基础平台：租户/组织/身份、RLS 隔离、RBAC、审计底座。
