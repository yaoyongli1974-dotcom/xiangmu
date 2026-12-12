# 审计政策
> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[租户隔离](./TENANT_ISOLATION.md)、[RBAC](./RBAC.md)、[数据完整性](../architecture/DATA_INTEGRITY.md)、[迁移政策](../database/MIGRATION_POLICY.md)

## 1. 目的

审计用于回答四个问题：**谁、在什么时间、对什么对象、做了什么，结果如何。** v0.1.0 的审计是 append-only：应用只能插入与查询，不能更新、删除或截断。审计不是调试日志，也不是业务时间线；它必须结构化、可检索、可归档、不可抵赖。

## 2. 审计事件分类

| 类别 | 前缀 | 典型动作 | 是否强制 |
| --- | --- | --- | --- |
| 认证 | `auth.*` | `auth.register`、`auth.login`（失败时 `result=failure`）、`auth.logout`、`auth.refresh`（轮换）、`auth.refresh_reuse_detected`（复用检测）、`auth.switch_tenant`、`auth.password.change` | 是 |
| 租户 | `tenant.*` | `tenant.create`、`tenant.update`、`tenant.suspend` | 是 |
| 成员 | `membership.*` | `membership.invite`、`membership.accept`、`membership.role.assign`、`membership.disable` | 是 |
| 组织 | `organization.*` | `organization.create`、`organization.update`、`organization.move`、`organization.disable` | 是 |
| 项目 | `project.*` | `project.create`、`project.update`、`project.member.add`、`project.member.remove` | 是 |
| 角色权限 | `role.*` | `role.create`、`role.permission.update`、`role.delete` | 是 |
| 文件 | `file.*` | `file.upload`、`file.download`、`file.delete` | 是（下载至少记录敏感文件） |
| 审计访问 | `audit.*` | `audit.query`、`audit.export` | 导出强制；查询可选 |
| 系统 | `system.*` | `system.migration`、`system.seed`、`system.restore` | 是（由运维记录） |

命名规则：`<resource>.<action>`，全小写，点分隔；动作使用过去式或稳定名词，避免同义多写（如 `update` 与 `modify` 只能选一个）。

### 2.1 租户切换事件

`POST /api/v1/auth/switch-tenant` 成功时写 `auth.switch_tenant`：

| 字段 | 值 |
| --- | --- |
| `action` | `auth.switch_tenant` |
| `resource_type` / `resource_id` | `tenant` / 目标租户 ID |
| `actor_user_id` / `actor_membership_id` | 操作者 / 目标租户成员记录 |
| `result` | `success` |
| `metadata.jti` | 被重指向的会话标识（内部 session ID，不是 token 字符串） |

切换失败（非成员、成员停用、租户停用、会话已撤销）不写成功事件；按拒绝/失败策略记录 `result=denied/failure`，不记录 token 或密码。

### 2.2 刷新轮换与复用检测事件

刷新令牌只在 `HttpOnly`、`Secure`、`SameSite=Strict`、路径 `/api/v1/auth` 的 Cookie 中传递，响应体不返回刷新令牌。每次刷新都会轮换并撤销被消费的会话行，同一登录派生的会话共享 `family_id`。

| 事件 | 触发条件 | `result` | 关键字段 |
| --- | --- | --- | --- |
| `auth.refresh` | 刷新成功并完成轮换 | `success` | `resource_type=session`；`resource_id=新会话 jti`；`metadata.rotated_from` 为被消费 jti；`metadata.remember`、`metadata.source_ip` |
| `auth.refresh_reuse_detected` | 已消费/已撤销的刷新令牌再次出现 | `failure` | `resource_type=session_family`；`resource_id=family_id`；`metadata.revoked_sessions` 为本次撤销的会话数；`reason=refresh token reuse` |

复用检测会撤销该 `family_id` 下全部未撤销会话，并返回 401 `refresh_reuse`。`jti`/`family_id` 仅作为内部会话标识记录，严禁记录刷新令牌原文、Cookie 值或完整 JWT。上述事件与其他认证事件一样受 append-only 约束：只能插入，不能更新、删除或截断。

