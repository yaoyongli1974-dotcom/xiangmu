# 架构决策记录（ADR 日志）

> 状态：草稿（待评审） | 版本：v1.0 | 日期：2026-12-12
> 所属阶段：第五阶段 | 负责人：产品战略专项
> 关联文档：[技术架构](../architecture/TECHNICAL_ARCHITECTURE.md)、[API 约定](../architecture/API_CONVENTIONS.md)、[安全架构](../architecture/SECURITY_ARCHITECTURE.md)、[文件存储设计](../architecture/FILE_STORAGE.md)

## 0. 说明

本文记录平台关键架构决策，每条采用「编号—标题—状态—上下文—决策—选择依据—替代方案及否决理由—风险与缓解—影响模块—关联文档」结构。决策变更须新增 ADR 而非修改历史记录。文中使用「假设」「待验证」标注未确认前提。

---

## ADR-001 采用模块化单体架构

- **编号**：ADR-001
- **标题**：采用模块化单体架构，禁止初期微服务化
- **状态**：接受
- **上下文**：首期客户为中小型建筑施工企业（20–500 人、5–50 项目、1–10 亿产值），团队规模有限，需求变动快。假设不具备多团队独立运维微服务的组织条件。
- **决策**：所有模块运行于单一应用进程内，模块是逻辑边界而非部署单元；业务逻辑在 Service 层，跨模块经 Service/领域事件交互。
- **选择依据**：降低分布式复杂度（网络、事务、部署），迭代效率高，契合团队与规模。
- **替代方案及否决理由**：微服务——运维与分布式事务成本过高，超出首期需要；Serverless——私有化不支持且冷启动影响体验。
- **风险与缓解**：模块边界随时间腐化。缓解：强制分层与依赖方向、代码评审、禁止跨模块改表、依赖检查。
- **影响模块**：全部模块。
- **关联文档**：`../architecture/TECHNICAL_ARCHITECTURE.md`。

---

## ADR-002 后端采用 Python + FastAPI

- **编号**：ADR-002
- **标题**：后端采用 Python 3.12 + FastAPI + SQLAlchemy 2.x
- **状态**：接受
- **上下文**：需快速迭代多业务模块，前后端类型契约对齐，支持 OpenAPI 自动生成与数据报表。假设团队 Python 积累更强。
- **决策**：Python + FastAPI + Pydantic + SQLAlchemy 2.x + Alembic。
- **选择依据**：类型注解驱动校验与文档，生态适合数据处理与集成，Alembic 满足私有化版本升级。
- **替代方案及否决理由**：Java/Spring Boot——重量高、迭代慢；Node/NestJS——后端数据生态弱；Django——约定过重不利分层；Go——业务开发效率不如 Python。
- **风险与缓解**：路由层易堆积业务逻辑、阻塞 IO 影响协程。缓解：路由只做校验与调用，阻塞调用走线程池/Celery。
- **影响模块**：全部模块。
- **关联文档**：`../architecture/TECHNICAL_ARCHITECTURE.md`、`../architecture/API_CONVENTIONS.md`。

---

## ADR-003 前端采用 React + TypeScript + Vite

- **编号**：ADR-003
- **标题**：前端采用 React + TypeScript + Vite + Ant Design
- **状态**：接受
- **上下文**：中后台重表格/表单，需私有化静态部署与多模块路由。
- **决策**：React 18 + TS + Vite + Ant Design + React Router + TanStack Query。
- **选择依据**：组件丰富缩短工期，类型契约对齐后端，Vite 静态产物便于 Nginx 托管。
- **替代方案及否决理由**：Vue/Element Plus——团队积累弱；Angular——学习曲线陡；Next.js——无 SEO 需求且加重部署；Redux 全局态——与 TanStack Query 职责重叠。
- **风险与缓解**：主题差异、chunk 碎片化、缓存串租户。缓解：Design Token、聚合懒加载、queryKey 含 tenant/project。
- **影响模块**：前端应用、identity（登录界面）。
- **关联文档**：`../architecture/TECHNICAL_ARCHITECTURE.md`。

---

## ADR-004 共享库共享 schema + RLS 多租户

- **编号**：ADR-004
- **标题**：采用共享库 + 共享 schema + tenant_id + PostgreSQL RLS 双重防线
- **状态**：接受
- **上下文**：SaaS 多租户与私有化单租户需同一代码库；隔离需在应用与数据库双层保障。
- **决策**：共享库/schema，每表含 tenant_id，启用 RLS；TenantContext 为应用防线，RLS 为数据库防线；私有化为单租户模式。
- **选择依据**：运维成本可控，升级备份统一，RLS 提供强隔离底线。
- **替代方案及否决理由**：每租户独立库/schema——迁移运维随租户线性增长；MySQL——无原生 RLS；MongoDB——关联查询弱。
- **风险与缓解**：策略遗漏、会话变量串租户。缓解：建表模板+CI 检查、事务 `SET LOCAL`、并发测试。
- **影响模块**：tenancy 及全部含 tenant_id 的模块。
- **关联文档**：`../architecture/TECHNICAL_ARCHITECTURE.md`、`../architecture/SECURITY_ARCHITECTURE.md`。

---

