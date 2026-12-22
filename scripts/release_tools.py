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


USAGE = (
    "usage: release_tools.py <require-notes|verify-tag|verify-annotated-tag|"
    "verify-tag-version|version-validation|notes-validation|validate-check-evidence|"
    "vuln-gate|validate-sbom|verify-checksums|verify-assets|publish> ..."
)


def _cli(argv: Sequence[str]) -> int:
    if not argv or argv[0] in {"-h", "--help"}:
        print(USAGE)
        return 0 if argv else 2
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
        if command == "verify-annotated-tag":
            if len(args) != 2:
                print(
                    "usage: verify-annotated-tag <tag> <expected-sha>", file=sys.stderr
                )
                return 2
            print(json.dumps(verify_annotated_tag(args[0], args[1])))
            return 0
        if command == "verify-tag-version":
            if len(args) != 3:
                print(
                    "usage: verify-tag-version <tag> <expected-sha> <project-version>",
                    file=sys.stderr,
                )
                return 2
            print(json.dumps(verify_tag_with_version(args[0], args[1], args[2])))
            return 0
        if command == "vuln-gate":
            if len(args) != 1:
                print("usage: vuln-gate <trivy-json>", file=sys.stderr)
                return 2
            path = Path(args[0])
            if not path.is_file():
                raise ReleaseToolError(f"trivy report missing: {path}")
            try:
                report = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ReleaseToolError(f"invalid trivy report JSON: {exc}") from exc
            counts = parse_vuln_counts(report)
            print(json.dumps(counts, sort_keys=True))
            evaluate_vulnerability_gate(counts)
            return 0
        if command == "validate-sbom":
            if len(args) < 1 or len(args) > 4:
                print(
                    "usage: validate-sbom <spdx.json> [expected-digest] [expected-sha] [min-packages]",
                    file=sys.stderr,
                )
                return 2
            digest = args[1] if len(args) >= 2 and args[1] else None
            source_sha = args[2] if len(args) >= 3 and args[2] else None
            min_packages = int(args[3]) if len(args) >= 4 and args[3] else 1
            print(
                json.dumps(
                    validate_spdx_document(
                        args[0],
                        expected_digest=digest,
                        expected_source_sha=source_sha,
                        min_packages=min_packages,
                    )
                )
            )
            return 0
        if command == "verify-checksums":
            if len(args) != 1:
                print("usage: verify-checksums <checksums.sha256>", file=sys.stderr)
                return 2
            print(json.dumps({"checked": verify_sha256_manifest(args[0])}))
            return 0
        if command == "verify-assets":
            if len(args) < 2:
                print("usage: verify-assets <tag> <asset>...", file=sys.stderr)
                return 2
            print(json.dumps(verify_release_assets(args[0], args[1:])))
            return 0
        if command == "version-validation":
            if len(args) != 4:
                print(
                    "usage: version-validation <tag> <expected-sha> <repo-root> <output.json>",
                    file=sys.stderr,
                )
                return 2
            record = build_version_validation_record(args[0], args[1], args[2])
            out_path = Path(args[3])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(record, ensure_ascii=False))
            return 0 if record["status"] == "passed" else 1
        if command == "notes-validation":
            if len(args) != 5:
                print(
                    "usage: notes-validation <tag> <version> <expected-sha> <repo-root> <output.json>",
                    file=sys.stderr,
                )
                return 2
            record = build_release_notes_validation_record(args[0], args[1], args[2], args[3])
            out_path = Path(args[4])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(record, ensure_ascii=False))
            return 0 if record["status"] == "passed" else 1
        if command == "validate-check-evidence":
            if len(args) != 4:
                print(
                    "usage: validate-check-evidence <checks-dir> <commit-sha> <tag> <version>",
                    file=sys.stderr,
                )
                return 2
            print(
                json.dumps(
                    validate_check_evidence(
                        args[0],
                        expected_commit=args[1],
                        expected_tag=args[2],
                        expected_version=args[3],
                    )
                )
            )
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


# --- Supply-chain helpers (v0.11.1 release pipeline hardening) -----------------


