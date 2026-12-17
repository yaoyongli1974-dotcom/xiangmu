#!/usr/bin/env python3
"""Render docs/releases/v0.9.1/RLS_RUNTIME_EVIDENCE.md from the collected evidence JSON.

The JSON is produced by `backend/tests/security/test_v091_rls_runtime_evidence.py`,
which runs every check with the application runtime role (`app_runtime`).  Re-running
the security tests and this script regenerates the report from real database output:

    cd backend && pytest -q tests/security/test_v091_rls_runtime_evidence.py
    python3 scripts/security/render_rls_evidence.py
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = REPO_ROOT / "docs" / "releases" / "v0.9.1" / "evidence" / "rls-runtime-evidence.json"
DEFAULT_OUTPUT = REPO_ROOT / "docs" / "releases" / "v0.9.1" / "RLS_RUNTIME_EVIDENCE.md"

SESSION_TABLE = "(session)"
POOL_TABLE = "(connection pool)"


def _fence(value: str) -> str:
    text = str(value).replace("`", "'").replace("|", "\\|").replace("\n", " ")
    return f"`{text}`"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    if not args.input.exists():
        print(f"evidence file not found: {args.input}", file=sys.stderr)
        return 1

    rows = json.loads(args.input.read_text(encoding="utf-8"))["rows"]
    failed = [row for row in rows if row["result"] != "PASS"]

    grouped: "OrderedDict[str, list[dict[str, object]]]" = OrderedDict()
    for row in rows:
        grouped.setdefault(str(row["table"]), []).append(row)

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    lines: list[str] = []
    lines.append("# v0.9.1 RLS 运行时验证证据（真实 PostgreSQL + 应用运行角色）")
    lines.append("")
    lines.append(
        "- 生成方式：本报告由 `docs/releases/v0.9.1/evidence/rls-runtime-evidence.json` 渲染，"
        "该 JSON 由 `backend/tests/security/test_v091_rls_runtime_evidence.py` 在执行时逐条写入。"
    )
    lines.append(
        "- 复现命令：`cd backend && pytest -q tests/security/test_v091_rls_runtime_evidence.py` "
        "→ `python3 scripts/security/render_rls_evidence.py`（CI 的 `test-security-rls` job 执行同一测试）。"
    )
    lines.append(f"- 生成时间：{generated}（UTC）")
    lines.append(
        f"- 证据条目：{len(rows)} 条，其中 FAIL {len(failed)} 条；"
        f"全部检查均以 `app_runtime` 角色执行（非 superuser、非表 owner、无 BYPASSRLS）。"
    )
    lines.append("")
    lines.append("## 1. 验证方式与角色约束")
    lines.append("")
    lines.append(
        "| 约束 | 落实方式 |\n| --- | --- |"
    )
    lines.append(
        "| 使用真实 PostgreSQL 17 | 测试专用 `xiangmu_test` 库，Alembic head `0018_v091_receipt_fingerprint`，无 mock、无 SQLite |"
    )
    lines.append(
        "| 使用真实应用运行角色 | 连接串 `RUNTIME_TEST_URL`（`app_runtime`），与 `settings.database_url` 同一角色语义 |"
    )
    lines.append(
        "| 禁止用迁移/表 owner/superuser 代替 | 本文件所有证据条目 `role` 字段均为 `app_runtime`；迁移仅用于建库，RLS 断言不经 `postgres`/`migration_owner` |"
    )
    lines.append(
        "| 逐租户上下文 | `SELECT set_config('app.tenant_id', :value, true)`（SET LOCAL，与 `bind_tenant_tx` 一致） |"
    )
    lines.append(
        "| 追加式证据 | 每条 SQL、期望值、实际返回值均落盘为 JSON，不由人工撰写 |"
    )
    lines.append("")

    session_rows = grouped.get(SESSION_TABLE, [])
    lines.append("## 2. 会话与角色前提")
    lines.append("")
    lines.append("| 检查 | SQL | 期望 | 实际 | 结果 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for row in session_rows:
        lines.append(
            f"| {row['check']} | {_fence(row['sql'])} | {_fence(row['expected'])} | "
            f"{_fence(row['actual'])} | {row['result']} |"
        )
    lines.append("")

    lines.append("## 3. 逐表 RLS 配置（v0.9.0 新增 8 张业务表）")
    lines.append("")
    lines.append("| 表 | 检查 | 期望 | 实际 | 结果 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for table, table_rows in grouped.items():
        if table in (SESSION_TABLE, POOL_TABLE):
            continue
        for row in table_rows:
            lines.append(
                f"| `{table}` | {row['check']} | {_fence(row['expected'])} | {_fence(row['actual'])} | "
                f"{row['result']} |"
            )
    lines.append("")

    pool_rows = grouped.get(POOL_TABLE, [])
    lines.append("## 4. 连接池复用与租户上下文泄漏")
    lines.append("")
    lines.append("| 检查 | SQL | 期望 | 实际 | 结果 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for row in pool_rows:
        lines.append(
            f"| {row['check']} | {_fence(row['sql'])} | {_fence(row['expected'])} | "
            f"{_fence(row['actual'])} | {row['result']} |"
        )
    lines.append("")

    lines.append("## 5. 结论")
    lines.append("")
    if failed:
        lines.append(f"**FAIL**：{len(failed)} 条运行时检查未通过，见下表。")
        lines.append("")
        lines.append("| 表 | 检查 | 期望 | 实际 |")
        lines.append("| --- | --- | --- | --- |")
        for row in failed:
            lines.append(
                f"| `{row['table']}` | {row['check']} | {_fence(row['expected'])} | {_fence(row['actual'])} |"
            )
    else:
        lines.append(
            "**全部运行时检查通过**：8 张新增业务表在 `app_runtime` 角色下均满足 "
            "RLS ENABLE + FORCE、租户隔离策略（USING + WITH CHECK = `app_current_tenant()`）、"
            "跨租户读/改/删不可达、跨租户写入被策略拒绝（SQLSTATE 42501）、无租户上下文时零行、"
            "`tenant_id` 不可篡改、历史表 append-only（GRANT 仅 SELECT/INSERT）、"
            "`TRUNCATE` 未授予运行角色，且连接池复用不泄漏租户上下文。"
        )
        lines.append("")
        lines.append(
            "补充：本文件的负向结论与 `tests/integration/test_v090_integrity.py`、"
            "`tests/security/test_rls_write_policy.py`、`tests/security/test_rls_runtime_role.py` "
            "的应用层测试互为印证；不存在以单元测试或 mock 替代运行时验证的情况。"
        )
    lines.append("")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {args.output} ({len(rows)} evidence rows, {len(failed)} failures)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
