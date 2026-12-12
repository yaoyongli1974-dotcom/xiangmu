# 数据完整性、一致性与修复机制
> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[领域模型与边界划分](./DOMAIN_MODEL.md) | [核心 ER 图](./ERD.md) | [数据所有权矩阵](./DATA_OWNERSHIP.md) | [多租户与授权](./TENANCY_AND_AUTHORIZATION.md)

## 1. 目标与适用边界

本文定义数据写入、并发、异步、编号、审计、修复与一致性校验的统一约定，适用于全部 21 个模块。核心目标：

- 状态由服务端状态机掌控，前端只提交意图。
- 每次写操作有明确事务边界；跨模块经 Outbox + Celery 最终一致。
- 所有写入可追溯、可幂等重试、并发安全。
- 口径分离：经营口径与成本口径互不覆盖；平台为管理辅助，非财务软件。

> 假设：模块化单体 + 单 PostgreSQL 实例，跨模块一致性以最终一致为主，避免分布式事务。
> 待验证：是否引入 saga 编排器管理长事务流程（合同→结算→回款），视首期流程复杂度决定。

## 2. 事务边界

### 2.1 基本原则

1. **单聚合根单事务**：一次事务只修改一个聚合根及其本地子实体（如 Contract + ContractItem + ContractChange）。
2. **跨模块不共享事务**：合同变更不得在同一事务内直接改预算/成本；通过领域事件异步传播。
3. **业务写入 + Outbox 事件 + 审计事件同事务**：三者原子提交，杜绝"业务成功但事件丢失"。
4. **事务首句设租户上下文**：`BEGIN; SET LOCAL app.current_tenant = '<uuid>';`（见 [多租户与授权](./TENANCY_AND_AUTHORIZATION.md)）。
5. **读操作**不强制事务，但一致读用事务 + RLS 上下文。

### 2.2 写请求事务时序

```mermaid
sequenceDiagram
    participant C as Client
    participant API as API 层
    participant TC as TenantContext
    participant S as Service
    participant DB as PostgreSQL(RLS)
    participant OB as Outbox Relay
    participant W as Celery Worker

    C->>API: 提交意图(如"确认验收")
    API->>TC: 构建 TenantContext + 鉴权
    TC->>S: 调用领域服务
    S->>DB: BEGIN; SET LOCAL app.current_tenant
    S->>DB: 加载聚合根(version)
    S->>S: 服务端状态机校验
    alt 状态不合法
        S-->>API: 409/422 拒绝
        API-->>C: 错误
    else 合法
        S->>DB: UPDATE 聚合根 SET version=version+1
        S->>DB: INSERT audit_events
        S->>DB: INSERT outbox_event
        S->>DB: COMMIT
        DB-->>OB: 可见新 outbox 行
        OB->>W: 投递事件
        W->>W: 幂等消费(event_id 去重)
        S-->>API: 成功
        API-->>C: 200
    end
```

## 3. 状态机服务端验证

1. 每个有状态实体在 Service 层有唯一状态机定义（见 [领域模型](./DOMAIN_MODEL.md) 第 6 节）。
2. API 接收"意图"而非"目标状态"，例如提交 `intent=APPROVE_CONTRACT`，由服务端计算 next state。
3. 非法迁移返回 409（冲突）或 422（语义错误），并记录审计。
4. 状态机校验与写入在同一事务内，避免校验后状态被并发改变。
5. 前端按钮禁用仅改善体验，不作为校验手段。

```mermaid
flowchart TD
    A[收到状态变更意图] --> B[加载聚合根当前状态]
    B --> C{状态机转移表允许?}
    C -->|否| D[返回 409 + 审计拒绝原因]
    C -->|是| E{权限允许该操作?}
    E -->|否| F[返回 403 + 审计]
    E -->|是| G[写入新状态 version+1]
    G --> H[写审计 + Outbox]
    H --> I[COMMIT]
```

## 4. 幂等设计

| 场景 | 幂等键 | 措施 |
| --- | --- | --- |
| API 写 | 请求头 `Idempotency-Key` | 服务端保存键→响应，重复返回首次结果 |
| Celery 消费 | `event_id` | 消费表 `processed_event(event_id)` 唯一约束去重 |
| 外部集成回调 | 外部事件 ID | `INTEGRATION_JOB` 记录已处理外部 ID |
| 文件下载 | 签名 token | 短时有效，重复下载不产生副作用 |
| 编号生成 | 业务键 + 日期 | 序列生成放在事务内，唯一约束兜底 |

> 幂等与业务写入同事务：消费事件处理业务 + 记录 `processed_event` + 写审计原子提交，防止"处理成功但未记去重"。

## 5. 并发乐观锁

