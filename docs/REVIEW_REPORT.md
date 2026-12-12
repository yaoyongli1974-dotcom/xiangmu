# BCP-STRATEGY-001 专项审查报告

> 状态：草稿（待评审） | 版本：v1.0 Strategic Baseline | 日期：2026-12-12
> 任务：BCP-STRATEGY-001 | 责任人：产品战略专项 / 架构评审组
> 关联文档：[README](README.md) · [产品战略](product/PRODUCT_STRATEGY.md) · [垂直业务架构](architecture/VERTICAL_BUSINESS_ARCHITECTURE.md) · [MVP 范围](product/MVP_SCOPE.md) · [筑序集成架构](integration/BUILDORDER_INTEGRATION_ARCHITECTURE.md)

## 0. 结论摘要

**总体结论：CONDITIONAL PASS。**

本轮完成了弱电智能化垂直战略基线的文档化与结构化验证：33/33 篇交付文档存在，合计 10,792 行、92 个 Mermaid 图，页眉/状态行齐全，断链 0，未发现待办标记、占位符、emoji 或凭空定价。战略、垂直业务模型、21 模块边界、设备五类与点位模型、调试验收链、多租户与筑序独立集成均形成了可审查的设计。

但以下关键前提**没有被本轮证据证明**，因此不能判定为 PASS：

1. 市场接受度、付费意愿、客户规模与弱电垂直竞品空白仅为假设或厂商页面推断，未完成客户访谈与试点。
2. 筑序 BuildOrder 仓库不可访问，全部接口均为建议契约，未做联调、未核验其现有能力、版本与 SLA。
3. 多租户 RLS、备份恢复、性能、并发、私有化部署均未实现或实测。
4. MVP 19 项 P0 与 13 步闭环的资源投入、工期与真实可完成性未验证。
5. 文档齐全不等于战略正确；本报告不把「写完了」当作「市场成立」。

升级为 PASS 的条件见第 10 节。

---

## 1. 基线状态审查

### 1.1 仓库与实现状态

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| Git 仓库 | 否 | `/mnt/data/project/xiangmu` 不是 Git 仓库，无 HEAD、分支、工作树 |
| 业务代码 | 无 | 无 `.py` / `.ts` / `.tsx` / `.sql` 实现 |
| 数据库 | 无 | 无 schema、迁移、种子数据 |
| API | 无 | 无路由、OpenAPI 产物 |
| 测试 | 无 | 无测试文件、无测试报告 |
| 部署 | 无 | 无 Dockerfile、Compose、CI/CD |
| 既有文档 | 有 | 上一轮通用基线 25 篇；本轮覆盖重写其中 16 篇，新增 17 篇，保留补充文档 |
| 筑序 BuildOrder | 不可访问 | 工作区与 `/mnt/data/project` 下未发现其代码仓库；集成文档全部标注「设计草案/待验证」 |

### 1.2 对上一轮基线的处理

- 覆盖重写：PRODUCT_STRATEGY、DOMAIN_MODEL、ERD、DATA_INTEGRITY、TENANCY_AND_AUTHORIZATION、TECHNICAL_ARCHITECTURE、API_CONVENTIONS、SECURITY_ARCHITECTURE、MVP_SCOPE、FEATURE_CATALOG、MVP_IMPLEMENTATION_PLAN、VERSION_PLAN、RELEASE_ROADMAP、COMMERCIALIZATION_STRATEGY、QUALITY_GATE、TEST_STRATEGY。
- 新增：MARKET_RESEARCH、COMPETITIVE_ANALYSIS、DIFFERENTIATION、VERTICAL_BUSINESS_ARCHITECTURE、LOW_VOLTAGE_LIFECYCLE、SYSTEM_DEVICE_POINT_MODEL、COMMISSIONING_AND_ACCEPTANCE、DATA_OWNERSHIP、MODULE_BOUNDARIES、DEPLOYMENT_ARCHITECTURE、4 篇筑序集成、PILOT_VALIDATION_PLAN、DEPENDENCY_GRAPH、PRODUCTION_READINESS。
- 保留并加注「基线说明」：BUSINESS_CAPABILITY_MAP、PROJECT_LIFECYCLE、BUSINESS_PROCESS_CATALOG、FILE_STORAGE、ACCEPTANCE_CRITERIA。它们仅作过程参考，首期口径以本轮文档为准。
- 补充维护：ADR_LOG（ADR-001–020）、RISK_REGISTER（R-01–R-30）、README、本报告。

### 1.3 本轮未做的事项（明确声明）