## 3. 字段定义

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `event_id` | uuid | 是 | 主键，UUIDv4；全局唯一 |
| `tenant_id` | uuid | 是 | 事件所属租户；v0.1.0 不写平台级事件 |
| `actor_user_id` | uuid | 否 | 操作者用户；系统任务为空 |
| `actor_membership_id` | uuid | 否 | 操作者当前租户成员；系统任务为空 |
| `action` | text | 是 | 事件动作，见第 2 节 |
| `resource_type` | text | 是 | 资源类型，如 `project`、`role`、`membership` |
| `resource_id` | uuid | 否 | 资源 ID；列表/批量操作可为空 |
| `result` | text | 是 | `success`、`denied`、`failure` |
| `occurred_at` | timestamptz | 是 | 服务端时间，UTC；默认 `clock_timestamp()` |
| `request_id` | text | 是 | 与 `X-Request-ID` 一致，便于串联日志 |
| `source_ip` | inet | 否 | 客户端 IP；仅信任已知代理的转发头 |
| `user_agent` | text | 否 | 截断至 512 字符 |
| `reason` | text | 否 | 管理动作、拒绝、导出时必填；截断至 512 字符 |
| `metadata` | jsonb | 否 | 结构化补充，大小与脱敏见第 6 节 |

### 3.1 建表示例

```sql
CREATE TABLE audit_events (
    event_id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id           uuid NOT NULL REFERENCES tenants(id),
    actor_user_id       uuid REFERENCES users(id),
    actor_membership_id uuid REFERENCES tenant_memberships(id),
    action              text NOT NULL,
    resource_type       text NOT NULL,
    resource_id         uuid,
    result              text NOT NULL CHECK (result IN ('success','denied','failure')),
    occurred_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
    request_id          text NOT NULL,
    source_ip           inet,
    user_agent          text,
    reason              text,
    metadata            jsonb NOT NULL DEFAULT '{}'::jsonb,
    CONSTRAINT audit_metadata_size CHECK (octet_length(metadata::text) <= 4096)
);

CREATE INDEX ix_audit_tenant_time ON audit_events (tenant_id, occurred_at DESC);
CREATE INDEX ix_audit_tenant_actor ON audit_events (tenant_id, actor_user_id, occurred_at DESC);
CREATE INDEX ix_audit_tenant_resource ON audit_events (tenant_id, resource_type, resource_id);
```

不建 `updated_at`、`deleted_at`、`version`：审计行没有"修改"语义。

## 4. 禁止记录的内容

以下内容**任何情况下**不得进入 `metadata`、`reason`、`user_agent` 或日志：

| 禁止项 | 示例 | 原因 |
| --- | --- | --- |
| 密码与哈希 | `password`、`password_hash` | 凭据泄露 |
| 令牌 | access token、refresh token、JWT 原文 | 会话劫持（`metadata.jti` 作为内部会话标识可记录，不得记录 token 字符串） |
| 密钥 | `JWT_SECRET`、数据库密码、加密密钥 | 全系统风险 |
| 文件字节/全文 | 上传内容、文档正文 | 体积与隐私 |
| 完整身份证/银行卡 | 18 位身份证、卡号 | 合规 |
| 未脱敏联系方式 | 完整手机号、邮箱 | 隐私 |
| SQL 与堆栈 | 原生 SQL、异常堆栈 | 结构泄露 |
| 内部存储路径 | 绝对路径、`storage_key` 全路径 | 攻击面 |

允许记录：对象 ID、动作、结果、权限 code 列表、字段名、变更前后摘要（仅非敏感字段）、错误码。

## 5. 写入时机与失败策略

### 5.1 同事务写入

所有改变状态的操作，审计与业务写入在**同一数据库事务**：

