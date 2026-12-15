# 工程系统-设备-点位模型

> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001
> 关联文档：[垂直业务架构](VERTICAL_BUSINESS_ARCHITECTURE.md) · [弱电工程全生命周期](LOW_VOLTAGE_LIFECYCLE.md) · [调试与验收](COMMISSIONING_AND_ACCEPTANCE.md) · [领域模型](DOMAIN_MODEL.md) · [数据完整性](DATA_INTEGRITY.md)

## 1. 文档目的与范围

本文档定义弱电/建筑智能化垂直场景的核心主数据模型：`SystemType` 可配置系统目录、`EngineeringSystem` 工程系统、五类严格区分的设备实体，以及 `EngineeringPoint` 点位模型的适用范围与边界。重点给出实体定义与反例、设备链路、系统-设备-点位关系图、字段与唯一约束、状态机、版本与变更、与施工/测试/资料的关联，以及系统分类配置的数据结构与治理。

本文档是业务与数据语义基线，不描述数据库物理实现细节，不承诺工期。数据库物理设计以 `ERD.md` 为准，通用约束继承[数据完整性](DATA_INTEGRITY.md)。

> 假设：首期弱电客户以「系统→设备→点位」三级台账为核心管理对象。
> 待验证：不同客户对点位定义与设备编码规则的实际差异。

## 2. 通用约定

- 模块化单体 21 模块；本文主责模块为 `engineering` 与 `equipment`，协作 `procurement`/`inventory`/`construction`/`commissioning`/`documents`。
- 多租户共享库 + 共享 schema + `tenant_id` + PostgreSQL RLS + `TenantContext` 双重防线。
- 主键 UUIDv4；业务编号为租户内序列（如 `SYS-2026-0001`、`DEV-2026-0001`）；软删除 `deleted_at`；审计 append-only；`version` 乐观锁；异步 Outbox + Celery。
- JSONB 仅用于扩展属性（`metadata`），不替代核心关系字段。
- 状态流转由 Service 层服务端状态机控制，前端不得直接改状态。
- 所有关联通过稳定标识引用，不靠显示名称匹配。

## 3. SystemType 可配置系统目录

### 3.1 设计原则

`SystemType` 是工程系统的分类目录，属租户可配置数据，不是代码枚举。原则如下：

1. 系统类型（如视频监控、门禁一卡通、综合布线、火灾报警、楼宇自控、公共广播、机房工程等）以数据行存储，代码中禁止写死系统类型枚举常量。
2. 目录项由租户管理员按租户配置，支持启用/停用；停用不影响已引用该目录的历史系统实例。
3. 支持父子层级（`parent_id`）表达系统大类/子类，不写死层级数。
4. 点位适用性规则（`PointRule`）关联到目录项，按需配置，不作强制校验写死。
5. 目录项以稳定 `system_type_code`（租户内唯一）供报表、集成与调试模板引用，显示名称可变而引用不失效。
6. 目录变更记录 `version` 与 append-only 审计。

### 3.2 数据结构

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | UUIDv4 | 主键 |
| `tenant_id` | UUIDv4 | 租户标识，RLS 约束 |
| `system_type_code` | 文本 | 租户内唯一稳定编码 |
| `name` | 文本 | 显示名称，可修改 |
| `parent_id` | UUIDv4 可空 | 父目录项，形成层级 |
| `enabled` | 布尔 | 是否启用 |
| `point_rule_ref` | UUIDv4 可空 | 关联点位规则 |
| `metadata` | JSONB | 扩展属性 |
| `version` | 整数 | 乐观锁 |
| `created_at` / `updated_at` / `deleted_at` | 时间戳 | 审计与软删除 |

唯一约束：`(tenant_id, system_type_code)` 唯一（未删除记录）；`(tenant_id, parent_id, name)` 同级唯一。

### 3.3 治理

- 目录项新增/停用/改名由平台租户管理员在服务端完成，留 append-only 审计。
- `system_type_code` 一经被 `EngineeringSystem` 引用，不得修改；需变更时新建目录项并迁移引用（留变更记录）。
- 系统分类配置变更通过领域事件通知 `engineering`/`commissioning`/`documents`，触发调试模板与资料目录的重新匹配。
- 目录导入模板为「待验证」项（见第 12 节）。

### 3.4 行业技术基线（BAS/BMS，来源引用）