1. 所有可变业务表含 `version` 列；UPDATE 带 `WHERE id=? AND version=?`，影响行数为 0 则返回 409。
2. 客户端读时携带 version，写时回传；不匹配需重新读取重试。
3. 对高冲突实体（进度填报、库存扣减、回款登记）可结合行锁 `SELECT ... FOR UPDATE`，但仍在单聚合内。
4. append-only 表（审计、成本流水、库存流水、复测记录）不使用乐观锁，依靠顺序追加。

```mermaid
sequenceDiagram
    participant U1 as 用户A
    participant U2 as 用户B
    participant S as Service
    participant DB as DB
    U1->>S: 读取实体 v=5
    U2->>S: 读取实体 v=5
    U1->>DB: UPDATE ... WHERE version=5
    DB-->>U1: 成功 v=6
    U2->>DB: UPDATE ... WHERE version=5
    DB-->>U2: 0 行 -> 409 冲突
    U2->>S: 重新读取 v=6 重试
```

## 6. 业务编号

1. **原则**：`id`=UUIDv4 技术主键；`biz_no`=租户内业务序列，用户可见、可公布。
2. 格式：`{前缀}-{年}-{序号}`，例如合同 `HT-2026-000123`、任务 `RW-2026-000456`。
3. 序号由租户内序列表 `biz_sequence(tenant_id, prefix, year, next_val)` 在事务内取号；唯一约束 `UNIQUE(tenant_id, biz_no)` 兜底。
4. 编号一经生成不可变；作废实体保留编号，不回收复用。
5. 私有化部署等同于单租户，规则不变。

## 7. 软删除与真实删除

| 操作 | 规则 | 审批 | 审计 |
| --- | --- | --- | --- |
| 软删除 | 置 `deleted_at`，默认查询过滤 | 普通权限 | 记审计 |
| 真实删除 | 仅法定/安全场景（销毁文件物理副本） | 管理员 + 销毁审批 | 强制审计 + 不可逆清单 |
| 归档 | 转冷存储，元数据在线 | 归档流程 | 记审计 |
| 禁止 | 有下游引用的实体物理删除 | — | RLS/触发器拦截 |

> 被引用实体（如已被 EngineeringSystem 引用的 SystemType）只能停用/软删除，不得物理删除。

## 8. 审计（append-only）

1. `AUDIT_EVENT` 只 INSERT；UPDATE/DELETE 由触发器拒绝（见 ERD 第 12 节）。
2. 记录 `tenant_id, actor, action, entity_type, entity_id, occurred_at, payload_ext`。
3. 业务写入 + 审计 + Outbox 同事务，保证"有变更必有审计"。
4. 权限变更、状态迁移、金额调整、审批结论、外部同步均为必审计事件。
5. 审计不可被业务模块修改；reporting 只读。

## 9. 不可逆操作清单

以下操作需二次确认 + 审批 + 审计，且不可通过普通 API 撤销：

| 操作 | 约束 |
| --- | --- |
| 合同作废 | 已生效合同作废需审批，关联变更/结算冻结 |
| 资料销毁 | 到期销毁审批通过后删除物理副本 |
| 租户停用 | 停止全部访问，数据保留 |
| 用户退出项目 | 保留历史，撤销当前访问权 |
| 主数据预置项变更 | 平台发布流程，租户不可改 |
| 审计表任何变更 | 触发器禁止 |

## 10. 数据修复机制

1. 修复以新增修正记录或新版本方式完成，禁止直接覆盖历史（如成本冲销用反向流水）。
2. 数据修复脚本必须：限定 `tenant_id`、走事务、写审计、经审批、先在预发验证。
3. 批量修复用 Celery 任务分片执行，记录每片结果与可回滚标记。
4. 修复后跑一致性校验（第 11 节）并输出差异报告。
5. 禁止绕过状态机的直接 SQL 改状态；确需修复则由归属模块提供"管理修正"入口并留痕。

## 11. 一致性不变量

以下不变量由 Service 校验 + 定时任务巡检（不一致告警），是核心正确性基线。

### 11.1 合同金额关系（经营口径）

```
合同最终额 = 合同原额 + Σ已生效变更额
已回款额   = Σ PaymentRecord.received_amount
结算额     = Σ Settlement.settlement_amount
不变式: 已回款额 <= 合同最终额(容差内), 结算额 <= 合同最终额
产值/收入/利润为经营估算口径，不与成本口径字段混写
```

### 11.2 成本四区分（成本口径）

预算/承诺/实际/支付四类分开，不互相覆盖：

```
预算 = Σ BUDGET.total_amount(按版本)
承诺 = Σ COST_TRANSACTION(side='commit')
实际 = Σ COST_TRANSACTION(side='actual')
支付 = Σ COST_TRANSACTION(side='payment')
不变式: 四类各自独立累加, 任一 access 不写经营口径表
平台为管理辅助, 不产生财务分录
```

### 11.3 设备链路完整