## ADR-005 UUIDv4 主键 + 租户内业务序列

- **编号**：ADR-005
- **标题**：主键采用 UUIDv4，业务编号采用租户内序列
- **状态**：接受
- **上下文**：需支持多库合并、离线产生标识、对外稳定引用，同时展示可读业务编号（如合同号）。
- **决策**：技术主键用 UUIDv4；业务编号为租户内序列，由 tenancy 计数器按租户生成。
- **选择依据**：UUID 全局唯一、无中心分配；序列满足业务可读与租户内连续。
- **替代方案及否决理由**：自增 ID——泄露规模、合并冲突；雪花 ID——引入时钟依赖；业务号当主键——变更困难。
- **风险与缓解**：UUID 索引碎片、序列并发。缓解：合理索引策略、计数器行锁。
- **影响模块**：全部模块、tenancy。
- **关联文档**：`../architecture/TECHNICAL_ARCHITECTURE.md`、`../architecture/API_CONVENTIONS.md`。

---

## ADR-006 服务端状态机与 workflow 审批

- **编号**：ADR-006
- **标题**：审批由 workflow 服务端状态机裁决，禁止前端状态切换
- **状态**：接受
- **上下文**：合同、质量、安全等需审批流转；前端状态切换易被绕过导致越权流转。
- **决策**：workflow 模块维护审批定义与实例，服务端状态机唯一裁决状态；业务模块通过 Service 发起并接收结果。
- **选择依据**：集中控制、可审计、强一致流转。
- **替代方案及否决理由**：前端驱动状态——易伪造、不可信；各业务模块自管审批——重复且不一致。
- **风险与缓解**：状态机复杂、业务耦合。缓解：显式流转日志、回调契约、状态与业务解耦。
- **影响模块**：workflow、contract、quality、safety、documents、notification。
- **关联文档**：`../architecture/TECHNICAL_ARCHITECTURE.md`、`../architecture/API_CONVENTIONS.md`。

---

## ADR-007 软删除 + append-only 审计

- **编号**：ADR-007
- **标题**：业务数据软删除（deleted_at），审计 append-only
- **状态**：接受
- **上下文**：工程资料需保留历史、可恢复；审计需防抵赖与篡改。
- **决策**：所有业务表含 `deleted_at`，删除为逻辑置位；审计表仅插入，禁止 UPDATE/DELETE。
- **选择依据**：满足追溯与恢复需求，审计不可变增强合规。
- **替代方案及否决理由**：物理删除——不可恢复、破坏关联；可变审计表——易被篡改。
- **风险与缓解**：表膨胀、查询需过滤 deleted_at。缓解：索引、默认过滤视图、定期归档策略。
- **影响模块**：全部模块、audit。
- **关联文档**：`../architecture/TECHNICAL_ARCHITECTURE.md`、`../architecture/SECURITY_ARCHITECTURE.md`。

---

## ADR-008 JSONB 边界限定

- **编号**：ADR-008
- **标题**：JSONB 仅用于扩展属性，核心字段显式列
- **状态**：接受
- **上下文**：不同专业工程存在差异化扩展属性，需灵活存储但不能牺牲查询与约束。
- **决策**：JSONB 仅承载扩展属性（`extra`/`metadata`）；核心业务字段必须显式列并有类型与约束。
- **选择依据**：兼顾灵活性与可查询性、索引与一致性。
- **替代方案及否决理由**：全 JSONB——无约束、难索引、易腐化；无扩展字段——无法适配差异需求。
- **风险与缓解**：JSONB 被滥用。缓解：代码评审、命名约定（仅 extra 字段）、CI 检查。
- **影响模块**：全部模块。
- **关联文档**：`../architecture/TECHNICAL_ARCHITECTURE.md`。

---

## ADR-009 乐观锁 version

- **编号**：ADR-009
- **标题**：实体采用 version 字段乐观锁
- **状态**：接受
- **上下文**：多人并发编辑合同、进度、资料，需防覆盖更新。
- **决策**：核心实体含 `version`，更新须携带并匹配，不匹配返回 409。
- **选择依据**：冲突率低，乐观锁开销小、无长锁。
- **替代方案及否决理由**：悲观锁——降低并发；无锁——丢更新。
- **风险与缓解**：高冲突体验差。缓解：前端提示刷新、批量操作部分失败返回。
- **影响模块**：contract、schedule、quality、safety、documents、workflow 等。
- **关联文档**：`../architecture/API_CONVENTIONS.md`。

---

## ADR-010 Outbox + Celery 异步

- **编号**：ADR-010
- **标题**：采用 Outbox 模式 + Celery 保障可靠异步
- **状态**：接受
- **上下文**：通知、归档、集成同步、报表生成允许最终一致，但需可靠投递与重试。
- **决策**：业务事务内写 Outbox 表；Celery Worker 消费 Outbox 行投递；以行 ID 为幂等键重试。
- **选择依据**：业务提交与消息同事务，避免消息丢失；重试与幂等可控。
- **替代方案及否决理由**：Kafka/RabbitMQ——运维过重；内存队列——重启丢任务；直调——阻塞请求且失败不可恢复。
- **风险与缓解**：重复投递、Outbox 积压。缓解：行锁抢占、幂等键、积压监控告警。
- **影响模块**：notification、documents、integration、reporting 及全部产出事件的模块。
- **关联文档**：`../architecture/TECHNICAL_ARCHITECTURE.md`、`../architecture/API_CONVENTIONS.md`。

