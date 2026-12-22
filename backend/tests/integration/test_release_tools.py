"""R-10: release notes path compatibility & GitHub Release workflow helper tests.

No real GitHub Release or tag is created; git/gh invocations are faked.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import release_tools  # noqa: E402
from release_tools import ReleaseToolError  # noqa: E402


def _proc(args, code=0, stdout="", stderr="") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=list(args), returncode=code, stdout=stdout, stderr=stderr
    )


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_resolve_version_dir_primary(tmp_path: Path) -> None:
    _write(tmp_path / "docs/releases/v1.2.3/RELEASE_NOTES.md", "# notes\n")
    path = release_tools.resolve_release_notes("v1.2.3", tmp_path)
    assert path == tmp_path / "docs/releases/v1.2.3/RELEASE_NOTES.md"


def test_resolve_root_fallback(tmp_path: Path) -> None:
    _write(tmp_path / "docs/RELEASE_NOTES_v1.2.3.md", "# fallback\n")
    path = release_tools.resolve_release_notes("v1.2.3", tmp_path)
    assert path == tmp_path / "docs/RELEASE_NOTES_v1.2.3.md"


def test_resolve_both_identical_prefers_version_dir(tmp_path: Path) -> None:
    content = "# same notes\n"
    _write(tmp_path / "docs/releases/v1.2.3/RELEASE_NOTES.md", content)
    _write(tmp_path / "docs/RELEASE_NOTES_v1.2.3.md", content)
    path = release_tools.resolve_release_notes("v1.2.3", tmp_path)
    assert path == tmp_path / "docs/releases/v1.2.3/RELEASE_NOTES.md"


def test_resolve_both_conflicting_fails(tmp_path: Path) -> None:
    _write(tmp_path / "docs/releases/v1.2.3/RELEASE_NOTES.md", "# new\n")
    _write(tmp_path / "docs/RELEASE_NOTES_v1.2.3.md", "# old\n")
    with pytest.raises(ReleaseToolError, match="conflict"):
        release_tools.resolve_release_notes("v1.2.3", tmp_path)


def test_resolve_missing_fails_with_expected_paths(tmp_path: Path) -> None:
    with pytest.raises(ReleaseToolError) as exc:
        release_tools.resolve_release_notes("v1.2.3", tmp_path)
    message = str(exc.value)
    assert "docs/releases/v1.2.3/RELEASE_NOTES.md" in message
    assert "docs/RELEASE_NOTES_v1.2.3.md" in message


def test_resolve_empty_file_fails(tmp_path: Path) -> None:
    _write(tmp_path / "docs/releases/v1.2.3/RELEASE_NOTES.md", "   \n")
    with pytest.raises(ReleaseToolError, match="empty"):
        release_tools.resolve_release_notes("v1.2.3", tmp_path)


@pytest.mark.parametrize(
    "bad",
    [
        "../../etc/passwd",
        "v1.2.3/../../evil",
        "v1.2",
        "1.2.3",
        "v1.2.3; rm -rf /",
        "v1.2.3/..",
        "",
        "v1.2.3/RELEASE_NOTES",
    ],
)
def test_invalid_version_rejected(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ReleaseToolError, match="invalid release version|unsafe"):
        release_tools.resolve_release_notes(bad, tmp_path)


def test_verify_tag_missing_fails(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def runner(cmd):
        calls.append(list(cmd))
        return _proc(cmd, code=128, stderr="fatal: ambiguous argument")

    with pytest.raises(ReleaseToolError, match="does not exist"):
        release_tools.verify_tag("v1.2.3", "a" * 40, tmp_path, runner=runner)
    assert calls[0][:3] == ["git", "-C", str(tmp_path)]


def test_verify_tag_points_to_wrong_commit_fails(tmp_path: Path) -> None:
    def runner(cmd):
        return _proc(cmd, code=0, stdout="b" * 40 + "\n")

    with pytest.raises(ReleaseToolError, match="points to"):
        release_tools.verify_tag("v1.2.3", "a" * 40, tmp_path, runner=runner)


def _publish_fixture(tmp_path: Path) -> Path:
    notes = tmp_path / "docs/releases/v1.2.3/RELEASE_NOTES.md"
    _write(notes, "# notes\n")
    return notes


def test_publish_created_with_notes_and_assets(tmp_path: Path) -> None:
    notes = _publish_fixture(tmp_path)
    calls: list[list[str]] = []
    sha = "c" * 40

    def runner(cmd):
        calls.append(list(cmd))
        if cmd[0] == "git" and "cat-file" in cmd:
            return _proc(cmd, code=0, stdout="tag\n")
        if cmd[0] == "git":
            return _proc(cmd, code=0, stdout=sha + "\n")
        if cmd[:3] == ["gh", "release", "view"]:
            return _proc(cmd, code=1, stderr="release not found")
        if cmd[:3] == ["gh", "release", "create"]:
            return _proc(cmd, code=0, stdout="https://example/release\n")
        raise AssertionError(cmd)

    events: list[str] = []
    result = release_tools.publish_release(
        "v1.2.3",
        sha,
        notes,
        ["dist/sbom.spdx.json"],
        repo_root=tmp_path,
        runner=runner,
        output=events.append,
    )
    assert result == "created"
    create = next(c for c in calls if c[:3] == ["gh", "release", "create"])
    assert "--verify-tag" in create
    assert "--notes-file" in create and str(notes) in create
    assert "dist/sbom.spdx.json" in create
    assert "Xiangmu v1.2.3" in create
    assert any("release_created" in event for event in events)


def test_publish_existing_release_is_idempotent(tmp_path: Path) -> None:
    notes = _publish_fixture(tmp_path)
    calls: list[list[str]] = []
    sha = "c" * 40

    def runner(cmd):
        calls.append(list(cmd))
        if cmd[0] == "git" and "cat-file" in cmd:
            return _proc(cmd, code=0, stdout="tag\n")
        if cmd[0] == "git":
            return _proc(cmd, code=0, stdout=sha + "\n")
        if cmd[:3] == ["gh", "release", "view"]:
            return _proc(
                cmd,
                code=0,
                stdout='{"tagName":"v1.2.3","isDraft":false,"isPrerelease":false,'
                '"url":"https://example/release","targetCommitish":"main"}',
            )
        raise AssertionError(cmd)

    events: list[str] = []
    result = release_tools.publish_release(
        "v1.2.3", sha, notes, [], repo_root=tmp_path, runner=runner, output=events.append
    )
    assert result == "already_exists"
    assert not any(c[:3] == ["gh", "release", "create"] for c in calls)
    assert any("release_already_exists" in event for event in events)


def test_publish_existing_draft_fails(tmp_path: Path) -> None:
    notes = _publish_fixture(tmp_path)
    sha = "c" * 40

    def runner(cmd):
        if cmd[0] == "git":
            return _proc(cmd, code=0, stdout=sha + "\n")
        return _proc(
            cmd,
            code=0,
            stdout='{"tagName":"v1.2.3","isDraft":true,"isPrerelease":false,'
            '"url":"https://example/release","targetCommitish":"main"}',
        )

    with pytest.raises(ReleaseToolError, match="draft"):
        release_tools.publish_release("v1.2.3", sha, notes, [], repo_root=tmp_path, runner=runner)


def test_publish_creation_failure_is_reported(tmp_path: Path) -> None:
    notes = _publish_fixture(tmp_path)
    sha = "c" * 40

    def runner(cmd):
        if cmd[0] == "git":
            return _proc(cmd, code=0, stdout=sha + "\n")
        if cmd[:3] == ["gh", "release", "view"]:
            return _proc(cmd, code=1, stderr="release not found")
        return _proc(cmd, code=1, stderr="HTTP 502: bad gateway")

    with pytest.raises(ReleaseToolError, match="gh release create failed"):
        release_tools.publish_release("v1.2.3", sha, notes, [], repo_root=tmp_path, runner=runner)


def test_publish_retry_after_creation_failure_is_safe(tmp_path: Path) -> None:
    """First attempt fails on create; retry sees nothing (still missing) and creates."""
    notes = _publish_fixture(tmp_path)
    sha = "c" * 40
    state = {"created": False, "creates": 0}

    def runner(cmd):
        if cmd[0] == "git":
            return _proc(cmd, code=0, stdout=sha + "\n")
        if cmd[:3] == ["gh", "release", "view"]:
            if state["created"]:
                return _proc(
                    cmd,
                    code=0,
                    stdout='{"tagName":"v1.2.3","isDraft":false,"isPrerelease":false,'
                    '"url":"https://example/release","targetCommitish":"main"}',
                )
            return _proc(cmd, code=1, stderr="release not found")
        if cmd[:3] == ["gh", "release", "create"]:
            state["creates"] += 1
            if state["creates"] == 1:
                return _proc(cmd, code=1, stderr="transient error")
            state["created"] = True
            return _proc(cmd, code=0, stdout="https://example/release\n")
        raise AssertionError(cmd)

    with pytest.raises(ReleaseToolError):
        release_tools.publish_release("v1.2.3", sha, notes, [], repo_root=tmp_path, runner=runner)
    assert state["created"] is False
    result = release_tools.publish_release(
        "v1.2.3", sha, notes, [], repo_root=tmp_path, runner=runner, output=lambda _: None
    )
    assert result == "created"
    # third call is idempotent: no extra create
    result2 = release_tools.publish_release(
        "v1.2.3", sha, notes, [], repo_root=tmp_path, runner=runner, output=lambda _: None
    )
    assert result2 == "already_exists"
    assert state["creates"] == 2


def test_publish_missing_notes_fails(tmp_path: Path) -> None:
    sha = "c" * 40

    def runner(cmd):
        if cmd[0] == "git":
            return _proc(cmd, code=0, stdout=sha + "\n")
        raise AssertionError("must not call gh when notes are missing")

    with pytest.raises(ReleaseToolError, match="missing or empty"):
        release_tools.publish_release(
            "v1.2.3", sha, tmp_path / "missing.md", [], repo_root=tmp_path, runner=runner
        )


def test_cli_commands(tmp_path: Path, monkeypatch, capsys) -> None:
    _write(tmp_path / "docs/releases/v9.9.9/RELEASE_NOTES.md", "# notes\n")
    monkeypatch.chdir(tmp_path)
    assert release_tools._cli(["require-notes", "v9.9.9"]) == 0
    assert capsys.readouterr().out.strip() == "docs/releases/v9.9.9/RELEASE_NOTES.md"
    assert release_tools._cli(["require-notes", "bad/version"]) == 1
    assert "release gate failed" in capsys.readouterr().err
    assert release_tools._cli([]) == 2
    assert release_tools._cli(["unknown"]) == 2


def test_workflow_uses_resolver_script_and_keeps_historical_release_untouched() -> None:
    workflow = (REPO_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "scripts/release_tools.py require-notes" in workflow
    assert "scripts/release_tools.py verify-annotated-tag" in workflow
    assert "scripts/release_tools.py verify-tag-version" in workflow
    assert "scripts/release_tools.py publish" in workflow
    # old hardcoded single path gate must be gone
    assert "NOTES=\"docs/RELEASE_NOTES_${GITHUB_REF_NAME}.md\"" not in workflow
    # release job still depends on upstream gates (no partial success marking)
    assert "needs: [version-gate, images, evidence]" in workflow