```python
with session.begin():
    project = project_service.update(session, ctx, project_id, payload)
    record_audit(session, AuditEventIn(
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user_id,
        actor_membership_id=ctx.membership_id,
        action="project.update",
        resource_type="project",
        resource_id=project.id,
        result="success",
        request_id=ctx.request_id,
        metadata={"changed_fields": ["name", "end_date"]},
    ))
```

审计失败则业务回滚，接口返回 500；不允许"业务成功、审计丢失"。

### 5.2 失败策略分级

| 级别 | 场景 | 策略 |
| --- | --- | --- |
| 一级 | 创建/更新/删除/授权/文件删除 | 审计失败即回滚，返回 500 |
| 二级 | 登录成功、refresh、登出 | 与会话写入同事务；失败则拒绝 |
| 三级 | 登录失败、权限拒绝、越权尝试 | 独立短事务尽力写入；失败记录指标并告警，不阻塞响应（防审计写入 DoS） |
| 四级 | 审计查询 | 不强制记 `audit.query`；导出强制记 `audit.export` |

三级事件若持续写入失败，说明数据库或磁盘异常，必须触发就绪检查失败，而不是静默丢弃。

### 5.3 幂等与重复

同一请求重试可能产生重复审计。允许重复（审计记录事实），但要求 `request_id` 可关联；不把审计当业务幂等键。

## 6. metadata 规则

1. 最大 4096 字节（序列化后）；超限截断并写 `"_truncated": true`，不静默丢弃整个事件。
2. 仅允许一层对象与标量数组；禁止深层嵌套（深度 ≤3）。
3. 键名白名单：`changed_fields`、`before`、`after`、`target_user_id`、`role_codes`、`permission_codes`、`file_name`、`file_size`、`content_type`、`error_code`、`jti`、`rotated_from`、`remember`、`revoked_sessions`、`source_ip`。
4. `before/after` 仅放非敏感字段；邮箱脱敏为 `a***@example.com`，手机号脱敏为 `138****0000`。
5. 不记录请求体全文；如需定位，记录字段名与错误码。
6. JSON 序列化使用稳定键序，便于比对；禁止 `NaN`/`Infinity`。

## 7. append-only 实现

四层保障：

| 层 | 措施 |
| --- | --- |
| 权限 | `app_runtime` 仅 `SELECT, INSERT`；`REVOKE UPDATE, DELETE, TRUNCATE` |
| RLS | 租户隔离 FOR ALL 策略；跨租户不可见/不可写 |
| 触发器 | `trg_audit_append_only` 在 `BEFORE UPDATE OR DELETE` 抛错 |
| 应用 | ORM 模型无更新方法；Service 只调用 `record_audit`；代码评审禁止 `session.delete(audit)` |

```sql
REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM app_runtime;
GRANT SELECT, INSERT ON audit_events TO app_runtime;

CREATE OR REPLACE FUNCTION public.forbid_audit_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only' USING ERRCODE = '42501';
END;
$$;

CREATE TRIGGER trg_audit_append_only
    BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION public.forbid_audit_mutation();
```

TRUNCATE 由权限层 `REVOKE` 拒绝，不再单独建 TRUNCATE 触发器。即使迁移角色也受 FORCE RLS 与触发器约束；确需清理时走审批与专用运维流程，不提供应用接口。

## 8. 查询权限

| 能力 | 权限 | 角色 | 说明 |
| --- | --- | --- | --- |
| 查询审计 | `audit.read` | `tenant_owner`、`tenant_admin` | 按租户过滤；游标分页 |
| 导出审计 | `audit.export`（保留） | v0.1.0 不授予 | 导出端点不开放；离线导出走备份 |
| 平台审计 | 无 | 无 | v0.1.0 不提供平台级审计查询 |

查询约束：

- 必须带时间范围，默认最近 7 天，最大 90 天；超范围 400。
- 过滤字段白名单：`actor_user_id`、`action`、`resource_type`、`resource_id`、`result`、`occurred_at`。
- 分页使用游标（`occurred_at + event_id`），单页最大 200。
- `total` 不返回，避免大表计数与范围泄露。
- 查询结果不包含其他租户行；RLS 兜底。
- 审计员只读，不得修改任何业务数据。