def verify_annotated_tag(
    tag: str,
    expected_sha: str,
    repo_root: Path | str = ".",
    runner: CommandRunner | None = None,
) -> str:
    """Require ``tag`` to be an *annotated* tag pointing at ``expected_sha``.

    Unlike :func:`verify_tag`, a lightweight tag is rejected because it has no
    tag object (``git cat-file -t <tag>`` returns ``commit`` instead of
    ``tag``).  The peeled commit is still compared against ``expected_sha``;
    tags are never moved or rewritten here, and a lightweight tag is never
    upgraded automatically.  The optional ``expected_version`` check lives in
    :func:`verify_tag_with_version`.
    """
    validate_version(tag)
    run = runner or _default_runner
    kind = run(["git", "-C", str(repo_root), "cat-file", "-t", tag])
    if kind.returncode != 0:
        raise ReleaseToolError(
            f"tag {tag} does not exist or cannot be resolved: {kind.stderr.strip()}"
        )
    object_type = kind.stdout.strip()
    if object_type != "tag":
        raise ReleaseToolError(
            f"tag {tag} is a lightweight {object_type or 'unknown'} tag; "
            "an annotated tag (git tag -a) is required for releases"
        )
    return verify_tag(tag, expected_sha, repo_root=repo_root, runner=run)


def verify_tag_with_version(
    tag: str,
    expected_sha: str,
    version: str,
    repo_root: Path | str = ".",
    runner: CommandRunner | None = None,
) -> dict[str, str]:
    """Verify annotated tag, target commit and tag/VERSION agreement.

    Returns a small validation dict suitable for writing
    ``release-evidence/checks/tag-validation.json``.
    """
    validate_version(tag)
    if version.strip() != tag.lstrip("v"):
        raise ReleaseToolError(
            f"tag {tag} does not match project VERSION {version.strip()!r}"
        )
    peeled = verify_annotated_tag(tag, expected_sha, repo_root=repo_root, runner=runner)
    run = runner or _default_runner
    tag_obj = run(["git", "-C", str(repo_root), "rev-parse", tag])
    if tag_obj.returncode != 0 or not tag_obj.stdout.strip():
        raise ReleaseToolError(f"cannot resolve tag object sha for {tag}")
    return {
        "tag_name": tag,
        "tag_object_type": "tag",
        "tag_object_sha": tag_obj.stdout.strip(),
        "peeled_commit": peeled,
        "version": version.strip(),
    }


def parse_vuln_counts(trivy_report: dict[str, Any]) -> dict[str, int]:
    """Extract vulnerability counts from a ``trivy image -f json`` report."""
    counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0}
    results = trivy_report.get("Results") or []
    if not isinstance(results, list):
        raise ReleaseToolError("invalid trivy report: Results must be a list")
    for result in results:
        if not isinstance(result, dict):
            continue
        for vuln in result.get("Vulnerabilities") or []:
            if not isinstance(vuln, dict):
                continue
            severity = str(vuln.get("Severity") or "UNKNOWN").upper()
            counts[severity] = counts.get(severity, 0) + 1
    return counts


def evaluate_vulnerability_gate(
    counts: dict[str, int],
    *,
    allowed_critical: int = 0,
    allowed_high: int = 0,
    allowlist: Sequence[str] = (),
) -> None:
    """Blocking Critical/High gate.

    ``allowlist`` is an explicit, human-approved list of CVE ids managed by the
    release owner; the workflow never populates it automatically.  Medium/Low
    findings are recorded but do not block.
    """
    if allowlist:
        raise ReleaseToolError(
            "allowlist entries require an owner-approved exception record; "
            "unexpected allowlist configuration"
        )
    if counts.get("CRITICAL", 0) > allowed_critical or counts.get("HIGH", 0) > allowed_high:
        raise ReleaseToolError(
            "image vulnerability gate failed: "
            f"CRITICAL={counts.get('CRITICAL', 0)} (allowed {allowed_critical}), "
            f"HIGH={counts.get('HIGH', 0)} (allowed {allowed_high}); "
            "unfixed/unapproved Critical/High vulnerabilities block the release"
        )


