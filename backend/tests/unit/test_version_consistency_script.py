"""Unit tests for the release version consistency gate (BLOCK-01).

The tests run the real shell script against isolated temporary repositories;
they never modify the project's VERSION, manifests or lockfile.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
CHECK_SCRIPT = REPO_ROOT / "scripts" / "check_version_consistency.sh"


def _make_repo(
    root: Path,
    product_version: str = "0.11.1",
    *,
    package_version: str | None = "0.11.1",
    lock_version: str | None = "0.11.1",
    root_version: str | None = "0.11.1",
    with_package: bool = True,
    with_lock: bool = True,
    corrupt_package: bool = False,
    corrupt_lock: bool = False,
    with_root_entry: bool = True,
) -> None:
    (root / "backend").mkdir(parents=True, exist_ok=True)
    (root / "frontend").mkdir(parents=True, exist_ok=True)
    (root / "scripts").mkdir(parents=True, exist_ok=True)
    shutil.copy2(CHECK_SCRIPT, root / "scripts" / CHECK_SCRIPT.name)
    (root / "VERSION").write_text(f"{product_version}\n", encoding="utf-8")
    (root / "backend" / "pyproject.toml").write_text(
        f'[project]\nname = "demo"\nversion = "{product_version}"\n', encoding="utf-8"
    )
    if with_package:
        package: dict[str, object] = {"name": "demo-frontend"}
        if package_version is not None:
            package["version"] = package_version
        package_text = "{ this is not json" if corrupt_package else json.dumps(package, indent=2)
        (root / "frontend" / "package.json").write_text(package_text, encoding="utf-8")
    if with_lock:
        lock: dict[str, object] = {"name": "demo-frontend", "lockfileVersion": 3}
        if lock_version is not None:
            lock["version"] = lock_version
        packages: dict[str, object] = {}
        if with_root_entry:
            entry: dict[str, object] = {"name": "demo-frontend"}
            if root_version is not None:
                entry["version"] = root_version
            packages[""] = entry
        lock["packages"] = packages
        lock_text = "{ this is not json" if corrupt_lock else json.dumps(lock, indent=2)
        (root / "frontend" / "package-lock.json").write_text(lock_text, encoding="utf-8")


def _run(root: Path, *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(root / "scripts" / CHECK_SCRIPT.name)],
        cwd=cwd or root,
        capture_output=True,
        text=True,
        check=False,
    )


def test_frontend_versions_all_match(tmp_path: Path) -> None:
    _make_repo(tmp_path)
    result = _run(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (
        "[PASS] frontend version consistency check" not in result.stdout
    )  # script uses lowercase prefix
    assert "PASS: frontend version consistency check" in result.stdout
    assert "version consistency: PASS (0.11.1)" in result.stdout


def test_invoked_from_subdirectory(tmp_path: Path) -> None:
    _make_repo(tmp_path)
    result = _run(tmp_path, cwd=tmp_path / "frontend")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "version consistency: PASS (0.11.1)" in result.stdout


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lock_version": "0.10.0"},
        {"root_version": "0.10.0"},
        {"lock_version": "0.11.1", "root_version": "0.10.0"},
        {"with_package": False},
        {"with_lock": False},
        {"corrupt_package": True},
        {"corrupt_lock": True},
        {"package_version": None},
        {"lock_version": None},
        {"with_root_entry": False},
        {"root_version": None},
    ],
    ids=[
        "lock-top-mismatch",
        "lock-root-mismatch",
        "lock-top-equals-package-root-differs",
        "package-missing",
        "lock-missing",
        "package-corrupt",
        "lock-corrupt",
        "package-version-missing",
        "lock-version-missing",
        "lock-root-missing",
        "lock-root-version-missing",
    ],
)
def test_invalid_frontend_version_state_fails(tmp_path: Path, kwargs: dict[str, object]) -> None:
    _make_repo(tmp_path, **kwargs)  # type: ignore[arg-type]
    result = _run(tmp_path)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "version consistency: FAIL" in result.stderr


@pytest.mark.parametrize("version", ["0.10.0", "0.11.0", "0.11.1"])
def test_other_valid_version_strings_pass(tmp_path: Path, version: str) -> None:
    _make_repo(
        tmp_path,
        product_version=version,
        package_version=version,
        lock_version=version,
        root_version=version,
    )
    result = _run(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"version consistency: PASS ({version})" in result.stdout


def test_real_repository_files_are_unchanged_by_the_gate(tmp_path: Path) -> None:
    real_files = {
        "VERSION": (REPO_ROOT / "VERSION").read_bytes(),
        "package.json": (REPO_ROOT / "frontend" / "package.json").read_bytes(),
        "package-lock.json": (REPO_ROOT / "frontend" / "package-lock.json").read_bytes(),
        "check_script": CHECK_SCRIPT.read_bytes(),
    }
    _make_repo(tmp_path)
    _run(tmp_path)
    for name, content in real_files.items():
        path = {
            "VERSION": REPO_ROOT / "VERSION",
            "package.json": REPO_ROOT / "frontend" / "package.json",
            "package-lock.json": REPO_ROOT / "frontend" / "package-lock.json",
            "check_script": CHECK_SCRIPT,
        }[name]
        assert path.read_bytes() == content, f"{name} was modified by the gate"


def test_script_is_portable_to_other_repositories(tmp_path: Path) -> None:
    """The gate resolves its repo root from the script location, not the caller cwd."""
    _make_repo(
        tmp_path,
        product_version="0.10.0",
        package_version="0.10.0",
        lock_version="0.10.0",
        root_version="0.10.0",
    )
    result = _run(tmp_path, cwd=tmp_path / "frontend")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "version consistency: PASS (0.10.0)" in result.stdout
