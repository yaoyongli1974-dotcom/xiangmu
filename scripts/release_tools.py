#!/usr/bin/env python3
"""Release workflow helpers (R-10).

Resolves the release notes path with a compatibility contract and handles
GitHub Release publication idempotently.

Release notes lookup priority for tag ``vX.Y.Z``:
1. ``docs/releases/<tag>/RELEASE_NOTES.md``
2. ``docs/RELEASE_NOTES_<tag>.md``

If both exist they must have identical content (otherwise the release stops
with a clear conflict error). If neither exists the release stops. The tag is
validated strictly to prevent path injection.

Only the Python standard library is used; ``git`` and ``gh`` invocations are
injectable for tests (never create a real GitHub Release in unit tests).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

TAG_PATTERN = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$")

CommandRunner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


class ReleaseToolError(RuntimeError):
    """Raised for any release gate failure; message is operator-facing."""


def validate_version(tag: str) -> str:
    """Validate a release tag/version string against path traversal."""
    if not isinstance(tag, str) or not TAG_PATTERN.fullmatch(tag):
        raise ReleaseToolError(f"invalid release version/tag: {tag!r}")
    if ".." in tag or "/" in tag or "\\" in tag:
        raise ReleaseToolError(f"unsafe release version/tag: {tag!r}")
    return tag


def notes_candidates(tag: str, repo_root: Path) -> tuple[Path, Path]:
    validate_version(tag)
    return (
        repo_root / "docs" / "releases" / tag / "RELEASE_NOTES.md",
        repo_root / "docs" / f"RELEASE_NOTES_{tag}.md",
    )


def resolve_release_notes(tag: str, repo_root: Path | str = ".") -> Path:
    """Return the authoritative release notes path or raise ReleaseToolError."""
    root = Path(repo_root)
    primary, fallback = notes_candidates(tag, root)
    primary_exists = primary.is_file()
    fallback_exists = fallback.is_file()
    if not primary_exists and not fallback_exists:
        raise ReleaseToolError(
            "release notes missing: expected "
            f"{primary.relative_to(root)} or {fallback.relative_to(root)}"
        )
    primary_text = primary.read_text(encoding="utf-8") if primary_exists else None
    fallback_text = fallback.read_text(encoding="utf-8") if fallback_exists else None
    if primary_exists and not (primary_text or "").strip():
        raise ReleaseToolError(f"release notes file is empty: {primary.relative_to(root)}")
    if fallback_exists and not (fallback_text or "").strip():
        raise ReleaseToolError(f"release notes file is empty: {fallback.relative_to(root)}")
    if primary_exists and fallback_exists and primary_text != fallback_text:
        raise ReleaseToolError(
            "release notes conflict: "
            f"{primary.relative_to(root)} and {fallback.relative_to(root)} differ; "
            "resolve before releasing"
        )
    return primary if primary_exists else fallback


def _default_runner(cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def verify_tag(
    tag: str,
    expected_sha: str,
    repo_root: Path | str = ".",
    runner: CommandRunner | None = None,
) -> str:
    """Verify ``tag`` exists and points to ``expected_sha``; return commit sha."""
    validate_version(tag)
    run = runner or _default_runner
    proc = run(["git", "-C", str(repo_root), "rev-parse", f"{tag}^{{commit}}"])
    if proc.returncode != 0:
        raise ReleaseToolError(f"tag {tag} does not exist in repository: {proc.stderr.strip()}")
    resolved = proc.stdout.strip()
    if not resolved or resolved != expected_sha:
        raise ReleaseToolError(
            f"tag {tag} points to {resolved or '<empty>'}, expected {expected_sha}"
        )
    return resolved


def publish_release(
    tag: str,
    expected_sha: str,
    notes_path: Path | str,
    assets: Sequence[Path | str] = (),
    *,
    repo_root: Path | str = ".",
    runner: CommandRunner | None = None,
    output: Callable[[str], None] | None = None,
) -> str:
    """Create the GitHub Release for ``tag`` once; safe to retry.

    Returns ``"created"`` or ``"already_exists"``. Never deletes or moves tags
    and never edits an existing release.
    """
    validate_version(tag)
    emit = output or print
    run = runner or _default_runner
    verify_tag(tag, expected_sha, repo_root=repo_root, runner=run)

    notes = Path(notes_path)
    if not notes.is_file() or not notes.read_text(encoding="utf-8").strip():
        raise ReleaseToolError(f"release notes missing or empty: {notes}")

    view = run(
        [
            "gh",
            "release",
            "view",
            tag,
            "--json",
            "tagName,isDraft,isPrerelease,url,targetCommitish",
        ]
    )
    if view.returncode == 0:
        try:
            info: dict[str, Any] = json.loads(view.stdout)
        except json.JSONDecodeError as exc:
            raise ReleaseToolError(f"cannot parse gh release view output: {exc}") from exc
        if info.get("isDraft"):
            raise ReleaseToolError(
                f"release {tag} exists as a draft; refusing to duplicate or auto-publish"
            )
        emit(json.dumps({"event": "release_already_exists", "tag": tag, "url": info.get("url")}))
        return "already_exists"
    message = (view.stderr or view.stdout or "").lower()
    if "not found" not in message and "could not resolve" not in message:
        raise ReleaseToolError(f"failed to inspect existing release {tag}: {view.stderr.strip()}")

    cmd: list[str] = [
        "gh",
        "release",
        "create",
        tag,
        "--verify-tag",
        "--title",
        f"Xiangmu {tag}",
        "--notes-file",
        str(notes),
    ]
    cmd.extend(str(asset) for asset in assets)
    created = run(cmd)
    if created.returncode != 0:
        raise ReleaseToolError(
            f"gh release create failed for {tag}: {(created.stderr or created.stdout).strip()}"
        )
    emit(json.dumps({"event": "release_created", "tag": tag, "output": created.stdout.strip()}))
    return "created"


def _cli(argv: Sequence[str]) -> int:
    if not argv:
        print("usage: release_tools.py <require-notes|verify-tag|publish> ...", file=sys.stderr)
        return 2
    command, args = argv[0], list(argv[1:])
    try:
        if command == "require-notes":
            if len(args) != 1:
                print("usage: require-notes <tag>", file=sys.stderr)
                return 2
            print(resolve_release_notes(args[0]))
            return 0
        if command == "verify-tag":
            if len(args) != 2:
                print("usage: verify-tag <tag> <expected-sha>", file=sys.stderr)
                return 2
            print(verify_tag(args[0], args[1]))
            return 0
        if command == "publish":
            if len(args) < 3:
                print("usage: publish <tag> <expected-sha> <notes-path> [assets...]", file=sys.stderr)
                return 2
            publish_release(args[0], args[1], args[2], args[3:])
            return 0
        print(f"unknown command: {command}", file=sys.stderr)
        return 2
    except ReleaseToolError as exc:
        print(f"release gate failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_cli(sys.argv[1:]))
