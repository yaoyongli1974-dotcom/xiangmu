# 风险登记册（RISK_REGISTER）

> 任务：XIANGMU-V0110-STRATEGY-001 ｜ 基线 `189d190b3583ae708dc091421c6c4effc24076bb`
> 分级：高/中/低。每项含：风险、影响、可能性、缓解措施、责任（建议）、关联文档。

---

## 1. 技术风险

| ID | 风险 | 影响 | 可能性 | 缓解 | 关联 |
|---|---|---|---|---|---|
| T-1 | 经营指标多口径重复实现（Router 各自写公式） | 数据不一致、口径漂移 | 中 | 强制单一指标服务（复用 `four_quadrants`/`effective_budget_totals`）；PR 评审；测试断言同源 | METRIC_DICTIONARY、ADR-001 |
| T-2 | 企业级汇总跨项目查询性能（500 项目、1 万成本明细） | 超时/P95 超标 | 中 | 批量 `IN` 查询 + SQL GROUP BY（避免 Python 逐项目 N+1）；索引；压测验证；必要时预聚合（P2） | REVIEW_REPORT 性能 |
| T-3 | N+1 查询（科目/WBS 维度逐项） | 延迟 | 中 | 一次取全表 group_by；递归 CTE/内存树 | WBS 文档 |
| T-4 | 预警扫描并发重复触发/重复指派 | 重复实例/状态双写 | 中 | 指纹唯一 + 活跃部分唯一索引 + `FOR UPDATE` + advisory lock；幂等 | 预警设计 §2.4/2.7 |
| T-5 | 时间/日期边界（`occurred_at` date vs `reviewed_at` timestamptz vs 时区） | 统计口径偏差 | 中 | 统一约定（见 METRIC_DICTIONARY §0）；仅 actual 用 `occurred_at`；返回 `date_scope`/`as_of`；测试覆盖边界 | METRIC_DICTIONARY |
| T-6 | 金额精度（float 泄漏） | 金额误差 | 低 | Decimal/Numeric 全程；前端字符串；禁 float；审查 `float()` 使用（`cost_summary.py` 一处 bool 判定可接受） | — |
| T-7 | 旧接口语义变化破坏前端/测试 | 回归 | 中 | 旧字段只加不删；兼容测试；deprecated 标注 | API_DESIGN §4 |
| T-8 | EAC/预测模型假设不当 | 误导决策 | 中 | 明确口径/假设/数据完整度；标注预测口径非会计；提供 `data_completeness` | METRIC_DICTIONARY |

## 2. 业务风险

| ID | 风险 | 影响 | 可能性 | 缓解 |
|---|---|---|---|---|
| B-1 | 把“合同额”当“已确认收入”、把“已支付”当“实际成本” | 管理误判 | 中 | 指标字典强声明；页面口径提示；`METRIC_NOTE` |
| B-2 | 资金预测口径混加（不同层相加） | 资金需求失真 | 中 | 分层口径、basis 标签、去重规则（同一应付只计一次）；页面分栏展示 |
| B-3 | 预警阈值不贴合弱电行业 | 误报/漏报 | 中 | 阈值可配置；内置默认可在后续按试点调整；规则可启停 |
| B-4 | 进度数据不可信/缺失（弱电项目工程量录入不足） | 进度偏差不可用 | 中 | 无进度返回 null；不拿成本消耗率冒充；先以工程量确认进度为准 |
| B-5 | 变更依据字段缺失 | 审计可追溯性弱 | 低 | 用 reason + 文档关联；需要时 P2 加字段 |
| B-6 | 无应付付款计划导致资金预测“预计付款”依赖假设 | 预测精度 | 中 | ADR-003：参数化预测 + basis=forecast_payment 标注；不建表 |

## 3. 数据风险

| ID | 风险 | 影响 | 可能性 | 缓解 |
|---|---|---|---|---|
| D-1 | 历史 legacy 手工成本（`project_cost_records`）与业务 `cost_entries` 并存 | 重复/漏计 | 中 | 四区已区分 `business_actual`/`legacy_manual`；对账 `LEGACY_COST_OVERLAP` 检查；经营口径明确合计 | 
| D-2 | 无 WBS 成本落入“未分配” | 维度不完整 | 高（取决于录入） | 显式“未分配”行 + 标注；不自动分配 |
| D-3 | v0.10 数据迁移升级到 v0.11 | 数据损坏 | 低 | 新迁移仅加表/列/权限 seed；可空；回填幂等；upgrade/downgrade 测试 |
| D-4 | 预警规则 `tenant_id NULL` 与 RLS 策略冲突 | 越权/读不到 | 中 | 定制读策略（`tenant_id IS NULL OR = app_current_tenant()`）+ RLS 运行时测试 |
| D-5 | 权限 seed 冲突/重复 | 权限数错误 | 低 | `ON CONFLICT DO NOTHING`；测试断言 111→114 |

