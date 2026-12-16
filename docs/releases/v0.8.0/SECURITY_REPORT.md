# v0.8.0 安全报告（SECURITY_REPORT）

- 执行日期：2026-12-16
- 范围：文档项目级授权、引用保护、GC 并发、上传内容校验、存储对账

## 1. 权限与隔离验证（真实 PostgreSQL）

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 跨租户下载/列表/删除文件 → 404 | PASS | `test_v080_document_permissions.py`、`tests/security/test_authz_idor.py` |
| 同租户跨项目文件列表/下载/删除 → 404 | PASS | `test_v080_document_permissions.py` |
| 无项目成员资格不返回项目文件 | PASS | 同上 |
| 移除项目成员后立即 404（含上传） | PASS | 同上 |
| 公共文件仅租户权限；项目角色不授予公共文件 | PASS | 同上 |
| 无权访问写 `security.denied` 审计 | PASS | 同上 |
| 被引用文件删除 409 `file_in_use`（不泄露业务对象，仅数量） | PASS | `test_v080_document_lifecycle.py` |
| GC 有引用保护（不再删除仍被引用文件） | PASS | `test_v080_gc_storage.py` |
| 并发删除+附件新增不产生悬空附件 | PASS | `test_v080_document_lifecycle.py` |
| 并发 GC 不重复处理 | PASS | `test_v080_gc_storage.py` |
| 对账只读默认 + 孤儿删除仅限本租户前缀且显式标志 | PASS | `test_v080_gc_storage.py` |
| 上传 MIME/扩展名/Magic/宏/HTML/SVG/可执行拒绝 | PASS | `test_v080_content_security.py` |
| 路径穿越/特殊文件名不逃逸、不覆盖 | PASS | `test_v080_content_security.py`、`test_file_access.py` |
| RLS/FORCE RLS 未回归 | PASS | `tests/db`、`tests/security/test_rls_runtime_role.py` |

## 2. 静态与依赖扫描

| 工具 | 命令 | 结果 |
| --- | --- | --- |
| ruff | `ruff check app tests` | All checks passed |
| mypy strict | `mypy app` | Success: no issues found in 109 source files |
| semgrep（CI 配置，informational） | `semgrep scan --config auto --severity ERROR ...` | 0 findings（173 rules, 224 targets） |
| npm audit（prod） | `npm audit --omit=dev --audit-level=high` | 0 vulnerabilities |
| npm audit（all） | `npm audit --audit-level=high` | 0 vulnerabilities |
| gitleaks / trivy / SBOM | 仅 CI workflow（本地未安装对应二进制） | 待 CI 运行确认 |

- 新增依赖：**无**（内容校验采用标准库手写 Magic 检测，未引入 python-magic 等第三方库）。
- 未降低任何已有门禁；未跳过任何扫描。

## 3. 安全边界说明

- 跨租户/同租户无权项目文件统一 404，避免资源枚举。
- 审计不写文件内容、访问令牌；仅记录 name/sha256/size/project_id/result。
- 对账与 GC 管理端点需 `gc.admin`，默认只读/不删物理对象。
- 本版未引入 S3、病毒扫描、版本管理，文档已明确标为 PLANNED/未实现。