def validate_spdx_document(
    path: Path | str,
    *,
    expected_digest: str | None = None,
    expected_source_sha: str | None = None,
    min_packages: int = 1,
) -> dict[str, Any]:
    """Validate an SPDX JSON SBOM structurally and return a summary.

    Checks document fields, unique SPDXID, package record shape, package count,
    and (for image SBOMs) digest / source-sha binding when expected values are
    supplied.  Raises :class:`ReleaseToolError` on any failure.
    """
    file_path = Path(path)
    if not file_path.is_file():
        raise ReleaseToolError(f"SBOM missing: {file_path}")
    try:
        doc = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReleaseToolError(f"SBOM is not valid JSON: {file_path}: {exc}") from exc
    if not isinstance(doc, dict):
        raise ReleaseToolError(f"SBOM root must be an object: {file_path}")
    for field in ("spdxVersion", "SPDXID", "name", "documentNamespace", "packages"):
        if field not in doc:
            raise ReleaseToolError(f"SBOM missing required SPDX field {field!r}: {file_path}")
    if not isinstance(doc["spdxVersion"], str) or not doc["spdxVersion"].startswith("SPDX-"):
        raise ReleaseToolError(f"SBOM has invalid spdxVersion: {file_path}")
    packages = doc["packages"]
    if not isinstance(packages, list):
        raise ReleaseToolError(f"SBOM packages must be a list: {file_path}")
    ids: set[str] = set()
    doc_id = doc.get("SPDXID")
    if isinstance(doc_id, str):
        ids.add(doc_id)
    valid_packages = 0
    for package in packages:
        if not isinstance(package, dict):
            raise ReleaseToolError(f"SBOM package entry must be an object: {file_path}")
        spdx_id = package.get("SPDXID")
        name = package.get("name")
        if not isinstance(spdx_id, str) or not spdx_id:
            raise ReleaseToolError(f"SBOM package missing SPDXID: {file_path}")
        if not isinstance(name, str) or not name:
            raise ReleaseToolError(f"SBOM package {spdx_id} missing name: {file_path}")
        if spdx_id in ids:
            raise ReleaseToolError(f"SBOM duplicate SPDXID {spdx_id!r}: {file_path}")
        ids.add(spdx_id)
        valid_packages += 1
    if valid_packages < min_packages:
        raise ReleaseToolError(
            f"SBOM has {valid_packages} packages, expected at least {min_packages}: {file_path}"
        )
    serialized = json.dumps(doc)
    if expected_digest and expected_digest not in serialized:
        raise ReleaseToolError(
            f"SBOM does not reference expected image digest {expected_digest}: {file_path}"
        )
    if expected_source_sha and expected_source_sha not in serialized:
        raise ReleaseToolError(
            f"SBOM does not reference expected source commit {expected_source_sha}: {file_path}"
        )
    return {
        "file": file_path.name,
        "spdx_version": doc["spdxVersion"],
        "document_spdxid": doc_id,
        "document_namespace": doc.get("documentNamespace"),
        "packages": valid_packages,
    }


def sha256_file(path: Path | str) -> str:
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256_manifest(manifest_path: Path | str, base_dir: Path | str | None = None) -> int:
    """Verify a ``sha256sum``-format manifest; return number of checked files."""
    manifest = Path(manifest_path)
    root = Path(base_dir) if base_dir is not None else manifest.parent
    if not manifest.is_file():
        raise ReleaseToolError(f"checksum manifest missing: {manifest}")
    checked = 0
    for raw_line in manifest.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise ReleaseToolError(f"malformed checksum line: {raw_line!r}")
        expected, rel = parts[0], parts[1].lstrip("*")
        target = root / rel
        if not target.is_file():
            raise ReleaseToolError(f"checksum references missing file: {rel}")
        actual = sha256_file(target)
        if actual != expected:
            raise ReleaseToolError(f"checksum mismatch for {rel}: {actual} != {expected}")
        checked += 1
    if checked == 0:
        raise ReleaseToolError("checksum manifest is empty")
    return checked