```
EQUIPMENT_BATCH.model_id -> DEVICE_MODEL.category_id -> DEVICE_CATEGORY
DEVICE_INSTANCE.batch_id 存在, model_id 与批次型号一致
DEVICE_INSTANCE.location_id 存在(可空于未安装态)
领用安装: EQUIPMENT(库存态) -> DEVICE_INSTANCE(现场态) 一一转换, 序列号唯一
五类实体不得合并; 链路列必须是真实外键, 不存于 JSONB
```

### 11.4 点位状态与绑定

```
ENGINEERING_POINT.system_id 必填; location_id 可空
POINT_DEVICE_BINDING 多对多可选: 点位可无设备/多设备/共享位置
状态迁移遵循设计->...->合格/不合格; 不合格必须整改复测后方可合格
不强制一设备一位置
```

### 11.5 测试结果与复测

```
TEST_RESULT 属于 TEST_EXECUTION; 一条执行含多条用例结果
失败用例产生 RETEST_RECORD(append-only), 不覆盖原 TEST_RESULT
CommissioningTask 状态: 有用例失败则不可直接"通过"
验收 ACCEPTANCE_RECORD 仅在调试通过后产生
```

### 11.6 资料完整性

```
DOCUMENT_VERSION 版本链连续(version_no 递增), 旧版本不可改
DOCUMENT_METADATA 归档需 ARCHIVE_RECORD 状态机完成
筑序外部资料仅 EXTERNAL_DOC_REFERENCE 存引用/同步态, 无内部编制数据
资料任务->元数据->版本->归档 链路无孤儿
```

### 11.7 不变量巡检时序

```mermaid
flowchart TD
    A[定时巡检任务] --> B[按租户扫描不变量]
    B --> C{合同金额/回款超限?}
    C -->|是| X[告警 + 生成差异报告]
    C -->|否| D{设备链路断裂?}
    D -->|是| X
    D -->|否| E{点位/测试状态矛盾?}
    E -->|是| X
    E -->|否| F{资料链孤儿?}
    F -->|是| X
    F -->|否| G[记录巡检通过审计]
```

## 12. Outbox + Celery

1. 业务写入时同事务插入 `OUTBOX_EVENT`（含 `event_id, tenant_id, type, payload, occurred_at`）。
2. Outbox Relay 轮询未投递事件，投递至 Celery；投递状态记 `published_at`。
3. Celery 消费者必须幂等（第 4 节），携带 TenantContext（见 [多租户与授权](./TENANCY_AND_AUTHORIZATION.md)）。
4. 失败进入重试与死信，超过阈值告警；不丢失事件（至少一次投递 + 幂等消费）。
5. 事件载荷用 ID + 版本号，不携带大字段正文。

## 13. JSONB 允许/禁止清单

JSONB **仅用于扩展属性**，不得承载核心关系、金额、状态或业务编号。

### 13.1 允许（扩展属性）

| 字段 | 用途 |
| --- | --- |
| `TENANT.settings_ext` | 租户界面/开关配置 |
| `DEVICE_MODEL.spec_ext` | 型号规格参数（厂商自定义键值） |
| `DEVICE_INSTANCE.attrs_ext` | 实例扩展属性（如自定义标签） |
| `SYSTEM_CONFIGURATION.config_ext` | 系统配置扩展参数（非关系引用） |
| `SCHEDULE_BASELINE.snapshot_ext` | 基线快照扩展（只读副本） |
| `AUDIT_EVENT.payload_ext` | 审计附加上下文 |

### 13.2 禁止（核心关系不得入 JSONB）

| 禁止项 | 正确做法 |
| --- | --- |
| 外键 ID（如 `device_id`、`point_id`）藏于 JSONB | 用真实外键列 |
| 金额/数量（合同额、成本、回款） | 用 numeric 列，便于约束与聚合 |
| 状态枚举 | 用 text 列 + 状态机校验 |
| 业务编号 `biz_no` | 用唯一约束列 |
| 版本/乐观锁 | 用 version 列 |
| 租户隔离列 | 用 tenant_id 列 + RLS |
| 可关联实体关系（点位-设备、系统-设备） | 用关联表/外键列 |

> 判定标准：若某字段会被 join、被约束、被聚合、被索引或参与状态机，则必须是真实列；只有"展示用、不参与逻辑"的键值才可放 JSONB。

```mermaid
flowchart TD
    A[待建模字段] --> B{会被 join 或作为外键?}
    B -->|是| Z[真实外键列]
    B -->|否| C{会被聚合/约束/索引?}
    C -->|是| Z
    C -->|否| D{参与状态机/权限/租户隔离?}
    D -->|是| Z
    D -->|否| E[可作为 JSONB 扩展属性]
```

## 14. 假设与待验证

> 假设：PostgreSQL 单实例 + 模块化单体，最终一致由 Outbox 保证，不引入分布式事务。
> 待验证：巡检频率与告警阈值需结合业务规模设定；高冲突实体是否改用行级锁需压测决定。
> 待验证：经营口径与成本口径的容差阈值（回款超合同额容差）需财务顾问确认，平台仅做提示不做账务处理。