---

## ADR-011 S3 兼容 + 元数据分离

- **编号**：ADR-011
- **标题**：S3 兼容对象存储，元数据与字节分离，本地 FS 适配器
- **状态**：接受
- **上下文**：公有云与私有化需统一文件抽象；私有化无对象存储服务。
- **决策**：DB 存元数据/版本/权限/哈希，对象存储存不可变字节；`FileStore` 接口下 S3 与本地 FS 两种适配器。
- **选择依据**：切换后端不改业务代码，私有化交付门槛低。
- **替代方案及否决理由**：BLOB 存库——膨胀、备份难；纯本地 FS——无法上云；外部网盘——私有化/数据出境不可控。
- **风险与缓解**：适配器行为差异、元数据与字节不一致。缓解：临时键+原子提交、对账任务、哈希校验。
- **影响模块**：documents、construction、quality、safety、integration。
- **关联文档**：`../architecture/FILE_STORAGE.md`、`../architecture/TECHNICAL_ARCHITECTURE.md`。

---

## ADR-012 筑序 BuildOrder 集成边界

- **编号**：ADR-012
- **标题**：明确平台与筑序 BuildOrder 的职责边界与稳定 API 协作
- **状态**：接受
- **上下文**：资料模板编制、专业表格生成、规则校验与文档生成由筑序负责；平台负责业务对象与资料任务/归档状态。
- **决策**（BCP-STRATEGY-001 强化）：筑序为完全独立产品（独立代码仓库、独立数据库、独立部署、独立版本管理、独立业务模块、独立授权与商业化）；平台拥有业务对象、施工过程、资料任务与归档状态，筑序拥有资料模板、专业表格编制、规则校验、文档生成；双方仅通过公开、版本化 API 与业务标识协作，异步重试 + 同步状态；禁止共享数据库表、数据库直连、跨产品内部代码调用，双方互不作为强制依赖。
- **选择依据**：边界清晰、互不穿透数据表，支持独立演进与失败重试。
- **替代方案及否决理由**：平台自建模板/生成能力——重复且越界；共享数据库——强耦合、边界模糊；同步直连无重试——不可靠。
- **风险与缓解**：状态不一致、接口变更。缓解：同步状态回传、版本化稳定 API、业务标识幂等、重试队列。
- **影响模块**：documents、integration、construction、workflow。
- **关联文档**：`../architecture/TECHNICAL_ARCHITECTURE.md`、`../architecture/FILE_STORAGE.md`。

---

## ADR-013 成本四区分的辅助定位

- **编号**：ADR-013
- **标题**：成本模块定位为平台管理辅助而非财务软件
- **状态**：提议
- **上下文**：客户存在预算、目标成本、实际成本等管理需求，但平台不承担财务核算与总账职能。假设首期不做财务/ERP/造价集成。
- **决策**：cost 模块实现成本四区分的管理视角与分析，明确标注为辅助；不对接财务总账、ERP、造价软件（均列 P1/P2/P3）。
- **选择依据**：避免越界为财务系统，聚焦施工过程管理辅助。
- **替代方案及否决理由**：内建财务核算——合规风险高、范围失控；初期集成 ERP/造价——超出首期范围且客户未就绪。
- **风险与缓解**：用户误当成财务系统。缓解：界面与文档明确辅助定位、口径说明、待验证成本口径。
- **影响模块**：cost、contract、materials、reporting。
- **关联文档**：`../architecture/TECHNICAL_ARCHITECTURE.md`。

---

## ADR-014 首期客户与垂直行业锁定

- **编号**：ADR-014
- **状态**：接受（产品负责人已确认，不可擅改）
- **上下文**：上一轮通用定位覆盖全部中小施工企业，范围过宽，无法形成弱电专业差异化。
- **决策**：核心客户为建筑施工企业；首期仅面向弱电工程施工企业、建筑智能化工程施工企业、智能化系统集成及专业承包企业、中小型工程项目管理企业、多项目交付专业施工企业；房地产开发商、物业公司、监理企业、设计院、一般制造企业不作为首期核心客户，仅作后续拓展。首期垂直切入口锁定弱电工程及建筑智能化施工管理。
- **选择依据**：客户决策链短、专业痛点密集、与设备和资料协同价值直观；竞品公开案例多集中大型央企，中小弱电垂类存在空间（来源见 MARKET_RESEARCH / COMPETITIVE_ANALYSIS）。
- **替代方案及否决理由**：全行业同步覆盖——MVP 范围失控；以监理/开发商为入口——与专业能力不匹配且被战略基线禁止。
- **风险与缓解**：市场容量不足或付费意愿低；缓解：3 类试点客户画像验证、付费实验、保留后续拓展路径但不影响 MVP 聚焦。
- **影响模块**：所有模块（范围约束）。
- **关联文档**：`../product/PRODUCT_STRATEGY.md`、`../product/MARKET_RESEARCH.md`。

---