- 未编写业务代码、未建库、未执行迁移、未运行测试、未做性能压测。
- 未修改任何生产环境，未发布版本，未创建 Release。
- 未生成虚假业务数据、客户数据、测试结果或联调结果。
- 未把规划能力描述为已实现能力。

---

## 2. 交付文件

### 2.1 33 篇必需交付

| # | 文件 | 行数 | Mermaid |
| --- | --- | --- | --- |
| 1 | product/PRODUCT_STRATEGY.md | 386 | 6 |
| 2 | product/MARKET_RESEARCH.md | 324 | 4 |
| 3 | product/COMPETITIVE_ANALYSIS.md | 277 | 1 |
| 4 | product/DIFFERENTIATION.md | 296 | 4 |
| 5 | architecture/VERTICAL_BUSINESS_ARCHITECTURE.md | 310 | 2 |
| 6 | architecture/LOW_VOLTAGE_LIFECYCLE.md | 308 | 2 |
| 7 | architecture/SYSTEM_DEVICE_POINT_MODEL.md | 298 | 3 |
| 8 | architecture/COMMISSIONING_AND_ACCEPTANCE.md | 236 | 2 |
| 9 | architecture/DOMAIN_MODEL.md | 490 | 14 |
| 10 | architecture/ERD.md | 855 | 7 |
| 11 | architecture/DATA_OWNERSHIP.md | 176 | 1 |
| 12 | architecture/DATA_INTEGRITY.md | 296 | 5 |
| 13 | architecture/TENANCY_AND_AUTHORIZATION.md | 239 | 4 |
| 14 | architecture/TECHNICAL_ARCHITECTURE.md | 387 | 2 |
| 15 | architecture/MODULE_BOUNDARIES.md | 419 | 1 |
| 16 | architecture/API_CONVENTIONS.md | 290 | 1 |
| 17 | architecture/SECURITY_ARCHITECTURE.md | 281 | 1 |
| 18 | architecture/DEPLOYMENT_ARCHITECTURE.md | 232 | 2 |
| 19 | integration/BUILDORDER_INTEGRATION_ARCHITECTURE.md | 376 | 7 |
| 20 | integration/BUILDORDER_API_CONTRACT.md | 284 | 1 |
| 21 | integration/INTEGRATION_FAILURE_HANDLING.md | 221 | 2 |
| 22 | integration/BUILDORDER_MAPPING.md | 195 | 1 |
| 23 | product/MVP_SCOPE.md | 470 | 2 |
| 24 | product/FEATURE_CATALOG.md | 845 | 1 |
| 25 | roadmap/MVP_IMPLEMENTATION_PLAN.md | 341 | 1 |
| 26 | roadmap/VERSION_PLAN.md | 277 | 1 |
| 27 | roadmap/RELEASE_ROADMAP.md | 191 | 1 |
| 28 | roadmap/DEPENDENCY_GRAPH.md | 186 | 5 |
| 29 | product/COMMERCIALIZATION_STRATEGY.md | 312 | 2 |
| 30 | product/PILOT_VALIDATION_PLAN.md | 353 | 2 |
| 31 | quality/QUALITY_GATE.md | 193 | 1 |
| 32 | quality/TEST_STRATEGY.md | 261 | 1 |
| 33 | quality/PRODUCTION_READINESS.md | 187 | 2 |

### 2.2 补充交付

- `adr/ADR_LOG.md`：ADR-001–020，含本轮 7 条战略/架构决策。
- `roadmap/RISK_REGISTER.md`：R-01–R-30，含本轮 10 条垂直化风险。
- `README.md`：33 篇导航与全局约定。
- 本报告：审查结论与下一阶段建议。

### 2.3 结构校验结果

| 校验项 | 结果 |
| --- | --- |
| 必需文件存在 | 33/33 |
| 每篇 ≥150 行 | 33/33（最短 176 行） |
| 规范页眉与状态行 | 33/33 |
| Mermaid 围栏成对 | 92 块，全部闭合 |
| 相对链接 | 断链 0 |
| 待办标记/占位符 | 0 |
| emoji | 0 |
| 「假设」「待验证」标注 | 33/33 均有 |
| 21 模块名称 | MODULE_BOUNDARIES、FEATURE_CATALOG、21 模块矩阵一致 |
| 19 项 MVP P0 | MVP_SCOPE 19/19 |
| 13 步专业闭环 | 13/13，三档为 8 完成 / 4 简化 / 1 后续 |
| 14 类测试 | 14/14 |
| 风险 / ADR | R-01–R-30 / ADR-001–020 |

---

## 3. 关键决策

### 3.1 本轮新增或强化的决策

