# Xiangmu v0.8.0 Release Notes

**Theme:** 文档生命周期、项目级数据权限、工程证据完整性与存储可靠性

**Baseline:** `04cd7b0` (v0.7.0 收尾 main) → `edd4610`（v0.8.0 tag 实际指向的 main 提交；此前曾记录 `66d943c`，其后合入 PR #32 发布说明文档；Tag 对象 `4d4fb3a5`，已通过 Git 核验）

## What's New

### 文档项目级授权（V080-01 / GAP-070-001 关闭）
- 新增 `backend/app/modules/documents/access.py`：**租户公共文件**（`project_id IS NULL`）仅凭租户级
  `document.*` 权限；**项目文件**必须同时具备 active 项目成员资格 + 合并权限（租户权限 ∪ 项目角色权限）。
- `documents` 四个端点（上传/列表/下载/删除）改为 `document_access` 端点门 + 行级/项目级判定：
  跨租户、同租户但无项目访问权统一 **404**（避免枚举），并写 `security.denied` 审计。
- 列表不带 `project_id` 时只返回公共文件（若租户有 `document.read`）+ 可访问项目文件，`total` 同口径；
  指定项目 404 或 200，不允许改参数越权。
- 移除项目成员后，下一次请求立即失效（读、传、列表均 404）。

### 文件生命周期与引用保护（V080-02）
- `FileObject` 新增 `status`（`active|pending|deleting|deleted|failed|orphaned`，迁移回填）、
  `deleted_by`、`deleted_reason`；`deleted_at` 仍是业务可见删除标记。
- `DELETE /documents/{id}` 先取 `FileObject FOR UPDATE` 行锁，统计有效 `EntityAttachment` 引用：
  有引用 → **409 `file_in_use`**（只暴露引用数量）；无引用 → 软删 + 审计（物理回收交由 GC）。
- `POST /projects/{id}/attachments` 对文件行加同一把锁（统一锁序 FileObject → EntityAttachment），
  删除与挂附件并发时不会产生悬空附件；公共文件不可作为项目证据（422 `file_project_mismatch`）。
- 附件列表返回 `file_status` / `file_accessible`；下载要求 `status='active'`——历史异常数据
  （活动附件指向已删文件）显式标识异常，不再伪装成可下载附件，也不丢失审计。
- 证据 `entity_type` 扩展至 **9 类**（+`project`、`commissioning_task/item`、`acceptance`），
  并删除迁移 0014 遗留的旧 5 类约束（此前调试/验收证据实际无法挂接）。

### GC 安全与可观测性（V080-03）
- GC 执行改为**逐 job 独立事务 + 行锁**；执行前重新检查活动引用，有引用的文件标记
  `protected`（`protected_at/reason`）并**永不物理删除**。
- 新增 `gc.run` 审计统计与 `GET /api/v1/gc/runs`（claimed/deleted/failed/protected/missing/retried/duration_ms）。
- `POST /gc/scan` 返回 `protected`；幂等（物理对象缺失视作成功）、失败退避重试、
  并发 worker `SKIP LOCKED` 不重复处理（均有测试）。

### 上传内容校验与存储可靠性（V080-04/05）
- 新增 `documents/content_check.py`：Magic Number/内容特征 + MIME + 扩展名三方一致性；
  OOXML 检查 zip 入口与 `vbaProject` 宏；拒绝 SVG/HTML/脚本/可执行/宏文档与
  "文本冒充图片"类伪造。**未引入任何新依赖**。
- `LocalStorage`：`fsync` + 原子 `os.replace`；新增 `hash_file/list_keys/cleanup_tmp`。
- 新增 `documents/reconcile.py` 与 `POST /api/v1/gc/reconcile`：默认**只读**对账
  （物理缺失/SHA 不符/孤儿对象/已删文件字节仍在/附件指向已删文件等 8 类发现），
  修复模式只做安全动作（active 缺失与哈希不符标记 `failed`；孤儿删除需显式
  `allow_orphan_delete` 且仅限本租户键前缀）。
- 新增只读历史数据扫描脚本 `backend/scripts/scan_document_integrity.py`（JSON 报告）。

### 前端（V080-07）
- 新增**文档中心**页面（`/documents`）：租户公共/项目资料视图、文件名搜索、上传、下载、
  删除确认与 409 引用保护提示、403/404 权限提示、文件状态/引用数展示。
- `EvidencePanel`：异常文件（`file_accessible=false`）显式标识并禁用下载。

## Database Migration

- **0016_v080_document_lifecycle**（down `0015_v070_master_data`）：`file_objects` +
  `status`（CHECK）/`deleted_by`/`deleted_reason` + 复合外键 `fk_file_objects_project_tenant` +
  索引；`entity_attachments` 删除旧 5 类残留 CHECK、重建 9 类 CHECK + 活动引用部分索引；
  `file_gc_jobs` + `protected_at/protected_reason`。**权限码不新增（仍 68）**；可降级，
  不删任何业务行；RLS ENABLE+FORCE 沿用。

## Testing（真实 PostgreSQL 17，非 SQLite）

- 后端 `pytest -q tests`：**335 passed**（基线 313 → +22 新用例）。
- `ruff check` All checks passed；`mypy` strict：109 files no issues。
- 前端：lint / typecheck / build 通过；vitest **16 files / 59 tests passed**。
- E2E（真实 compose 栈 nginx→FastAPI→PG17→Redis）：**19 passed**（含 2 条 v0.8.0 新 spec）。
- 迁移升级/降级演练、RLS、并发、引用保护、GC 并发、内容校验、对账均有专项测试。
- 性能：`scripts/perf_v080.py`（2000 文件/1000 附件）文档列表 SQL 恒定 10–11 条（无 N+1），
  p95 37–47ms；对账全量 249ms。

## Security

- semgrep（CI 配置）0 findings；npm audit 0 vulnerabilities；CI：gitleaks / trivy / pip-audit /
  SBOM（syft）全部通过（见 PR #29/#30/#31 checks）。
- 跨租户/越权统一 404 + `security.denied` 审计；审计不含文件内容与令牌。

## Known Limitations（P2/P3，均已记录）

- 文档列表的搜索/类型筛选目前在前端对当前页过滤；服务端 `q`/游标分页为后续项。
- `file_objects` 无 `updated_at`；状态变更时间依赖审计记录。
- 迁移 0016 使用普通 `CREATE INDEX`（非 CONCURRENTLY），大表生产升级需评估。
- S3/MinIO 适配器、病毒扫描、文件版本管理：**未实现**（文档已标 PLANNED）。

**验收结论：PASS（P0=0, P1=0）** — 详见 `docs/releases/v0.8.0/REVIEW_REPORT.md`。