## ADR-015 筑序 BuildOrder 作为完全独立产品

- **编号**：ADR-015
- **状态**：接受（产品负责人已确认，不可擅改）
- **上下文**：资料编制专业能力已由筑序承担，双方需形成生态但不得互相绑定。
- **决策**：独立仓库、独立数据库、独立部署、独立版本、独立业务模块、独立授权与商业化；通过公开版本化 API 集成；禁止代码合并、共享表、直连数据库、跨产品内部代码调用；平台禁止复制专业资料编制引擎；双方非强制依赖。
- **选择依据**：独立演进与独立商业化；故障时本地业务不被拖垮。
- **替代方案及否决理由**：合并代码库/共享库——边界消失、发布耦合、故障传播；数据库直连——绕过契约与安全；复制资料引擎——重复建设且规范维护不可持续。
- **风险与缓解**：接口变更导致不同步、外部不可用；缓解：Integration Layer、契约版本兼容、幂等、失败队列、人工补偿、降级路径。
- **影响模块**：integration、documents、workflow、reporting。
- **关联文档**：`../integration/BUILDORDER_INTEGRATION_ARCHITECTURE.md`。

---

## ADR-016 工程系统分类采用可配置目录

- **编号**：ADR-016
- **状态**：接受
- **上下文**：弱电涵盖视频监控、门禁、综合布线、楼控、能耗、智能照明、会议、机房等十余类系统，分类随标准与产品演进。
- **决策**：建立 SystemType 可配置数据目录（编码/名称/层级/适用规则/版本/启停），业务代码只引用目录编码；系统范围、字段扩展通过配置与扩展属性承载，不把系统分类写死在代码或前端常量中。
- **选择依据**：可扩展、支持多专业演进与客户自定义；避免每次新增系统类型都要发版。
- **替代方案及否决理由**：枚举硬编码——改动需发版、无法适配客户差异；纯 JSON 大字段——丢失关系与约束，仅可作扩展属性。
- **风险与缓解**：配置错误影响统计口径；缓解：目录治理流程、变更审计、版本化、引用完整性校验。
- **影响模块**：engineering、equipment、schedule、reporting。
- **关联文档**：`../architecture/SYSTEM_DEVICE_POINT_MODEL.md`。

---

## ADR-017 设备五实体分离与点位可选模型

- **编号**：ADR-017
- **状态**：接受
- **上下文**：弱电项目中设备类别、型号、到货批次、实体实例、安装位置语义不同；点位仅适用于部分专业，一设备一位置并非通用规则。
- **决策**：严格分离 DeviceCategory / DeviceModel / EquipmentBatch / DeviceInstance（序列号、设备编码）/ InstallationLocation；建立工程链路 采购订单→到货批次→设备实例→安装位置→所属系统→调试→验收→交付；EngineeringPoint 作为独立可选模型，按 SystemType 规则决定是否需要点位及是否允许逻辑多点位对应多设备，不强制统一。
- **选择依据**：型号与实例混同会导致序列号、保修、调试与验收无法追溯；点位强制统一会扭曲桥架/管网等专业。
- **替代方案及否决理由**：单一设备表——无法追踪序列号与批次；所有系统强制点位——与业务不符。
- **风险与缓解**：数据录入负担；缓解：清单导入、批量编码、按系统类型配置必填规则。
- **影响模块**：equipment、engineering、commissioning、procurement、inventory。
- **关联文档**：`../architecture/SYSTEM_DEVICE_POINT_MODEL.md`、`../architecture/ERD.md`。

---

## ADR-018 调试与验收作为独立专业链路

- **编号**：ADR-018
- **状态**：接受
- **上下文**：弱电项目区别于一般施工的核心在于单机测试、点位测试、系统功能测试、联动测试、整改复测与调试验收。
- **决策**：commissioning 模块独立建模 CommissioningPlan/Task、TestCase/TestExecution/TestResult/RetestRecord/AcceptanceRecord，形成 系统→设备→点位→用例→执行→结果→整改→复测→验收 链路，支持附件、责任人、版本追溯；竣工交付复用该证据链。
- **选择依据**：调试是弱电专业核心价值，不得以普通质量任务代替。
- **替代方案及否决理由**：合并到 quality——丢失测试用例与联动语义；用通用表单——无状态机与追溯。
- **风险与缓解**：用例模板缺失；缓解：按 SystemType 提供可扩展模板，客户可配置。
- **影响模块**：commissioning、quality、documents、engineering。
- **关联文档**：`../architecture/COMMISSIONING_AND_ACCEPTANCE.md`。

---

## ADR-019 21 模块模块化单体边界

- **编号**：ADR-019
- **状态**：接受
- **上下文**：ADR-001 确定模块化单体，但上一轮模块清单为 17 个通用模块，无法承载弱电专业域。
- **决策**：BCP-STRATEGY-001 模块清单更新为 21 个：identity, tenancy, organization, project, commercial, contract, engineering, equipment, schedule, construction, quality, safety, commissioning, procurement, inventory, cost, documents, workflow, integration, reporting, audit；新增 commercial/engineering/equipment/commissioning/procurement/inventory 六域，模块间仅通过接口与领域事件交互，禁止跨模块写表。
- **选择依据**：专业域独立所有权，避免工程系统/设备/调试被 Generic 模块吞并。
- **替代方案及否决理由**：微服务化——运维成本超首期需求；维持 17 模块——专业语义无处归属。
- **风险与缓解**：模块间调用增多；缓解：依赖图门禁、循环依赖检测、明确数据所有权。
- **影响模块**：全部。
- **关联文档**：`../architecture/MODULE_BOUNDARIES.md`。