## 9. 保留与归档

| 项 | 策略 |
| --- | --- |
| 默认保留期 | 24 个月 |
| 法律保留 | 客户可指定 hold；hold 期间禁止任何清理 |
| 归档 | 通过加密备份归档；归档文件含校验和与时间戳 |
| 清理 | v0.1.0 不自动清理；如需清理，运维角色审批后执行，并记录 `system.audit.purge` |
| 恢复 | 恢复后审计必须完整；缺失按事故处理 |
| 容量 | 按月监控行数与磁盘；超过阈值告警，不自动删除 |

保留期从 `occurred_at` 起算。清理不得使用 `TRUNCATE`；必须按时间分批删除，且只在维护窗口、经双人复核、先备份。

## 10. 审计事件示例

### 10.1 项目创建成功

```json
{
  "event_id": "6f1c2a9e-5b7d-4c2a-9e1f-2b3c4d5e6f70",
  "tenant_id": "11111111-1111-1111-1111-111111111111",
  "actor_user_id": "22222222-2222-2222-2222-222222222222",
  "actor_membership_id": "33333333-3333-3333-3333-333333333333",
  "action": "project.create",
  "resource_type": "project",
  "resource_id": "44444444-4444-4444-4444-444444444444",
  "result": "success",
  "occurred_at": "2026-12-12T10:30:00Z",
  "request_id": "4bf92f3577b34da6a3ce929d0e0e4736",
  "source_ip": "203.0.113.10",
  "user_agent": "Mozilla/5.0",
  "reason": null,
  "metadata": {"code": "PRJ-2026-0001", "changed_fields": ["name", "start_date"]}
}
```

### 10.2 越权拒绝

```json
{
  "action": "project.update",
  "resource_type": "project",
  "resource_id": "55555555-5555-5555-5555-555555555555",
  "result": "denied",
  "reason": "missing_permission:project:update",
  "metadata": {"required_permission": "project:update", "actual_scope": "tenant_member"}
}
```

拒绝事件不记录目标对象的敏感字段，只记录 ID 与权限差异。

## 11. 运维审计

数据库迁移、seed、备份、恢复、密钥轮换不属于租户业务事件，但仍需记录：

| 操作 | 记录位置 | 内容 |
| --- | --- | --- |
| `alembic upgrade` | 发布记录 + 运维日志 | revision、执行人、时间、结果 |
| seed | 运维日志 | 租户、角色数量、是否幂等 |
| 备份 | 备份清单 | 文件、大小、SHA-256、加密标识 |
| 恢复 | 演练/事故记录 | 源备份、目标库、验证结果 |
| 权限变更 | `audit_events` | 见第 2 节 |

## 12. 检查清单

- [ ] 审计表字段与本文一致，`metadata` 有 4 KB 限制。
- [ ] 所有一级/二级操作同事务写审计。
- [ ] `app_runtime` 无 UPDATE/DELETE/TRUNCATE 权限。
- [ ] 触发器阻止 UPDATE/DELETE；TRUNCATE 由权限层 `REVOKE` 拒绝。
- [ ] 审计查询仅 `audit.read`，按租户过滤，时间范围受限。
- [ ] 日志与审计均无密码、token、密钥、文件内容。
- [ ] `auth.refresh` 轮换与 `auth.refresh_reuse_detected` 家族撤销均有审计记录，且不含令牌原文。
- [ ] 导出未开放；如开放需新增 `audit.export` 与审批。
- [ ] 保留期与法律 hold 已写入运维手册。
- [ ] 备份包含审计表，恢复后行数一致。
- [ ] 审计失败策略按级别实现，三级失败有告警。

## 更新记录

- 2026-12-12: 回填 `auth.refresh` 轮换与 `auth.refresh_reuse_detected` 复用检测审计动作；按真实测试与演练结果回填。