以下为公开可核验的行业事实，作为 `SystemType` 目录、设备型号技术参数、点位类型与联动测试用例设计的输入依据。

> 来源：Wikipedia, "Building automation", https://en.wikipedia.org/wiki/Building_automation ，信息日期 2026-12-12。

- **BAS/BMS 集中控制范围**：楼宇自动化系统/楼宇管理系统（BAS/BMS）集中控制暖通空调（HVAC）、电气、照明、遮阳、门禁与安防。这些领域可作为 `SystemType` 目录项的默认建议分类（HVAC、电气、照明、遮阳、门禁、安防等），但目录本身仍为租户可配置数据，代码不写死系统类型枚举。
- **消防与电梯联动**：BAS/BMS 可与火灾报警、电梯联动，例如烟雾报警时关闭风阀、启动排烟、电梯返回首层。此类联动关系作为系统间联动场景与联动测试用例的设计依据（见[调试与验收](COMMISSIONING_AND_ACCEPTANCE.md)）。
- **I/O 信号类型**：输入/输出分模拟量与数字量。模拟量如温度、湿度、压力，常见信号为 4–20mA、0–10V；数字量如门磁、电流开关、干接点、脉冲。该分类作为 `EngineeringPoint` 点位类型与 `PointRule` 信号口径的设计依据（见第 7.4 节）。
- **控制器层级**：控制器可分为 PLC、系统级控制器、末端控制器。该层级作为 `DeviceCategory`/`DeviceModel` 的技术分类维度建议，以目录数据表达，不写死枚举。
- **通信协议**：行业常见协议包括 BACnet、LonTalk、KNX、DALI、Zigbee、SNMP。协议作为 `DeviceModel` 规格（`spec`）与 `SystemType` 扩展属性（`metadata`）的可配置登记字段，用于兼容性登记；平台不声明任何具体厂商的支持情况。
- **市场与集成现状**：原文指出专有硬件在控制器市场占主导、跨厂商软件集成较差。此为背景事实，正是采用可配置 `SystemType` 目录、避免代码写死系统类型与协议枚举、以稳定标识支撑集成的设计动机；不代表本平台已解决跨厂商集成问题。

> 假设：上述默认分类与信号类型可覆盖首期客户常见弱电场景。
> 待验证：客户实际采用的协议与控制器层级分布，决定是否提供目录导入模板（第 3.3 节）。

## 4. EngineeringSystem 工程系统

### 4.1 定义

`EngineeringSystem` 是某项目下按 `SystemType` 建立的工程系统实例，代表一组协同实现特定功能的设备与点位的集合（如「3 号楼视频监控系统」）。支持系统/子系统层级（`parent_id`）。

### 4.2 字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | UUIDv4 | 主键 |
| `tenant_id` | UUIDv4 | 租户标识 |
| `project_id` | UUIDv4 | 所属项目 |
| `system_type_id` | UUIDv4 | 引用 `SystemType` |
| `parent_id` | UUIDv4 可空 | 父系统/子系统 |
| `code` | 文本 | 租户内业务编号，如 `SYS-2026-0001` |
| `name` | 文本 | 系统名称 |
| `status` | 枚举 | 系统状态（见第 8 节） |
| `location_scope` | 文本 | 覆盖范围描述 |
| `version` | 整数 | 乐观锁 |
| `metadata` | JSONB | 扩展属性 |
| `created_at` / `updated_at` / `deleted_at` | 时间戳 | 审计与软删除 |

唯一约束：`(tenant_id, code)` 唯一（未删除记录）；`(tenant_id, project_id, system_type_id, name)` 不重复。

### 4.3 关联

- 一个 `EngineeringSystem` 关联多个 `DeviceInstance`（通过安装位置与归属系统），一个设备实例可归属一个主系统并可被多系统逻辑引用（由 `PointRule` 决定）。
- 一个 `EngineeringSystem` 关联多个 `EngineeringPoint`；点位与系统的关联按可配置规则建立。
- 系统状态随设备与调试进度由 Service 层汇总推进。

## 5. 五类设备实体定义与区别

五类实体严格区分，各自表达不同业务语义，禁止混用。

### 5.1 DeviceCategory（设备类别）

- **语义**：分类维度（如摄像机、门禁控制器、交换机、线缆），是目录/分类，不是可采购或可安装的实物。
- **字段**：`id`、`tenant_id`、`code`、`name`、`parent_id`、`enabled`、`version`、`metadata`、时间戳。
- **唯一约束**：`(tenant_id, code)` 唯一。
- **示例**：类别「网络摄像机」。

