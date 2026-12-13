# 审计策略 (AUDIT_POLICY) — v0.2.0

> 本文档与实现一致。审计机制沿用 v0.1.0 append-only 架构（`app/modules/audit/`，迁移 0004 + 0008 收权）。
> 业务历史记录（status_history）与安全审计（audit_events）是**两套独立记录**，职责不同、不能相互替代。

---

## 一、审计事件模型

`audit_events` 表：

| 列 | 说明 |
|----|------|
| id | BigInteger Identity PK（append-only） |
| tenant_id | FK tenants（RLS 隔离） |
| actor_user_id / actor_membership_id | 操作者 |
| action | 动作编码（见下） |
| resource_type / resource_id | 被操作资源 |
| result | success（失败审计也记录） |
| occurred_at | 事件时间 |
| request_id / source_ip / user_agent | 请求来源 |
| reason | 原因 |
| metadata (JSONB) | 变更摘要 |

- **不可覆盖**：0008 重新撤销 `app_runtime` 对 `audit_events` 的 `UPDATE/DELETE/TRUNCATE`，仅保留 `SELECT/INSERT`。
- **事务原子性**：业务写 + 审计写同一事务提交（`test_v020_constraints` 验证单 commit 计数=1）。
- **上下文**：`record_audit()` 读取 `current_audit_context()`（含 actor、request_id、source_ip、user_agent）。

---

## 二、业务动作与审计动作映射

### 企业组织域
`org.member.add`、`org.member.update`、`org.position.create`、`org.position.update`。

### 项目域
`project.create`、`project.update`、`project.delete`、
`project.status.change`（通用状态迁移）、`project.archive`（仅 `to_status==archived`）、
`project.manager.change`（项目负责人变更）、
`project.participant.add` / `project.participant.remove`、
`project.milestone.create` / `project.milestone.update`。

### 任务域
`task.create`、`task.update`、`task.status.change`、`task.assign`。

### 问题域
`issue.create`、`issue.update`、`issue.status.change`、`issue.comment`。

---

## 三、业务历史记录（与审计互补）

- `project_status_history`、`task_status_history`、`issue_status_history`：append-only，记录
  `from_status → to_status`、`reason`、操作者、时间，用于「操作历史」页面展示。
- 这些是**业务可追溯数据**，安全审计是**合规证据**，两者并存不替代。

---

## 四、禁止记录的内容

- 密码、口令哈希、完整 Access/Refresh Token、Cookie、会话密钥等认证敏感数据。
- `test_v020_constraints.py` 有专项测试：扫描 `audit_events.metadata::text`，确认不含
  `password`/`access_token`/`refresh_token`/`cookie` 等关键字。

---

## 五、查询

- API：`GET /api/v1/audit/events`（需 `audit.read` 权限），按租户 RLS 过滤。
- 审计记录只增不改，普通业务用户（`app_runtime`）无法篡改。