| ADR | 决策 | 理由 |
| --- | --- | --- |
| ADR-014 | 首期客户锁定弱电/建筑智能化施工等五类，排除开发商、物业、监理、设计院、一般制造 | 防止范围蔓延，形成专业差异化 |
| ADR-015 | 筑序为完全独立产品：独立仓库/DB/部署/版本/模块/授权，仅公开版本化 API | 边界清晰、独立演进、故障隔离 |
| ADR-016 | 系统分类采用可配置 SystemType 目录 | 弱电十余类系统持续演进，不能硬编码 |
| ADR-017 | 设备五实体分离；点位为可选模型，不强制一设备一位置 | 保证序列号/批次/保修/调试可追溯，同时不扭曲桥架管网等专业 |
| ADR-018 | 调试与验收独立建模，形成用例-执行-结果-整改-复测-验收链 | 调试是弱电专业核心价值，不能用普通质量任务代替 |
| ADR-019 | 模块化单体 21 模块，取代上一轮 17 模块 | 为 commercial/engineering/equipment/commissioning/procurement/inventory 建立数据所有权 |
| ADR-020 | 合同额/产值/收入/回款/利润分离；预算/承诺/实际/支付分离 | 防止经营看板与成本台账口径失真 |

### 3.2 继承并继续有效的决策

- 模块化单体，禁止初期微服务化；业务逻辑在 Service 层，禁止跨模块写表与循环依赖。
- 共享库 + 共享 schema + tenant_id + PostgreSQL RLS + TenantContext 双重防线；私有化为同源单租户。
- UUIDv4 主键 + 租户内业务序列编号；软删除 `deleted_at`；append-only 审计；version 乐观锁；Outbox + Celery；JSONB 仅扩展属性。
- 服务端状态机与审批，禁止前端直接切换业务状态。
- 平台是管理辅助系统，不替代财务软件；不把支付金额直接视为实际成本。

---

## 4. 十二项验收回答

| # | 问题 | 结论 | 依据与限制 |
| --- | --- | --- | --- |
| 1 | 产品定位是否清晰 | **PASS** | 单一垂类、五类客户、明确排除对象、产品边界与非目标已写入 PRODUCT_STRATEGY |
| 2 | 垂直切入口是否具有合理差异化 | **CONDITIONAL PASS** | 设备五类、点位可选、调试联动、资料协同形成组合差异；但独立第三方弱电垂直竞品/客户证据不足，属待验证假设 |
| 3 | 核心业务模型是否完整 | **PASS** | 4.1–4.15 全覆盖；61 个候选实体归并/拆分；13 个状态机；合同-项目-采购-成本-资料关系闭合 |
| 4 | 设备、系统、点位关系是否合理 | **PASS** | SystemType 可配置；DeviceCategory/Model/Batch/Instance/Location 分离；点位按系统规则可选；链路完整 |
| 5 | MVP 是否可控制且可交付 | **CONDITIONAL PASS** | 19 项 P0、13 步三档、IN/OUT 与退出条件明确；但资源、工期、真实项目可完成性未验证；MVP 以最小调试/验收记录闭环，问题整改与复测为简化档，完整调试与联动能力在 v0.4 增强 |
| 6 | 数据模型是否支持未来多专业扩展 | **PASS** | 可配置目录 + 扩展属性 + 21 模块所有权 + 多专业实体不写死；但扩展性需在第二个专业验证 |
| 7 | 多租户隔离是否具备可实施方案 | **CONDITIONAL PASS** | 共享 schema + RLS + TenantContext + 项目 scope 设计完整，含负面用例；未实现、未压测、未验证 SQLAlchemy 下 RLS 绕过风险 |
| 8 | 筑序集成是否保持独立性 | **CONDITIONAL PASS** | 文档层面硬约束完整，禁止共享表/直连/代码合并；但筑序仓库不可访问，无法核验其实际部署与接口是否满足 |
| 9 | API 集成是否具备可靠性与失败补偿 | **CONDITIONAL PASS** | 场景 A–E、幂等、重试、失败队列、断路、人工补偿、对账均已设计；契约未联调，重试/SLA 数值为建议初值 |
| 10 | SaaS 与私有化能否共用核心架构 | **CONDITIONAL PASS** | 同源单租户设计、部署差异与配置边界清晰；未做私有化实机部署与备份恢复演练 |
| 11 | 商业化路径是否有可验证假设 | **CONDITIONAL PASS** | 5 版本、8 收费模型、3 类试点、18 问访谈、价格实验与决策门设计完整；无客户、付费、价格证据 |
| 12 | 下一阶段是否可直接进入 v0.1 | **CONDITIONAL PASS** | 可进入「受限 v0.1 基础平台 + 技术验证」，不建议直接全量商业开发；前置条件见第 8 节 |