### 5.2 DeviceModel（设备型号）

- **语义**：厂商+型号规格定义（如某厂商某型号摄像机），是规格模板，不是某一台具体设备。
- **字段**：`id`、`tenant_id`、`device_category_id`、`manufacturer`、`model_code`、`spec`（JSONB 扩展规格）、`version`、`metadata`、时间戳。
- **技术参数（来源引用）**：`spec` 可登记通信协议（BACnet、LonTalk、KNX、DALI、Zigbee、SNMP 等，见第 3.4 节）、I/O 信号类型（模拟量/数字量）与控制器层级（PLC/系统/末端）；这些作为规格属性由目录配置，不写死枚举；平台不声明具体厂商支持情况。
- **唯一约束**：`(tenant_id, manufacturer, model_code)` 唯一。
- **示例**：型号「厂商 A / IPC-123」。
- **状态标注（v0.7.0）**：本节目标模型已由 v0.7.0 **`equipment_models` 表落地（项目级，非租户级）**
  —— `manufacturer`/`model_code`/`category`（文本）/`spec_version`/`status(active|archived)`/`spec`
  已建列（`spec` 为文本列而非本节所述 JSONB），code 项目内唯一、软删除、RLS+复合外键；
  未建 `version` 乐观锁与 `device_category_id` 关联，租户级共享型号目录延后（ADR-022）。

### 5.3 EquipmentBatch（到货批次）

- **语义**：一次采购到货的批次，承载采购订单、到货日期、数量、供应商、检验状态。是「货到了一批」的事实，不区分到货后的每一台。
- **字段**：`id`、`tenant_id`、`purchase_order_id`、`supplier_id`、`device_model_id`、`batch_code`、`arrival_date`、`quantity`、`expected_quantity`、`inspection_status`、`version`、`metadata`、时间戳。
- **唯一约束**：`(tenant_id, batch_code)` 唯一。
- **状态**：`EXPECTED/ARRIVED/INSPECTED/DELAYED/REJECTED`。

### 5.4 DeviceInstance（实例 + 序列号 + 设备编码）

- **语义**：一台可安装、可调试、可移交的具体设备实物，是设备链路的核心实体。必须带序列号（厂商唯一）与设备编码（租户内唯一）。
- **字段**：`id`、`tenant_id`、`device_model_id`、`equipment_batch_id`、`serial_number`、`device_code`、`status`、`current_location_id`（可空）、`version`、`metadata`、时间戳。
- **唯一约束**：`(tenant_id, device_code)` 唯一；`(tenant_id, device_model_id, serial_number)` 唯一。
- **示例**：某型号摄像机的一台，序列号 `SN-0001`，设备编码 `DEV-2026-0102`。

### 5.5 InstallationLocation（安装位置）

- **语义**：设备安装的具体位置（楼/层/房间/点位描述），是位置实体，不是设备本身。
- **字段**：`id`、`tenant_id`、`project_id`、`building`、`floor`、`room`、`description`、`version`、`metadata`、时间戳。
- **唯一约束**：`(tenant_id, project_id, building, floor, room, description)` 唯一。
- **关联**：`DeviceInstance.current_location_id` 引用安装位置；安装位置可关联多个设备实例。
- **状态标注（v0.7.0）**：本节目标模型已由 v0.7.0 **`locations` 物化路径树落地（项目级）**——
  `building/floor/area/room/equipment_room/outdoor/other` 节点类型 + `path` 物化路径（项目内唯一）+
  复合父外键 RESTRICT；点位经可选 `location_points.location_id` 挂接。本节扁平
  `building/floor/room` 列描述的存量形态见 `location_points` 既有自由文本列（本版保留）。

### 5.6 反例：不得把型号当实例

```text
错误示例：把 DeviceModel「IPC-123」当作一台已安装设备，给「型号」赋予序列号与安装位置。
- 后果：无法区分同一型号的多台实物；序列号与设备编码无处安放；到货批次与实物无法对应；调试与移交对象失真。
正确做法：
- DeviceCategory「网络摄像机」→ DeviceModel「厂商A/IPC-123」→ EquipmentBatch「到货批次 B-001」→
  DeviceInstance「DEV-2026-0102，SN-0001」→ InstallationLocation「3号楼5层走廊」。
- 序列号与设备编码只属于 DeviceInstance；安装位置只属于实例的安装事实。
```