## 4. 权限风险

| ID | 风险 | 影响 | 可能性 | 缓解 |
|---|---|---|---|---|
| P-1 | 企业级汇总泄露无权项目 | 数据越权 | 中 | `accessible_project_ids(...,"business.read")` 强制收敛；测试覆盖「项目级授权不聚合其他项目」 |
| P-2 | 预警跨项目访问 | 越权 | 低 | `project_data_access`/`row_project_access` 实例项目归属 |
| P-3 | 查看/处理权限未分离 | 越权操作 | 中 | `business.alert.read` vs `business.alert.manage` 分离 |
| P-4 | 资金预测查看=付款权限 | 越权支付 | 中 | `business.cashflow.read` 独立于 `payables.pay` |
| P-5 | 前端权限与后端不一致（F-4） | 403/入口错 | 高（已存在） | Phase 0 修复；前端 gate 与后端权限码对齐；测试 |
| P-6 | 追溯明细绕过聚合权限 | 越权读明细 | 中 | 明细接口各自校验（`contract.read`/`cost.read`/`payables.read`…）；聚合不替代明细权限 |
| P-7 | 导出绕过数据权限 | 越权导出 | 低 | 导出服务复用同一过滤；`business.analysis.export`（如做） |

## 5. 性能风险

| ID | 风险 | 影响 | 可能性 | 缓解 |
|---|---|---|---|---|
| PF-1 | 企业汇总全租户全表扫描 | P95 超 1000ms | 中 | 时间范围索引（`occurred_at`）、按 `tenant_id/project_id` 索引、GROUP BY；压测 |
| PF-2 | 趋势查询按日/周聚合大表 | 慢 | 中 | 索引 + 必要时预聚合/快照（P2） |
| PF-3 | WBS 多层级聚合大 WBS 树 | 慢 | 中 | 递归 CTE 或一次取树内存聚合；分页 |
| PF-4 | 预警全租户扫描 | 慢/重复 | 中 | 批量化评估（项目级一次汇总）；分页游标；定时错峰 |
| PF-5 | 缓存跨租户泄漏 | 安全 | 低 | 若引入缓存须含 tenant_id + project 范围键；默认先不加缓存，测性能再定 |

**性能测试场景（实施阶段必须）**：单项目 1 万条成本明细；单租户 100 项目；500 项目；单项目 1000 条合同/采购/分包来源；单项目 1 万条成本来源；企业汇总；项目汇总；90 天资金预测；WBS 多层级。目标：项目经营 P95 ≤ 500ms、企业汇总 P95 ≤ 1000ms、常见明细 P95 ≤ 500ms（真实规模，不用空库）。

## 6. 迁移风险

| ID | 风险 | 影响 | 可能性 | 缓解 |
|---|---|---|---|---|
| M-1 | 迁移顺序错误/循环 | 升级失败 | 低 | 线性链 0021→0022→0023；测试 | 
| M-2 | 回填 `effective_at` 不准 | 生效时间口径 | 低 | 回填 `reviewed_at`；NULL 兜底；文档说明 |
| M-3 | downgrade 破坏数据 | 回滚受损 | 低 | drop 新表仅影响 v0.11 数据；回填列 drop 可逆；测试 |
| M-4 | 修改历史迁移 | 发布不可复现 | 低 | 明确禁止 0001–0020 改动；评审检查 |

---

## 7. 待裁定事项汇总（详见 ADR_LOG）

- ADR-003：不建应付付款计划表（以参数化预测）。
- ADR-004：计划进度数据来源（工程量计划/批准 vs 任务计划日期）。
- ADR-005：新增权限最小集（alert.read/alert.manage/cashflow.read）。
- ADR-006：前端以现有页面扩展+tab 实现，不新增多个顶级路由。
- ADR-002：EAC 采用“承诺法”（`actual + open_commitment`，并 `max(actual, ...)`）为默认，进度法列为可选项。
- P2#6/#7 处置；F-2 `effective_at` 是否本版做。
