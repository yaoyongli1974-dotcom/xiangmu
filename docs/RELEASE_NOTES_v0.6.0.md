# Xiangmu v0.6.0 Release Notes

**Theme:** 弱电智能化专业履约闭环 — 调试测试 / 整改复测 / 分项验收 / 跨模块一致性

**Baseline:** `4933ad9` (v0.5.0) → `3ad40d3` (v0.6.0 merge)

## What's New

### 调试测试闭环
- **CommissioningTask**: `planned → executed → passed/failed/blocked/cancelled`；`result pass/fail/blocked`
- **CommissioningItem**: 检查项 `pass/fail/blocked/not_applicable`，task+seq 唯一
- **CommissioningHistory**: append-only（运行时角色仅 INSERT/SELECT）
- FAIL 必须同事务关联质量问题（DB CHECK + 服务层双重校验）
- 复测 = 新建任务行（复制检查项、继承 issue_id），原结论永不覆盖

### 分项验收
- **Acceptance**: `draft → submitted → accepted/rejected`；恰好一个被验收对象
- 前置条件在 submit 与 decide 各校验一次
- 提交人不能自签（422 `acceptance_self_review_forbidden`）
- version 乐观锁，并发签署单一赢家

### 履约指标独立输出
- `GET /projects/{id}/compliance`：五类指标独立输出、无总分
- 任务完成率 / 调试通过率 / 问题关闭率 / 验收通过率 / 施工记录确认数

### 跨模块一致性
- `project_issues` 新增 `system_id/point_id/equipment_id`（复合外键，同 project+tenant）
- 状态转换与历史写入同一事务
- 乐观锁 + 幂等保护

### 性能优化
- 修复真实 N+1：履约汇总按系统循环（12 系统 × 10 指标 = 120 次往返）改为 6 条 GROUP BY
- **158→32 查询/请求，p50 174.91ms→34.94ms**

## Database Migration

- **0014_v060_commissioning**: 4 新表 + FORCE RLS + append-only 授权 + 复合 FK + entity CHECK 放宽 + 权限种子 59→64 + 对称 downgrade
- 向前兼容：v0.5.0 数据完整保留，downgrade 可执行且不丢历史

## Testing

| Suite | Result |
| --- | --- |
| Backend (real PG) | **297 passed** (baseline 259 + new 38) |
| Frontend | **44 tests passed** (baseline 38 + new 6) |
| E2E (real stack) | **16 passed** (baseline 15 + new 1) |
| Ruff + mypy strict | **All checks passed** |
| Version consistency | **PASS (0.6.0)** |
| npm audit | **0 vulnerabilities** |
| semgrep (ERROR) | **0 findings (106 files)** |
| CI (18 jobs) | **All pass** |

## Known Limitations

- **GAP-060-001 (P1, controlled)**: project-scope builtin roles (e.g. `quality_inspector`) permissions not currently entering principal (load_permissions not passing project_membership_id). Direction is deny-not-allow; using tenant-scope custom roles as workaround. Target v0.7.0.
- **GAP-060-002/003 (P2)**: equipment model master data, location hierarchy — deferred to v0.7.0.

## Upgrade

```bash
# From v0.5.0
git checkout v0.6.0
cd backend && alembic upgrade head
```

## Breaking Changes

None. All v0.5.0 capabilities preserved.

---

**Full evidence:** `docs/releases/v0.6.0/` (BASELINE_REPORT, DOMAIN_GAP_ANALYSIS, DOMAIN_DESIGN, ARCHITECTURE_DECISIONS, SECURITY_REPORT, PERFORMANCE_REPORT, TEST_REPORT)
