# 筑序集成失败处理与可靠性设计（设计草案）

> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[集成架构](./BUILDORDER_INTEGRATION_ARCHITECTURE.md) · [API 契约草案](./BUILDORDER_API_CONTRACT.md) · [映射治理](./BUILDORDER_MAPPING.md) · [数据完整性、一致性与修复机制](../architecture/DATA_INTEGRITY.md)

## 0. 文档说明（设计草案）

> **重要声明**：本文为 **Design Draft（设计草案）**。筑序 BuildOrder 代码仓库在本轮环境中**不可访问**。本文涉及的接口、错误码、超时/退避/重试/断路数值、状态语义均为**建议契约 / 平台侧建议初值 / 待验证**，**不代表筑序已实现或已承诺**。须在筑序仓库审查与联调后确认。本文不引用任何筑序 SLA，不臆断筑序内部实现。

- **假设**：平台以 Outbox + `IntegrationJob` + 失败队列实现异步最终一致（与 [数据完整性](../architecture/DATA_INTEGRITY.md) 一致）。
- **待验证**：退避参数、超时上限、断路阈值、重试次数均为平台侧**建议初值**，须经压测与试点校准。
- **待验证**：筑序是否提供 `Retry-After`、限流策略、错误码表，均未核验。

## 1. 失败分类

| 类别 | 判定依据 | 可重试 | 平台处置 | 审计要求 |
| --- | --- | --- | --- | --- |
| 网络失败 | 连接异常、DNS、TLS 握手失败 | 是 | 退避重试 + 断路统计 | 记录 trace + 目标实例 |
| 超时 | 连接/读取超过建议上限 | 是（有限） | 退避重试；记录耗时 | 记录超时阶段与耗时 |
| 4xx（校验类） | 400/404/409 等业务错误 | 否 | 不重试，转人工/修正映射；409 按既有结果收敛 | 记录错误码与请求摘要 |
| 4xx（认证/限流） | 401/403/429 | 条件 | 401/403 修凭据后重试；429 按 `Retry-After` 退避 | 记录凭据引用与限流 |
| 5xx | 500/502/503/504 | 是 | 退避重试 + 断路统计 | 记录响应摘要 |
| 契约不符 | 响应缺字段/类型错/语义异常 | 否 | 暂停调用，告警，纳入契约修复 | 记录原始响应样本（脱敏） |
| 版本不兼容 | 兼容矩阵判定破坏性变更 | 否 | 场景 E：降级 + 版本适配 | 记录版本与差异 |
| 数据冲突 | 幂等冲突/映射冲突/状态冲突 | 否 | 按既有结果收敛或人工核对 | 记录冲突键值 |

> **原则**：只有「瞬态」失败（网络/超时/5xx/429）进入自动重试；「确定性」失败（校验、契约、版本、冲突）不盲目重试，转人工或修复流程。

## 2. 重试策略与退避上限

- **算法**：指数退避 + 随机抖动（jitter），避免重试风暴；建议公式 `delay = min(base * 2^n, max_delay) * (0.5 + random*0.5)`。
- **建议初值（待验证/待压测校准）**：
  - 基础间隔 `base`：建议 1 秒；最大间隔 `max_delay`：建议 60 秒。
  - 最大重试次数：建议 5 次；最大经过时长：建议 15 分钟。
  - 抖动比例：建议 0.5；尊重筑序 `Retry-After`（若提供，建议契约，待验证）。
- **边界**：达到次数或时长上限即进入失败队列，不再自动重试；重试全程复用同一幂等键与 trace。
- **退避与断路协同**：断路打开期间停止重试，快速失败并走降级；半开后允许受控探测重试。

> **待验证**：以上数值为平台侧建议初值，非筑序 SLA；最终值由试点压测确定。

## 3. 幂等设计

### 3.1 幂等键生成

| 动作 | 幂等键建议 | 唯一约束落点 |
| --- | --- | --- |
| 创建编制任务 | `document-task-create:{business_event_id}` | `IntegrationJob (idempotency_key)` 唯一索引 |
| 审核/归档协同 | `document-action:{external_task_id}:{action}:{version}` | 同上 |
| Webhook 处理 | `event_id` | 去重表唯一索引 |
| 映射写入 | `tenant-mapping:{tenant_id}` 等 | 映射表唯一索引 |

### 3.2 幂等语义

- 同一业务动作固定一个幂等键；重试必须复用，**禁止**每次重试生成新键。
- 平台侧以唯一约束保证「至多一次成功副作用」；重复请求按既有结果返回收敛（不重复创建）。
- 筑序侧是否尊重幂等键需确认（待验证）；即便筑序不尊重，平台仍以 `business_event_id` + 外部任务 ID 去重兜底。
- `409 IDEMPOTENCY_CONFLICT`（建议码，待验证）视为成功收敛，不进入失败队列。

