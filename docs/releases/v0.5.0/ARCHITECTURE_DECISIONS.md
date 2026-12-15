# v0.5.0 架构决策记录 (ARCHITECTURE_DECISIONS)

> 与 `docs/architecture/MODULE_BOUNDARIES.md` 的 v0.5.0 附录配套。仅记录本版本发生的、影响模块边界的决策。

## ADR-001：WBS 独立于 EngineeringSystem

- **背景**：已有 `engineering_systems` 表示弱电/智能化子系统分类树（视频监控、门禁等）；WBS 表示施工范围/区域/楼层/施工单元分解，二者语义、生命周期与权限不同。
- **决策**：新建 `wbs` 模块与 `wbs_nodes` 表；`engineering_systems` 保持不变，任务既有 `system_id`/`point_id` 继续可用。
- **后果**：任务可同时关联 `system_id`（系统分类）、`point_id`（点位）与新增 `wbs_node_id`（工程分解），语义互不覆盖；无数据迁移冲突。
- **备选**：复用 `engineering_systems` 加类型字段 —— 否决，破坏既有系统树唯一性语义与前端。

## ADR-002：工程量独立于任务进度百分比

- **背景**：`project_tasks.progress` 是任务完成度（人工/流程驱动），不能等同于工程量完成率。
- **决策**：新增 `quantity_items`（计划/批准/已确认完成量，Numeric）、`quantity_revisions`（append-only 变更历史）、`quantity_progress_entries`（append-only 完成量申报/确认/退回/撤销历史），以及 `task_quantity_links`（任务↔工程量多对多，同项目约束）。
- **规则**：工程量完成率 = `sum(confirmed completed_quantity) / sum(approved_quantity)`，分子分母均来自权威表；任务完成与工程量确认互不无条件推导。
- **后果**：进度统计需聚合两套指标，分别展示；工作台明确区分「任务完成率」「工程量完成率」。

## ADR-003：WBS 变更采用「当前值 + 追加历史」而非多版本并行

- **决策**：`wbs_nodes` 保存当前状态与 `version`（乐观锁），`wbs_node_history` 追加记录变更前后值与理由；不实现历史版本回放/多版本树。
- **理由**：任务书 P0 要求变更记录与受控覆盖；P1 的「版本语义」通过版本号+历史满足，避免多版本树对任务引用造成歧义。

## ADR-004：业务删除不再直接物理删除文件

- **背景**：v0.4.1 `documents.delete_document` 软删除 FileObject 后立即调用 `storage.delete`，与 v0.5.0 GC 原则冲突，且可能破坏其他实体/历史引用。
- **决策**：`DELETE /documents/{id}` 仅软删除 FileObject 并写审计，物理回收统一交由 GC 生命周期（候选发现→dry-run→受控执行）。附件解绑（`entity_attachments`）仍只软删除关联。
- **兼容性**：删除后列表不可见、下载 404 的既有契约保持不变；物理文件在宽限期与安全门禁满足后才回收。
- **后果**：短期存储占用上升，换取可审计、可重试、不误删的安全边界。

## ADR-005：GC 采用数据库状态机 + 租约 + SKIP LOCKED

- **决策**：`file_gc_jobs` 单表状态机（candidate/pending/leased/deleting/deleted/failed_retryable/failed_terminal/cancelled/protected），`SELECT ... FOR UPDATE SKIP LOCKED` 原子领取，`lease_owner`/`lease_expires_at` 防双删，指数退避 + 抖动，默认 dry-run。
- **理由**：满足多 worker、崩溃恢复、幂等删除；不使用进程内锁作为唯一保障。

## ADR-006：进度/偏差默认自然日

- **决策**：延期天数按自然日计算（`date.today()` 与计划日期之差），文档明确时区为租户本地日期（应用层 `date.today()`）；不实现节假日日历。
- **后果**：如未来需工作日口径，必须引入真实日历表，禁止简单减周末。