> 说明：型号是「规格模板」，批次是「到货事实」，实例是「可管理实物」，位置是「空间事实」。四者不可替代。

## 6. 设备链路

```mermaid
flowchart TD
    PO[PurchaseOrder 采购订单] --> EB[EquipmentBatch 到货批次]
    EB --> DI[DeviceInstance 实例 序列号+设备编码]
    DI --> IL[InstallationLocation 安装位置]
    IL --> ES[EngineeringSystem 工程系统]
    ES --> COM[Commissioning 调试]
    COM --> ACC[Acceptance 验收]
    ACC --> HD[Handover 交付]
    DM[DeviceModel 型号] -.规格定义.-> DI
    DC[DeviceCategory 类别] -.分类.-> DM
    EB -.到货对应型号.-> DM
```

链路语义：采购订单→到货批次→实例→安装位置→系统→调试→验收→交付；型号与类别作为定义维度横向引用，不构成链路主链。

## 7. 点位模型适用性与边界

### 7.1 定义

`EngineeringPoint` 是工程中可被标识、施工与测试的逻辑或物理「点」，承载点位编码、类型、关联设备/系统、安装位置与状态。点位是弱电管理的的高价值对象，但**不强制一设备一位置**。

### 7.2 适用性规则（可配置，非强制）

点位适用性由 `PointRule` 配置到 `SystemType`，典型规则如下：

| 场景 | 规则 | 说明 |
| --- | --- | --- |
| 摄像机 | 一设备一点位 | 一台摄像机对应一个监控点位，常见默认 |
| 门禁读卡器 | 一设备一点位或一门一点位 | 按客户口径配置 |
| 逻辑点位（如报警防区、联动分组） | 一点位多设备 | 一个逻辑点位关联多台设备 |
| 多设备共点（如一对日夜摄像机） | 一点位多设备 | 由规则允许，不强制单设备 |
| 桥架/管线/线缆 | 无点位 | 此类实体不建点位，按材料/长度管理 |
| 公共广播扬声器 | 一设备一点位或按区域点位 | 按配置 |

### 7.3 边界

- 点位不是设备实例的别名；点位可对应设备、一组设备，或纯逻辑对象。
- 桥架/管线/线缆类无点位，避免制造无意义点位数据。
- 点位与安装位置可关联但不等同：逻辑点位可能无物理位置，物理点位可映射到安装位置。
- 点位规则按租户配置，平台提供默认模板，不强制统一口径。

> 假设：默认规则覆盖多数弱电客户常见系统。
> 待验证：客户自定义点位规则的复杂程度。

### 7.4 点位信号类型（来源引用）

依据公开行业事实（来源见第 3.4 节），点位可按信号性质分类，作为 `EngineeringPoint` 类型字段与 `PointRule` 信号口径的设计依据：

| 信号类型 | 典型对象 | 典型信号 | 点位设计含义 |
| --- | --- | --- | --- |
| 模拟量（ANALOG） | 温度、湿度、压力 | 4–20mA、0–10V | 点位需登记量程与单位，测试记录需保留读数 |
| 数字量（DIGITAL） | 门磁、电流开关、干接点、脉冲 | 开/关、脉冲计数 | 点位记录状态或计数值，测试关注通断与计数 |

- 信号类型作为点位扩展属性按租户配置，不强制所有系统采用同一口径。
- 模拟量点位的测试执行应记录读数与判定阈值；数字量点位记录通断/计数结果（见[调试与验收](COMMISSIONING_AND_ACCEPTANCE.md)第 7 节）。
- 系统间联动场景（如烟雾报警关闭风阀/排烟/电梯归首）作为联动测试用例的设计依据，详见[调试与验收](COMMISSIONING_AND_ACCEPTANCE.md)。

## 8. 状态机

系统、设备实例、点位分别有状态机，均由 Service 层服务端控制。

### 8.1 系统/设备实例状态机

```mermaid
stateDiagram-v2
    [*] --> 设计: 立项/深化
    设计 --> 采购: 列入采购清单
    采购 --> 到货: 到货登记
    到货 --> 安装: 安装记录
    安装 --> 调试: 调试计划启用
    调试 --> 验收: 测试通过
    调试 --> 安装: 测试失败整改
    验收 --> 移交: 验收通过
    移交 --> 保修: 保修期开始
    保修 --> [*]: 保修关闭
    采购 --> 设计: 采购取消回退
    到货 --> 采购: 到货延迟回退
```