## 4. 失败队列与补偿任务

- **失败队列持久化**：基于本地 `IntegrationJob` + Outbox；入队时保存完整请求快照（映射引用、幂等键、trace、tenant、project、payload 摘要）。
- **字段建议**（平台侧）：`job_id`、`idempotency_key`、`tenant_id`、`project_id`、`action`、`payload_ref`、`attempts`、`last_error_code`、`sync_status`、`next_retry_at`、`dead_letter_at`、`compensation_status`。
- **补偿任务类型**：
  - 自动补偿：重试成功则收敛状态；对账发现差异则补发/修正。
  - 人工补偿：超过上限或确定性失败生成工单，由运维按流程处理。
- **顺序保障**：同一 `business_event_id` 的补偿串行处理，避免并发覆盖。

## 5. 人工补偿流程

1. 失败队列产生人工补偿工单，附 trace、错误码、请求快照、已尝试次数、建议处置。
2. 运维在后台核对：平台 `DocumentTask` 状态、筑序侧实际状态（经查询接口，建议契约，待验证）、映射是否有效。
3. 选择处置：**重试**（修复凭据/映射后重放，复用幂等键）、**标记为手工归档**（降级路径）、**取消任务**（需二次确认）。
4. 处置结果写入审计，包含操作人（映射后身份）、时间、依据、前后状态。
5. Compound 校验：`IntegrationJob.sync_status` 与 `DocumentTask` 状态收敛一致。
6. **权限**：仅授权运维可执行；后端校验 TenantContext 与 RBAC，**禁止前端隐藏代替授权**。

> **待验证**：人工补偿的审批层级、SLA 目标、工单系统集成方式需与运营确认。

## 6. 状态机（本地任务同步状态）

```mermaid
stateDiagram-v2
    [*] --> PENDING: 平台创建资料任务
    PENDING --> ENQUEUED: 写入 Outbox + IntegrationJob
    ENQUEUED --> SENDING: 首次调用筑序 API
    SENDING --> ACCEPTED: 筑序受理并返回外部任务ID
    SENDING --> RETRYING: 瞬态失败（网络/超时/5xx/429）
    RETRYING --> SENDING: 退避后重试（复用幂等键）
    RETRYING --> DEAD_LETTER: 达到次数/时长上限
    SENDING --> FAILED: 确定性失败（4xx/契约/版本/冲突）
    FAILED --> COMPENSATING: 启动补偿
    DEAD_LETTER --> COMPENSATING: 生成人工补偿工单
    COMPENSATING --> ACCEPTED: 补偿成功
    COMPENSATING --> COMPENSATED: 手工归档/取消收敛
    ACCEPTED --> COMPLETED: Webhook 完成事件/查询确认
    COMPLETED --> [*]
    COMPENSATED --> [*]
    COMPENSATING --> CANCELLED: 人工取消（二次确认）
    CANCELLED --> [*]
```

> 状态名为平台侧定义（建议），与外部任务状态区分；`DocumentTask` 业务状态由平台维护，`sync_status` 仅表达协同进展。

## 7. 断路保护与降级

- **维度**：按「筑序实例 + 接口」统计失败率与延迟。
- **状态**：Closed（正常）→ Open（失败率/延迟超建议阈值，快速失败）→ Half-Open（受控探测）→ Closed/Open。
- **建议初值（待验证）**：统计窗口建议 60 秒，失败率阈值建议 50%，熔断时长建议 30 秒，半开探测请求数建议 3。
- **降级**：Open 期间新资料任务保留为本地 `PENDING`，允许手工归档；不阻塞平台核心施工流程。
- **恢复**：半开探测成功后逐步放量；失败则延长熔断时长（指数）。
- **待验证**：阈值与时长须压测校准；不得对外承诺筑序可用性。

## 8. 数据一致性对账

- **对账周期**：建议定时（如每 15 分钟）扫描 `IntegrationJob` 中 `ACCEPTED`/`SENDING` 但长时间未 `COMPLETED` 的任务（周期待验证）。
- **对账动作**：经查询接口（建议契约，待验证）比对筑序侧状态与平台 `sync_status`。
- **差异处置**：
  - 平台以为失败但筑序成功 → 收敛为 `ACCEPTED`/`COMPLETED`，补写 `ExternalDocumentReference`。
  - 平台以为成功但筑序无记录 → 触发补偿（重放或人工）。
- **对账审计**：记录扫描范围、差异数、处置结果。

## 9. 监控告警