**统计：PASS 4 项，CONDITIONAL PASS 8 项，FAIL 0 项。**

---

## 5. 主要风险与缓解

| 风险 | 影响 | 缓解 | 残留 |
| --- | --- | --- | --- |
| R-21 客户范围蔓延 | 产品失焦、MVP 膨胀 | ADR-014、需求门禁、客户画像校验 | 销售压力下仍可能破例 |
| R-22 SystemType 硬编码 | 新专业需改代码发版 | 目录配置化、版本化、变更审计 | 配置治理能力未验证 |
| R-23 设备五实体混用 | 序列号/保修/调试不可追溯 | 唯一约束、链路校验、清单导入校验 | 存量数据清洗成本未知 |
| R-24 强制一设备一位置 | 桥架/管网/逻辑点位失真 | 点位可选、按系统类型配置 | 规则复杂度可能上升 |
| R-25 调试用例缺失 | 验收无证据、尾款争议 | 用例模板、证据门禁、复测链 | 模板覆盖率未验证 |
| R-26 筑序耦合 | 独立产品边界被破坏 | ADR-015、架构门禁、集成层唯一通道 | 组织协作与商业利益冲突 |
| R-27 筑序 API 不可核验 | 契约返工、联调延期 | 五类能力盘点、契约冻结前置、降级路径 | 高，需仓库审查 |
| R-28 假闭环 | 演示可信度崩塌、验收失败 | 真实持久化门禁、E2E、审计证据 | 进度压力下易发生 |
| R-29 经营口径混淆 | 经营决策失真 | ADR-020、对账测试、界面标注 | 客户财务习惯难改 |
| R-30 试点画像不匹配 | 付费与留存验证失效 | 三类画像准入、付费实验、决策门 | 样本量可能不足 |

完整清单与概率/影响评级见 [RISK_REGISTER](roadmap/RISK_REGISTER.md)。

---

## 6. 待验证假设

| # | 假设 | 验证方式 | 责任 |
| --- | --- | --- | --- |
| A1 | 中小弱电/智能化企业存在可付费的项目管理痛点 | ≥20 家访谈 + 3 类试点 | 产品/销售 |
| A2 | 设备五类 + 点位可选模型能覆盖多数弱电项目 | 3 个真实项目建模演练 | 产品/实施 |
| A3 | 可配置 SystemType 足以覆盖客户系统分类 | 试点目录配置与变更记录 | 产品/架构 |
| A4 | 13 步闭环在真实项目可完成，简化档可被接受 | 试点闭环证据与签字 | 实施/客户 |
| A5 | 客户接受浏览器 SaaS，或愿意为私有化付费 | 部署偏好访谈 + 报价实验 | 商务 |
| A6 | 筑序现有 API 可支撑场景 A–E，或可按期扩展 | 筑序仓库审查 + 联调 | 集成/筑序 |
| A7 | RLS + SQLAlchemy 2.x 在目标规模下性能可接受 | 技术 spike + 压测 | 架构 |
| A8 | 备份可真实恢复，私有化可同源交付 | 恢复演练 + 私有化部署演练 | 运维 |
| A9 | MVP 19 项可在既定资源内交付 | 工作包估算 + 迭代燃尽 | PM |
| A10 | 经营口径能被客户正确理解 | 对账测试 + 客户培训反馈 | 产品/财务顾问 |

---

## 7. 商业化验证建议

1. **先验证，后定价**：完成 3 类试点客户（小型弱电、中型智能化、多项目专业工程公司）各至少 1 家，收集真实工时、角色、频次与付费意愿，再确定价格区间。
2. **价格实验**：按企业订阅/项目数/用户数/模块组合设计 3 组报价，记录接受、拒绝与替代方案；禁止在实验前对外承诺具体金额。
3. **付费意愿三层验证**：访谈意向 → 试用后报价 → 试点结束续费/转正式合同；只有第三层可作为商业化证据。
4. **实施成本测算**：记录开通、数据迁移、系统目录配置、培训、陪跑、售后工时；单客户交付成本必须可核算。
5. **决策门**：试点达到约定使用频率、闭环完成率、续费意向与 NPS/访谈证据才进入 v1.0 商业发布；否则调整定位或停止扩张。
6. **证据留存**：访谈纪要、报价记录、试点日志、验收签字、续费凭证；禁止用厂商页面数字替代客户证据。

---

## 8. 下一阶段 v0.1 工程开发建议

### 8.1 建议范围（受限基础平台）