---

## ADR-020 经营口径严格分离

- **编号**：ADR-020
- **状态**：接受（取代 ADR-013 的「提议」状态为正式基线要求）
- **上下文**：中小工程企业常把合同额、产值、收入、回款、利润混为一谈，导致经营看板误导决策。
- **决策**：合同额/产值/收入/回款/利润分列定义与计算口径；成本侧预算/合同承诺/实际发生/已支付四分；平台为管理辅助，不替代财务软件，不自动把支付写入财务总账。
- **选择依据**：口径正确是经营分析与成本台账可信的前提。
- **替代方案及否决理由**：单一金额口径——决策失真；内建会计核算——越界且合规风险。
- **风险与缓解**：客户仍误读；缓解：界面标注、口径说明、对账测试、验收用例。
- **影响模块**：commercial、contract、cost、procurement、reporting。
- **关联文档**：`../architecture/DATA_INTEGRITY.md`、`../product/COMMERCIALIZATION_STRATEGY.md`。

---

## ADR-021 v0.6.0 调试验收闭环采用模块内状态机与最小对象集

- **编号**：ADR-021
- **标题**：v0.6.0 调试验收闭环采用模块内状态机与最小对象集
- **状态**：接受（v0.6.0 已实施）
- **上下文**：任务书要求形成「专业系统 → 设备点位 → WBS → 施工记录 → 工程量 → 调试测试 → 整改复测 → 验收 → 追溯」的履约闭环，同时禁止重复建设平行模型与无业务必要性的微服务/消息队列/工作流引擎。既有 `docs/architecture/COMMISSIONING_AND_ACCEPTANCE.md`（战略基线）规划了 CommissioningPlan/TestScheme/TestCase/TestExecution/TestResult/RetestRecord、workflow 服务与 Outbox + Celery，对象集远大于本版需要（GAP-060-004）。
- **决策**：
  1. **最小对象集**：全部复用既有设备（`Equipment`）、点位（`LocationPoint`）、绑定、施工记录、施工任务、WBS、工程量与 `issues` 整改复检，仅新增 `commissioning` 模块四表（`commissioning_tasks`/`commissioning_items`/append-only `commissioning_history`/`acceptances`）与 `project_issues` 三个对象关联列（`system_id`/`point_id`/`equipment_id`）。
  2. **模块内状态机**：调试与验收状态机在 `commissioning/service.py` 内以同步事务实现，动作端点唯一（无通用 PATCH status），历史与审计同事务写入；不引入 workflow 服务与消息中间件。
  3. **对象基数**：调试任务「至少一个对象」（system/point/equipment 可组合），验收「恰好一个对象」（DB CHECK `acceptances_exactly_one_object`）。
  4. **复测 = 新建任务行**：`retest` 复制检查项、继承 `issue_id`，原任务行结论永不覆盖；`commissioning_history` 对运行时角色仅 INSERT/SELECT。
  5. **FAIL 同事务关联问题**：任务级 `result='fail'` 时 `issue_id` 非空为 DB CHECK，API 层 422 `commissioning_failure_requires_issue`，问题经 `issues` 服务既有函数在同事务登记，任一步失败整体回滚。
  6. **验收双重校验与禁止自签**：前置条件在 `submit` 与 `decide` 各校验一次；提交人不能签署自己的验收（422 `acceptance_self_review_forbidden`）。
  7. **五类履约指标独立输出，不提供总分**：与 v0.5.0 `workbench` 项目总体指标口径分离（GAP-060-006）。
  8. **不改动既有权限解析**：project-scope 内建角色权限不进入权限判定（`load_permissions` 未传 `project_membership_id`）属既有架构限制，本版受控绕过（闭环使用 tenant-scope 自定义角色），登记 GAP-060-001，目标 v0.7.0。
- **选择依据**：任务书明确禁止无业务必要性的微服务/消息队列/工作流引擎；当前状态复杂度不足以证明其价值；复用既有对象避免双份真相与跨模块一致性风险；DB CHECK + 同事务写入保证闭环不可被绕过（服务层直写也被数据库拒绝）。
- **替代方案及否决理由**：
  - 为调试单独建设备/点位镜像表 —— 否决，制造双份真相与跨模块一致性风险；
  - 两者（调试与验收）都强制「恰好一个对象」—— 否决，无法表达「点位 + 所属系统」的常见调试工单；
  - 在原任务行上追加复测字段覆盖 `result` —— 否决，同一行承载两次结论会破坏追溯且易被覆盖；
  - FAIL 关联仅在 API 层校验 —— 否决，绕过服务层的直接写入会破坏闭环；
  - 验收只在提交时校验前置条件 —— 否决，签署前世界状态可能已变化（并发）；
  - 引入 workflow 服务 + Outbox + Celery 承载调试验收流转 —— 否决，超出本版必要性，未来出现跨系统异步审批时另立 ADR。
