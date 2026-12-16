# 企业经营工作台领域设计（v0.9.0）

## 1. 定位

经营工作台是只读聚合层，从真实合同、付款计划、收款、成本、项目与任务/问题/里程碑数据计算企业/项目经营视图；不拥有业务表、不写业务事实，不使用前端写死数据或 Mock。

## 2. 数据范围与权限

- `tenant_owner` / `tenant_admin`：租户级全量项目（`scope=tenant`）。
- 其他用户：仅 active `ProjectMembership` 所属项目（`scope=projects`）；无项目时返回全 0 空列表；查询参数不能绕过范围。
- `/workbench/enterprise` 需 `business.read`（租户权限或项目角色授予）；`/workbench/projects/{project_id}/business` 需项目 `workbench.read`。
- 跨租户访问 404/空结果；前端菜单隐藏只是体验，不是安全边界。

## 3. 指标与口径

- 项目：总数、在建（active）、已完工（completed）、暂停/异常项目计数。
- 合同：原始合同金额合计、变更金额合计（current-original）、当前合同金额合计。
- 收款：计划收款（非取消付款计划）、有效收款（active receipts）、待收款（当前合同金额-有效收款）。
- 成本：累计确认成本、未确认成本（draft+submitted）。
- 登记口径毛利 = 当前合同金额合计 - 累计确认成本合计（响应带 `metric_note` 明确不等同财务利润）。
- 日期筛选按合同 `created_at` 落在 `[date_from, date_to]` 过滤；项目筛选按 `project_id`。
- 金额均为 Decimal（JSON 字符串），币种默认 CNY；空数据返回 0。
- 聚合查询按项目集合批量查询并在内存按项目分组汇总，避免 N+1 与重复 JOIN 导致金额重复累计。

## 4. 项目经营列表

每个项目返回：名称、编号、状态、负责人、合同原始/变更/当前金额、计划收款、已收款、待收款、确认成本、未确认成本、登记口径毛利、风险状态/数量、币种。

## 5. 经营风险（仅真实数据）

- `contract_missing`：active 项目无 active 合同。
- `contract_incomplete`：active 合同缺少对方名称/签订日期/生效日期或金额≤0。
- `overdue_payment_plan`：非取消计划剩余>0 且计划日期<今日。
- `overdue_receivable`：active 合同已过期（expired_at<今日）且待收款>0。
- `pending_contract_change`：存在 submitted 合同变更。
- `cost_over_contract`：确认成本 > 当前合同金额（且当前合同金额>0）。
- `abnormal_project_status`：suspended 或 cancelled 项目。

## 6. 项目经营详情

项目经营接口 + 既有项目任务/问题/里程碑/文档/进度能力，通过各领域服务和关联查询组合展示，不复制业务数据。