v0.1 只做**可验证的基础平台**，不做全量商业功能：

1. 认证、租户、组织、项目、成员、角色/权限、项目阶段。
2. 真实 PostgreSQL 持久化；共享 schema + tenant_id + RLS + TenantContext；服务端鉴权。
3. append-only 审计、软删除、乐观锁、统一错误结构、请求追踪。
4. 最小项目仪表盘（真实聚合，不做静态数字）。
5. Docker Compose、迁移、种子数据、CI、备份/恢复脚本与一次真实恢复演练。
6. 技术 spike：RLS 与 SQLAlchemy 2.x 的绕过风险、私有化同源部署、SystemType 配置原型、设备清单导入原型。

### 8.2 明确不做（v0.1）

- 不做合同/成本/采购/库存完整业务，不做质量/安全/调试完整模块。
- 不做筑序自动同步；如需演示，仅做手动资料任务与外部引用占位，且必须明确标注「未联调」。
- 不做 BIM、AI、离线、原生 App、电子签章、财务 ERP、造价、多语言。
- 不做微服务、不做跨模块直写表、不做前端状态切换冒充审批。

### 8.3 v0.1 退出条件

1. 新租户开通 → 建项目 → 加成员 → 配权限 → 建 WBS/任务 → 写日志 → 审计可查，全链路真实持久化。
2. 跨租户与跨项目越权自动化测试全绿（含直接 ID 猜测、导出、文件下载、回调）。
3. 关键写操作审计完整；审计不可更新/删除。
4. 迁移可从空库重复执行；回滚方案演练通过。
5. 备份可恢复到一个干净环境并通过业务校验。
6. 私有化单租户同源构建可启动，配置与密钥不落镜像。
7. 性能基线达标（目标值待压测确认，不预先承诺）。
8. 代码、测试、构建、迁移证据可追溯；发布检查表签署。

### 8.4 进入 v0.1 的前置条件

- 完成至少 5 家深度访谈，确认首期客户画像与 19 项 P0 优先级。
- 获得筑序仓库/接口文档访问权，完成接口能力盘点与契约冻结（或明确只做手动协同）。
- 完成 RLS、备份恢复、私有化部署 3 个技术 spike。
- 冻结 MVP 范围与验收标准，指定产品/架构/测试/实施责任人。
- 若上述条件未满足，仅允许原型与技术验证，不得对外承诺交付。

---

## 9. 文档质量与证据边界

### 9.1 已证明的

- 文档结构完整、互链可解析、图表可维护、无占位符与虚构测试结果。
- 战略约束在 33 篇中基本一致：客户范围、垂直切入口、筑序独立性、21 模块、设备五类、点位可选、调试链、口径分离。
- 领域模型覆盖 61 个候选实体，21 模块数据所有权明确，13 个状态机与 14 类测试有落点。
- MVP 19 项 P0、13 步闭环与三档切分、版本依赖顺序、质量门禁与生产就绪清单可执行。

### 9.2 未证明的

- 市场需求、付费意愿、客户留存、竞品价格与份额。
- 筑序现有 API、版本、SLA、部署形态与联调可行性。
- RLS 性能与绕过风险、并发、灾备、私有化实机表现。
- 13 步闭环在真实项目中的可完成性与实施成本。
- 团队能在既定资源内交付 19 项 P0。

### 9.3 结论使用限制

本报告是**战略与架构审查**，不是产品验收报告，也不是投资/采购决策依据。任何对外承诺、报价、交付日期与功能声明，必须以试点证据、技术验证与合同为准。

---

## 10. 最终结论

**CONDITIONAL PASS。**

- 战略方向、垂直业务模型、领域与数据架构、技术架构、筑序独立集成设计、MVP 范围与质量体系**具备进入受限 v0.1 的条件**。
- 但市场、筑序接口、多租户性能与灾备、MVP 真实可交付性**尚未验证**，不得判定为 PASS，也不得直接进入全量商业开发。

**升级为 PASS 的条件（全部满足）：**

1. 完成 ≥20 家目标客户访谈与 3 类试点签约，形成付费意愿与留存证据。
2. 完成筑序仓库审查、接口能力盘点、契约冻结与至少场景 A/B/D 联调。
3. 完成 RLS、备份恢复、私有化部署三项技术验证，并有可复现证据。
4. 完成 v0.1 受限范围交付与验收，13 步闭环在至少 1 个真实项目跑通（允许简化档）。
5. 关键风险 R-21–R-30 均有责任人、触发信号与复审记录。

**若条件 1–3 任一无法满足，建议维持「技术验证/试点准备」，不启动全量 v0.1 商业开发。**
