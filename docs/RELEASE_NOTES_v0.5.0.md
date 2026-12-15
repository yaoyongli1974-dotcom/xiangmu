# 发布说明：v0.5.0 — 工程分解 / 工程量 / 执行工作台 / 附件生命周期 GC

发布日期：2026-12-15

## 定位

v0.5.0 将 v0.4.1 的可靠施工与质量闭环，升级为具备**工程分解（WBS）、工程量管理、现场执行协同、
项目执行工作台与安全附件生命周期治理**能力的施工企业项目管理平台。

业务主线：**项目 → WBS 工程分解 → 工程量 → 施工任务 → 现场执行 → 质量整改 → 进度统计 → 证据归档**。

## 能力

### 工程分解（WBS）
- 树形分解（阶段 / 单体楼栋 / 楼层 / 区域 / 工作包 / 施工单元），同项目编码唯一，深度上限 50。
- 节点创建 / 修改 / 移动 / 归档 / 变更历史；移动禁止指向自身或自身后代、禁止跨项目挂接、
  被工程量或任务引用的节点受保护（422 `wbs_node_in_use`）。
- 施工任务可关联 WBS 节点（`wbs_node_id`，可空，兼容既有数据）。
- 接口：`GET /projects/{id}/wbs/tree`、`/wbs/nodes/{id}{,/subtree,/path,/history}`、
  `POST /projects/{id}/wbs/nodes`、`PATCH /wbs/nodes/{id}`、`POST /wbs/nodes/{id}/{move,archive}`；
  权限 `wbs.read` / `wbs.manage`。

### 工程量管理
- `QuantityItem`（计划 / 批准 / 完成量 `Numeric(18,4)`，非负、`完成 ≤ 批准`、单位字典、版本乐观锁），
  基准批准后不可直接覆盖（409 `quantity_baseline_locked`）。
- 完成量申报 → 他人确认 → 完成量累计；自审拒绝（422 `quantity_self_review_forbidden`）；
  超量确认拒绝（409 `quantity_overrun`）；申报可退回 / 撤销。
- 接口：`/projects/{id}/quantities`、`/quantities/{id}/{approve,revisions}`、
  `POST /quantities/{id}/progress`、`/quantity-progress/{id}/{confirm,reject,cancel,history}`、
  `/quantities/{id}/tasks`；权限 `quantity.read` / `quantity.manage` / `quantity.approve`。

### 项目执行工作台
- `GET /workbench/projects/{id}/execution`（`workbench.read`）：项目计划/实际日期与偏差天数（自然日）、
  WBS/任务/工程量/施工记录/质量问题真实聚合、我的待办、风险提示；服务端聚合、租户与项目过滤、
  任务完成率与工程量完成率分别展示。
- 前端新增「执行工作台」「工程分解」标签页，权限门控、分页、载入/空/错误态齐全，无 mock 数据。

### 附件生命周期与安全 GC
- 业务删除（`DELETE /documents/{id}`）只做**元数据**软删除，物理回收统一走 GC。
- GC 状态机 `candidate → pending → leased → deleting → deleted`（+ failed_retryable / failed_terminal /
  cancelled / protected），`SKIP LOCKED` 原子领取、租约、有上限指数退避重试、幂等删除、逐条审计。
- 默认 dry-run；删除前二次核验（活跃引用、租户路径、存储对象身份）；本地存储拒绝 symlink 与路径穿越。
- 管理入口：`POST /api/v1/gc/{scan,dry-run,enqueue,execute,report}`、`POST /gc/jobs/{id}/cancel`，
  仅 `gc.admin`（tenant_owner / tenant_admin）；CLI `backend/scripts/gc_admin.py`（`execute` 需 `--confirm`）。
- 详见 `docs/releases/v0.5.0/GC_LIFECYCLE_DESIGN.md`。

## 数据库

- 新迁移 `0013_v050_project_execution`（向前，不修改历史迁移）：8 张新表 + `project_tasks.wbs_node_id`；
  全部 ENABLE+FORCE RLS、租户隔离策略、复合外键与 CHECK；权限种子 53 → **59**。
- 升级演练通过：v0.4.1 数据升级后无损、既有任务 `wbs_node_id` 为 NULL、GC 表初始为空（不自动删除）。

## 测试

- 后端 **259** 通过（+20）、前端 **38** 通过（+6）、e2e **15/15**（新增全链路专项）；
  ruff / mypy --strict / 版本一致性全部干净。
- 性能基线 `artifacts/perf-v050-baseline.json`：1900 WBS / 5000 工程量 / 5000 任务，
  全部探针 0 业务错误，p95 ≤ 254 ms。

## 结论

**PASS**（证据见 `docs/releases/v0.5.0/RELEASE_REPORT.md`）。