- **风险与缓解**：① 运营侧按内建角色分配预期操作会受阻 —— 已在发布报告与文档明示（GAP-060-001），v0.7.0 修复；② 双指标口径被混用 —— 无总分输出 + 文档/前端分项展示锁定（GAP-060-006）；③ 规划文档对象集大于交付易被误读 —— 在 `COMMISSIONING_AND_ACCEPTANCE.md` 顶部登记「v0.6.0 实际交付范围」对照（GAP-060-004）；④ 状态被前端任意指定 —— 动作端点唯一 + `version` 乐观锁 + 非法流转 409 `commissioning_invalid_transition`（GAP-060-010 受控）。
- **影响模块**：commissioning（新增）、issues（三对象关联列，写权不变）、equipment/engineering/wbs/tasks（只读引用）、attachments（entity_type 词表放宽）、tenancy（权限 59 → 64）、workbench（口径分离）。
- **关联文档**：`../releases/v0.6.0/ARCHITECTURE_DECISIONS.md`、`../releases/v0.6.0/DOMAIN_DESIGN.md`、
  `../releases/v0.6.0/DOMAIN_GAP_ANALYSIS.md`、`../architecture/COMMISSIONING_AND_ACCEPTANCE.md`、
  `../architecture/MODULE_BOUNDARIES.md`（附录 A.1）、`../RBAC_MATRIX.md`。

---

## ADR-022 v0.7.0 设备型号定义与现场设备实例分离

- **编号**：ADR-022
- **标题**：v0.7.0 设备型号定义与现场设备实例分离
- **状态**：接受（v0.7.0 已实施）
- **上下文**：GAP-060-002 指出 `equipment` 表把厂商、型号、规格压在 `brand`/`model`/`spec` 三个自由文本列上，无法表达「产品定义」这一独立概念，也无法按型号统计与复用。任务书 4.2 要求区分设备型号/产品定义与现场实际设备，且明确「不要把厂商、型号、现场设备实例、设备批次混成一个表或一个实体」。同时 v0.7.0 已让 project-scope 内建角色在 `/projects/{project_id}/...` 与资源 id 路由上生效（GAP-060-001），主数据的可管理范围必须与该权限模型一致。
- **决策**：
  1. **新增 `equipment_models` 定义表，与 `equipment` 实例表分离**：字段 `code`（项目内唯一）、`name`、`manufacturer`、`model_code`、`category`、`spec`、`interfaces`、`capabilities`、`spec_version`、`status(active|archived)`、`remark`，软删除（`deleted_at`）。
  2. **实例经可空复合外键引用定义**：`equipment.model_id` + `FOREIGN KEY (model_id, project_id, tenant_id) REFERENCES equipment_models(id, project_id, tenant_id)`。可空，存量数据无需回填；跨项目/跨租户引用由数据库直接拒绝。
  3. **既有自由文本列保留、不删除、不回填**：`equipment.model/brand/spec` 继续可写，避免破坏既有导入、审计 diff 与前端表单；结构化引用是增量能力，不是替换。
  4. **主数据定为「项目级」而非租户级**：与 `engineering_systems`、`wbs_nodes` 一致，走 `project_access` / `project_access_by_row`，使 `project_manager` 等 project-scope 角色可在其项目内维护型号。租户级共享型号目录（跨项目复用）本版不建：租户级路由只合并租户权限，project-scope 角色读不到（见 ADR-021 第 8 点的权限模型），强行引入会造成「能选不能建」的割裂，登记为后续版本（需先解决租户主数据对 project-scope 角色的授权路径）。
  5. **「适用工程系统」不在型号上建关联表**：任务书 4.2 列出该属性，但真正落地的适用关系已由 `equipment.system_id`（实例所属系统）表达；型号级多对多集合需新增关联表与维护端点，收益不足，本版不做并在文档标注。
  6. **权限新增 2 个**：`equipment.model.read` / `equipment.model.manage`，授予 `tenant_owner`/`tenant_admin`/`project_manager`（权限总数 64 → 68）。
- **选择依据**：任务书要求「区分定义与实例」而非「新建一套设备模型」；可空外键 + 复合外键在不迁移存量的前提下提供强一致的引用完整性；项目级范围使 v0.7.0 的 project-scope 权限改造与主数据管理一次到位。
- **替代方案及否决理由**：
  - 把 `equipment` 拆成「型号表 + 实例表」并强制回填 —— 否决，需要数据迁移且会让既有导入/审计/前端同时失效，违反「仅增加或安全扩展结构」；
  - 型号做成租户级主数据（`tenant_id` 唯一）—— 否决，见决策 4，与 v0.7.0 权限模型冲突；
  - 型号存 JSONB 规格 —— 否决，失去列级约束与可查询性，且与既有 `spec` 文本列口径不一致；
  - 直接把 `model` 文本列改成 `model_id` —— 否决，破坏既有数据与接口兼容性。
