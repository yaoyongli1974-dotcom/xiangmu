# 发布说明 — v0.2.0 (施工企业核心业务闭环)

> 版本状态：**已发布（Released）**。基线：v0.1.0（commit `c254191`）。
> 本文档与真实实现、真实测试、真实 Git 证据一致。

---

## 一、版本信息

- 分支：`feature/v0.2.0-core-business` → 已合并 `main`（PR #4）
- 基线 Commit：`c254191`（v0.1.0）
- 基线主线 Commit：`23e33aa`
- v0.2.0 开发提交：12 个（见下文）
- 合并提交（main）：`956cddc`
- 工作树：干净
- Tag：`v0.2.0`（annotated，指向 `956cddc`）
- Release：GitHub Release `v0.2.0` 已发布
- CI：13 项必需检查全绿（PR #4）

## 二、v0.2.0 开发提交

```
8c56370 test(perf): add v0.2.0 core business endpoint load probe
800ad03 chore(version): align package versions to 0.2.0
1c9c21a docs(release): publish v0.2.0 documentation set and bump VERSION to 0.2.0
57f171e test(e2e): add core project workflow and align project workflow with participant team tab
03f08db test(frontend): add v0.2.0 page render, form, permission and operation coverage
f3099ea feat(frontend): v0.2.0 project workbench, detail, enterprise members and API layer
8bddd62 feat(workbench): expose upcoming milestone list in summary
96f3e27 test(security): cross-tenant, constraint, concurrency and audit coverage
a0f47a1 test(v0.2.0): add domain state-machine, task, issue and project-collab coverage
bc3bd29 fix(api): correct task/issue route prefixes and org member/dependency/task-history semantics
a2fa16e feat(project): implement lifecycle, participants, milestones; tasks; issues; org positions/members; workbench
cebadb7 feat(domain): add v0.2.0 core business domain models and migration
```

---

## 三、核心能力

1. **企业组织与项目业务关系闭环**：组织树 + 部门 + 岗位（OrganizationPosition）+ 企业成员
   （OrganizationMembership，含入职/停用/离职/权限回收）。
2. **工程项目完整生命周期**：`draft/planned/active/suspended/completed/archived/cancelled` 七态，
   领域服务强制合法迁移、条件验证、审计、并发保护、终态防恢复。
3. **项目成员、角色与责任体系**：ProjectParticipant 八类角色（负责人/技术/施工/安全/质量/资料/普通/只读），
   支持外部协作身份，移除即时撤销访问。
4. **任务、进度、问题与风险协同闭环**：任务状态机 + 完成度校验 + 依赖防环；问题/风险状态机 + 整改闭环 + 评论 + 历史。
5. **产品化界面**：项目工作台（真实驾驶舱统计）、项目详情（概览/团队/里程碑/任务/问题/历史）、
   企业成员与岗位管理。

---

## 四、领域模型与状态机

| 域 | 实体 | 状态机 |
|----|------|--------|
| 组织 | OrganizationPosition / OrganizationMembership | 成员 active/disabled/left |
| 项目 | Project / ProjectParticipant / ProjectMilestone / ProjectStatusHistory | 7 态 |
| 任务 | ProjectTask / TaskAssignment / TaskDependency / TaskStatusHistory | todo/in_progress/blocked/completed/cancelled |
| 问题 | ProjectIssue / IssueComment / IssueStatusHistory | open/in_progress/resolved/closed |

详见 `docs/DOMAIN_MODEL.md`、`docs/PROJECT_LIFECYCLE.md`、`docs/API_CONTRACTS.md`、`docs/DATABASE_SCHEMA.md`。

---

## 五、安全与隔离

- 12 张新租户表全部 FORCE RLS + 租户隔离策略 + tenant_id 不可变触发器（共 19 张保护表）。
- 新增 12 个权限码（共 34），内置角色矩阵见 `docs/RBAC_MATRIX.md`。
- 审计 append-only（0008 收权），业务历史与安全审计并存。
- 跨租户/越权/并发/归档/敏感扫描测试全部通过（见 `docs/MULTI_TENANCY_SECURITY.md`）。

---

## 六、测试与质量证据

- **后端**：145 通过（91 基线 + 54 新增），ruff clean，mypy(strict) clean。
- **前端**：21 项通过，typecheck + lint + build 通过。
- **E2E**：13 项通过（Playwright，真实 nginx+FastAPI+PG17+Redis 栈），含完整业务闭环。
- **迁移**：全新安装 HEAD=0008、升级、downgrade round-trip 真实 PG 验证。
- 安全扫描 / Docker 全栈 / 性能测试：见最终验收报告（Phase 6）。

---

## 七、文档交付

PRODUCT_VISION、DOMAIN_MODEL、DOMAIN_BOUNDARIES、PROJECT_LIFECYCLE、RBAC_MATRIX、API_CONTRACTS、
DATABASE_SCHEMA、MULTI_TENANCY_SECURITY、AUDIT_POLICY、BUILDORDER_INTEGRATION、MIGRATION_PLAN、
TEST_STRATEGY、RELEASE_NOTES_v0.2.0 —— 全部与真实实现一致。

---

## 八、后续版本（P2 登记）

外部系统正式集成（BuildOrder）、商业计费与 Feature Entitlement、甘特图高级交互、批量操作优化、
高级通知、移动端深度适配。
