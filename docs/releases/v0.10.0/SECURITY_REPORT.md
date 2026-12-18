# v0.10.0 安全专项报告

| 检查项 | 措施/证据 | 结果 |
| --- | --- | --- |
| 依赖漏洞 | 未引入新的后端/前端运行时依赖（前端复用既有 antd/react-query，后端复用既有 SQLAlchemy/Pydantic/FastAPI）；`npm run build`/`pytest` 通过 | 无新增依赖 |
| SQL 注入 | 全部查询使用 SQLAlchemy 参数化/ORM；LIKE 使用绑定参数（`ilike(f"%{kw}%")` 参数化）；无字符串拼接 SQL（除迁移固定 DDL） | 通过 |
| 越权读取 | `project_data_access`/`row_project_access` 统一项目边界；跨项目 403/404；跨租户 404；资源隐藏不泄露存在性 | 通过（test_v010_rbac.py、test_v010_flows.py） |
| 项目级财务权限 | 项目 A 角色无法读项目 B 预算/应付（`accessible_project_ids` 按 permission 计算）；viewer/普通成员不可见新域 | 通过 |
| 附件/凭证访问 | 支付仅接收 `voucher_document_id`（文档权限仍由既有 documents 模块控制），不提供裸 URL 绕过 | 通过 |
| 敏感字段 | 不采集身份证/银行卡/工资；往来方仅业务必要字段（信用代码/联系人/电话/地址）；审计 metadata 不含无关敏感信息 | 通过 |
| 业务编号枚举 | 资源不存在/无权限统一 NotFound 404；已存在于租户但无项目权限按 403 不返回数据 | 通过 |
| 金额篡改 | 所有金额/数量服务端重算（行金额、总额、出库移动加权成本、结算金额、应付、支付校验），不信任前端传入合计 | 通过 |
| 重复提交 | 关键写接口 `Idempotency-Key` + 指纹（验收、领用、付款申请、支付、冲销）；业务唯一约束兜底 | 通过（流程/并发测试） |
| 状态伪造 | 无 status PATCH；全部动作端点服务端状态机校验（`ConflictError` 409） | 通过 |
| 库存负数 | 余额 CHECK `quantity_on_hand >= 0` + 行锁 + 服务校验；并发超发测试通过 | 通过 |
| 重复支付 | 申请批准额/未付校验 + 行锁 + 幂等键 + 唯一约束；并发测试 2/4 成功、总额一致 | 通过 |
| 跨租户外键关联 | 复合外键 `(project_id, tenant_id)` / `(counterparty_id, tenant_id)` / `(warehouse_id, tenant_id)` 等 + 服务校验 + RLS | 通过 |
| 审计绕过 | 写操作同事务 `record_audit`；`audit_events` 追加表权限最小化（既有迁移） | 通过 |
| 导出泄露 | v0.10.0 未新增无权限导出端点；所有列表分页并执行同等权限过滤；对账/四区明细均分页 | 通过 |
| 自审/自付 | 预算、采购、分包、劳务、付款申请审批默认拒绝提交人自审（409 `self_approval_forbidden`） | 通过 |
| 负库存/超验收/超结算/超申请/超付/超冲销 | 服务层前置校验 + DB CHECK/唯一约束；对应测试均返回 409 | 通过 |

## 已知限制/后续项
- `payables.summary.applied_amount` 命名与四区 `applied_payment_amount` 语义差异（均按未付/申请口径明确记录，见 COST_RECONCILIATION_REPORT §4）为 P2 命名项，不影响资金计算。
- 部分批准付款申请（行级部分批准）在 v0.10.0 简化为整单按行全额批准；字段已预留 `approved_amount`。