- **风险与缓解**：① 同一型号在多个项目重复录入 —— 项目级范围的已知代价，后续以租户级目录 + 项目选择解决（ADR-022 决策 4）；② 自由文本与结构化引用并存导致口径分歧 —— 文档与 API 契约注明 `model_id` 为结构化主引用、文本列仅兼容保留；③ 型号被引用后误删 —— `delete` 先查引用计数，`equipment_model_in_use` 409 拒绝，软删除保留历史。
- **影响模块**：equipment（新表 + `equipment.model_id` 列 + schemas/service/router）、tenancy（权限 64 → 68）、alembic（0015）、测试常量（HEAD、权限数、TENANT_TABLES、policy_tables）。
- **关联文档**：`../architecture/SYSTEM_DEVICE_POINT_MODEL.md`、`../architecture/DATA_OWNERSHIP.md`、`../DOMAIN_MODEL.md`、`../RBAC_MATRIX.md`、`../DATABASE_SCHEMA.md`。

---

## ADR-023 v0.7.0 位置层级采用项目级物化路径树

- **编号**：ADR-023
- **标题**：v0.7.0 位置层级采用项目级物化路径树
- **状态**：接受（v0.7.0 已实施）
- **上下文**：GAP-060-003 指出 `location_points` 只有 `floor`/`area`/`room`/`location` 四个自由文本列，无法表达「建筑 → 楼层 → 区域 → 房间 → 机房 / 室外」的层级、无法按层级过滤与统计、也无法校验点位落在合法位置上。任务书 4.5 要求优先复用现有通用位置结构、不要为每一种层级建独立表，若不足须用 ADR 说明采用树形位置 / 路径编码 / 结构化关联的理由。
- **决策**：
  1. **新增 `locations` 项目级树表**，字段 `code`（项目内唯一）、`name`、`location_type`（CHECK：`building|floor|area|room|equipment_room|outdoor|other`）、`parent_id`、`path`（物化路径）、`sort_no`、`status(active|archived)`、`remark`，软删除。
  2. **物化路径**：根 `path = code`，子节点 `path = parent.path + '/' + code`，`UNIQUE (tenant_id, project_id, path)`；子树判定用前缀匹配，单条 LIKE 即可，与 `engineering_systems` 同构（迁移 0009 的既有范式）。改父节点时同事务重算自身与全部后代路径。
  3. **单表承载所有层级，不为建筑/楼层/房间各建一表**：层级由 `location_type` 表达，避免任务书禁止的「每一种位置层级一张重复表」；`other` 兜底保证可扩展而不必改迁移。
  4. **点位经可空复合外键挂接**：`location_points.location_id` + `FOREIGN KEY (location_id, project_id, tenant_id) REFERENCES locations(id, project_id, tenant_id)`；既有 `floor/area/room/location` 文本列保留不删，存量点位无需回填。
  5. **父子外键带 project_id（比 `engineering_systems` 更强）**：`FOREIGN KEY (parent_id, project_id, tenant_id)`，使同租户跨项目挂父节点也被数据库拒绝（`engineering_systems` 用的是 `(parent_id, tenant_id)`，只挡跨租户）；同时 `CHECK (parent_id IS NULL OR parent_id <> id)` 禁自环。
  6. **删除受引用保护**：有子节点 → 409 `location_has_children`；被点位引用 → 409 `location_in_use`；否则软删除。移动到自身后代 → 422 `location_parent_invalid`（物化路径前缀判定）。
  7. **权限新增 2 个**：`location.read` / `location.manage`，授予 `tenant_owner`/`tenant_admin`/`project_manager`（与 ADR-022 合计 64 → 68）。
- **选择依据**：树形 + 物化路径是仓库既有范式（`engineering_systems`），无需新查询机制；项目级范围与 WBS、工程系统一致并可被 project-scope 角色管理；复合外键把跨项目引用从「API 层过滤」提升为「数据库强制」。
- **替代方案及否决理由**：
  - 每一层级一张表（buildings/floors/rooms）—— 否决，任务书 4.5 明确禁止，且层级类型会随业务增长反复改迁移；
  - 只给 `location_points` 加 `building` 结构化列（GAP-060-003 方案 b）—— 否决，只能表达一层且无法承载房间/机房/室外的任意深度与父子关系；
  - 递归 CTE 而非物化路径 —— 否决，子树查询与「是否后代」判定都要递归，成本高于本版需要，且仓库已有 path 范式；
  - 位置做成租户级 —— 否决，楼栋楼层天然属于具体项目，且与 ADR-022 决策 4 同样的权限可达性理由；
  - 删除点位的 `floor/area/room/location` 文本列 —— 否决，破坏既有数据、导入与前端表单。
- **风险与缓解**：① 路径重算在大子树上的写放大 —— 子树为单条参数化 UPDATE，位置树规模（单项目数十至数百节点）远低于阈值；② 文本列与结构化位置并存口径分歧 —— 文档注明 `location_id` 为结构化主引用，文本列仅兼容保留；③ 移动节点产生环 —— 服务层前缀判定 + DB 自环 CHECK 双重防护；④ 改父导致路径唯一键冲突 —— `uq_locations_proj_path` 冲突转 409 `location_code_exists` 语义（同项目同路径即同编码）。
- **影响模块**：equipment（新表 + `location_points.location_id` + schemas/service/router）、tenancy（权限 64 → 68）、alembic（0015）、测试常量。
- **关联文档**：`../architecture/SYSTEM_DEVICE_POINT_MODEL.md`、`../architecture/DOMAIN_MODEL.md`、`../DOMAIN_MODEL.md`、`../RBAC_MATRIX.md`、`../DATABASE_SCHEMA.md`。

