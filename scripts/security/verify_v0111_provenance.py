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
import sys
import tarfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAX_JSON_BYTES = 50 * 1024 * 1024  # protect against absurdly large inputs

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

        sa = item.get("source_attribution") or {}
        require(
            sa.get("source_attribution_status") == "SOURCE_ATTRIBUTION_VERIFIED",
            result,
            f"image-manifest[{kind}]: source_attribution_status "
            "must be SOURCE_ATTRIBUTION_VERIFIED",
        )
        require(
            sa.get("verification_status") == "VERIFIED",
            result,
            f"image-manifest[{kind}]: source verification_status must be VERIFIED",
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
        require(
            isinstance(sa.get("dockerfile_path"), str) and sa["dockerfile_path"],
            result,
            f"image-manifest[{kind}]: dockerfile_path missing",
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
                if status == "VERIFIED":
                    require(
                        is_digest(bi.get("index_digest"))
                        and is_digest(bi.get("platform_manifest_digest")),
                        result,
                        f"image-manifest[{kind}] base image: cannot mark VERIFIED without digests",
                    )
                elif status in {"UNVERIFIABLE", "FAILED"}:
                    result.mark_unverifiable(
                        f"image-manifest[{kind}] base image status={status}: {bi.get('name')}"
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
                pi.get("source_attribution_status") == "SOURCE_ATTRIBUTION_VERIFIED",
                result,
                f"provenance-manifest[{kind}]: source_attribution_status must be VERIFIED",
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
    if provenance.get("verification_status") in {"UNVERIFIABLE", "FAILED"}:
        result.mark_unverifiable(
            f"provenance-manifest verification_status={provenance.get('verification_status')}"
        )
    else:
        require(
            provenance.get("verification_status") in {"VERIFIED", "PARTIALLY_VERIFIED"},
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
            src = base.parent / src_rel
            if not src.is_file():
                result.fail(f"historical original source missing: {src_rel}")
            else:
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
        status = entry.get("verification_status")
        if status in {"UNVERIFIABLE", "FAILED"}:
            result.mark_unverifiable(f"{label}: verification_status={status}")
        else:
            require(
                status in {"VERIFIED", "PARTIALLY_VERIFIED"},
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

        sbom_path = base / str(entry.get("file"))
        if sbom_path.is_file():
            require(
                sha256_file(sbom_path) == entry.get("sha256"),
                result,
                f"{label}: SBOM file sha256 mismatch",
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


def check_checksums(base: Path, result: Result, manifests: dict[str, Any] | None) -> None:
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

    # Verify archive + sidecar if declared in release manifest.
    if manifests:
        archive = manifests["release-manifest.json"].get("evidence_archive") or {}
        arc_rel = archive.get("path")
        sum_rel = archive.get("checksum_file")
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
            expected = sum_path.read_text(encoding="utf-8").split()[0]
            actual = sha256_file(arc_path)
            require(expected == actual, result, "archive: sha256 does not match sidecar")
            # Validate archive readability and safe member paths.
            try:
                with tarfile.open(arc_path, "r:gz") as tf:
                    names = tf.getnames()
                    for name in names:
                        if name.startswith("/") or ".." in Path(name).parts:
                            result.fail(f"archive: unsafe member path: {name}")
                    require(
                        "checksums/SHA256SUMS" in names,
                        result,
                        "archive: missing checksums/SHA256SUMS",
                    )
                    require(
                        "manifests/provenance-manifest.json" in names,
                        result,
                        "archive: missing manifests/provenance-manifest.json",
                    )
                    if "checksums/SHA256SUMS" in names:
                        member = tf.extractfile("checksums/SHA256SUMS")
                        if member is None:
                            result.fail("archive: cannot read checksums/SHA256SUMS")
                        else:
                            arc_cs = member.read()
                            require(
                                arc_cs == cs_path.read_bytes(),
                                result,
                                "archive: checksums/SHA256SUMS differs from on-disk checksums",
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
# Entrypoints


def verify_evidence(
    evidence_dir: Path,
    *,
    strict: bool = False,
    verify_manifests: bool = True,
    verify_sboms: bool = True,
    verify_attestations: bool = True,
    verify_checksums: bool = True,
) -> Result:
    result = Result()
    if not evidence_dir.is_dir():
        raise InputError(f"evidence directory not found: {evidence_dir}")
    manifests: dict[str, Any] | None = None
    if verify_manifests or verify_sboms or verify_attestations or verify_checksums:
        manifests = check_manifests(evidence_dir, result)
    if verify_attestations:
        check_attestations(evidence_dir, result, manifests)
    if verify_sboms:
        check_sboms(evidence_dir, result, manifests)
    if verify_checksums:
        check_checksums(evidence_dir, result, manifests)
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
        result = verify_evidence(args.evidence_dir, strict=args.strict, **flags)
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
        "schema_version": "1.0",
        "generated_at": _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evidence_dir": str(args.evidence_dir),
        "strict": bool(args.strict),
        "checks_executed": result.checked,
        "exit_code": exit_code,
        "ok": exit_code == 0,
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
