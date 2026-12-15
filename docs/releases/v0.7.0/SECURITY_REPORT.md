# v0.7.0 安全与合规报告（SECURITY_REPORT）

- 版本：v0.7.0（项目级角色权限生效 + 设备型号与位置层级主数据）
- 分支：`feature/v0.7.0-permissions-and-masterdata`
- 执行日期：2026-12-16
- 关联：[DOMAIN_GAP_ANALYSIS.md](./DOMAIN_GAP_ANALYSIS.md)（含安全相关差距）、[ARCHITECTURE_DECISIONS.md](./ARCHITECTURE_DECISIONS.md)（ADR-010/011）

## 1. 本版安全相关改动

| 类别 | 改动 | 风险方向 |
| --- | --- | --- |
| 权限解析 | 新增 `project_access` / `project_access_by_row`，按请求合并项目级角色权限 | **收紧**（新增了 68 处行级检查）+ 局部放松（项目成员获得原本没有的权限，属预期授权） |
| 数据隔离 | 两张新表 `equipment_models`、`locations` 均带 `tenant_id` + `project_id`，启用并强制 RLS | 收紧 |
| 引用完整性 | 3 个新复合外键（型号引用、点位引用、位置父子） | 收紧（DB 层拒绝跨项目引用） |
| 权限目录 | 4 个新权限码，64 → 68，只授 owner/admin/project_manager | 中性 |

## 2. 隔离与授权验证（真实执行的测试）

### 2.1 租户隔离
- `backend/tests/db/test_v070_constraints.py`（8 passed）：
  - 两表 `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` + 策略 `p_{table}_tenant_isolation`（`tenant_id = app_current_tenant()`）。
  - 跨租户创建/引用被拒，且在 RLS 下**不可见**。
  - `trg_*_tenant_immutable` 触发器阻止应用改写 `tenant_id`。
- `backend/tests/db/test_v070_upgrade_drill.py`（1 passed）：0014 → 0015 升级后两表存在、为空、FORCE RLS 生效；downgrade 回 0014 后表与列消失、权限回到 64、既有业务数据保留。

### 2.2 跨项目隔离（复合外键，不只靠 API 过滤）
- `equipment.model_id` → `(model_id, tenant_id) → equipment_models(id, tenant_id)`：跨项目引用 `IntegrityError`。
- `location_points.location_id` → `(location_id, project_id, tenant_id) → locations(...)`：同上。
- `locations.parent_id` → `(parent_id, project_id, tenant_id) → locations(...)` `ON DELETE RESTRICT`：跨项目父子被 DB 拒绝。
- 三处均有服务端 422 预检（`model_project_mismatch` / `location_project_mismatch`），DB 复合外键作为第二道防线。

### 2.3 授权（项目级角色）
`backend/tests/integration/test_v070_project_roles.py`（4 passed）：
1. `project_manager` 项目成员在**本项目** `POST /projects/{id}/wbs/nodes` → 201；对**另一项目**同端点 → **403 `permission_denied`**。
2. `quality_inspector` 项目成员可读、可提交验收，但**不能自签**（自审限制保持）。
3. 移除项目成员（`status='removed'`）后，同端点**立即 403**。
4. 资源 id 路由：项目成员 `GET/POST /commissioning/tasks/{id}` 成功；非成员项目 403；**跨租户 404**（不泄露存在性）；纯 tenant `member` 可 read（加性不回退）但不能 execute；移除成员后 read 仍 200、execute 立即 403。

`backend/tests/integration/test_v070_master_data.py`（3 passed）补充：
- 纯 tenant `member`（无项目成员身份）`POST /equipment-models` → 403 `permission_denied`；`GET /projects/{id}/locations` → 403。
- `project_manager` 在项目 A 可建、在项目 B → 403。
- 跨租户型号 id 用本租户 token `GET` → **404 `not_found`**。

### 2.4 拒绝审计
权限拒绝仍走 `_audit_denial` 写入 `security.denied` 审计事件（既有机制未改）；行级依赖的拒绝审计 resource 为 `{resource_type}:{id}`，可定位到具体对象。

### 2.5 敏感信息
- 新增代码中 `grep -rn "password\|token\|secret\|api_key" backend/app/modules/equipment` → 无命中（型号/位置字段为业务字段）。
- 审计 metadata 只记录 `code`、`changed_fields`、`before`、`after`（业务字段值），不含凭证。
- 错误响应沿用既有 `{code,message,request_id,details}` 结构，不返回堆栈。

## 3. 依赖与代码扫描（本地真实执行）

| 扫描 | 命令 | 结果 |
| --- | --- | --- |
| Python 依赖 | `backend/.venv/bin/python -m pip_audit --local --skip-editable -f markdown` | **6 个已知漏洞 / 2 个包**：`mcp 1.29.0`（5 CVE）+ `wcmatch 8.5.2`（1 CVE）——**均为本地 `.venv` 中 `semgrep` 的传递依赖，不在 `pyproject.toml` 运行时依赖内**，不进生产镜像（与 v0.6.0 结论一致） |
| 前端生产依赖 | `cd frontend && npm audit --omit=dev` | **0 vulnerabilities** |
| 静态分析 | `backend/.venv/bin/semgrep --config p/python --severity ERROR backend/app` | **Ran 55 rules on 106 files: 0 findings**（exit 0） |

### 3.1 由 CI 取证（本地未执行）
以下扫描在本地无对应工具或依赖远端服务，**由 CI workflow 执行**，本报告不代为宣称通过：
`secret-scan`（gitleaks）、`filesystem-scan`、`dependency-scan`、`sbom`、`semgrep --config auto`（本地引擎崩溃，v0.6.0 同样情况，CI 该 job 为 informational/`continue-on-error`）。

**待 PR CI 结果回填后，本节才可写成「已通过」。**

## 4. 与 v0.6.0 的安全差异

| 项 | v0.6.0 | v0.7.0 |
| --- | --- | --- |
| 权限检查粒度 | 租户级（163 处 `tenant_access`） | 租户级 + **项目级两层**（45 处 `project_access` + 68 处 `project_access_by_row`） |
| project-scope 角色 | **不生效**（P1 受控缺口） | **生效**，按请求精确合并、移除即失效 |
| 租户级端点 | 全部租户级 | 仍全部租户级（documents 除外，见下） |
| 新表 RLS | 4 张 | 2 张，同样 ENABLE+FORCE + policy + 触发器 |
| 已知安全缺口 | GAP-060-001（P1） | GAP-070-001（P2，documents 行级项目权限）、GAP-070-005（P3，邀请端点两步） |

**总体：本版把最严重的权限缺口（P1）关闭，新增缺口均为 P2/P3 且不跨租户。**

## 5. 已知限制（如实标注）

1. **GAP-070-001（P2）**：`documents` 端点仍只做租户级校验，租户内跨项目可见（不跨租户）。延后至 v0.8.0。
2. **GAP-070-005（P3）**：`POST /tenants/{id}/memberships` 不接受 project-scope 角色，需两步授权（先邀请 tenant 角色，再加项目成员）。这是既有约束，反而防止了「邀请即获得项目权限」。
3. **未执行**：并发/负载下的权限缓存行为、生产规模 RLS 性能、gitleaks/filesystem-scan/sbom 本地版、semgrep `--config auto` 本地版。
4. 本报告的 CI 扫描结论需在 PR CI 全绿后才成立（见 §3.1）。
