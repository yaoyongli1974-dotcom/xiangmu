# v0.4.1 发布报告（RELEASE_REPORT）

## 1. 版本与基线

| 项 | 值 |
|---|---|
| 目标版本 | 0.4.1 |
| 起始基线 | `main` @ `1551861`（v0.4.0 审查基线） |
| v0.4.0 Release 提交 | `8b6c51f` |
| 专项分支 | `fix/v0.4.1-integrity-state-machine` |
| 数据库迁移 | `0012_v041_integrity_hardening`（向前，不修改历史迁移） |
| PR | #14 已合并（merge commit `1c6cfd4`）；#15 测试稳定性已合并（merge commit `8208882`） |
| Tag / Release | tag `v0.4.1` → `8208882`；Release：https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.4.1 |
| 最终 main SHA | `8208882`（发布 tag 指向该提交） |

## 2. 11 项审查结论

| 结论 | 数量 | 明细 |
|---|---|---|
| TRUE_POSITIVE | 7 | P1-01、P1-02、P1-03、P1-04、P1-05、P2-02、P2-04 |
| PARTIAL | 4 | P2-01、P2-03、P2-05、P2-06 |
| FALSE_POSITIVE | 0 | — |
| 已修复 | 11 | 含 3 项纵深防御/治理（P2-01、P2-05、P2-06） |
| 明确延期 | 1 子项 | P2-03 物理存储 GC（v0.5.0） |

## 3. 主要变更

- **状态机统一**：任务完成的三个入口（PATCH 进度、状态转换、审核通过）共用同一完成校验；质量类 issue 禁止通用转换接口。
- **权限边界**：负责人/复核人/执行人必须是当前租户有效成员且账号启用。
- **数据库完整性**：`equipment_point_bindings` 新增 `project_id` 与项目级组合外键；附件 active 关联部分唯一索引；施工记录/任务时间-状态 CHECK。
- **ORM 对齐**：修正 6 处 ORM 漂移，数据库未重复变更。
- **并发**：依赖写入项目级 advisory lock（纵深防御）、附件唯一约束兜底、关闭绑定当前复检轮次。
- **证据生命周期**：明确软删除/引用/物理回收边界，新增只读巡检工具。

## 4. 迁移

| Revision | 说明 |
|---|---|
| `0012_v041_integrity_hardening` | 绑定项目化 + 部分唯一索引 + 时间/状态 CHECK；含预检与 downgrade |

升级路径：v0.4.0（0011）→ 0012。演练测试覆盖既有数据、回填、约束与 RLS。

## 5. 测试

- 后端 239 通过（新增 16）；tests/db 29；ruff/mypy 干净。
- 前端 32 通过；typecheck/lint 干净。
- E2E 真实栈；CI 结果见 §8。
- 详见 `TEST_REPORT.md`、`REVIEW_FINDINGS.md`。

## 6. 安全与隔离

- 未引入跨租户读写路径；新增约束均在 RLS 之下；迁移预检失败即中止，不静默改数据。
- 新错误码不泄露对象存在性（跨租户仍 404）。
- 审计覆盖：任务完成/分配、质量关闭/重开/复检、绑定、附件解除。

## 7. 已知风险与延期

| 项 | 风险 | 处理 |
|---|---|---|
| P2-03 物理 GC | 孤儿文件长期占用存储 | 只读巡检 + 生命周期文档；v0.5.0 队列化 GC |
| Alembic 反射噪声 | `alembic check` 有历史噪声 | 以 catalog 断言与迁移演练为准，已记录 |

## 8. CI / PR / Tag / Release 证据

| 项 | 结果 |
|---|---|
| PR #14 CI（fix/v0.4.1-integrity-state-machine，提交 `1ec4a76`） | 18/18 通过；runs 49454330971（PR 门禁）、49454330626（安全扫描） |
| PR #14 合并 | merge commit `1c6cfd4` |
| 首次 Release 运行（tag `1c6cfd4`） | run 49455123034：`build-frontend` 失败（前端测试偶发，见 PR #15），其余 13 job 通过 |
| PR #15（测试稳定性修复）CI（提交 `e8d20d2`） | 18/18 通过；合并 commit `8208882` |
| Tag `v0.4.1` | 指向 `8208882`（annotated） |
| Release 工作流（v0.4.1） | run **49457178144 成功**（version gate、full CI、GHCR 镜像、SBOM、GitHub Release） |
| GitHub Release | https://github.com/yaoyongli1974-dotcom/xiangmu/releases/tag/v0.4.1 |
| 稳定化说明 | `renderWithProviders` 默认 `refetchOnWindowFocus: false`，复检测试显式等待按钮、超时 30s；无生产代码变更 |

## 9. 发布判定

**PASS**：无 P0、无已确认 P1；P2 均已修复或书面延期；迁移、RLS、并发、租户隔离与状态机验证通过。

## 10. 是否建议进入 v0.5.0

建议进入 v0.5.0，但应优先安排 P2-03 物理存储 GC 与附件保留策略，作为 v0.5.0 的基础设施子项。
