# 建筑项目管理平台 v1.0 — 弱电智能化垂直战略基线文档集

> 状态：草稿（待评审） | 任务：BCP-STRATEGY-001 | 日期：2026-12-12
> 本轮只交付战略规划、架构设计与可执行开发规划；无实现代码、无数据库操作、无生产变更、无虚构数据或测试结果。

## 战略基线（不可擅改）

- 核心客户：建筑施工企业；首期 = 弱电工程 / 建筑智能化施工 / 系统集成及专业承包 / 中小型工程项目管理 / 多项目交付专业施工企业。
- 排除首期核心客户：房地产开发商、物业公司、监理企业、设计院、一般制造企业。
- 垂直切入口：弱电工程及建筑智能化施工管理；系统分类为可配置 SystemType 目录，不写死代码。
- 筑序 BuildOrder 为独立产品：独立仓库/数据库/部署/版本/模块/授权商业化，仅通过公开版本化 API 集成；禁止共享表、直连数据库、代码合并、内部代码调用；平台不复制专业资料编制引擎。

## 交付物导航（33 篇）

### 产品战略与研究（product）

1. [PRODUCT_STRATEGY.md](product/PRODUCT_STRATEGY.md)
2. [MARKET_RESEARCH.md](product/MARKET_RESEARCH.md)
3. [COMPETITIVE_ANALYSIS.md](product/COMPETITIVE_ANALYSIS.md)
4. [DIFFERENTIATION.md](product/DIFFERENTIATION.md)
23. [MVP_SCOPE.md](product/MVP_SCOPE.md)
24. [FEATURE_CATALOG.md](product/FEATURE_CATALOG.md)
29. [COMMERCIALIZATION_STRATEGY.md](product/COMMERCIALIZATION_STRATEGY.md)
30. [PILOT_VALIDATION_PLAN.md](product/PILOT_VALIDATION_PLAN.md)

### 垂直业务架构（architecture）

5. [VERTICAL_BUSINESS_ARCHITECTURE.md](architecture/VERTICAL_BUSINESS_ARCHITECTURE.md)
6. [LOW_VOLTAGE_LIFECYCLE.md](architecture/LOW_VOLTAGE_LIFECYCLE.md)
7. [SYSTEM_DEVICE_POINT_MODEL.md](architecture/SYSTEM_DEVICE_POINT_MODEL.md)
8. [COMMISSIONING_AND_ACCEPTANCE.md](architecture/COMMISSIONING_AND_ACCEPTANCE.md)

### 领域与数据（architecture）

9. [DOMAIN_MODEL.md](architecture/DOMAIN_MODEL.md)
10. [ERD.md](architecture/ERD.md)
11. [DATA_OWNERSHIP.md](architecture/DATA_OWNERSHIP.md)
12. [DATA_INTEGRITY.md](architecture/DATA_INTEGRITY.md)
13. [TENANCY_AND_AUTHORIZATION.md](architecture/TENANCY_AND_AUTHORIZATION.md)

### 技术架构（architecture）

14. [TECHNICAL_ARCHITECTURE.md](architecture/TECHNICAL_ARCHITECTURE.md)
15. [MODULE_BOUNDARIES.md](architecture/MODULE_BOUNDARIES.md)
16. [API_CONVENTIONS.md](architecture/API_CONVENTIONS.md)
17. [SECURITY_ARCHITECTURE.md](architecture/SECURITY_ARCHITECTURE.md)
18. [DEPLOYMENT_ARCHITECTURE.md](architecture/DEPLOYMENT_ARCHITECTURE.md)

### 筑序集成（integration）

19. [BUILDORDER_INTEGRATION_ARCHITECTURE.md](integration/BUILDORDER_INTEGRATION_ARCHITECTURE.md)
20. [BUILDORDER_API_CONTRACT.md](integration/BUILDORDER_API_CONTRACT.md)
21. [INTEGRATION_FAILURE_HANDLING.md](integration/INTEGRATION_FAILURE_HANDLING.md)
22. [BUILDORDER_MAPPING.md](integration/BUILDORDER_MAPPING.md)

> 筑序仓库本轮不可访问：四篇集成文档均为建议契约草案，所有接口/字段标为「待验证」，不声称现有接口已存在。

### 路线图（roadmap）

25. [MVP_IMPLEMENTATION_PLAN.md](roadmap/MVP_IMPLEMENTATION_PLAN.md)
26. [VERSION_PLAN.md](roadmap/VERSION_PLAN.md)
27. [RELEASE_ROADMAP.md](roadmap/RELEASE_ROADMAP.md)
28. [DEPENDENCY_GRAPH.md](roadmap/DEPENDENCY_GRAPH.md)

### 商业化与质量（quality）

30. [PILOT_VALIDATION_PLAN.md](product/PILOT_VALIDATION_PLAN.md)
31. [QUALITY_GATE.md](quality/QUALITY_GATE.md)
32. [TEST_STRATEGY.md](quality/TEST_STRATEGY.md)
33. [PRODUCTION_READINESS.md](quality/PRODUCTION_READINESS.md)

## 补充交付

- [ADR_LOG.md](adr/ADR_LOG.md) — 技术/战略决策记录（ADR-001–020）
- [RISK_REGISTER.md](roadmap/RISK_REGISTER.md) — 主要风险清单（R-01–R-30）
- [REVIEW_REPORT.md](REVIEW_REPORT.md) — 专项最终审查报告
- 上一轮通用基线留存文档（BUSINESS_CAPABILITY_MAP / PROJECT_LIFECYCLE / BUSINESS_PROCESS_CATALOG / FILE_STORAGE / ACCEPTANCE_CRITERIA）已加注基准说明，仅作过程参考，不作为首期开发依据。

## 全局约定

- 文档状态均为「草稿（待评审）」，不代表任何功能已实现。
- 「假设」= 未验证前提；「待验证」= 需调研/试点/技术验证确认的事项。
- 图表统一使用 Mermaid 可维护文本格式。
- 竞品价格、市场份额、客户数量、独立用户反馈无来源不写具体数字；厂商自述数据显式标注。
- 图示要求：产品架构图、弱电业务流程图、核心 ER 图、系统-设备-点位关系图、筑序集成时序图、MVP 优先级矩阵、版本依赖图、关键风险清单、ADR 记录。
