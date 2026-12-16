# v0.8.0 测试报告（TEST_REPORT）

- 版本：v0.8.0（文档生命周期、项目级数据权限、工程证据完整性、存储可靠性）
- 分支：`feature/v0.8.0-document-security-lifecycle`
- 起点基线：`04cd7b0aae19dd68a0ffb1dc468cb0797230b6f9`（origin/main）
- 执行日期：2026-12-16
- 环境：PostgreSQL 17 容器 `xm-pg`（:55432）、Redis 容器 `xm-redis-test`（:56379）；E2E 使用 compose 项目 `xme2e2e`（nginx → FastAPI → PG17 → Redis）

## 1. 后端测试（真实 PostgreSQL，非 SQLite）

```bash
cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 \
  .venv/bin/python -m pytest -q tests
```

结果：**335 passed in 100.90s**（v0.7.0 基线 313 → 新增 22）。

| 新增文件 | 用例数 | 覆盖 |
| --- | --- | --- |
| `tests/integration/test_v080_document_permissions.py` | 4 | 项目成员仅能读/下本项目文件，跨项目列表/下载 404；无项目成员不泄露项目文件；移除项目成员后立即 404 且不能上传；公共文件仅租户权限（项目角色无租户权限时公共文件 403、列表排除公共文件）；无权访问写 `security.denied`；跨租户 404 |
| `tests/integration/test_v080_document_lifecycle.py` | 4 | 被引用文件删除 409 `file_in_use`（多引用计数）；逐条解除引用后仍保护；全部解除后可删且二次删 404；未引用公共文件可删 + 列表 `reference_count`；文件异常（活动附件指向已删文件）列表 `file_accessible=false` 与下载 404 一致且保留审计；删除与附件新增并发不产生悬空附件 |
| `tests/integration/test_v080_gc_storage.py` | 6 | GC 有引用标记 `protected` 永不删除 + `runs` 统计；物理缺失幂等；I/O 失败重试后成功；并发 worker 不重复处理；对账检测物理缺失/SHA 不符/孤儿/已删字节仍在/dry-run 只读/修复置 failed/孤儿仅本租户前缀且需显式标志/幂等；`POST /gc/reconcile` 鉴权与默认只读 |
| `tests/integration/test_v080_content_security.py` | 5 | 合法 PDF/PNG/JPEG/TXT/CSV/DOCX/ZIP 上传与 SHA-256；MIME 伪造/扩展名伪造/扩展名不匹配/SVG/HTML/EXE/SH/宏文档/宏伪装 DOCX 拒绝 415；非 OOXML 内容伪装 DOCX 拒绝；特殊文件名与路径穿越不逃逸存储且不覆盖（唯一键）；空文件 422 |
| `tests/integration/test_v080_evidence_chain.py` | 1 | 完整工程证据链：项目级+施工任务+施工记录+质量问题+整改+复检+调试任务/检查项+分项验收 9 类证据挂接；业务对象反查证据；文件反查业务对象；被引用文件 409；解除后可删且其余仍可下载；跨项目附件 422；公共文件不可作项目证据 422 |
| `tests/db/test_v080_document_lifecycle_db.py` | 2 | 0015→0016 升级：既有行状态回填、权限仍 68、新列/复合外键存在、旧 5 类约束已删除且 9 类 CHECK 可插入 `project` 类型、跨租户 project_id 被复合外键拒绝；降级回 0015 仅删新增且行保留；status CHECK 拒绝非法值 |

既有测试更新（仅夹具/常量调整，无断言删除或弱化）：
- `test_v040_attachments.py`：JPEG 夹具补齐真实 JPEG Magic（原为纯文本伪装，按新校验会被拒绝）。
- `tests/db/test_migration_*.py`、`test_v050/v060/v070_upgrade_drill.py`：HEAD 更新为 `0016_v080_document_lifecycle`。
- `tests/integration/test_tenant_switch.py`：版本断言 0.7.0 → 0.8.0。

## 2. 静态检查

```bash
cd backend && .venv/bin/python -m ruff check app tests   # All checks passed!
cd backend && .venv/bin/python -m mypy app               # Success: no issues found in 109 source files
```

## 3. 前端测试

```bash
cd frontend && npm run lint      # exit 0
cd frontend && npm run test      # Test Files 16 passed (16) / Tests 59 passed (59)
cd frontend && npm run typecheck # exit 0
cd frontend && npm run build     # ✓ built in 4.93s
```

新增：`src/test/document-center.test.tsx` 5 用例（公共/项目视图与引用数展示、项目切换重载不保留旧项目文件、引用保护 409 提示、下载 404 权限提示、上传调用）。v0.7.0 基线 54 → 59。

## 4. E2E 测试（真实 compose 栈）

```bash
E2E_RELAX_CAPS=1 E2E_SKIP_INSTALL=1 bash scripts/e2e/run.sh
→ 19 passed (1.0m)
```

新增 `e2e/v080-document-lifecycle.spec.ts` 2 用例（文档中心页面公共/项目资料展示、搜索过滤；完整工程证据链上传→关联→反查→引用保护 409→解除→删除→跨项目 404→页面可见）。既有 17 用例全部通过。

## 5. 迁移验证

- 全量迁移在测试库 `xiangmu_test`（0001 → 0016）与 `perf_v080.py` 一次性库上执行成功。
- 升级/降级演练：`test_v080_document_lifecycle_db.py`（另见既有 0010–0015 演练全部通过）。
- 历史数据只读扫描：`backend/scripts/scan_document_integrity.py` 在测试库 `total=0`（见 `data_integrity_scan.json`）。

## 6. 性能回归

见 `PERFORMANCE_REPORT.md` / `perf_raw.json`（2000 文件 / 1000 附件）：文档列表 SQL 数恒定（10/11 条，无 N+1），p95 37–47ms；附件列表 p50 45ms；对账全量扫描 2000 文件 249ms。