def build_release_manifest(
    *,
    release_version: str,
    tag_name: str,
    tag_validation: dict[str, str],
    source_commit: str,
    main_baseline: str,
    workflow_run_id: str,
    images: dict[str, dict[str, Any]],
    sbom_files: Sequence[str],
    scan_files: Sequence[str],
) -> dict[str, Any]:
    """Build the release evidence manifest (pure data, written by caller)."""
    validate_version(tag_name)
    if tag_validation.get("tag_object_type") != "tag":
        raise ReleaseToolError("release manifest requires an annotated tag validation record")
    if tag_validation.get("peeled_commit") != source_commit:
        raise ReleaseToolError("release manifest source commit does not match peeled tag commit")
    for key in ("api", "web"):
        image = images.get(key)
        if not isinstance(image, dict):
            raise ReleaseToolError(f"release manifest missing image {key}")
        digest = image.get("digest")
        if not isinstance(digest, str) or not digest.startswith("sha256:") or len(digest) < 20:
            raise ReleaseToolError(f"release manifest image {key} missing sha256 digest")
    return {
        "release_version": release_version,
        "tag_name": tag_name,
        "tag_object_type": tag_validation["tag_object_type"],
        "tag_object_sha": tag_validation["tag_object_sha"],
        "source_commit_sha": source_commit,
        "main_baseline": main_baseline,
        "workflow_run_id": workflow_run_id,
        "images": images,
        "sbom_files": list(sbom_files),
        "scan_files": list(scan_files),
    }


def verify_release_assets(
    tag: str,
    required_assets: Sequence[str],
    runner: CommandRunner | None = None,
    *,
    repo: str | None = None,
) -> dict[str, Any]:
    """Read back the published GitHub Release and verify expected assets.

    Confirms the release exists, is not a draft, is not a prerelease, targets
    ``tag`` and that every required asset is present with a positive size.
    """
    validate_version(tag)
    run = runner or _default_runner
    cmd = ["gh", "release", "view", tag, "--json",
           "tagName,isDraft,isPrerelease,url,assets,body"]
    if repo:
        cmd.extend(["--repo", repo])
    view = run(cmd)
    if view.returncode != 0:
        raise ReleaseToolError(f"cannot verify release {tag}: {view.stderr.strip()}")
    try:
        info = json.loads(view.stdout)
    except json.JSONDecodeError as exc:
        raise ReleaseToolError(f"cannot parse gh release view output: {exc}") from exc
    if info.get("isDraft"):
        raise ReleaseToolError(f"release {tag} is still a draft")
    if info.get("isPrerelease"):
        raise ReleaseToolError(f"release {tag} is marked prerelease")
    if info.get("tagName") != tag:
        raise ReleaseToolError(f"release tag mismatch: {info.get('tagName')!r} != {tag!r}")
    assets = {a.get("name"): a for a in info.get("assets") or [] if isinstance(a, dict)}
    missing = [name for name in required_assets if name not in assets]
    if missing:
        raise ReleaseToolError(f"release {tag} missing required assets: {missing}")
    empty = [name for name in required_assets if int(assets[name].get("size") or 0) <= 0]
    if empty:
        raise ReleaseToolError(f"release {tag} has empty required assets: {empty}")
    return {"tag": tag, "url": info.get("url"), "assets": sorted(assets)}


def parse_platforms(buildx_metadata: dict[str, Any]) -> list[str]:
    """Extract platforms from build-push-action buildx metadata output.

    ``docker/build-push-action`` writes a JSON file (``metadata`` field) that
    includes ``image.name`` (comma separated refs) and digest; platform info
    is taken from the optional ``platforms`` list we pass explicitly or from
    ``metadata["buildx.build.ref"]``-independent defaults.
    """
    platforms: list[str] = []
    if isinstance(buildx_metadata, dict):
        for p in buildx_metadata.get("platforms") or []:
            if isinstance(p, str) and p and p not in platforms:
                platforms.append(p)
        metadata = buildx_metadata.get("metadata")
        if isinstance(metadata, dict):
            for p in metadata.get("platforms") or []:
                if isinstance(p, str) and p and p not in platforms:
                    platforms.append(p)
    return platforms if platforms else ["linux/amd64"]