---

## 附录：优先级边界提醒

BIM、AI、电子签章、财务集成、ERP、IoT、造价、多语言、离线、原生移动等能力不得默认列为 P0；须按客户价值与依赖评估列入 P1/P2/P3。新增 ADR 时须同步核对本约定。

---

## ADR-024 v0.8.0 文档项目级授权、文件生命周期与存储对账

- **编号**：ADR-024
- **标题**：v0.8.0 文档项目级授权、文件生命周期状态与存储对账
- **状态**：接受（v0.8.0 已实施）
- **上下文**：v0.7.0 遗留 GAP-070-001（documents 端点仅 `tenant_access`）。基线复核确认：列表/下载/删除无项目级授权；`delete_document` 不检查 `EntityAttachment` 引用；附件列表与下载在文件软删后不一致；上传仅信任客户端 MIME；无 DB↔物理存储对账；0014 放宽 `entity_attachments` CHECK 但旧 5 类约束残留，调试/验收证据实际无法挂接。
- **决策**：
  1. **文档专用授权** `documents/access.py`：公共文件仅租户权限；项目文件需 active 项目成员 + 合并权限；跨租户/无权 404 + `security.denied`。端点门 `document_access` 允许租户权限或项目角色权限先通过，再由行级判定精准裁决（避免 project-scope 角色被 403 提前拒绝）。
  2. **文件生命周期**：新增 `FileObject.status ∈ {active,pending,deleting,deleted,failed,orphaned}`，复用 `deleted_at` 为业务可见删除标记；迁移回填既有行。
  3. **引用保护 + 并发**：`delete_document` 与 `create_attachment` 均对 `FileObject` 行 `FOR UPDATE`，统一锁序 FileObject → EntityAttachment；有有效引用 → 409 `file_in_use`（仅暴露数量）。
  4. **附件一致性**：`list_attachments` 返回 `file_status/file_accessible`；下载要求 `status='active'`；附件仅允许项目文件（公共文件不可作证据）。
  5. **GC**：有引用只标记 `protected`；逐 job 独立事务 + 行锁；幂等/重试/并发沿用；新增 `gc.run` 审计统计与 `GET /gc/runs`。
  6. **上传校验**：`content_check.py` 基于 Magic Number/内容特征 + 扩展名 + MIME 一致性（OOXML 校验 zip 入口与宏），拒绝 SVG/HTML/脚本/可执行/宏文档；无新增第三方依赖。
  7. **存储对账**：`reconcile.py` + `POST /gc/reconcile`，默认只读，修复仅安全动作（active 缺失/哈希不符→failed；孤儿删除需显式 `allow_orphan_delete` 且限本租户前缀）；只读脚本 `scan_document_integrity.py`。
  8. **证据类型**：迁移 0016 删除旧约束 `ck_entity_attachments_entity_attachments_entity_type_valid`，重建 9 类 CHECK（含 `project` 与 commissioning/acceptance 类型）；ORM/schema/service 同步。
  9. **迁移 0016**：`status/deleted_by/deleted_reason`、复合外键 `fk_file_objects_project_tenant`、`file_gc_jobs.protected_at/protected_reason`、索引 `ix_entity_attachments_file_active` / `ix_file_objects_tenant_status`；不新增权限码。
- **替代方案及否决理由**：为公共文件/项目文件建两套服务层路由 —— 否决（重复服务、路径破坏）；全部端点改用 `project_access_by_row` —— 否决（公共文件 `project_id IS NULL` 会被误判 404）；引入完整状态图工作流表/版本表 —— 否决（超出范围，要求复用现有字段）；引入 python-magic/filetype 依赖 —— 否决（Magic Number 集合小且可控，避免新依赖风险与部署成本）。
- **风险与缓解**：① 行为收紧影响旧客户端（无项目成员身份的租户成员不再看到项目文件）—— 已在 RBAC/API 文档说明，项目文件本就应项目授权；② 大表 `CREATE INDEX` 锁表 —— 当前规模小，文档提示生产评估 CONCURRENTLY；③ 对账修复误删 —— 默认只读、孤儿删除需显式标志、只处理本租户前缀、写审计。
- **影响模块**：documents（access/content_check/reconcile/models/repository/service/router/storage/schemas）、attachments、gc（models/service/router/schemas）、alembic 0016、前端文档中心、E2E、测试、文档。
- **关联文档**：`../releases/v0.8.0/DOCUMENT_PERMISSION_DESIGN.md`、`FILE_LIFECYCLE_DESIGN.md`、`STORAGE_RECOVERY_DESIGN.md`、`DATA_INTEGRITY_AUDIT.md`、`API_CHANGELOG.md`、`../architecture/FILE_STORAGE.md`、`../architecture/DOMAIN_INVARIANTS.md`、`../RBAC_MATRIX.md`、`../DATABASE_SCHEMA.md`。
