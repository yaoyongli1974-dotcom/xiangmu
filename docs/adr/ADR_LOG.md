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

## 附录：优先级边界提醒

BIM、AI、电子签章、财务集成、ERP、IoT、造价、多语言、离线、原生移动等能力不得默认列为 P0；须按客户价值与依赖评估列入 P1/P2/P3。新增 ADR 时须同步核对本约定。