def build_image_manifest(
    *,
    release_version: str,
    source_commit: str,
    images: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Validate and shape the ``image-manifest.json`` content."""
    validate_version(f"v{release_version}")
    for key in ("api", "web"):
        image = images.get(key)
        if not isinstance(image, dict):
            raise ReleaseToolError(f"image manifest missing {key} image entry")
        for field in ("repository", "version_tag", "commit_tag", "digest", "platforms"):
            if not image.get(field):
                raise ReleaseToolError(f"image manifest {key} missing {field}")
        if not str(image["digest"]).startswith("sha256:"):
            raise ReleaseToolError(f"image manifest {key} digest must be sha256:<hex>")
        if image["commit_tag"] != f"sha-{source_commit}":
            raise ReleaseToolError(
                f"image manifest {key} commit tag {image['commit_tag']} does not match source commit"
            )
    return {"release_version": release_version, "source_commit": source_commit, "images": images}


def write_evidence_bundle(
    evidence_dir: Path | str,
    archive_path: Path | str | None = None,
) -> Path:
    """Create ``checksums.sha256`` for all files under ``evidence_dir`` (sorted).

    Returns the checksum manifest path.  If ``archive_path`` is provided the
    directory is archived (tar.gz, deterministic order) and its sha256 is also
    written next to it as ``<archive>.sha256``.
    """
    import tarfile

    root = Path(evidence_dir)
    if not root.is_dir():
        raise ReleaseToolError(f"evidence directory missing: {root}")
    files = sorted(
        p for p in root.rglob("*") if p.is_file() and p.name != "checksums.sha256"
    )
    if not files:
        raise ReleaseToolError(f"evidence directory is empty: {root}")
    lines = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        lines.append(f"{sha256_file(path)}  {rel}")
    manifest = root / "checksums.sha256"
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if archive_path is not None:
        archive = Path(archive_path)
        archive.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive, "w:gz") as tar:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    arcname = Path(root.name) / path.relative_to(root)
                    info = tar.gettarinfo(str(path), arcname=str(arcname))
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mtime = 0
                    with open(path, "rb") as fh:
                        tar.addfile(info, fh)
        (archive.parent / (archive.name + ".sha256")).write_text(
            f"{sha256_file(archive)}  {archive.name}\n", encoding="utf-8"
        )
    return manifest


def _utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_version_validation_record(
    tag: str,
    expected_sha: str,
    repo_root: Path | str = ".",
    runner: CommandRunner | None = None,
    *,
    validated_at: str | None = None,
) -> dict[str, Any]:
    """Run the version/tag gates and return a structured evidence record.

    Reuses ``validate_version``, ``verify_tag`` and the project
    ``scripts/check_version_consistency.sh`` script; failures are captured as
    failed checks with an error message and ``status="failed"`` instead of
    raising, so the caller can persist a diagnosable JSON record and then exit
    non-zero.
    """
    root = Path(repo_root)
    run = runner or _default_runner
    version_path = root / "VERSION"
    version = ""
    try:
        version = version_path.read_text(encoding="utf-8").strip()
    except OSError:
        version = ""
    checks: list[dict[str, str]] = []
    errors: list[str] = []

    def record(name: str, fn: Any) -> None:
        try:
            details = fn()
            if not isinstance(details, str):
                details = str(details)
            checks.append({"name": name, "status": "passed", "details": details})
        except ReleaseToolError as exc:
            checks.append({"name": name, "status": "failed", "details": str(exc)})
            errors.append(f"{name}: {exc}")
        except Exception as exc:  # noqa: BLE001 - never hide unexpected failures
            checks.append({"name": name, "status": "failed", "details": str(exc)})
            errors.append(f"{name}: {exc}")

    record("tag_format", lambda: (validate_version(tag), f"tag {tag} matches vMAJOR.MINOR.PATCH")[1])

    def _annotated() -> str:
        proc = run(["git", "-C", str(root), "cat-file", "-t", tag])
        if proc.returncode != 0:
            raise ReleaseToolError(f"tag {tag} does not exist or cannot be resolved: {proc.stderr.strip()}")
        kind = proc.stdout.strip()
        if kind != "tag":
            raise ReleaseToolError(f"tag {tag} is a lightweight {kind or 'unknown'} tag; annotated tag required")
        return f"tag object type is tag ({tag})"

    record("annotated_tag", _annotated)

    def _tag_version() -> str:
        if not version:
            raise ReleaseToolError("VERSION file missing or empty")
        if version != tag.lstrip("v"):
            raise ReleaseToolError(f"tag {tag} does not match project VERSION {version!r}")
        return f"tag version {tag.lstrip('v')} == VERSION {version}"

    record("tag_version_match", _tag_version)
    record("tag_commit_match", lambda: (verify_tag(tag, expected_sha, repo_root=root, runner=run), f"tag {tag} peels to {expected_sha}")[1])

    def _version_files() -> str:
        script = root / "scripts" / "check_version_consistency.sh"
        if not script.is_file():
            raise ReleaseToolError(f"version consistency script missing: {script}")
        proc = subprocess.run(
            ["bash", str(script), "--tag", tag],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip() or "version consistency failed"
            raise ReleaseToolError(f"check_version_consistency.sh exited {proc.returncode}: {detail}")
        lines = [line for line in proc.stdout.splitlines() if line.strip()]
        return lines[-1] if lines else "version consistency PASS"

    record("version_file_consistency", _version_files)

    tag_object_sha = ""
    peeled_commit = ""
    try:
        obj = run(["git", "-C", str(root), "rev-parse", tag])
        if obj.returncode == 0:
            tag_object_sha = obj.stdout.strip()
    except Exception:  # noqa: BLE001 - best-effort metadata for failed records
        tag_object_sha = ""
    try:
        peeled = run(["git", "-C", str(root), "rev-parse", f"{tag}^{{commit}}"])
        if peeled.returncode == 0:
            peeled_commit = peeled.stdout.strip()
    except Exception:  # noqa: BLE001
        peeled_commit = ""
    status = "passed" if all(c["status"] == "passed" for c in checks) and not errors else "failed"
    return {
        "schema_version": "1.0",
        "check_type": "version_validation",
        "status": status,
        "validated_at": validated_at or _utc_now(),
        "source": {
            "commit_sha": expected_sha,
            "version": version,
            "tag": tag,
            "tag_object_sha": tag_object_sha,
            "peeled_commit": peeled_commit,
        },
        "checks": checks,
        "errors": errors,
    }


def build_release_notes_validation_record(
    tag: str,
    version: str,
    expected_sha: str,
    repo_root: Path | str = ".",
    *,
    validated_at: str | None = None,
) -> dict[str, Any]:
    """Validate release notes using ``resolve_release_notes`` and record evidence.

    ``content_length`` is the UTF-8 byte length of the validated notes file.
    """
    root = Path(repo_root)
    checks: list[dict[str, str]] = []
    errors: list[str] = []
    notes_path: Path | None = None
    text: str | None = None

    def record(name: str, fn: Any) -> None:
        try:
            details = fn()
            if not isinstance(details, str):
                details = str(details)
            checks.append({"name": name, "status": "passed", "details": details})
        except ReleaseToolError as exc:
            checks.append({"name": name, "status": "failed", "details": str(exc)})
            errors.append(f"{name}: {exc}")
        except Exception as exc:  # noqa: BLE001
            checks.append({"name": name, "status": "failed", "details": str(exc)})
            errors.append(f"{name}: {exc}")

    def _present() -> str:
        nonlocal notes_path, text
        primary, fallback = notes_candidates(tag, root)
        if primary.is_file():
            notes_path = primary
        elif fallback.is_file():
            notes_path = fallback
        else:
            raise ReleaseToolError(
                f"release notes missing: expected {primary.relative_to(root)} or {fallback.relative_to(root)}"
            )
        text = notes_path.read_text(encoding="utf-8")
        return str(notes_path.relative_to(root))

    record("release_notes_present", _present)

    def _not_empty() -> str:
        if notes_path is None or text is None:
            raise ReleaseToolError("release notes unavailable")
        if not text.strip():
            raise ReleaseToolError("release notes file is empty")
        return f"{len(text.encode('utf-8'))} bytes"

    record("release_notes_not_empty", _not_empty)

    def _version_match() -> str:
        if text is None:
            raise ReleaseToolError("release notes unavailable")
        if version not in text and tag not in text:
            raise ReleaseToolError(f"release notes do not mention version {version} or tag {tag}")
        return f"release notes mention {version}/{tag}"

    record("release_notes_version_match", _version_match)

    def _content_valid() -> str:
        resolved = resolve_release_notes(tag, root)
        return f"resolve_release_notes selected {resolved.relative_to(root)}"

    record("release_notes_content_valid", _content_valid)

    status = "passed" if all(c["status"] == "passed" for c in checks) and not errors else "failed"
    if notes_path is not None and text is not None:
        content_sha = sha256_file(notes_path)
        content_length = len(text.encode("utf-8"))
        source_path = notes_path.relative_to(root).as_posix()
    else:
        content_sha = ""
        content_length = 0
        source_path = ""
    return {
        "schema_version": "1.0",
        "check_type": "release_notes_validation",
        "status": status,
        "validated_at": validated_at or _utc_now(),
        "source": {
            "commit_sha": expected_sha,
            "version": version,
            "tag": tag,
        },
        "notes": {
            "source": source_path,
            "content_sha256": content_sha,
            "content_length": content_length,
        },
        "checks": checks,
        "errors": errors,
    }


def validate_check_evidence(
    checks_dir: Path | str,
    *,
    expected_commit: str,
    expected_tag: str,
    expected_version: str,
) -> dict[str, Any]:
    """Validate the structured check evidence JSON files before publishing.

    Requires ``version-validation.json`` and ``release-notes-validation.json``
    to exist, parse as JSON, have the expected schema/check_type, passed status,
    all required check names passed, and matching source commit/tag/version.
    """
    directory = Path(checks_dir)
    required = {
        "version-validation.json": {
            "schema_version": "1.0",
            "check_type": "version_validation",
            "required_checks": {
                "tag_format",
                "annotated_tag",
                "tag_version_match",
                "tag_commit_match",
                "version_file_consistency",
            },
        },
        "release-notes-validation.json": {
            "schema_version": "1.0",
            "check_type": "release_notes_validation",
            "required_checks": {
                "release_notes_present",
                "release_notes_not_empty",
                "release_notes_version_match",
                "release_notes_content_valid",
            },
        },
    }
    results: dict[str, Any] = {}
    for filename, spec in required.items():
        path = directory / filename
        if not path.is_file():
            raise ReleaseToolError(f"check evidence missing: {filename}")
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ReleaseToolError(f"check evidence invalid JSON {filename}: {exc}") from exc
        if not isinstance(doc, dict):
            raise ReleaseToolError(f"check evidence root must be an object: {filename}")
        for field, expected in (("schema_version", spec["schema_version"]), ("check_type", spec["check_type"])):
            if doc.get(field) != expected:
                raise ReleaseToolError(f"{filename}: {field} must be {expected!r}")
        if doc.get("status") != "passed":
            raise ReleaseToolError(f"{filename}: status is {doc.get('status')!r}, expected 'passed'")
        source = doc.get("source")
        if not isinstance(source, dict):
            raise ReleaseToolError(f"{filename}: missing source block")
        if source.get("commit_sha") != expected_commit:
            raise ReleaseToolError(f"{filename}: source.commit_sha mismatch")
        if source.get("tag") != expected_tag:
            raise ReleaseToolError(f"{filename}: source.tag mismatch")
        if source.get("version") != expected_version:
            raise ReleaseToolError(f"{filename}: source.version mismatch")
        checks = doc.get("checks")
        if not isinstance(checks, list) or not checks:
            raise ReleaseToolError(f"{filename}: checks list missing")
        passed_names = {
            c.get("name") for c in checks if isinstance(c, dict) and c.get("status") == "passed"
        }
        missing = sorted(spec["required_checks"] - passed_names)
        if missing:
            raise ReleaseToolError(f"{filename}: missing/failed checks: {missing}")
        if doc.get("errors"):
            raise ReleaseToolError(f"{filename}: errors present: {doc['errors']}")
        results[filename] = {"checks": len(checks), "sha256": sha256_file(path)}
    return results
