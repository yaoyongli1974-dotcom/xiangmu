# v0.8.0 发布检查清单（RELEASE_CHECKLIST）

- 目标版本：0.8.0；分支：`feature/v0.8.0-document-security-lifecycle`；基线：`04cd7b0aae19dd68a0ffb1dc468cb0797230b6f9`
- 检查日期：2026-12-16

## 质量门禁

| 项 | 要求 | 结果 |
| --- | --- | --- |
| P0 遗留 | = 0 | 0 |
| P1 遗留 | = 0 | 0（全部关闭） |
| P2 遗留 | 有风险说明可延期 | 见下 |
| 数据迁移（0016）升级/降级演练 | 通过 | PASS（`test_v080_document_lifecycle_db.py`） |
| 迁移历史数据兼容 | 评估并只读扫描 | PASS（`DATA_INTEGRITY_AUDIT.md`，扫描 total=0） |
| 真实 PostgreSQL 测试 | 通过 | 335 passed |
| ruff / mypy strict | 通过 | PASS |
| 前端测试（lint/test/typecheck/build） | 通过 | 59 passed（16 文件），构建通过 |
| E2E（真实 compose 栈） | 通过 | 19 passed |
| CI（GitHub Actions，PR #29） | 全绿 | 见 PR checks |
| 安全扫描（semgrep/npm audit/trivy/gitleaks/pip-audit） | 通过 | 本地 semgrep 0 / npm audit 0；其余见 CI |
| SBOM（syft） | 成功生成 | 见 CI |
| 版本一致性 | PASS (0.8.0) | PASS |
| 备份与恢复兼容性 | 确认 | 备份脚本按目录备份 `STORAGE_DIR` + DB；新增列可空/有默认，旧备份可恢复；恢复后运行对账只读模式确认 |
| Git 工作树干净 | 是 | 是 |
| Tag 指向验证提交 | 是 | 发布后附 |
| Release 附带验收报告 | 是 | `REVIEW_REPORT.md` |

## 遗留清单

- P0：无
- P1：无
- P2（受控、明确后续计划）：
  - `/documents` 列表接口未提供服务端文件名搜索/类型筛选（搜索在页面侧对当前页过滤）；后续版本增加 `q`/`content_type` 参数与服务端分页搜索。
  - 前端以 `DocumentCenterPage` 对当前页（page_size=100）做筛选；超大数据量需服务端搜索与游标分页。
  - `file_objects` 无 `updated_at`；状态变更时间依赖审计。
  - 迁移 0016 使用普通 `CREATE INDEX`（非 CONCURRENTLY）；大表生产升级前需评估锁表或调整。
- P3：`docs/architecture/FILE_STORAGE.md` 早期规划章节仍保留历史内容，已在第 13 节标注实现状态；后续可全面重写。

## 发布结论

- 本地全部门禁通过；最终判定以 CI 通过后为 PASS。
