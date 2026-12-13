# 筑序 BuildOrder 集成边界 — v0.2.0

> 本版本**只建立集成架构原则**，不强制完成正式双系统集成。详细契约见 `docs/integration/`。
> 核心原则：建筑项目管理平台负责项目、组织、成员、业务协同与项目上下文；
> 筑序 BuildOrder 负责建筑工程资料编制、模板、专业表格、资料工作流及其核心能力。

---

## 一、集成边界

| 领域 | 归属 |
|------|------|
| 项目 / 组织 / 成员 / 任务 / 问题 / 里程碑 / 工作台 | 本项目 |
| 资料编制 / 标准模板 / 专业表格 / 资料导出 | BuildOrder |
| 身份 / 租户 / 授权 | 各产品独立，通过契约映射 |

**约束：**
- 不得双向复制完整业务数据库。
- 不得共享数据库作为长期集成方案。
- 不得把 BuildOrder 核心业务逻辑复制到本项目。
- 不因技术炫耀引入无业务价值的微服务/消息队列。

---

## 二、API 契约设计

- 使用本项目统一 API 约定（`docs/API_CONVENTIONS.md`、`docs/API_CONTRACTS.md`）：错误体、分页、资源命名、版本前缀。
- BuildOrder 通过受授权的 API 与事件集成，双向鉴权。
- 详见 `docs/integration/BUILDORDER_API_CONTRACT.md`。

---

## 三、Tenant / Organization / Project 映射

- 本平台的 `Tenant`（租户）↔ BuildOrder 企业账套。
- `Organization`（组织）↔ BuildOrder 企业组织结构。
- `Project`（项目）↔ BuildOrder 工程项目。
- 映射表与字段对照见 `docs/integration/BUILDORDER_MAPPING.md`。

---

## 四、身份认证与授权

- 系统间通过受信客户端凭证 + 双向 API 认证，不共享用户会话。
- 数据所有权归属各自系统，跨系统访问经授权机制。

---

## 五、事件与回调安全、幂等、错误重试

- 事件投递采用幂等键，回调验签。
- 错误与重试策略、故障处理见 `docs/integration/INTEGRATION_FAILURE_HANDLING.md`。
- 集成原则详见 `docs/integration/BUILDORDER_INTEGRATION_ARCHITECTURE.md`。