| 指标（建议） | 告警条件（建议初值，待验证） | 通知对象 |
| --- | --- | --- |
| 调用失败率 | 窗口内 > 阈值 | 集成层值班 |
| P95/P99 延迟 | 超建议上限 | 集成层值班 |
| 断路开启次数 | 短时多次开启 | 架构/运维 |
| 失败队列积压 | 积压 > 建议阈值 | 运维 |
| Webhook 验签失败率 | 异常升高 | 安全/运维 |
| 补偿成功率 | 低于建议阈值 | 运维 |
| 契约不兼容事件 | 任意一次 | 架构 |

> 告警阈值与通知渠道为建议，需与运营确认；不得依据本文宣称筑序 SLA。

## 10. 审计证据

每次失败与补偿留存 append-only 审计：

| 字段 | 说明 |
| --- | --- |
| `trace_id` | 全链路追踪 ID |
| `tenant_id` / `project_id` | 租户与项目上下文 |
| `idempotency_key` | 幂等键 |
| `action` / `external_task_id` | 动作与外部任务标识 |
| `error_code` / `error_category` | 建议错误码与分类 |
| `attempts` / `next_retry_at` | 重试进度 |
| `compensation_type` / `operator_ref` | 补偿类型与操作人（映射后） |
| `before_status` / `after_status` | 状态迁移前后 |

## 11. 场景 D 端到端演练步骤与验收标准

> 目标：验证「筑序不可用 → 保留任务 → 记录失败 → 自动重试 → 人工补偿」全链路（场景 D，见 [集成架构](./BUILDORDER_INTEGRATION_ARCHITECTURE.md)）。

### 11.1 演练步骤

1. **准备**：在测试租户下创建施工任务与资料任务；确认映射有效；记录基线状态。
2. **注入故障**：在测试环境模拟筑序不可用（超时 / 5xx / 断路），不触达生产。
3. **触发创建**：发起资料任务创建请求。
4. **观察保留**：确认 `DocumentTask` 保留、`IntegrationJob.sync_status=FAILED`、失败原因与 trace 已记录。
5. **观察重试**：确认按退避重试、复用幂等键、attempts 递增、未产生重复任务。
6. **观察断路**：达到阈值后断路打开，新任务快速失败并降级为本地 `PENDING`，允许手工归档。
7. **人工补偿**：生成工单；运维核对并选择补偿/手工归档/取消；确认状态收敛。
8. **恢复验证**：筑序恢复后半开探测成功，断路关闭，积压任务收敛。
9. **证据留存**：导出审计、失败队列记录、对账报告。

### 11.2 验收标准

- AC-D1：筑序不可用时平台核心流程不中断，任务不丢失。
- AC-D2：失败原因、trace、幂等键、租户上下文完整记录，可检索。
- AC-D3：重试复用幂等键，未产生重复外部任务。
- AC-D4：达到上限进入失败队列，断路触发降级路径。
- AC-D5：人工补偿后状态收敛，审计证据完整。
- AC-D6：恢复后积压任务自动收敛，对账差异清零。

> **待验证**：演练环境如何模拟筑序故障、故障注入工具、演练频次需与测试/运维确认（见 [测试策略](../quality/TEST_STRATEGY.md)）。

## 12. 补偿时序（建议契约，待验证）

```mermaid
sequenceDiagram
    participant FQ as 失败队列
    participant IL as Integration Layer
    participant DB as 平台数据库
    participant OP as 运维
    participant BO as 筑序 API（恢复后，建议契约）
    FQ->>IL: 取出超时任务（attempts 达上限）
    IL->>CB: 查询断路状态
    alt 断路关闭/半开
        IL->>BO: 复用幂等键重放
        alt 成功
            BO-->>IL: 外部任务ID/确认
            IL->>DB: 收敛 sync_status=ACCEPTED
        else 仍失败
            IL->>DB: 生成人工补偿工单
        end
    else 断路打开
        IL->>DB: 生成人工补偿工单 + 降级
    end
    OP->>IL: 核对并提交处置（重试/手工归档/取消）
    IL->>DB: 写审计 before/after + operator_ref
    IL->>DB: 最终状态收敛（COMPENSATED/CANCELLED）
```

## 13. 假设与待验证清单

**假设**
- A1：平台具备 Outbox、失败队列、断路、对账能力（设计目标）。
- A2：瞬态失败可重试，确定性失败不可重试。

**待验证**
- V1：退避/超时/断路/重试阈值的校准值。
- V2：筑序错误码、限流策略、`Retry-After` 支持情况。
- V3：补偿与工单系统集成方式、审批层级。
- V4：对账周期与状态语义与筑序联调确认。

## 14. 关联文档

- [集成架构](./BUILDORDER_INTEGRATION_ARCHITECTURE.md) · [API 契约草案](./BUILDORDER_API_CONTRACT.md) · [映射治理](./BUILDORDER_MAPPING.md)
- [数据完整性、一致性与修复机制](../architecture/DATA_INTEGRITY.md) · [测试策略](../quality/TEST_STRATEGY.md)
