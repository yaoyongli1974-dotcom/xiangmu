#!/usr/bin/env python3
"""Verify v0.11.1 candidate container provenance evidence.

This script validates the corrected container supply-chain evidence produced
for XIANGMU-V0.11.1-PR47-PROVENANCE-CORRECTION-01. It is intentionally
offline and deterministic: it never executes commands from manifests and never
downloads remote content.

Exit codes:
  0  all mandatory validations passed
  1  validation failure (inconsistent data, bad hash, bad SPDX, ...)
  2  input/configuration/argument error
  3  strict mode rejected evidence containing UNVERIFIABLE/FAILED key items
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAX_JSON_BYTES = 50 * 1024 * 1024  # protect against absurdly large inputs
PROVENANCE_REPO_PATH = "docs/releases/v0.11.1/security/provenance-correction-01"
REQUIRED_LIST_REL = "evidence/REQUIRED_EVIDENCE_FILES.md"
PROOF_LEVELS = (
    "UNVERIFIABLE",
    "FIELD_CONSISTENT",
    "SOURCE_ATTRIBUTION_VERIFIED",
    "CRYPTOGRAPHICALLY_VERIFIED",
)
PROOF_RANK = {name: idx for idx, name in enumerate(PROOF_LEVELS)}

SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
UTC_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
PLACEHOLDER_TOKENS = {"tbd", "placeholder", "0000-00-00t00:00:00z", "none", "unknown"}

SECRET_PATTERNS = [
    re.compile(r"ghp_[A-Za-z0-9]{30,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]

MANIFEST_NAMES = (
    "image-manifest.json",
    "sbom-manifest.json",
    "release-manifest.json",
    "provenance-manifest.json",
)


class InputError(Exception):
    """Invalid input or configuration (exit code 2)."""


@dataclass
class Result:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unverifiable: list[str] = field(default_factory=list)
    checked: int = 0
    strict: bool = False
    source_attribution: dict[str, Any] = field(default_factory=dict)
    cryptographic_attestation: dict[str, Any] = field(default_factory=dict)
    required_files: list[str] = field(default_factory=list)
    required_worktree_count: int = 0
    required_git_tree_count: int = 0
    required_archive_count: int = 0
    git_tree_verified: bool = False
    git_object_verified: bool = False

    def fail(self, message: str) -> None:
        self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def mark_unverifiable(self, message: str) -> None:
        self.unverifiable.append(message)

    def ok(self) -> bool:
        return not self.errors


# ---------------------------------------------------------------------------
# Low-level helpers


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def git_blob_sha(path: Path) -> str:
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def safe_resolve(base: Path, rel: Any, result: Result, *, label: str) -> Path | None:
    """Resolve a relative path staying strictly inside base (no traversal/symlink)."""
    if not isinstance(rel, str) or not rel:
        result.fail(f"{label}: path must be a non-empty string")
        return None
    if rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
        result.fail(f"{label}: absolute path not allowed: {rel}")
        return None
    norm = Path(rel)
    if any(part == ".." for part in norm.parts):
        result.fail(f"{label}: path traversal not allowed: {rel}")
        return None
    candidate = base / norm
    # Reject symlinks at any component between base and candidate.
    cur = base
    for part in norm.parts:
        cur = cur / part
        if cur.is_symlink():
            result.fail(f"{label}: symlink not allowed in evidence path: {rel}")
            return None
    try:
        resolved = candidate.resolve(strict=False)
        base_resolved = base.resolve()
        resolved.relative_to(base_resolved)
    except Exception:
        result.fail(f"{label}: path escapes evidence directory: {rel}")
        return None
    if not candidate.exists() or not candidate.is_file():
        result.fail(f"{label}: referenced file missing: {rel}")
        return None
    return candidate


def load_json(base: Path, rel: Any, result: Result, *, label: str) -> Any | None:
    path = safe_resolve(base, rel, result, label=label)
    if path is None:
        return None
    if path.stat().st_size > MAX_JSON_BYTES:
        result.fail(f"{label}: JSON file too large (> {MAX_JSON_BYTES} bytes): {rel}")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - report exact parse failure
        result.fail(f"{label}: invalid JSON in {rel}: {exc}")
        return None


def valid_utc_timestamp(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    if value.strip().lower() in PLACEHOLDER_TOKENS:
        return False
    if not UTC_TS_RE.match(value):
        return False
    try:
        _dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def is_digest(value: Any) -> bool:
    return isinstance(value, str) and bool(SHA256_RE.match(value))


def is_git_sha(value: Any) -> bool:
    return isinstance(value, str) and bool(GIT_SHA_RE.match(value))


def require(cond: bool, result: Result, message: str) -> bool:
    if not cond:
        result.fail(message)
    return cond


def _normalize_repo_url(url: str) -> str:
    value = url.strip().rstrip("/")
    if value.startswith("git@") and ":" in value:
        host, path = value[4:].split(":", 1)
        value = f"https://{host}/{path}"
    elif value.startswith("ssh://git@"):
        value = "https://" + value[len("ssh://git@") :]
    return value.removesuffix(".git").lower()


@dataclass
class RequiredEvidence:
    path: str
    purpose: str
    source: str
    in_git: bool
    in_checksums: bool
    in_archive: bool
    manifest_ref: str


class GitObjectDB:
    """Read-only access to a local Git object database (never fetches or executes manifest data)."""

    def __init__(self, path: Path) -> None:
        candidate = path.expanduser()
        if candidate.is_file():
            try:
                first = candidate.read_text(encoding="utf-8").splitlines()[0]
            except Exception as exc:
                raise InputError(f"invalid git-dir file {candidate}: {exc}") from exc
            if not first.startswith("gitdir:"):
                raise InputError(f"invalid git-dir file (missing gitdir): {candidate}")
            candidate = (candidate.parent / first.split(":", 1)[1].strip()).resolve()
        if not candidate.is_dir():
            raise InputError(f"git object database directory not found: {candidate}")
        self.path = candidate
        if not self._run_ok(["rev-parse", "--git-dir"]):
            raise InputError(f"not a readable Git object database: {candidate}")

    def _run(self, args: list[str], *, binary: bool = False) -> subprocess.CompletedProcess[Any]:
        cmd = ["git", "--git-dir", str(self.path), *args]
        try:
            return subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                timeout=15,
                text=not binary,
                encoding=None if binary else "utf-8",
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise InputError(f"cannot execute git for {self.path}: {exc}") from exc

    def _run_ok(self, args: list[str]) -> bool:
        return self._run(args).returncode == 0

    def object_type(self, sha: str | None) -> str | None:
        if not isinstance(sha, str) or not is_git_sha(sha):
            return None
        proc = self._run(["cat-file", "-t", sha])
        if proc.returncode != 0:
            return None
        return (proc.stdout or "").strip() or None

    def commit_info(self, commit: str | None) -> tuple[str, list[str], list[str]] | None:
        if not isinstance(commit, str) or self.object_type(commit) != "commit":
            return None
        proc = self._run(["cat-file", "-p", commit])
        if proc.returncode != 0:
            return None
        tree = ""
        parents: list[str] = []
        author: list[str] = []
        for line in (proc.stdout or "").splitlines():
            if line.startswith("tree "):
                tree = line.split(" ", 1)[1].strip()
            elif line.startswith("parent "):
                parents.append(line.split(" ", 1)[1].strip())
            elif line.startswith("author "):
                author.append(line)
            elif line == "":
                break
        if not is_git_sha(tree):
            return None
        return tree, parents, author

    def tree_blob(self, commit: str | None, path: str) -> tuple[str, str] | None:
        if (
            not isinstance(commit, str)
            or not is_git_sha(commit)
            or not path
            or path.startswith("/")
            or any(p == ".." for p in Path(path).parts)
        ):
            return None
        proc = self._run(["ls-tree", "-z", commit, "--", path], binary=True)
        if proc.returncode != 0:
            return None
        entries = [e for e in (proc.stdout or b"").split(b"\0") if e]
        if len(entries) != 1:
            return None
        try:
            meta, raw_path = entries[0].split(b"\t", 1)
            mode_b, type_b, sha_b = meta.split(b" ", 2)
            if type_b.decode("ascii") != "blob" or raw_path.decode("utf-8") != path:
                return None
            return mode_b.decode("ascii"), sha_b.decode("ascii")
        except Exception:  # noqa: BLE001
            return None

    def tree_files(self, commit: str, prefix: str) -> dict[str, tuple[str, str]] | None:
        proc = self._run(["ls-tree", "-r", "-z", commit, "--", prefix], binary=True)
        if proc.returncode != 0:
            return None
        result: dict[str, tuple[str, str]] = {}
        prefix_clean = prefix.rstrip("/") + "/"
        for raw in (proc.stdout or b"").split(b"\0"):
            if not raw:
                continue
            try:
                meta, raw_path = raw.split(b"\t", 1)
                mode_b, type_b, sha_b = meta.split(b" ", 2)
                mode = mode_b.decode("ascii")
                type_name = type_b.decode("ascii")
                sha = sha_b.decode("ascii")
                path = raw_path.decode("utf-8")
            except Exception:  # noqa: BLE001
                return None
            if not path.startswith(prefix_clean):
                continue
            rel = path[len(prefix_clean) :]
            if type_name != "blob":
                result[rel] = (mode, "non-blob:" + sha)
            else:
                result[rel] = (mode, sha)
        return result

    def blob_content(self, sha: str) -> bytes | None:
        if not is_git_sha(sha):
            return None
        proc = self._run(["cat-file", "-p", sha], binary=True)
        if proc.returncode != 0:
            return None
        return proc.stdout or b""

    def remote_urls(self) -> list[str]:
        proc = self._run(["config", "--get-regexp", r"^remote\..*\.url$"])
        if proc.returncode not in (0, 1):
            return []
        urls: list[str] = []
        for line in (proc.stdout or "").splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2:
                urls.append(parts[1].strip())
        return urls

    def is_ancestor(self, ancestor: str | None, descendant: str | None) -> bool:
        if not (
            isinstance(ancestor, str)
            and isinstance(descendant, str)
            and is_git_sha(ancestor)
            and is_git_sha(descendant)
        ):
            return False
        return self._run(["merge-base", "--is-ancestor", ancestor, descendant]).returncode == 0


def parse_required_evidence(base: Path, result: Result) -> list[RequiredEvidence]:
    list_path = base / REQUIRED_LIST_REL
    if not list_path.is_file():
        result.fail(f"required evidence list missing: {REQUIRED_LIST_REL}")
        return []
    try:
        text = list_path.read_text(encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        result.fail(f"required evidence list unreadable: {exc}")
        return []
    row_re = re.compile(
        r"^\|\s*`([^`]+)`\s*\|\s*([^|]*)\|\s*([^|]*)\|\s*(yes|no)\s*\|\s*(yes|no)\s*\|\s*(yes|no)\s*\|\s*([^|]*)\|\s*$"
    )
    entries: list[RequiredEvidence] = []
    seen: set[str] = set()
    for lineno, raw in enumerate(text.splitlines(), start=1):
        m = row_re.match(raw.strip())
        if not m:
            continue
        path = m.group(1).strip()
        if path in seen:
            result.fail(f"required evidence list: duplicate path: {path}")
            continue
        seen.add(path)
        if not path or path.startswith("/") or re.match(r"^[A-Za-z]:", path):
            result.fail(f"required evidence list line {lineno}: absolute path not allowed: {path}")
            continue
        if any(part == ".." for part in Path(path).parts):
            result.fail(f"required evidence list line {lineno}: path traversal not allowed: {path}")
            continue
        entries.append(
            RequiredEvidence(
                path=path,
                purpose=m.group(2).strip(),
                source=m.group(3).strip(),
                in_git=m.group(4) == "yes",
                in_checksums=m.group(5) == "yes",
                in_archive=m.group(6) == "yes",
                manifest_ref=m.group(7).strip(),
            )
        )
    if not entries:
        result.fail("required evidence list: no required evidence rows found")
    return entries


# ---------------------------------------------------------------------------
# Individual verification stages


def check_manifests(base: Path, result: Result) -> dict[str, Any] | None:
    manifests: dict[str, Any] = {}
    for name in MANIFEST_NAMES:
        rel = f"manifests/{name}"
        data = load_json(base, rel, result, label=f"manifest {name}")
        if data is None:
            continue
        if not isinstance(data, dict):
            result.fail(f"manifest {name}: top-level must be a JSON object")
            continue
        require(
            data.get("schema_version") == "1.0",
            result,
            f"manifest {name}: schema_version must be '1.0'",
        )
        require(
            valid_utc_timestamp(data.get("generated_at")),
            result,
            f"manifest {name}: generated_at must be a real UTC timestamp (YYYY-MM-DDTHH:MM:SSZ)",
        )
        manifests[name] = data
        result.checked += 1

    if len(manifests) != 4:
        return None

    image = manifests["image-manifest.json"]
    release = manifests["release-manifest.json"]
    provenance = manifests["provenance-manifest.json"]

    images = image.get("images") or {}
    prov_images = {i.get("id"): i for i in (provenance.get("images") or []) if isinstance(i, dict)}
    require(
        set(images) == {"api", "web"},
        result,
        "image-manifest: images must define exactly api and web",
    )
    require(
        set(prov_images) == {"api", "web"},
        result,
        "provenance-manifest: images must define exactly api and web",
    )

    primary_digests: dict[str, str] = {}
    for kind in ("api", "web"):
        item = images.get(kind)
        if not isinstance(item, dict):
            result.fail(f"image-manifest: missing image '{kind}'")
            continue
        for field_name in ("digest", "index_digest", "platform_manifest_digest", "config_digest"):
            require(
                is_digest(item.get(field_name)),
                result,
                f"image-manifest[{kind}].{field_name}: invalid sha256 digest",
            )
        primary_digests[kind] = str(item.get("digest"))
        require(
            item.get("platform") == "linux/amd64",
            result,
            f"image-manifest[{kind}]: platform must be linux/amd64",
        )

        # File references exist and are safe.
        for key in ("image_inspect_file", "descriptor_file"):
            if isinstance(item.get(key), str):
                safe_resolve(base, item[key], result, label=f"image-manifest[{kind}].{key}")

        descriptor_rel = item.get("descriptor_file")
        if isinstance(descriptor_rel, str):
            descriptor = load_json(
                base, descriptor_rel, result, label=f"image-manifest[{kind}].descriptor_file"
            )
            if isinstance(descriptor, dict):
                require(
                    descriptor.get("index_digest") == item.get("index_digest"),
                    result,
                    f"image-manifest[{kind}]: descriptor index_digest mismatch",
                )
                require(
                    descriptor.get("image_manifest_digest")
                    == item.get("platform_manifest_digest"),
                    result,
                    f"image-manifest[{kind}]: descriptor image_manifest_digest "
                    "must match platform_manifest_digest",
                )
                plat = descriptor.get("platform") or {}
                require(
                    plat.get("os") == "linux" and plat.get("architecture") == "amd64",
                    result,
                    f"image-manifest[{kind}]: descriptor platform must be linux/amd64",
                )

        sa = item.get("source_attribution") or {}
        declared_sa = sa.get("status")
        require(
            declared_sa in {"SOURCE_ATTRIBUTION_VERIFIED", "FIELD_CONSISTENT", "UNVERIFIABLE"},
            result,
            f"image-manifest[{kind}]: source_attribution.status must be a proof level "
            "(not ambiguous VERIFIED)",
        )
        require(
            sa.get("source_attribution_status") == declared_sa,
            result,
            f"image-manifest[{kind}]: source_attribution_status must equal status",
        )
        require(
            sa.get("verification_status") != "VERIFIED",
            result,
            f"image-manifest[{kind}]: ambiguous legacy status VERIFIED is not allowed",
        )
        require(
            is_git_sha(sa.get("build_context_tree")),
            result,
            f"image-manifest[{kind}]: build_context_tree must be a 40-char git tree SHA",
        )
        require(
            is_git_sha(sa.get("source_commit")),
            result,
            f"image-manifest[{kind}]: source_commit must be a 40-char git SHA",
        )
        require(
            is_git_sha(sa.get("main_baseline")),
            result,
            f"image-manifest[{kind}]: main_baseline must be a 40-char git SHA",
        )
        require(
            sa.get("source_commit") != sa.get("main_baseline"),
            result,
            f"image-manifest[{kind}]: source_commit must not be conflated with main_baseline",
        )
        require(
            sa.get("build_context_clean") is True,
            result,
            f"image-manifest[{kind}]: build_context_clean must be true",
        )
        require(
            sa.get("build_context_commit") == sa.get("source_commit"),
            result,
            f"image-manifest[{kind}]: build_context_commit must equal source_commit",
        )
        require(
            sa.get("provenance_vcs_revision") == sa.get("source_commit"),
            result,
            f"image-manifest[{kind}]: provenance vcs revision must equal source_commit",
        )
        dockerfile_path = sa.get("dockerfile_path")
        require(
            isinstance(dockerfile_path, str) and bool(dockerfile_path),
            result,
            f"image-manifest[{kind}]: dockerfile_path missing",
        )
        if isinstance(dockerfile_path, str) and dockerfile_path:
            require(
                dockerfile_path == f"deploy/Dockerfile.{kind}",
                result,
                f"image-manifest[{kind}]: dockerfile_path must be deploy/Dockerfile.{kind}",
            )
            require(
                not dockerfile_path.startswith("/")
                and not re.match(r"^[A-Za-z]:", dockerfile_path)
                and not any(part == ".." for part in Path(dockerfile_path).parts),
                result,
                f"image-manifest[{kind}]: dockerfile_path must be repository-relative",
            )
        require(
            is_git_sha(sa.get("dockerfile_blob_sha")),
            result,
            f"image-manifest[{kind}]: dockerfile_blob_sha must be 40-char git blob SHA",
        )
        require(
            isinstance(sa.get("dockerfile_sha256"), str)
            and bool(SHA256_HEX_RE.match(sa["dockerfile_sha256"])),
            result,
            f"image-manifest[{kind}]: dockerfile_sha256 must be 64-hex sha256",
        )

        # Verify Dockerfile copy against recorded blob sha / sha256.
        dockerfile_evidence = f"evidence/build/Dockerfile.{kind}"
        df_path = safe_resolve(
            base, dockerfile_evidence, result, label=f"Dockerfile evidence[{kind}]"
        )
        if df_path is not None:
            require(
                git_blob_sha(df_path) == sa.get("dockerfile_blob_sha"),
                result,
                f"image-manifest[{kind}]: Dockerfile git blob SHA mismatch",
            )
            require(
                sha256_file(df_path) == sa.get("dockerfile_sha256"),
                result,
                f"image-manifest[{kind}]: Dockerfile sha256 mismatch",
            )

        # Provenance attestation subject + vcs revision + base materials.
        att_rel = sa.get("provenance_attestation_file")
        att = (
            load_json(base, att_rel, result, label=f"provenance attestation[{kind}]")
            if isinstance(att_rel, str)
            else None
        )
        if isinstance(att, dict):
            require(
                att.get("predicateType") == "https://slsa.dev/provenance/v1",
                result,
                f"image-manifest[{kind}]: provenance predicateType mismatch",
            )
            subjects = att.get("subject") or []
            subj_digest = (
                subjects[0].get("digest", {}).get("sha256")
                if subjects and isinstance(subjects[0], dict)
                else None
            )
            require(
                is_digest(sa.get("provenance_subject_digest")),
                result,
                f"image-manifest[{kind}]: provenance_subject_digest invalid",
            )
            require(
                subj_digest is not None
                and f"sha256:{subj_digest}" == sa.get("provenance_subject_digest"),
                result,
                f"image-manifest[{kind}]: provenance subject digest mismatch",
            )
            require(
                f"sha256:{subj_digest}" == item.get("platform_manifest_digest"),
                result,
                f"image-manifest[{kind}]: provenance subject must bind platform manifest digest",
            )
            bd = (att.get("predicate") or {}).get("buildDefinition") or {}
            root_args = (
                (((bd.get("externalParameters") or {}).get("request") or {}).get("root") or {})
                .get("request", {})
                .get("args", {})
            )
            require(
                root_args.get("vcs:revision") == sa.get("source_commit"),
                result,
                f"image-manifest[{kind}]: provenance vcs:revision mismatch",
            )
            require(
                root_args.get("vcs:source") == sa.get("provenance_vcs_source"),
                result,
                f"image-manifest[{kind}]: provenance vcs:source mismatch",
            )
            materials = bd.get("resolvedDependencies") or []
            material_digests = {
                f"sha256:{m['digest']['sha256']}"
                for m in materials
                if isinstance(m, dict)
                and isinstance(m.get("digest"), dict)
                and m["digest"].get("sha256")
            }
            base_items = item.get("base_images") or []
            require(
                len(base_items) >= 1,
                result,
                f"image-manifest[{kind}]: base_images must not be empty",
            )
            for bi in base_items:
                if not isinstance(bi, dict):
                    result.fail(f"image-manifest[{kind}]: base image entry must be object")
                    continue
                require(
                    is_digest(bi.get("index_digest")),
                    result,
                    f"image-manifest[{kind}] base image: missing/invalid index_digest",
                )
                require(
                    is_digest(bi.get("platform_manifest_digest")),
                    result,
                    f"image-manifest[{kind}] base image: missing/invalid platform_manifest_digest",
                )
                require(
                    bi.get("index_digest") in material_digests,
                    result,
                    f"image-manifest[{kind}] base image: index_digest "
                    "not found in provenance materials",
                )
                status = bi.get("verification_status")
                if status == "FIELD_CONSISTENT":
                    require(
                        is_digest(bi.get("index_digest"))
                        and is_digest(bi.get("platform_manifest_digest")),
                        result,
                        f"image-manifest[{kind}] base image: cannot mark FIELD_CONSISTENT "
                        "without digests",
                    )
                elif status in {"UNVERIFIABLE", "FAILED"}:
                    result.mark_unverifiable(
                        f"image-manifest[{kind}] base image status={status}: {bi.get('name')}"
                    )
                elif status == "VERIFIED":
                    result.fail(
                        f"image-manifest[{kind}] base image: cannot mark VERIFIED without digests; "
                        "ambiguous legacy status VERIFIED is not allowed"
                    )
                else:
                    result.fail(
                        f"image-manifest[{kind}] base image: invalid verification_status {status!r}"
                    )

        # Cross-check provenance-manifest entry for this image.
        pi = prov_images.get(kind)
        if isinstance(pi, dict):
            require(
                pi.get("digest") == item.get("digest"),
                result,
                f"provenance-manifest[{kind}]: digest mismatch with image-manifest",
            )
            require(
                pi.get("platform_manifest_digest") == item.get("platform_manifest_digest"),
                result,
                f"provenance-manifest[{kind}]: platform_manifest_digest mismatch",
            )
            require(
                pi.get("source_commit") == sa.get("source_commit"),
                result,
                f"provenance-manifest[{kind}]: source_commit mismatch",
            )
            require(
                pi.get("source_attribution_status")
                in {"SOURCE_ATTRIBUTION_VERIFIED", "FIELD_CONSISTENT", "UNVERIFIABLE"},
                result,
                f"provenance-manifest[{kind}]: source_attribution_status must be a proof level",
            )
            require(
                pi.get("status", pi.get("source_attribution_status"))
                == pi.get("source_attribution_status"),
                result,
                f"provenance-manifest[{kind}]: status must equal source_attribution_status",
            )
            require(
                pi.get("verification_status") != "VERIFIED",
                result,
                f"provenance-manifest[{kind}]: ambiguous legacy status VERIFIED is not allowed",
            )
            require(
                pi.get("source_attribution_status") == sa.get("source_attribution_status"),
                result,
                f"provenance-manifest[{kind}]: source_attribution_status "
                "must match image-manifest",
            )

    require(
        len(primary_digests) == 2 and primary_digests.get("api") != primary_digests.get("web"),
        result,
        "primary API/Web digests must be present and distinct (no API/Web swap)",
    )

    # Historical images: must be quarantined, superseded, not claimed verified.
    hist = image.get("historical_images") or {}
    hist_prov = {
        i.get("id"): i for i in (provenance.get("historical_images") or []) if isinstance(i, dict)
    }
    require(
        set(hist) == {"api", "web"},
        result,
        "image-manifest: historical_images must define api and web",
    )
    for kind in ("api", "web"):
        hi = hist.get(kind)
        if not isinstance(hi, dict):
            continue
        require(
            is_digest(hi.get("digest")),
            result,
            f"image-manifest historical[{kind}]: invalid digest",
        )
        require(
            hi.get("digest") != primary_digests.get(kind),
            result,
            f"image-manifest historical[{kind}]: historical digest must differ from candidate",
        )
        require(
            hi.get("superseded_by") == primary_digests.get(kind),
            result,
            f"image-manifest historical[{kind}]: superseded_by "
            "must reference verified candidate digest",
        )
        require(
            hi.get("source_attribution_status")
            in {"SOURCE_ATTRIBUTION_PARTIAL", "SOURCE_ATTRIBUTION_UNVERIFIABLE"},
            result,
            f"image-manifest historical[{kind}]: must not claim verified source attribution",
        )
        require(
            hi.get("source_commit") is None,
            result,
            f"image-manifest historical[{kind}]: source_commit must be null (not guessed)",
        )
        att_rel = hi.get("provenance_attestation_file")
        att = (
            load_json(base, att_rel, result, label=f"historical provenance[{kind}]")
            if isinstance(att_rel, str)
            else None
        )
        if isinstance(att, dict):
            subjects = att.get("subject") or []
            subj = (
                subjects[0].get("digest", {}).get("sha256")
                if subjects and isinstance(subjects[0], dict)
                else None
            )
            require(
                f"sha256:{subj}" == hi.get("provenance_subject_digest"),
                result,
                f"image-manifest historical[{kind}]: provenance subject mismatch",
            )
            require(
                f"sha256:{subj}" == hi.get("platform_manifest_digest"),
                result,
                f"image-manifest historical[{kind}]: subject must bind platform manifest digest",
            )
            bd = (att.get("predicate") or {}).get("buildDefinition") or {}
            root_args = (
                (((bd.get("externalParameters") or {}).get("request") or {}).get("root") or {})
                .get("request", {})
                .get("args", {})
            )
            require(
                root_args.get("vcs:revision") == hi.get("provenance_vcs_revision"),
                result,
                f"image-manifest historical[{kind}]: vcs revision mismatch",
            )
            for bi in hi.get("base_images") or []:
                if isinstance(bi, dict) and bi.get("verification_status") == "VERIFIED":
                    require(
                        is_digest(bi.get("index_digest")),
                        result,
                        f"image-manifest historical[{kind}] base: VERIFIED without index_digest",
                    )
            hp = hist_prov.get(kind)
            if isinstance(hp, dict):
                require(
                    hp.get("digest") == hi.get("digest"),
                    result,
                    f"provenance-manifest historical[{kind}]: digest mismatch",
                )
                require(
                    hp.get("source_commit") is None,
                    result,
                    f"provenance-manifest historical[{kind}]: source_commit must be null",
                )

    # Release manifest checks.
    require(
        release.get("release_status") == "NOT_RELEASED",
        result,
        "release-manifest: release_status must be NOT_RELEASED",
    )
    require(
        release.get("release_authorized") is False,
        result,
        "release-manifest: release_authorized must be false",
    )
    require(
        release.get("tag_mutation_authorized") is False,
        result,
        "release-manifest: tag_mutation_authorized must be false",
    )
    require(
        release.get("registry_push_authorized") is False,
        result,
        "release-manifest: registry_push_authorized must be false",
    )
    pr = release.get("pr") or {}
    require(pr.get("merged") is False, result, "release-manifest: pr.merged must be false")
    require(
        pr.get("head_sha")
        == (images.get("api") or {}).get("source_attribution", {}).get("source_commit"),
        result,
        "release-manifest: pr.head_sha must match candidate source_commit",
    )
    r_images = release.get("images") or {}
    for kind in ("api", "web"):
        ri = r_images.get(kind) or {}
        require(
            ri.get("digest") == primary_digests.get(kind),
            result,
            f"release-manifest[{kind}]: digest mismatch with image-manifest",
        )
        require(
            ri.get("source_commit")
            == images[kind].get("source_attribution", {}).get("source_commit"),
            result,
            f"release-manifest[{kind}]: source_commit mismatch",
        )
    r_hist = release.get("historical_images") or {}
    for kind in ("api", "web"):
        require(
            (r_hist.get(kind) or {}).get("digest") == (hist.get(kind) or {}).get("digest"),
            result,
            f"release-manifest historical[{kind}]: digest mismatch",
        )

    # Manifest references exist.
    for key in (
        "provenance_manifest",
        "image_manifest",
        "sbom_manifest",
        "checksums_file",
        "validation_report",
    ):
        if isinstance(release.get(key), str):
            safe_resolve(base, release[key], result, label=f"release-manifest.{key}")
    archive = release.get("evidence_archive") or {}
    if isinstance(archive, dict):
        for key in ("path", "checksum_file"):
            if isinstance(archive.get(key), str):
                safe_resolve(
                    base, archive[key], result, label=f"release-manifest.evidence_archive.{key}"
                )

    # Provenance manifest top-level release authorization.
    require(
        provenance.get("release_authorized") is False,
        result,
        "provenance-manifest: release_authorized must be false",
    )
    pver = provenance.get("verification_status")
    if pver in {"UNVERIFIABLE", "FAILED"}:
        result.mark_unverifiable(f"provenance-manifest verification_status={pver}")
    elif pver == "VERIFIED":
        result.fail("provenance-manifest: ambiguous legacy status VERIFIED is not allowed")
    elif pver == "CRYPTOGRAPHICALLY_VERIFIED":
        result.fail(
            "provenance-manifest: cannot claim CRYPTOGRAPHICALLY_VERIFIED without "
            "verified signatures and trusted identity"
        )
    else:
        require(
            pver in {"PARTIALLY_VERIFIED", "FIELD_CONSISTENT", "SOURCE_ATTRIBUTION_VERIFIED"},
            result,
            "provenance-manifest: invalid verification_status",
        )

    # Evidence file list completeness/hashes.
    listed: set[str] = set()
    for entry in provenance.get("evidence_files") or []:
        if not isinstance(entry, dict):
            result.fail("provenance-manifest: evidence_files entry must be object")
            continue
        rel_raw = entry.get("path")
        p = safe_resolve(base, rel_raw, result, label="provenance-manifest.evidence_files")
        if p is None or not isinstance(rel_raw, str):
            continue
        rel = rel_raw
        if rel in listed:
            result.fail(f"provenance-manifest: duplicate evidence file entry: {rel}")
        listed.add(rel)
        require(
            entry.get("sha256") == sha256_file(p),
            result,
            f"provenance-manifest: evidence file hash mismatch: {rel}",
        )

    # Every non-archive file under evidence/ must be listed.
    ev_dir = base / "evidence"
    if ev_dir.is_dir():
        actual = {
            str(p.relative_to(base)).replace(os.sep, "/")
            for p in ev_dir.rglob("*")
            if p.is_file() and "archive" not in p.relative_to(ev_dir).parts
        }
        missing = sorted(actual - listed)
        if missing:
            result.fail(f"provenance-manifest: unlisted evidence files: {missing[:5]}")

    # Historical originals still present and unchanged (both copies and originals).
    for entry in release.get("historical_original_evidence") or []:
        if not isinstance(entry, dict):
            result.fail("release-manifest: historical_original_evidence entry must be object")
            continue
        copy_rel = entry.get("path")
        src_rel = entry.get("source_path")
        p = safe_resolve(base, copy_rel, result, label="historical original copy")
        if p is not None:
            require(
                entry.get("sha256") == sha256_file(p),
                result,
                f"historical original copy hash mismatch: {copy_rel}",
            )
        if isinstance(src_rel, str):
            src = safe_resolve(
                base.parent, src_rel, result, label="historical original source"
            )
            if src is not None:
                require(
                    entry.get("sha256") == sha256_file(src),
                    result,
                    f"historical original source modified: {src_rel}",
                )

    return manifests


def check_attestations(base: Path, result: Result, manifests: dict[str, Any] | None) -> None:
    if not manifests:
        return
    prov = manifests["provenance-manifest.json"]
    listed = prov.get("attestations") or []
    require(
        len(listed) >= 4,
        result,
        "provenance-manifest: expected API/Web provenance + SBOM attestations",
    )
    for entry in listed:
        if not isinstance(entry, dict):
            result.fail("provenance-manifest: attestation entry must be object")
            continue
        label = f"attestation[{entry.get('id')}]"
        data = load_json(base, entry.get("file"), result, label=label)
        if not isinstance(data, dict):
            continue
        require(
            data.get("predicateType") == entry.get("predicate_type"),
            result,
            f"{label}: predicateType mismatch",
        )
        subjects = data.get("subject") or []
        subj = (
            subjects[0].get("digest", {}).get("sha256")
            if subjects and isinstance(subjects[0], dict)
            else None
        )
        require(
            subj is not None and f"sha256:{subj}" == entry.get("subject_digest"),
            result,
            f"{label}: subject digest mismatch",
        )
        # If a signature is claimed, require an explicit signature object marked verified.
        if entry.get("signature_verified") is True:
            sig = entry.get("signature") or {}
            ok = (
                isinstance(sig, dict)
                and sig.get("verified") is True
                and isinstance(sig.get("method"), str)
                and bool(sig.get("method"))
                and isinstance(sig.get("file"), str)
                and safe_resolve(
                    base,
                    sig.get("file"),
                    result,
                    label=f"{label}.signature",
                )
                is not None
            )
            require(
                ok,
                result,
                f"{label}: signature_verified=true but no valid verified signature evidence",
            )
        else:
            require(
                entry.get("signature_verified") is False,
                result,
                f"{label}: signature_verified must be boolean",
            )
        if entry.get("trusted_identity_verified") is True:
            ti = entry.get("trusted_identity") or {}
            ti_ok = (
                isinstance(ti, dict)
                and ti.get("verified") is True
                and isinstance(ti.get("issuer"), str)
                and bool(ti.get("issuer"))
                and isinstance(ti.get("subject"), str)
                and bool(ti.get("subject"))
                and entry.get("signature_verified") is True
            )
            require(
                ti_ok,
                result,
                f"{label}: trusted_identity_verified=true without verified identity evidence",
            )
        elif entry.get("trusted_identity_verified") not in (False, None):
            result.fail(f"{label}: trusted_identity_verified must be boolean")
        status = entry.get("verification_status")
        if status in {"UNVERIFIABLE", "FAILED"}:
            result.mark_unverifiable(f"{label}: verification_status={status}")
        elif status == "VERIFIED":
            result.fail(f"{label}: ambiguous legacy status VERIFIED is not allowed")
        elif status == "CRYPTOGRAPHICALLY_VERIFIED":
            require(
                entry.get("signature_verified") is True
                and entry.get("trusted_identity_verified") is True,
                result,
                f"{label}: cannot claim CRYPTOGRAPHICALLY_VERIFIED without signature "
                "and trusted identity verification",
            )
        else:
            require(
                status in {"PARTIALLY_VERIFIED", "FIELD_CONSISTENT"},
                result,
                f"{label}: invalid verification_status {status!r}",
            )
        result.checked += 1


def check_sboms(base: Path, result: Result, manifests: dict[str, Any] | None) -> None:
    if not manifests:
        return
    image = manifests["image-manifest.json"]
    sbom = manifests["sbom-manifest.json"]
    primary = image.get("images") or {}
    hist = image.get("historical_images") or {}

    for kind in ("api", "web"):
        entry = (sbom.get("sboms") or {}).get(kind)
        if not isinstance(entry, dict):
            result.fail(f"sbom-manifest: missing sbom entry '{kind}'")
            continue
        label = f"sbom[{kind}]"
        binding = load_json(base, entry.get("binding_file"), result, label=f"{label} binding")
        spdx = load_json(base, entry.get("file"), result, label=f"{label} SPDX")
        img_digest = (primary.get(kind) or {}).get("digest")
        manifest_digest = (primary.get(kind) or {}).get("platform_manifest_digest")

        if spdx is not None:
            if not isinstance(spdx, dict):
                result.fail(f"{label}: SPDX document must be an object")
            else:
                require(
                    spdx.get("spdxVersion") == "SPDX-2.3",
                    result,
                    f"{label}: SPDX version must be SPDX-2.3",
                )
                require(
                    isinstance(spdx.get("name"), str) and spdx["name"],
                    result,
                    f"{label}: SPDX name missing",
                )
                require(
                    isinstance(spdx.get("documentNamespace"), str) and spdx["documentNamespace"],
                    result,
                    f"{label}: SPDX documentNamespace missing",
                )
                creators = (spdx.get("creationInfo") or {}).get("creators") or []
                require(
                    any(isinstance(c, str) and "syft" in c.lower() for c in creators),
                    result,
                    f"{label}: SPDX creators must include syft generator",
                )
                packages = spdx.get("packages")
                require(
                    isinstance(packages, list) and len(packages) > 0,
                    result,
                    f"{label}: SPDX packages missing/empty",
                )
                if isinstance(packages, list):
                    require(
                        len(packages) == entry.get("packages"),
                        result,
                        f"{label}: package count mismatch "
                        f"({len(packages)} != {entry.get('packages')})",
                    )

        sbom_path = (
            safe_resolve(base, entry.get("file"), result, label=f"{label} SPDX")
            if isinstance(entry.get("file"), str)
            else None
        )
        if sbom_path is not None:
            require(
                sha256_file(sbom_path) == entry.get("sha256"),
                result,
                f"{label}: SBOM file sha256 mismatch",
            )
        require(
            entry.get("cryptographic_attestation") is False
            or entry.get("verification_status") != "VERIFIED",
            result,
            f"{label}: cryptographic_attestation=false cannot be treated as VERIFIED",
        )
        require(
            entry.get("verification_status") != "VERIFIED",
            result,
            f"{label}: ambiguous legacy status VERIFIED is not allowed",
        )
        require(
            entry.get("verification_status") != "CRYPTOGRAPHICALLY_VERIFIED",
            result,
            f"{label}: cannot claim CRYPTOGRAPHICALLY_VERIFIED without verified signatures",
        )
        require(
            entry.get("image_digest") == img_digest,
            result,
            f"{label}: image digest mismatch with image-manifest",
        )
        require(
            entry.get("image_manifest_digest") == manifest_digest,
            result,
            f"{label}: image manifest digest mismatch",
        )
        require(
            entry.get("attestation_subject_digest") == manifest_digest,
            result,
            f"{label}: attestation subject digest must bind image manifest digest",
        )

        # Binding record (external digest + file hash reference; attestation if present).
        if isinstance(binding, dict):
            b_img = binding.get("image") or {}
            b_sbom = binding.get("sbom") or {}
            require(
                b_img.get("digest") == img_digest, result, f"{label}: binding image digest mismatch"
            )
            require(
                b_img.get("platform_manifest_digest") == manifest_digest,
                result,
                f"{label}: binding platform manifest digest mismatch",
            )
            require(
                b_sbom.get("sha256") == entry.get("sha256"),
                result,
                f"{label}: binding SBOM sha256 mismatch",
            )
            require(
                b_sbom.get("file") == entry.get("file"),
                result,
                f"{label}: binding SBOM file path mismatch",
            )
            require(
                isinstance(binding.get("binding_type"), str) and binding["binding_type"],
                result,
                f"{label}: binding_type missing",
            )
            crypto = binding.get("cryptographic_attestation")
            require(
                isinstance(crypto, bool), result, f"{label}: cryptographic_attestation must be bool"
            )
            bstatus = binding.get("verification_status")
            if bstatus in {"UNVERIFIABLE", "FAILED"}:
                result.mark_unverifiable(f"{label} binding verification_status={bstatus}")
            elif bstatus == "VERIFIED":
                # Only allowed if a cryptographic attestation is actually claimed and proven.
                require(
                    crypto is True,
                    result,
                    f"{label}: cannot mark binding VERIFIED while cryptographic_attestation=false",
                )
            else:
                require(
                    bstatus == "PARTIALLY_VERIFIED",
                    result,
                    f"{label}: invalid binding verification_status {bstatus!r}",
                )
            if crypto is False:
                require(
                    bstatus != "VERIFIED",
                    result,
                    f"{label}: cryptographic_attestation=false cannot be treated as VERIFIED",
                )
            att_file = binding.get("attestation")
            if isinstance(att_file, dict):
                att = load_json(base, att_file.get("file"), result, label=f"{label} attestation")
                if isinstance(att, dict):
                    require(
                        att.get("predicateType") == "https://spdx.dev/Document",
                        result,
                        f"{label}: attestation predicateType mismatch",
                    )
                    subjects = att.get("subject") or []
                    sd = (
                        subjects[0].get("digest", {}).get("sha256")
                        if subjects and isinstance(subjects[0], dict)
                        else None
                    )
                    require(
                        sd is not None and f"sha256:{sd}" == manifest_digest,
                        result,
                        f"{label}: attestation subject does not match image manifest digest",
                    )
                    require(
                        att_file.get("signature_verified") is False,
                        result,
                        f"{label}: unsigned buildkit attestation must record "
                        "signature_verified=false",
                    )
        else:
            result.fail(f"{label}: binding file missing/invalid")
        result.checked += 1

    # Historical SBOMs: must remain present and external binding honest.
    for kind in ("api", "web"):
        entry = (sbom.get("historical_sboms") or {}).get(kind)
        if not isinstance(entry, dict):
            result.fail(f"sbom-manifest: missing historical_sboms['{kind}']")
            continue
        label = f"historical sbom[{kind}]"
        p = safe_resolve(base, entry.get("file"), result, label=label)
        if p is not None:
            require(sha256_file(p) == entry.get("sha256"), result, f"{label}: sha256 mismatch")
        require(
            entry.get("image_digest") == (hist.get(kind) or {}).get("digest"),
            result,
            f"{label}: digest mismatch with historical image",
        )
        require(
            entry.get("binding_type") == "external-digest-and-file-hash-reference",
            result,
            f"{label}: historical binding type must be external-digest-and-file-hash-reference",
        )
        require(
            entry.get("cryptographic_attestation") is False,
            result,
            f"{label}: historical SBOM has no cryptographic attestation",
        )
        require(
            entry.get("verification_status") == "PARTIALLY_VERIFIED",
            result,
            f"{label}: historical SBOM must be PARTIALLY_VERIFIED",
        )
        binding = load_json(base, entry.get("binding_file"), result, label=f"{label} binding")
        if isinstance(binding, dict):
            require(
                binding.get("image", {}).get("digest") == entry.get("image_digest"),
                result,
                f"{label}: binding digest mismatch",
            )
            require(
                binding.get("sbom", {}).get("sha256") == entry.get("sha256"),
                result,
                f"{label}: binding sha mismatch",
            )
        result.checked += 1


def check_required_evidence(
    base: Path,
    result: Result,
    manifests: dict[str, Any] | None,
    *,
    git_db: GitObjectDB | None,
    candidate_commit: str | None,
    evidence_repo_path: str,
) -> list[RequiredEvidence]:
    entries = parse_required_evidence(base, result)
    if not entries:
        return []
    result.required_files = [e.path for e in entries]
    required_paths = {e.path for e in entries}
    require(
        "checksums/SHA256SUMS" in required_paths,
        result,
        "required evidence list must include checksums/SHA256SUMS",
    )
    require(
        REQUIRED_LIST_REL in required_paths,
        result,
        "required evidence list must include itself",
    )
    require(
        not any(p.startswith("/") or ".." in Path(p).parts for p in required_paths),
        result,
        "required evidence list contains unsafe path",
    )
    require(
        isinstance(evidence_repo_path, str)
        and bool(evidence_repo_path)
        and not evidence_repo_path.startswith("/")
        and not re.match(r"^[A-Za-z]:", evidence_repo_path)
        and not any(part == ".." for part in Path(evidence_repo_path).parts),
        result,
        "evidence repository path must be repository-relative",
    )

    worktree_present: set[str] = set()
    for entry in entries:
        p = safe_resolve(base, entry.path, result, label=f"required evidence {entry.path}")
        if p is not None:
            worktree_present.add(entry.path)
        require(entry.in_git, result, f"required evidence {entry.path}: In Git must be yes")
    result.required_worktree_count = len(worktree_present)
    require(
        worktree_present == required_paths,
        result,
        "required evidence files missing from worktree: "
        f"{sorted(required_paths - worktree_present)}",
    )

    if manifests:
        prov = manifests["provenance-manifest.json"]
        release = manifests["release-manifest.json"]
        listed = {
            e.get("path")
            for e in (prov.get("evidence_files") or [])
            if isinstance(e, dict) and isinstance(e.get("path"), str)
        }
        archive = release.get("evidence_archive") or {}
        prov_archive = prov.get("evidence_archive") or {}
        for entry in entries:
            path = entry.path
            if path.startswith("evidence/") and not path.startswith("evidence/archive/"):
                require(
                    path in listed,
                    result,
                    "required evidence file not referenced in "
                    f"provenance-manifest.evidence_files: {path}",
                )
            elif path == "checksums/SHA256SUMS":
                require(
                    prov.get("checksums_file") == path and release.get("checksums_file") == path,
                    result,
                    "checksums/SHA256SUMS must be referenced by provenance/release manifests",
                )
            elif path == "manifests/image-manifest.json":
                require(
                    release.get("image_manifest") == path,
                    result,
                    "manifests/image-manifest.json not referenced by release-manifest",
                )
            elif path == "manifests/sbom-manifest.json":
                require(
                    release.get("sbom_manifest") == path,
                    result,
                    "manifests/sbom-manifest.json not referenced by release-manifest",
                )
            elif path == "manifests/provenance-manifest.json":
                require(
                    release.get("provenance_manifest") == path,
                    result,
                    "manifests/provenance-manifest.json not referenced by release-manifest",
                )
            elif path == "VALIDATION_REPORT.md":
                require(
                    release.get("validation_report") == path,
                    result,
                    "VALIDATION_REPORT.md not referenced by release-manifest.validation_report",
                )
            elif path == archive.get("path"):
                require(
                    prov_archive.get("path") == path,
                    result,
                    "evidence archive path mismatch between release/provenance manifests",
                )
            elif path == archive.get("checksum_file"):
                require(
                    prov_archive.get("checksum_file") == path,
                    result,
                    "evidence archive sidecar path mismatch between release/provenance manifests",
                )

    if git_db is None or candidate_commit is None:
        if git_db is not None or candidate_commit is not None:
            result.fail(
                "both --git-dir and --candidate-commit are required for Git tree verification"
            )
        else:
            result.mark_unverifiable(
                "committed evidence Git tree not verified: "
                "--git-dir and --candidate-commit not provided"
            )
            if result.strict:
                result.fail(
                    "strict: --git-dir and --candidate-commit are required to verify committed "
                    "evidence Git tree"
                )
        result.git_tree_verified = False
        return entries

    if not is_git_sha(candidate_commit):
        result.fail(f"candidate evidence commit must be a 40-char git SHA: {candidate_commit}")
        return entries
    if git_db.object_type(candidate_commit) != "commit":
        result.fail(
            f"candidate evidence commit does not exist or is not a commit: {candidate_commit}"
        )
        return entries
    tree_entries = git_db.tree_files(candidate_commit, evidence_repo_path)
    if tree_entries is None:
        result.fail(
            f"cannot read Git tree for candidate evidence commit {candidate_commit} "
            f"at {evidence_repo_path}"
        )
        return entries

    git_present: set[str] = set()
    all_match = True
    for entry in entries:
        tree_item = tree_entries.get(entry.path)
        if tree_item is None:
            result.fail(
                f"required file exists on disk but is missing from Git tree: {entry.path} "
                f"(commit {candidate_commit})"
            )
            all_match = False
            continue
        mode, blob_sha = tree_item
        git_present.add(entry.path)
        if mode != "100644" and mode != "100755":
            result.fail(f"required evidence Git tree entry has unsafe mode {mode}: {entry.path}")
            all_match = False
            continue
        disk_path = base / entry.path
        if not disk_path.is_file() or disk_path.is_symlink():
            result.fail(f"required evidence missing from worktree for Git comparison: {entry.path}")
            all_match = False
            continue
        disk_blob = git_blob_sha(disk_path)
        if disk_blob != blob_sha:
            result.fail(f"required file differs from committed Git tree blob: {entry.path}")
            all_match = False
        if git_db.object_type(blob_sha) != "blob":
            result.fail(f"required evidence Git blob object missing: {entry.path}")
            all_match = False
            continue
        blob_data = git_db.blob_content(blob_sha)
        if blob_data is None or hashlib.sha256(blob_data).hexdigest() != sha256_file(disk_path):
            result.fail(f"required file content mismatch with Git blob object: {entry.path}")
            all_match = False
        result.checked += 1

    result.required_git_tree_count = len(git_present)
    require(
        git_present == required_paths,
        result,
        "required evidence files missing from Git tree: "
        f"{sorted(required_paths - git_present)}",
    )
    result.git_tree_verified = (
        all_match and git_present == required_paths and worktree_present == required_paths
    )
    return entries


def check_checksums(
    base: Path,
    result: Result,
    manifests: dict[str, Any] | None,
    required: list[RequiredEvidence] | None = None,
) -> None:
    cs_rel = "checksums/SHA256SUMS"
    cs_path = base / cs_rel
    if not cs_path.is_file():
        result.fail(f"checksums: missing {cs_rel}")
        return
    seen: set[str] = set()
    count = 0
    for lineno, raw in enumerate(cs_path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            result.fail(f"checksums: malformed line {lineno}")
            continue
        digest, rel = parts[0], parts[1].lstrip("*").strip()
        if not SHA256_HEX_RE.match(digest):
            result.fail(f"checksums: invalid sha256 on line {lineno}")
            continue
        if rel in seen:
            result.fail(f"checksums: duplicate path: {rel}")
            continue
        seen.add(rel)
        if rel == cs_rel:
            result.fail("checksums: SHA256SUMS must not hash itself")
            continue
        if rel.startswith("evidence/archive/"):
            result.fail(f"checksums: archive directory must be excluded from SHA256SUMS: {rel}")
            continue
        p = safe_resolve(base, rel, result, label=f"checksums line {lineno}")
        if p is None:
            continue
        if sha256_file(p) != digest:
            result.fail(f"checksums: hash mismatch for {rel}")
        count += 1
        result.checked += 1
    require(count > 0, result, "checksums: no entries found")

    required_checksummed: set[str] = set()
    required_archive: set[str] = set()
    if required is not None:
        required_checksummed = {e.path for e in required if e.in_checksums}
        required_archive = {e.path for e in required if e.in_archive}
        missing_cs = sorted(required_checksummed - seen)
        if missing_cs:
            result.fail(f"required files missing from SHA256SUMS: {missing_cs[:10]}")
        extra_cs = sorted(seen - required_checksummed)
        if extra_cs:
            result.fail(f"SHA256SUMS entries not declared as required evidence: {extra_cs[:10]}")
        require(
            "checksums/SHA256SUMS" not in seen,
            result,
            "checksums: SHA256SUMS must not hash itself",
        )

    if manifests:
        release_archive = manifests["release-manifest.json"].get("evidence_archive") or {}
        prov_archive = manifests["provenance-manifest.json"].get("evidence_archive") or {}
        arc_rel = release_archive.get("path")
        sum_rel = release_archive.get("checksum_file")
        require(
            prov_archive.get("path") == arc_rel,
            result,
            "archive: release/provenance manifest path mismatch",
        )
        require(
            prov_archive.get("checksum_file") == sum_rel,
            result,
            "archive: release/provenance manifest checksum_file mismatch",
        )
        arc_path = (
            safe_resolve(base, arc_rel, result, label="evidence archive")
            if isinstance(arc_rel, str)
            else None
        )
        sum_path = (
            safe_resolve(base, sum_rel, result, label="archive checksum")
            if isinstance(sum_rel, str)
            else None
        )
        if arc_path is not None and sum_path is not None:
            sidecar_parts = sum_path.read_text(encoding="utf-8").split()
            if not sidecar_parts:
                result.fail("archive: empty checksum sidecar")
                return
            expected = sidecar_parts[0]
            actual = sha256_file(arc_path)
            require(
                bool(SHA256_HEX_RE.match(expected)),
                result,
                "archive: invalid sha256 in checksum sidecar",
            )
            require(expected == actual, result, "archive: sha256 does not match sidecar")
            try:
                with tarfile.open(arc_path, "r:gz") as tf:
                    members = tf.getmembers()
                    names: list[str] = []
                    expected_members = required_archive | {cs_rel}
                    for member in members:
                        name = member.name
                        if name.startswith("/") or ".." in Path(name).parts:
                            result.fail(f"archive: unsafe member path: {name}")
                        if member.issym() or member.islnk():
                            result.fail(f"archive: symlink/hardlink member not allowed: {name}")
                        if not member.isfile() and not member.isdir():
                            result.fail(f"archive: non-regular member not allowed: {name}")
                        if member.isdir():
                            continue
                        if name in names:
                            result.fail(f"archive: duplicate member: {name}")
                        names.append(name)
                    actual_members = set(names)
                    missing_members = sorted(expected_members - actual_members)
                    extra_members = sorted(actual_members - expected_members)
                    if missing_members:
                        result.fail(f"archive: missing required members: {missing_members[:10]}")
                    if extra_members:
                        result.fail(f"archive: unexpected members: {extra_members[:10]}")
                    require(
                        cs_rel in actual_members,
                        result,
                        "archive: missing checksums/SHA256SUMS",
                    )
                    require(
                        "manifests/provenance-manifest.json" in actual_members,
                        result,
                        "archive: missing manifests/provenance-manifest.json",
                    )
                    archive_present_required = {
                        e.path
                        for e in (required or [])
                        if e.in_archive and e.path in actual_members
                    }
                    result.required_archive_count = len(archive_present_required)
                    if required is not None:
                        require(
                            archive_present_required == required_archive,
                            result,
                            "archive required file set mismatch: missing "
                            f"{sorted(required_archive - archive_present_required)}",
                        )
                    for name in sorted(actual_members):
                        extracted = tf.extractfile(name)
                        if extracted is None:
                            result.fail(f"archive: cannot read member: {name}")
                            continue
                        data = extracted.read()
                        if name == cs_rel:
                            if data != cs_path.read_bytes():
                                result.fail(
                                    "archive: checksums/SHA256SUMS differs from on-disk checksums"
                                )
                            continue
                        disk_path = safe_resolve(base, name, result, label=f"archive member {name}")
                        if disk_path is not None:
                            require(
                                hashlib.sha256(data).hexdigest() == sha256_file(disk_path),
                                result,
                                f"archive: member content differs from source file: {name}",
                            )
            except tarfile.TarError as exc:
                result.fail(f"archive: invalid tar.gz: {exc}")
            result.checked += 1


def check_secrets(base: Path, result: Result) -> None:
    """Basic secret-leak guard over text evidence files."""
    text_suffixes = {".md", ".json", ".txt", ".log", ".sha256", ".py", ""}
    for p in base.rglob("*"):
        if not p.is_file() or "archive" in p.relative_to(base).parts:
            continue
        if p.stat().st_size > 10 * 1024 * 1024:
            continue
        if p.suffix.lower() not in text_suffixes and p.name.upper() != "SHA256SUMS":
            continue
        if p.suffix.lower() == ".json" and p.stat().st_size > 3 * 1024 * 1024:
            # Large SBOM JSON is still scanned lightly (avoid huge cost only for >3MB).
            pass
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:  # noqa: BLE001
            continue
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                result.fail(f"secret scan: potential credential pattern in {p.relative_to(base)}")
                break


# ---------------------------------------------------------------------------
# Proof-level verification


def _read_json_safe(base: Path, rel: Any) -> Any | None:
    if not isinstance(rel, str) or not rel:
        return None
    if rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
        return None
    norm = Path(rel)
    if any(part == ".." for part in norm.parts):
        return None
    cur = base
    for part in norm.parts:
        cur = cur / part
        if cur.is_symlink():
            return None
    candidate = base / norm
    if not candidate.is_file():
        return None
    try:
        return json.loads(candidate.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _extract_provenance_args(att: Any) -> dict[str, Any]:
    if not isinstance(att, dict):
        return {}
    bd = (att.get("predicate") or {}).get("buildDefinition") or {}
    root_args = (
        (((bd.get("externalParameters") or {}).get("request") or {}).get("root") or {})
        .get("request", {})
        .get("args", {})
    )
    return root_args if isinstance(root_args, dict) else {}


def _provenance_subject_digest(att: Any) -> str | None:
    if not isinstance(att, dict):
        return None
    subjects = att.get("subject") or []
    if not subjects or not isinstance(subjects[0], dict):
        return None
    digest = (subjects[0].get("digest") or {}).get("sha256")
    return f"sha256:{digest}" if isinstance(digest, str) else None


def _proof_rank(status: Any) -> int:
    return PROOF_RANK.get(str(status), -1)


def check_source_attribution(
    base: Path,
    result: Result,
    manifests: dict[str, Any],
    git_db: GitObjectDB | None,
    candidate_commit: str | None,
    evidence_repo_path: str,
) -> None:
    image = manifests["image-manifest.json"]
    provenance = manifests["provenance-manifest.json"]
    repo_declared = _normalize_repo_url(str(provenance.get("repository") or ""))
    prov_images = {i.get("id"): i for i in (provenance.get("images") or []) if isinstance(i, dict)}
    images = image.get("images") or {}
    details: dict[str, dict[str, Any]] = {}
    source_commits: list[Any] = []

    for kind in ("api", "web"):
        item = images.get(kind) or {}
        sa = item.get("source_attribution") or {}
        src = sa.get("source_commit")
        source_commits.append(src)
        declared = sa.get("source_attribution_status") or sa.get("status")
        detail: dict[str, Any] = {
            "status": "UNVERIFIABLE",
            "declared_status": declared,
            "declared_source_commit": src,
            "git_object_verified": False,
            "repository_verified": False,
            "tree_verified": False,
            "dockerfile_blob_verified": False,
            "provenance_revision_matched": False,
            "subject_digest_matched": False,
        }
        att = _read_json_safe(base, sa.get("provenance_attestation_file"))
        args = _extract_provenance_args(att)
        prov_rev = args.get("vcs:revision")
        prov_source = args.get("vcs:source")
        declared_source = sa.get("provenance_vcs_source")
        subject_actual = _provenance_subject_digest(att)
        subject_ok = (
            subject_actual is not None
            and subject_actual == sa.get("provenance_subject_digest")
            and subject_actual == item.get("platform_manifest_digest")
        )
        descriptor = _read_json_safe(base, item.get("descriptor_file"))
        descriptor_ok = (
            isinstance(descriptor, dict)
            and descriptor.get("index_digest") == item.get("index_digest")
            and descriptor.get("image_manifest_digest") == item.get("platform_manifest_digest")
            and (descriptor.get("platform") or {}).get("os") == "linux"
            and (descriptor.get("platform") or {}).get("architecture") == "amd64"
        )
        detail["provenance_revision_matched"] = bool(
            is_git_sha(src) and prov_rev == src and sa.get("provenance_vcs_revision") == src
        )
        detail["subject_digest_matched"] = bool(subject_ok and descriptor_ok)

        dockerfile_path = sa.get("dockerfile_path")
        df_copy_path = base / "evidence" / "build" / f"Dockerfile.{kind}"
        df_copy_ok = (
            df_copy_path.is_file()
            and not df_copy_path.is_symlink()
            and git_blob_sha(df_copy_path) == sa.get("dockerfile_blob_sha")
            and sha256_file(df_copy_path) == sa.get("dockerfile_sha256")
        )
        repo_match_fields = bool(
            _normalize_repo_url(str(prov_source or ""))
            == _normalize_repo_url(str(declared_source or ""))
            and repo_declared == _normalize_repo_url(str(declared_source or ""))
            and bool(declared_source)
        )
        fields_ok = bool(
            is_git_sha(src)
            and src != sa.get("main_baseline")
            and sa.get("build_context_commit") == src
            and isinstance(dockerfile_path, str)
            and dockerfile_path == f"deploy/Dockerfile.{kind}"
            and is_git_sha(sa.get("build_context_tree"))
            and is_git_sha(sa.get("dockerfile_blob_sha"))
            and isinstance(sa.get("dockerfile_sha256"), str)
            and bool(SHA256_HEX_RE.match(sa["dockerfile_sha256"]))
            and df_copy_ok
            and isinstance(att, dict)
            and att.get("predicateType") == "https://slsa.dev/provenance/v1"
            and detail["provenance_revision_matched"]
            and repo_match_fields
            and detail["subject_digest_matched"]
            and sa.get("build_context_clean") is True
            and is_git_sha(sa.get("main_baseline"))
            and isinstance(prov_images.get(kind), dict)
            and prov_images[kind].get("source_commit") == src
            and prov_images[kind].get("source_attribution_status") == declared
            and prov_images[kind].get("status", declared) == declared
        )

        if git_db is not None and candidate_commit is not None:
            if not is_git_sha(src):
                result.fail(f"{kind}: source commit SHA is missing or invalid")
            elif git_db.object_type(src) != "commit":
                result.fail(f"{kind}: source commit object missing or not a commit: {src}")
            elif git_db.commit_info(src) is None:
                result.fail(f"{kind}: source commit object cannot be parsed: {src}")
            else:
                tree, parents, _authors = git_db.commit_info(src) or ("", [], [])
                git_obj_ok = True
                if len(parents) > 1:
                    result.fail(f"{kind}: source_commit must not be a merge commit: {src}")
                    git_obj_ok = False
                if src == sa.get("main_baseline"):
                    result.fail(f"{kind}: source_commit must not equal main_baseline")
                    git_obj_ok = False
                if src == candidate_commit:
                    result.fail(
                        f"{kind}: source_commit must not equal candidate evidence commit / PR head"
                    )
                    git_obj_ok = False
                if is_git_sha(candidate_commit) and not git_db.is_ancestor(src, candidate_commit):
                    result.fail(
                        f"{kind}: source_commit {src} is not an ancestor of candidate commit "
                        f"{candidate_commit}"
                    )
                    git_obj_ok = False
                detail["git_object_verified"] = git_obj_ok

                tree_obj_type = git_db.object_type(tree) if is_git_sha(tree) else None
                declared_tree = sa.get("build_context_tree")
                if not is_git_sha(declared_tree):
                    result.fail(f"{kind}: build_context_tree is not a valid git tree SHA")
                elif git_db.object_type(declared_tree) != "tree":
                    result.fail(
                        f"{kind}: build_context_tree object missing or not a tree: {declared_tree}"
                    )
                elif tree != declared_tree:
                    result.fail(
                        f"{kind}: source commit tree {tree} does not match build_context_tree "
                        f"{declared_tree}"
                    )
                else:
                    detail["tree_verified"] = tree_obj_type == "tree"

                remote_urls = {_normalize_repo_url(u) for u in git_db.remote_urls()}
                expected_repo = _normalize_repo_url(str(declared_source or ""))
                if (
                    not remote_urls
                    or expected_repo not in remote_urls
                    or repo_declared != expected_repo
                    or _normalize_repo_url(str(prov_source or "")) != expected_repo
                ):
                    result.fail(
                        f"{kind}: repository identity mismatch: declared={declared_source!r} "
                        f"git_remotes={sorted(remote_urls)} "
                        f"provenance_repository={provenance.get('repository')!r}"
                    )
                else:
                    detail["repository_verified"] = True

                if isinstance(dockerfile_path, str) and dockerfile_path:
                    tb = git_db.tree_blob(src, dockerfile_path)
                    if tb is None:
                        result.fail(
                            f"{kind}: Dockerfile path missing in source commit: {dockerfile_path}"
                        )
                    else:
                        mode, blob_sha = tb
                        if mode not in {"100644", "100755"}:
                            result.fail(
                                f"{kind}: Dockerfile path in source commit has unsafe mode {mode}"
                            )
                        elif blob_sha != sa.get("dockerfile_blob_sha"):
                            result.fail(
                                f"{kind}: Dockerfile blob SHA mismatch in source commit "
                                f"({blob_sha} != {sa.get('dockerfile_blob_sha')})"
                            )
                        else:
                            blob_data = git_db.blob_content(blob_sha)
                            if (
                                blob_data is None
                                or hashlib.sha256(blob_data).hexdigest()
                                != sa.get("dockerfile_sha256")
                            ):
                                result.fail(
                                    f"{kind}: Dockerfile content in source commit does not match "
                                    "dockerfile_sha256"
                                )
                            else:
                                detail["dockerfile_blob_verified"] = bool(
                                    df_copy_ok and detail["git_object_verified"]
                                )

                status = (
                    "SOURCE_ATTRIBUTION_VERIFIED"
                    if all(
                        [
                            fields_ok,
                            detail["git_object_verified"],
                            detail["repository_verified"],
                            detail["tree_verified"],
                            detail["dockerfile_blob_verified"],
                            detail["provenance_revision_matched"],
                            detail["subject_digest_matched"],
                        ]
                    )
                    else "UNVERIFIABLE"
                )
                detail["status"] = status
        else:
            detail["status"] = "FIELD_CONSISTENT" if fields_ok else "UNVERIFIABLE"
            if fields_ok:
                result.mark_unverifiable(
                    f"{kind}: source attribution limited to FIELD_CONSISTENT "
                    "(Git object verification unavailable)"
                )

        computed = detail["status"]
        if declared == "CRYPTOGRAPHICALLY_VERIFIED":
            result.fail(
                f"{kind}: declared proof level CRYPTOGRAPHICALLY_VERIFIED without cryptographic "
                "verification"
            )
        elif declared in PROOF_LEVELS:
            if _proof_rank(declared) > _proof_rank(computed):
                msg = (
                    f"{kind}: declared proof level {declared} exceeds computed proof level "
                    f"{computed}"
                )
                if result.strict:
                    result.fail(msg)
                else:
                    result.warn(msg)
                    result.mark_unverifiable(msg)
        else:
            result.fail(f"{kind}: invalid declared source attribution proof level {declared!r}")
        details[kind] = detail

    if len(source_commits) == 2 and source_commits[0] != source_commits[1]:
        result.fail("API/Web source_commit mismatch in image-manifest")

    statuses = [details.get(k, {}).get("status", "UNVERIFIABLE") for k in ("api", "web")]
    if all(s == "SOURCE_ATTRIBUTION_VERIFIED" for s in statuses):
        aggregate = "SOURCE_ATTRIBUTION_VERIFIED"
    elif any(s == "UNVERIFIABLE" for s in statuses):
        aggregate = "UNVERIFIABLE"
    else:
        aggregate = "FIELD_CONSISTENT"

    same_source = len(source_commits) == 2 and source_commits[0] == source_commits[1]
    result.source_attribution = {
        "status": aggregate,
        "declared_source_commit": source_commits[0] if same_source else None,
        "git_object_verified": all(
            bool(details.get(k, {}).get("git_object_verified")) for k in ("api", "web")
        ),
        "repository_verified": all(
            bool(details.get(k, {}).get("repository_verified")) for k in ("api", "web")
        ),
        "tree_verified": all(
            bool(details.get(k, {}).get("tree_verified")) for k in ("api", "web")
        ),
        "dockerfile_blob_verified": all(
            bool(details.get(k, {}).get("dockerfile_blob_verified")) for k in ("api", "web")
        ),
        "provenance_revision_matched": all(
            bool(details.get(k, {}).get("provenance_revision_matched")) for k in ("api", "web")
        ),
        "subject_digest_matched": all(
            bool(details.get(k, {}).get("subject_digest_matched")) for k in ("api", "web")
        ),
        "images": details,
    }
    result.git_object_verified = all(
        bool(details.get(k, {}).get("git_object_verified")) for k in ("api", "web")
    ) and aggregate == "SOURCE_ATTRIBUTION_VERIFIED"


def check_cryptographic_status(
    base: Path,
    result: Result,
    manifests: dict[str, Any],
) -> None:
    provenance = manifests["provenance-manifest.json"]
    entries = provenance.get("attestations") or []
    details: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        att = _read_json_safe(base, entry.get("file"))
        sig_obj = entry.get("signature")
        attestation_has_sig = isinstance(att, dict) and bool(
            att.get("signatures") or att.get("dsseEnvelope")
        )
        sig_present = bool(
            entry.get("signature_verified") is True
            or isinstance(sig_obj, dict)
            or attestation_has_sig
        )
        sig_verified = False
        if (
            entry.get("signature_verified") is True
            and isinstance(sig_obj, dict)
            and sig_obj.get("verified") is True
            and isinstance(sig_obj.get("method"), str)
            and bool(sig_obj.get("method"))
            and isinstance(sig_obj.get("file"), str)
            and (base / str(sig_obj.get("file"))).is_file()
            and not (base / str(sig_obj.get("file"))).is_symlink()
        ):
            sig_verified = True
        trusted = bool(
            entry.get("trusted_identity_verified") is True
            and sig_verified
            and isinstance(entry.get("trusted_identity"), dict)
            and entry["trusted_identity"].get("verified") is True
            and isinstance(entry["trusted_identity"].get("issuer"), str)
            and bool(entry["trusted_identity"].get("issuer"))
            and isinstance(entry["trusted_identity"].get("subject"), str)
            and bool(entry["trusted_identity"].get("subject"))
        )
        key = str(entry.get("id") or entry.get("file") or "unknown")
        details[key] = {
            "signature_present": sig_present,
            "signature_verified": sig_verified,
            "trusted_identity_verified": trusted,
            "declared_status": entry.get("verification_status"),
        }
    if entries and all(
        d["signature_present"] and d["signature_verified"] and d["trusted_identity_verified"]
        for d in details.values()
    ):
        status = "CRYPTOGRAPHICALLY_VERIFIED"
    else:
        status = "UNVERIFIABLE"
    result.cryptographic_attestation = {
        "status": status,
        "signature_present": bool(details)
        and all(d["signature_present"] for d in details.values()),
        "signature_verified": bool(details)
        and all(d["signature_verified"] for d in details.values()),
        "trusted_identity_verified": bool(details)
        and all(d["trusted_identity_verified"] for d in details.values()),
        "attestations": details,
    }
    for key, detail in details.items():
        if (
            detail["declared_status"] == "CRYPTOGRAPHICALLY_VERIFIED"
            and status != "CRYPTOGRAPHICALLY_VERIFIED"
        ):
            result.fail(
                f"attestation[{key}]: declared CRYPTOGRAPHICALLY_VERIFIED without verified "
                "signature and trusted identity"
            )
    if (
        provenance.get("cryptographic_status") == "CRYPTOGRAPHICALLY_VERIFIED"
        and status != "CRYPTOGRAPHICALLY_VERIFIED"
    ):
        result.fail(
            "provenance-manifest: declared CRYPTOGRAPHICALLY_VERIFIED without verified signatures"
        )


# ---------------------------------------------------------------------------
# Entrypoints


def verify_evidence(
    evidence_dir: Path,
    *,
    strict: bool = False,
    verify_manifests: bool = True,
    verify_sboms: bool = True,
    verify_attestations: bool = True,
    verify_checksums: bool = True,
    git_dir: Path | None = None,
    candidate_commit: str | None = None,
    evidence_repo_path: str = PROVENANCE_REPO_PATH,
) -> Result:
    result = Result(strict=strict)
    if not evidence_dir.is_dir():
        raise InputError(f"evidence directory not found: {evidence_dir}")
    git_db = GitObjectDB(git_dir) if git_dir is not None else None
    manifests: dict[str, Any] | None = None
    if verify_manifests or verify_sboms or verify_attestations or verify_checksums:
        manifests = check_manifests(evidence_dir, result)
    if verify_attestations:
        check_attestations(evidence_dir, result, manifests)
    if verify_sboms:
        check_sboms(evidence_dir, result, manifests)
    if manifests is not None and verify_manifests:
        check_source_attribution(
            evidence_dir,
            result,
            manifests,
            git_db,
            candidate_commit,
            evidence_repo_path,
        )
        check_cryptographic_status(evidence_dir, result, manifests)
        if strict and result.source_attribution.get("status") != "SOURCE_ATTRIBUTION_VERIFIED":
            result.fail(
                "strict: source attribution proof level "
                f"{result.source_attribution.get('status')} is below SOURCE_ATTRIBUTION_VERIFIED"
            )
    if verify_checksums:
        required = check_required_evidence(
            evidence_dir,
            result,
            manifests,
            git_db=git_db,
            candidate_commit=candidate_commit,
            evidence_repo_path=evidence_repo_path,
        )
        check_checksums(evidence_dir, result, manifests, required)
    check_secrets(evidence_dir, result)
    return result


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "--evidence-dir",
        required=True,
        type=Path,
        help="Path to provenance-correction-01 directory",
    )
    p.add_argument(
        "--strict",
        action="store_true",
        help="Reject UNVERIFIABLE/FAILED key evidence with exit code 3",
    )
    p.add_argument(
        "--json-report",
        type=Path,
        default=None,
        help="Write machine-readable verification report to PATH",
    )
    p.add_argument("--verify-checksums", action="store_true", help="Verify SHA256SUMS and archive")
    p.add_argument("--verify-sbom", action="store_true", help="Verify SBOM files and bindings")
    p.add_argument(
        "--verify-manifests", action="store_true", help="Verify manifests and source attribution"
    )
    p.add_argument("--verify-attestations", action="store_true", help="Verify in-toto attestations")
    p.add_argument(
        "--git-dir",
        type=Path,
        default=None,
        help=(
            "Read-only local Git object database (directory or gitdir file) "
            "for source/Git tree checks"
        ),
    )
    p.add_argument(
        "--candidate-commit",
        default=None,
        help=(
            "40-char commit SHA containing the committed evidence tree "
            "(PR head / candidate commit)"
        ),
    )
    p.add_argument(
        "--evidence-repo-path",
        default=PROVENANCE_REPO_PATH,
        help="Repository-relative path to the evidence directory inside candidate commit",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code != 0 else 0

    selected = [
        args.verify_manifests,
        args.verify_sbom,
        args.verify_attestations,
        args.verify_checksums,
    ]
    all_enabled = not any(selected)
    flags = {
        "verify_manifests": args.verify_manifests or all_enabled,
        "verify_sboms": args.verify_sbom or all_enabled,
        "verify_attestations": args.verify_attestations or all_enabled,
        "verify_checksums": args.verify_checksums or all_enabled,
    }
    try:
        result = verify_evidence(
            args.evidence_dir,
            strict=args.strict,
            git_dir=args.git_dir,
            candidate_commit=args.candidate_commit,
            evidence_repo_path=args.evidence_repo_path,
            **flags,
        )
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if result.errors:
        exit_code = 1
    elif args.strict and result.unverifiable:
        exit_code = 3
    else:
        exit_code = 0

    report = {
        "schema_version": "1.1",
        "verifier_version": "1.1.0",
        "generated_at": _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evidence_dir": str(args.evidence_dir),
        "verification_scope": "COMMITTED_GIT_OBJECTS"
        if args.git_dir is not None and args.candidate_commit
        else "WORKTREE_ONLY",
        "candidate_commit": args.candidate_commit,
        "final_candidate_commit": args.candidate_commit,
        "git_object_db": str(args.git_dir) if args.git_dir is not None else None,
        "evidence_repo_path": args.evidence_repo_path,
        "strict": bool(args.strict),
        "checks_executed": result.checked,
        "exit_code": exit_code,
        "ok": exit_code == 0,
        "required_files": len(result.required_files),
        "required_worktree_files": result.required_worktree_count,
        "required_git_tree_files": result.required_git_tree_count,
        "required_archive_files": result.required_archive_count,
        "git_tree_verified": result.git_tree_verified,
        "git_object_verified": result.git_object_verified,
        "source_attribution": result.source_attribution,
        "cryptographic_attestation": result.cryptographic_attestation,
        "errors": result.errors,
        "warnings": result.warnings,
        "unverifiable": result.unverifiable,
    }
    if args.json_report is not None:
        try:
            args.json_report.parent.mkdir(parents=True, exist_ok=True)
            args.json_report.write_text(
                json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
        except OSError as exc:
            print(f"ERROR: cannot write json report: {exc}", file=sys.stderr)
            return 2

    if exit_code == 0:
        print(f"VERIFICATION PASSED ({result.checked} checks, strict={args.strict})")
    else:
        print(
            f"VERIFICATION FAILED (exit={exit_code}, {len(result.errors)} errors, "
            f"{len(result.unverifiable)} unverifiable)",
            file=sys.stderr,
        )
        for err in result.errors:
            print(f"  ERROR: {err}", file=sys.stderr)
        for item in result.unverifiable:
            print(f"  UNVERIFIABLE: {item}", file=sys.stderr)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
