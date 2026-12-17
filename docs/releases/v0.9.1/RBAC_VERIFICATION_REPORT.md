# v0.9.1 RBAC 与项目级权限验证报告（RBAC VERIFICATION REPORT）

- 基线：v0.9.0（`02ae532`）
- 修复对象：审计项 F-091-09（财务/经营数据项目级授权绕过）
- 验证方式：真实 PostgreSQL + 真实 API 请求，正向与负向断言的组合矩阵
- 测试文件：`backend/tests/integration/test_v091_rbac_matrix.py`（7 组）、`backend/tests/integration/test_v090_business.py`（既有回归）

## 1. 发现的问题（v0.9.0 实际行为）

`backend/app/modules/contracts/access.py`：

```python
# v0.9.0
def accessible_project_ids(session, principal):
    if is_tenant_admin(...): return None
    return active ProjectMembership.project_ids   # 无角色/权限判定
```

- `finance_access(permission)` 通过租户级权限或“任一项目角色授权”放行，但服务层随后使用上述
  **成员关系集合**复核，导致“在项目 A 有财务授权的用户”可以读取其仅作为成员的项目 B 的合同/收款/成本；
- 同租户但未授权项目在行级依赖上返回 403，服务层返回 404，两处判定口径不一致；
- 付款计划/收款读端点复用了 `contract.read`，`business.read` 与明细权限边界未落到测试。

结论：**确认为真实越权路径（P1）**，不是理论风险。

## 2. 修复后的授权模型

```text
可见项目集合(permission) =
  tenant_owner / tenant_admin            -> 全租户
  租户级具有该 permission                -> 本人全部 active 项目成员关系
  否则                                   -> 仅“项目角色授予该 permission”的项目
  其他                                   -> 空集 -> 404（不泄露存在性）

行级 Endpoint:
  project_access / project_access_by_row 解析归属项目
  service.ensure_project_visible(project_id, permission) 二次校验
```

关键点：

1. **能力化**：`contract.read`、`contract.manage`、`contract.review`、`payment.read`、`payment.manage`、
   `cost.read`、`cost.manage`、`cost.confirm`、`business.read` 各自独立计算可见范围；
2. **租户级授权不外溢**：只覆盖本人项目成员关系，不覆盖未参与项目；
3. **项目级授权不外溢**：只覆盖被授予项目，即使在同一租户内还有其他成员身份；
4. **读/写/审/确认分离**：付款端点使用 `payment.read`/`payment.manage`，成本确认/冲销使用 `cost.confirm`；
5. **`business.read` 仅汇总**：经营工作台指标可见，明细端点 403/404；
6. **服务层二次校验**：参数篡改 `project_id` 或直接猜测对象 id 均无法扩大范围。

## 3. 角色 × 能力矩阵（实测结论）

| 角色 / 授权 | 合同查看 | 合同管理 | 合同审核 | 收款查看 | 收款管理 | 成本查看 | 成本管理 | 成本确认 | 企业经营汇总 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tenant_owner / tenant_admin | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓（全租户） |
| project_manager（项目角色） | ✓（该项目） | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓（仅授权项目） |
| member（租户只读三项） | ✓（本人项目） | ✗ 403 | ✗ 403 | ✓ | ✗ 403 | ✓ | ✗ 403 | ✗ 403 | ✗ 403 |
| viewer（项目只读三项） | ✓（该项目） | ✗ 403 | ✗ 403 | ✓ | ✗ 403 | ✓ | ✗ 403 | ✗ 403 | ✗ 403 |
| quality_inspector（项目角色） | ✓（该项目） | ✗ 403 | ✗ 403 | ✓ | ✗ 403 | ✓ | ✗ 403 | ✗ 403 | ✗ 403 |
| 仅 `business.read` | ✗ 403/404 | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✓（仅汇总） |

说明：✓ 均指“授权范围内”；member 的 `contract.read/payment.read/cost.read` 是**租户级只读**，
因此覆盖本人 active 项目成员关系，但管理/审核/确认仍需对应权限，且不会扩展到未参与项目。

## 4. 逐项验证用例

| # | 场景 | 期望 | 实测 |
| --- | --- | --- | --- |
| 1 | `member` + 项目成员读取本项目合同/计划/收款/成本 | 200 | 200 |
| 2 | 同上调用合同编辑/提交/审核、计划/收款写、成本写、企业工作台 | 403 `permission_denied` | 403 |
| 3 | 同上访问同租户未参与项目合同 id | 404 | 404 |
| 4 | 同上 `GET /contracts?project_id=<未参与>` | 不扩大，列表不含目标项目 | 通过 |
| 5 | `project_manager` 全流程（计划、收款、变更提交+审批、成本提交+确认） | 200 | 200 |
| 6 | `project_manager` 访问未授权项目合同/成本 | 403/404 且无数据 | 通过 |
| 7 | 项目级 `finance_officer`（项目 A）+ 项目 B 无角色成员 | A 明细 200；B 明细/汇总/写 403/404 | 通过 |
| 8 | 同上企业工作台 | 仅聚合 A（100000/25000） | 通过 |
| 9 | 仅 `business.read` | 汇总 200；`/workbench/projects/{id}/business` 与全部明细 403/404 | 通过 |
| 10 | `pay_only` 项目角色 | 计划/收款可写；合同变更、成本创建 403 | 通过 |
| 11 | `cost_only` 项目角色 | 成本提交/确认/冲销可写，汇总 reversed 正确；收款、合同审核 403 | 通过 |
| 12 | `drafter`（contract.read/manage） | 编辑/提交 200；审核 403，合同仍 `submitted` | 通过 |
| 13 | 跨租户合同/成本/列表/工作台 | 404 / 空 / 零值 | 通过 |

## 5. 与既有策略的关系

- **文档权限（v0.8.0）不变**：文档使用 `documents/access.py` 的“成员 + 合并权限”策略，与本版财务策略分域定义，未修改；
- **工作台 `/workbench/summary`（v0.8.1）不变**：仍按租户管理员/项目成员范围过滤；本版仅将 `/workbench/enterprise`
  与 `/workbench/projects/{id}/business` 的聚合范围改为 `business.read` 能力集合；
- **菜单隐藏不是鉴权**：前端仍按权限隐藏入口，后端所有端点独立校验（本报告全部为 API 层断言）。

## 6. 结论

- F-091-09 已修复并有正反向测试；无“仅凭成员身份读取财务明细”的路径；
- 未发现新的权限绕过；
- **PASS（权限边界口径）**；文档矩阵已同步更新（`docs/RBAC_MATRIX.md` §7）。