状态枚举统一为 `DESIGN/PROCURED/ARRIVED/INSTALLED/COMMISSIONED/ACCEPTED/HANDED_OVER/WARRANTY`。系统状态由设备与调试进度汇总，设备实例状态绑定实物事实，二者可不同步但可追溯。

### 8.2 点位状态机

`DESIGN/INSTALLED/TESTED/ACCEPTED`，回退以变更事件与版本递增表达，不直接改历史状态。

## 9. 系统-设备-点位关系图

```mermaid
graph TD
    ST[SystemType 可配置目录] --> ES[EngineeringSystem 工程系统]
    ES --> ES2[子系统 parent_id]
    DC[DeviceCategory 类别] --> DM[DeviceModel 型号]
    DM --> DI[DeviceInstance 实例]
    EB[EquipmentBatch 批次] --> DI
    DI --> IL[InstallationLocation 安装位置]
    DI -->|归属| ES
    IL -->|物理映射| EP[EngineeringPoint 点位]
    ES -->|按 PointRule 关联| EP
    EP -->|逻辑关联多设备| DI
    EP --> TC[TestCase 测试用例]
    ES --> CC[CommissioningCase 调试用例]
```

关系约束：

- `EngineeringSystem` 通过 `system_type_id` 引用 `SystemType`；系统层级用 `parent_id`。
- `DeviceInstance` 通过 `device_model_id` 引用型号、`equipment_batch_id` 引用到货批次、`current_location_id` 引用安装位置，通过归属字段关联主系统。
- `EngineeringPoint` 与 `DeviceInstance`、`EngineeringSystem`、`InstallationLocation` 的关联按 `PointRule` 配置，数量关系可为 1:1、1:N 或 N:M，不写死。
- 系统间联动（如火灾报警联动 HVAC 风阀/排烟/电梯归首，来源见第 3.4 节）以 `EngineeringSystem` 集合为对象，联动测试用例引用多系统稳定标识（见[调试与验收](COMMISSIONING_AND_ACCEPTANCE.md)）。
- 点位与测试用例、系统与调试用例关联，驱动调试链路。

## 10. 版本与变更

- 所有核心实体带 `version` 乐观锁；并发更新冲突以 `version` 校验拒绝，由 Service 层重试或报错。
- 关键变更（系统分类调整、实例归属系统调整、点位关联变更、安装位置调整）登记 `version` 递增并写 append-only 审计，记录 `before`/`after` 摘要与 `reason`。
- 变更通过领域事件通知下游（`construction`/`commissioning`/`documents`），驱动施工任务、测试方案与资料目录更新。
- 实体软删除用 `deleted_at`；被调试或交付引用的实体不得物理删除，只能停用并保留引用完整。

## 11. 与施工/测试/资料的关联

- **施工任务**：`DeviceInstance` 安装、`EngineeringPoint` 施工关联 `Task`/`InstallationRecord`；任务完工触发资料任务。
- **测试**：`EngineeringSystem`/`DeviceInstance`/`EngineeringPoint` 是测试用例的执行对象；测试结果回写实例/点位状态（见[调试与验收](COMMISSIONING_AND_ACCEPTANCE.md)）。
- **资料**：系统/设备/点位台账与 `DocumentTask`/`DocumentFolder` 关联，竣工时按系统输出验收资料清单；平台持有业务对象与归档状态，筑序负责专业编制与校验，仅通过公开版本化 API 集成。
- **经营与成本**：设备/材料采购金额引用 `cost` 预算/承诺口径，不写实际支付（口径分离）。

## 12. 假设与待验证汇总

| 编号 | 类型 | 内容 | 验证路径 |
| --- | --- | --- | --- |
| A-1 | 假设 | 五类实体区分覆盖首期客户设备管理 | 试点客户台账对照 |
| A-2 | 假设 | 点位可配置规则满足多数系统 | 现场跟班调研 |
| V-1 | 待验证 | 系统分类目录是否存在跨客户共用标准 | 多客户目录汇总 |
| V-2 | 待验证 | 设备编码/序列号规则差异 | 客户台账抽样 |
| V-3 | 待验证 | 点位规则自定义复杂度与导入模板需求 | 技术负责人访谈 |
