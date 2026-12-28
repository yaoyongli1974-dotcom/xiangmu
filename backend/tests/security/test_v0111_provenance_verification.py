"""Tests for scripts/security/verify_v0111_provenance.py.

All tests use synthetic temporary evidence directories; no Docker, Git,
PostgreSQL, Redis or network access is required.
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SECURITY_SCRIPTS = REPO_ROOT / "scripts" / "security"
if str(SECURITY_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SECURITY_SCRIPTS))

import verify_v0111_provenance as verifier  # noqa: E402


@pytest.fixture(autouse=True)
def clean_state():
    """Override backend/tests/conftest.py DB fixture: these tests are pure offline."""
    yield


@pytest.fixture(autouse=True)
def reset_redis_degraded_state():
    """Override conftest Redis fixture; no app/Redis imports needed."""
    yield


API_D = "sha256:" + "a" * 64
API_M = "sha256:" + "b" * 64
API_C = "sha256:" + "c" * 64
WEB_D = "sha256:" + "d" * 64
WEB_M = "sha256:" + "e" * 64
WEB_C = "sha256:" + "f" * 64
HIST_API_D = "sha256:" + "1" * 64
HIST_API_M = "sha256:" + "2" * 64
HIST_WEB_D = "sha256:" + "3" * 64
HIST_WEB_M = "sha256:" + "4" * 64
BASE_INDEX = "sha256:" + "5" * 64
BASE_PLAT = "sha256:" + "6" * 64
SRC_COMMIT = "1" * 40
MAIN_BASE = "2" * 40
TREE = "3" * 40
HIST_VCS = "4" * 40
VCS_SOURCE = "https://github.com/example/repo.git"
GENERATED_AT = "2026-12-27T00:00:00Z"
HIST_API_PROV = "evidence/original/api-original-provenance-attestation.json"
HIST_WEB_PROV = "evidence/original/web-original-provenance-attestation.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_blob(path: Path) -> str:
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def _prov_att(subject_manifest: str, commit: str, dockerfile: str = "Dockerfile.api") -> dict:
    return {
        "_type": "https://in-toto.io/Statement/v1",
        "predicateType": "https://slsa.dev/provenance/v1",
        "subject": [
            {"name": "pkg:docker/fixture", "digest": {"sha256": subject_manifest.split(":")[1]}}
        ],
        "predicate": {
            "buildDefinition": {
                "buildType": "https://github.com/moby/buildkit/blob/master/docs/attestations/slsa-definitions.md",
                "externalParameters": {
                    "request": {
                        "root": {
                            "request": {
                                "args": {
                                    "vcs:revision": commit,
                                    "vcs:source": VCS_SOURCE,
                                }
                            }
                        }
                    }
                },
                "resolvedDependencies": [
                    {
                        "uri": "pkg:docker/example@tag?platform=linux%2Famd64",
                        "digest": {"sha256": BASE_INDEX.split(":")[1]},
                    },
                    {"uri": "pkg:docker/docker/dockerfile@1.7", "digest": {"sha256": "9" * 64}},
                ],
            }
        },
    }


def _sbom_att(subject_manifest: str) -> dict:
    return {
        "_type": "https://in-toto.io/Statement/v1",
        "predicateType": "https://spdx.dev/Document",
        "subject": [
            {"name": "pkg:docker/fixture", "digest": {"sha256": subject_manifest.split(":")[1]}}
        ],
        "predicate": {"spdxVersion": "SPDX-2.3"},
    }


def _spdx(name: str, created: str = "2026-12-26T00:00:00Z") -> dict:
    return {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": name,
        "documentNamespace": f"https://example.invalid/{name}",
        "creationInfo": {
            "creators": ["Organization: Anchore, Inc", "Tool: syft-v1.57.2"],
            "created": created,
        },
        "packages": [{"name": "pkg-a", "SPDXID": "SPDXRef-1", "versionInfo": "1.0"}],
    }


def _git(repo: Path, *args: str) -> str:
    env = {
        **__import__("os").environ,
        "GIT_AUTHOR_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
        "GIT_AUTHOR_DATE": "2026-12-27T00:00:00Z",
        "GIT_COMMITTER_DATE": "2026-12-27T00:00:00Z",
    }
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr}")
    return proc.stdout


def _write_required_list(base: Path) -> None:
    files = []
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(base)).replace("\\", "/")
        if rel.startswith("evidence/archive/") or rel == "checksums/SHA256SUMS":
            continue
        if rel == "evidence/REQUIRED_EVIDENCE_FILES.md":
            continue
        files.append(rel)
    row = "| `{rel}` | fixture evidence | fixture | yes | yes | yes | fixture manifest |"
    lines = [
        "# Required Evidence Files (fixture)",
        "",
        "| Path | Purpose | Source | In Git | In SHA256SUMS | In Archive | Manifest reference |",
        "|---|---|---|---|---|---|---|",
    ]
    for rel in files:
        lines.append(row.format(rel=rel))
    lines.append(row.format(rel="evidence/REQUIRED_EVIDENCE_FILES.md"))
    lines.append(
        "| `checksums/SHA256SUMS` | fixture checksums | fixture | yes | no | yes | "
        "fixture manifest |"
    )
    lines.append(
        f"| `{base_archive_rel}` | fixture archive | fixture | yes | no | no | fixture manifest |"
    )
    lines.append(
        f"| `{base_archive_rel}.sha256` | fixture archive sidecar | fixture | yes | no | no | "
        "fixture manifest |"
    )
    (base / "evidence" / "REQUIRED_EVIDENCE_FILES.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


base_archive_rel = "evidence/archive/fixture-evidence.tar.gz"


def make_evidence(tmp_path: Path):
    base = tmp_path / "security" / "provenance-correction-01"
    ev = base / "evidence"
    meta = {}

    # Dockerfiles (copies) for blob/sha verification.
    api_df = ev / "build" / "Dockerfile.api"
    web_df = ev / "build" / "Dockerfile.web"
    _write(api_df, "FROM python:3.13-alpine\n")
    _write(web_df, "FROM nginx:1.29-alpine\n")
    api_blob, api_sha = _git_blob(api_df), _sha(api_df)
    web_blob, web_sha = _git_blob(web_df), _sha(web_df)

    # Real temporary Git repository: main baseline -> source commit -> evidence candidate commit.
    global SRC_COMMIT, MAIN_BASE, TREE
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "fixture@example.invalid")
    _git(repo, "config", "user.name", "Fixture")
    _git(repo, "remote", "add", "origin", VCS_SOURCE)
    _git(repo, "commit", "--allow-empty", "-q", "-m", "main baseline")
    MAIN_BASE = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "deploy").mkdir()
    shutil.copyfile(api_df, repo / "deploy" / "Dockerfile.api")
    shutil.copyfile(web_df, repo / "deploy" / "Dockerfile.web")
    _git(repo, "add", "deploy/Dockerfile.api", "deploy/Dockerfile.web")
    _git(repo, "commit", "-q", "-m", "source commit")
    SRC_COMMIT = _git(repo, "rev-parse", "HEAD").strip()
    TREE = _git(repo, "rev-parse", "HEAD^{tree}").strip()

    # Provenance / SBOM attestations.
    _dump(
        ev / "build" / "api-provenance-attestation.json",
        _prov_att(API_M, SRC_COMMIT, "Dockerfile.api"),
    )
    _dump(
        ev / "build" / "web-provenance-attestation.json",
        _prov_att(WEB_M, SRC_COMMIT, "Dockerfile.web"),
    )
    _dump(
        ev / "original" / "api-original-provenance-attestation.json",
        _prov_att(HIST_API_M, HIST_VCS),
    )
    _dump(
        ev / "original" / "web-original-provenance-attestation.json",
        _prov_att(HIST_WEB_M, HIST_VCS),
    )

    # SPDX + attestations + bindings for candidate and historical SBOMs.
    for kind, digest, manifest_digest, name in [
        ("api", API_D, API_M, "api-new"),
        ("web", WEB_D, WEB_M, "web-new"),
    ]:
        sbom_path = ev / "sbom" / f"{kind}-image.spdx.json"
        _dump(sbom_path, _spdx(name))
        _dump(ev / "sbom" / f"{kind}-sbom-attestation.json", _sbom_att(manifest_digest))
        binding = {
            "schema_version": "1.0",
            "generated_at": GENERATED_AT,
            "image": {
                "repository": f"local/xiangmu-{kind}",
                "tag": "fixture",
                "digest": digest,
                "index_digest": digest,
                "platform_manifest_digest": manifest_digest,
                "platform": "linux/amd64",
            },
            "sbom": {
                "file": f"evidence/sbom/{kind}-image.spdx.json",
                "format": "SPDX-2.3",
                "sha256": _sha(sbom_path),
                "packages": 1,
                "generated_at": "2026-12-26T00:00:00Z",
            },
            "generator": {"name": "syft", "version": "1.57.2"},
            "attestation": {
                "file": f"evidence/sbom/{kind}-sbom-attestation.json",
                "predicate_type": "https://spdx.dev/Document",
                "subject_digest": manifest_digest,
                "signature_verified": False,
            },
            "binding_type": "buildkit-sbom-attestation+external-digest-and-file-hash-reference",
            "cryptographic_attestation": False,
            "verification_status": "PARTIALLY_VERIFIED",
        }
        _dump(ev / "sbom" / f"{kind}-sbom-binding.json", binding)

    for kind, digest, manifest_digest, name, created in [
        ("api", HIST_API_D, HIST_API_M, "api-hist", "2026-12-25T08:22:01Z"),
        ("web", HIST_WEB_D, HIST_WEB_M, "web-hist", "2026-12-25T08:22:04Z"),
    ]:
        sbom_path = ev / "original" / f"{kind}-original-image.spdx.json"
        _dump(sbom_path, _spdx(name, created))
        binding = {
            "schema_version": "1.0",
            "generated_at": GENERATED_AT,
            "image": {
                "repository": f"local/xiangmu-{kind}",
                "tag": "sec",
                "digest": digest,
                "index_digest": digest,
                "platform_manifest_digest": manifest_digest,
                "platform": "linux/amd64",
            },
            "sbom": {
                "file": f"evidence/original/{kind}-original-image.spdx.json",
                "format": "SPDX-2.3",
                "sha256": _sha(sbom_path),
                "packages": 1,
                "generated_at": created,
            },
            "generator": {"name": "syft", "version": "1.31.0"},
            "attestation": None,
            "binding_type": "external-digest-and-file-hash-reference",
            "cryptographic_attestation": False,
            "verification_status": "PARTIALLY_VERIFIED",
        }
        _dump(ev / "sbom" / f"{kind}-historical-sbom-binding.json", binding)

    # Minimal referenced metadata / scan files.
    for kind in ("api", "web"):
        _dump(
            ev / "images" / f"{kind}-image-inspect.json",
            [{"Id": API_D if kind == "api" else WEB_D}],
        )
        _dump(
            ev / "images" / f"{kind}-index-descriptor.json",
            {
                "index_digest": API_D if kind == "api" else WEB_D,
                "image_manifest_digest": API_M if kind == "api" else WEB_M,
                "platform": {"os": "linux", "architecture": "amd64"},
            },
        )
    for kind in ("api", "web"):
        _dump(ev / "scans" / f"{kind}-trivy.json", {"Results": []})
        _write(ev / "scans" / f"{kind}-trivy.txt", "no vulnerabilities\n")

    # Historical original copies + original source locations under security/.
    hist_sources = [
        (
            "evidence/original/api-original-trivy.json",
            "candidate/api-trivy.json",
            '{"historical":"api"}',
        ),
        (
            "evidence/original/web-original-trivy.json",
            "candidate/web-trivy.json",
            '{"historical":"web"}',
        ),
    ]
    hist_entries = []
    for copy_rel, src_rel, content in hist_sources:
        _write(base / copy_rel, content)
        src = base.parent / src_rel
        _write(src, content)
        hist_entries.append(
            {"path": copy_rel, "source_path": src_rel, "sha256": _sha(base / copy_rel)}
        )

    # Image manifest.
    image_manifest = {
        "schema_version": "1.0",
        "generated_at": GENERATED_AT,
        "project": "xiangmu",
        "target_version": "0.11.1",
        "evidence_type": "candidate-container-provenance",
        "images": {
            "api": {
                "role": "candidate",
                "repository": "local/xiangmu-api",
                "tag": "fixture",
                "digest": API_D,
                "index_digest": API_D,
                "platform_manifest_digest": API_M,
                "config_digest": API_C,
                "platform": "linux/amd64",
                "image_inspect_file": "evidence/images/api-image-inspect.json",
                "descriptor_file": "evidence/images/api-index-descriptor.json",
                "source_attribution": {
                    "source_commit": SRC_COMMIT,
                    "source_ref": "PR #47 head",
                    "main_baseline": MAIN_BASE,
                    "pr_number": 47,
                    "pr_head": SRC_COMMIT,
                    "dockerfile_path": "deploy/Dockerfile.api",
                    "dockerfile_blob_sha": api_blob,
                    "dockerfile_sha256": api_sha,
                    "build_context_commit": SRC_COMMIT,
                    "build_context_tree": TREE,
                    "build_context_clean": True,
                    "provenance_attestation_file": "evidence/build/api-provenance-attestation.json",
                    "provenance_subject_digest": API_M,
                    "provenance_predicate_type": "https://slsa.dev/provenance/v1",
                    "provenance_vcs_revision": SRC_COMMIT,
                    "provenance_vcs_source": VCS_SOURCE,
                    "provenance_signature_verified": False,
                    "provenance_source": "buildkit-local-build",
                    "source_attribution_status": "SOURCE_ATTRIBUTION_VERIFIED",
                    "status": "SOURCE_ATTRIBUTION_VERIFIED",
                },
                "base_images": [
                    {
                        "name": "python:3.13-alpine",
                        "requested_reference": "python:3.13-alpine",
                        "resolved_reference": f"docker.io/library/python@{BASE_INDEX}",
                        "registry": "docker.io",
                        "repository": "library/python",
                        "index_digest": BASE_INDEX,
                        "platform": "linux/amd64",
                        "platform_manifest_digest": BASE_PLAT,
                        "resolution_timestamp": "2026-12-27T00:00:00Z",
                        "resolution_source": "buildkit-provenance-materials",
                        "verification_status": "FIELD_CONSISTENT",
                        "attestation_signature_verified": False,
                    }
                ],
                "security_scan": {
                    "file": "evidence/scans/api-trivy.json",
                    "text_file": "evidence/scans/api-trivy.txt",
                    "digest": API_D,
                    "tool": "trivy 0.77.0",
                    "critical": 0,
                    "high": 0,
                    "medium": 0,
                    "low": 0,
                    "unknown": 0,
                    "unique_cve": 0,
                },
            },
            "web": {
                "role": "candidate",
                "repository": "local/xiangmu-web",
                "tag": "fixture",
                "digest": WEB_D,
                "index_digest": WEB_D,
                "platform_manifest_digest": WEB_M,
                "config_digest": WEB_C,
                "platform": "linux/amd64",
                "image_inspect_file": "evidence/images/web-image-inspect.json",
                "descriptor_file": "evidence/images/web-index-descriptor.json",
                "source_attribution": {
                    "source_commit": SRC_COMMIT,
                    "source_ref": "PR #47 head",
                    "main_baseline": MAIN_BASE,
                    "pr_number": 47,
                    "pr_head": SRC_COMMIT,
                    "dockerfile_path": "deploy/Dockerfile.web",
                    "dockerfile_blob_sha": web_blob,
                    "dockerfile_sha256": web_sha,
                    "build_context_commit": SRC_COMMIT,
                    "build_context_tree": TREE,
                    "build_context_clean": True,
                    "provenance_attestation_file": "evidence/build/web-provenance-attestation.json",
                    "provenance_subject_digest": WEB_M,
                    "provenance_predicate_type": "https://slsa.dev/provenance/v1",
                    "provenance_vcs_revision": SRC_COMMIT,
                    "provenance_vcs_source": VCS_SOURCE,
                    "provenance_signature_verified": False,
                    "provenance_source": "buildkit-local-build",
                    "source_attribution_status": "SOURCE_ATTRIBUTION_VERIFIED",
                    "status": "SOURCE_ATTRIBUTION_VERIFIED",
                },
                "base_images": [
                    {
                        "name": "nginx:1.29-alpine",
                        "requested_reference": "nginx:1.29-alpine",
                        "resolved_reference": f"docker.io/library/nginx@{BASE_INDEX}",
                        "registry": "docker.io",
                        "repository": "library/nginx",
                        "index_digest": BASE_INDEX,
                        "platform": "linux/amd64",
                        "platform_manifest_digest": BASE_PLAT,
                        "resolution_timestamp": "2026-12-27T00:00:00Z",
                        "resolution_source": "buildkit-provenance-materials",
                        "verification_status": "FIELD_CONSISTENT",
                        "attestation_signature_verified": False,
                    }
                ],
                "security_scan": {
                    "file": "evidence/scans/web-trivy.json",
                    "text_file": "evidence/scans/web-trivy.txt",
                    "digest": WEB_D,
                    "tool": "trivy 0.77.0",
                    "critical": 0,
                    "high": 0,
                    "medium": 0,
                    "low": 0,
                    "unknown": 0,
                    "unique_cve": 0,
                },
            },
        },
        "historical_images": {
            "api": {
                "role": "historical-superseded",
                "digest": HIST_API_D,
                "index_digest": HIST_API_D,
                "platform_manifest_digest": HIST_API_M,
                "config_digest": API_C,
                "platform": "linux/amd64",
                "provenance_attestation_file": HIST_API_PROV,
                "provenance_subject_digest": HIST_API_M,
                "provenance_predicate_type": "https://slsa.dev/provenance/v1",
                "provenance_vcs_revision": HIST_VCS,
                "provenance_vcs_source": VCS_SOURCE,
                "provenance_signature_verified": False,
                "source_commit": None,
                "source_attribution_status": "SOURCE_ATTRIBUTION_PARTIAL",
                "verification_status": "PARTIALLY_VERIFIED",
                "superseded_by": API_D,
            },
            "web": {
                "role": "historical-superseded",
                "digest": HIST_WEB_D,
                "index_digest": HIST_WEB_D,
                "platform_manifest_digest": HIST_WEB_M,
                "config_digest": WEB_C,
                "platform": "linux/amd64",
                "provenance_attestation_file": HIST_WEB_PROV,
                "provenance_subject_digest": HIST_WEB_M,
                "provenance_predicate_type": "https://slsa.dev/provenance/v1",
                "provenance_vcs_revision": HIST_VCS,
                "provenance_vcs_source": VCS_SOURCE,
                "provenance_signature_verified": False,
                "source_commit": None,
                "source_attribution_status": "SOURCE_ATTRIBUTION_PARTIAL",
                "verification_status": "PARTIALLY_VERIFIED",
                "superseded_by": WEB_D,
            },
        },
    }
    _dump(base / "manifests" / "image-manifest.json", image_manifest)

    sbom_manifest = {
        "schema_version": "1.0",
        "generated_at": GENERATED_AT,
        "project": "xiangmu",
        "sboms": {
            "api": {
                "file": "evidence/sbom/api-image.spdx.json",
                "format": "SPDX-2.3",
                "generator": {"name": "syft", "version": "1.57.2"},
                "generated_at": "2026-12-26T00:00:00Z",
                "sha256": _sha(ev / "sbom" / "api-image.spdx.json"),
                "packages": 1,
                "image_digest": API_D,
                "image_index_digest": API_D,
                "image_manifest_digest": API_M,
                "binding_file": "evidence/sbom/api-sbom-binding.json",
                "binding_type": "buildkit-sbom-attestation+external-digest-and-file-hash-reference",
                "attestation_file": "evidence/sbom/api-sbom-attestation.json",
                "attestation_subject_digest": API_M,
                "cryptographic_attestation": False,
                "verification_status": "PARTIALLY_VERIFIED",
            },
            "web": {
                "file": "evidence/sbom/web-image.spdx.json",
                "format": "SPDX-2.3",
                "generator": {"name": "syft", "version": "1.57.2"},
                "generated_at": "2026-12-26T00:00:00Z",
                "sha256": _sha(ev / "sbom" / "web-image.spdx.json"),
                "packages": 1,
                "image_digest": WEB_D,
                "image_index_digest": WEB_D,
                "image_manifest_digest": WEB_M,
                "binding_file": "evidence/sbom/web-sbom-binding.json",
                "binding_type": "buildkit-sbom-attestation+external-digest-and-file-hash-reference",
                "attestation_file": "evidence/sbom/web-sbom-attestation.json",
                "attestation_subject_digest": WEB_M,
                "cryptographic_attestation": False,
                "verification_status": "PARTIALLY_VERIFIED",
            },
        },
        "historical_sboms": {
            "api": {
                "file": "evidence/original/api-original-image.spdx.json",
                "format": "SPDX-2.3",
                "generator": {"name": "syft", "version": "1.31.0"},
                "generated_at": "2026-12-25T08:22:01Z",
                "sha256": _sha(ev / "original" / "api-original-image.spdx.json"),
                "packages": 1,
                "image_digest": HIST_API_D,
                "binding_file": "evidence/sbom/api-historical-sbom-binding.json",
                "binding_type": "external-digest-and-file-hash-reference",
                "attestation_file": None,
                "cryptographic_attestation": False,
                "verification_status": "PARTIALLY_VERIFIED",
            },
            "web": {
                "file": "evidence/original/web-original-image.spdx.json",
                "format": "SPDX-2.3",
                "generator": {"name": "syft", "version": "1.31.0"},
                "generated_at": "2026-12-25T08:22:04Z",
                "sha256": _sha(ev / "original" / "web-original-image.spdx.json"),
                "packages": 1,
                "image_digest": HIST_WEB_D,
                "binding_file": "evidence/sbom/web-historical-sbom-binding.json",
                "binding_type": "external-digest-and-file-hash-reference",
                "attestation_file": None,
                "cryptographic_attestation": False,
                "verification_status": "PARTIALLY_VERIFIED",
            },
        },
    }
    _dump(base / "manifests" / "sbom-manifest.json", sbom_manifest)

    archive_rel = "evidence/archive/fixture-evidence.tar.gz"
    archive_sum_rel = archive_rel + ".sha256"
    release_manifest = {
        "schema_version": "1.0",
        "generated_at": GENERATED_AT,
        "project": "xiangmu",
        "release_version": "0.11.1",
        "tag_name": "v0.11.1",
        "tag_object_sha": "5" * 40,
        "tag_peeled_commit": MAIN_BASE,
        "main_baseline": MAIN_BASE,
        "pr": {
            "number": 47,
            "state": "OPEN",
            "head_sha": SRC_COMMIT,
            "base_sha": MAIN_BASE,
            "merged": False,
        },
        "release_status": "NOT_RELEASED",
        "release_authorized": False,
        "tag_mutation_authorized": False,
        "registry_push_authorized": False,
        "images": {
            "api": {
                "digest": API_D,
                "index_digest": API_D,
                "platform_manifest_digest": API_M,
                "source_commit": SRC_COMMIT,
                "source_attribution_status": "SOURCE_ATTRIBUTION_VERIFIED",
            },
            "web": {
                "digest": WEB_D,
                "index_digest": WEB_D,
                "platform_manifest_digest": WEB_M,
                "source_commit": SRC_COMMIT,
                "source_attribution_status": "SOURCE_ATTRIBUTION_VERIFIED",
            },
        },
        "historical_images": {
            "api": {
                "digest": HIST_API_D,
                "source_attribution_status": "SOURCE_ATTRIBUTION_PARTIAL",
                "superseded_by": API_D,
            },
            "web": {
                "digest": HIST_WEB_D,
                "source_attribution_status": "SOURCE_ATTRIBUTION_PARTIAL",
                "superseded_by": WEB_D,
            },
        },
        "sbom_files": [
            "evidence/sbom/api-image.spdx.json",
            "evidence/sbom/web-image.spdx.json",
            "evidence/sbom/api-sbom-binding.json",
            "evidence/sbom/web-sbom-binding.json",
        ],
        "scan_files": [
            "evidence/scans/api-trivy.json",
            "evidence/scans/api-trivy.txt",
            "evidence/scans/web-trivy.json",
            "evidence/scans/web-trivy.txt",
        ],
        "provenance_manifest": "manifests/provenance-manifest.json",
        "image_manifest": "manifests/image-manifest.json",
        "sbom_manifest": "manifests/sbom-manifest.json",
        "checksums_file": "checksums/SHA256SUMS",
        "evidence_archive": {"path": archive_rel, "checksum_file": archive_sum_rel},
        "historical_original_evidence": hist_entries,
        "validation_report": "VALIDATION_REPORT.md",
    }
    _dump(base / "manifests" / "release-manifest.json", release_manifest)

    # Evidence files list (all files under evidence excluding archive).
    ev_files = []
    for p in sorted(ev.rglob("*")):
        if p.is_file() and "archive" not in p.relative_to(ev).parts:
            rel = str(p.relative_to(base)).replace("\\", "/")
            ev_files.append({"path": rel, "sha256": _sha(p), "size": p.stat().st_size})

    provenance_manifest = {
        "schema_version": "1.0",
        "project": "xiangmu",
        "target_version": "0.11.1",
        "evidence_type": "candidate-container-provenance",
        "generated_at": GENERATED_AT,
        "repository": "https://github.com/example/repo",
        "git": {
            "main_baseline": MAIN_BASE,
            "pr_number": 47,
            "pr_head": SRC_COMMIT,
            "source_commit": SRC_COMMIT,
            "source_tree": TREE,
            "tag_object_sha": "5" * 40,
            "tag_peeled_commit": MAIN_BASE,
        },
        "images": [
            {
                "id": "api",
                "digest": API_D,
                "index_digest": API_D,
                "platform_manifest_digest": API_M,
                "platform": "linux/amd64",
                "source_commit": SRC_COMMIT,
                "dockerfile_blob_sha": api_blob,
                "build_context_clean": True,
                "build_context_tree": TREE,
                "provenance_attestation_file": "evidence/build/api-provenance-attestation.json",
                "provenance_subject_digest": API_M,
                "source_attribution_status": "SOURCE_ATTRIBUTION_VERIFIED",
                "status": "SOURCE_ATTRIBUTION_VERIFIED",
            },
            {
                "id": "web",
                "digest": WEB_D,
                "index_digest": WEB_D,
                "platform_manifest_digest": WEB_M,
                "platform": "linux/amd64",
                "source_commit": SRC_COMMIT,
                "dockerfile_blob_sha": web_blob,
                "build_context_clean": True,
                "build_context_tree": TREE,
                "provenance_attestation_file": "evidence/build/web-provenance-attestation.json",
                "provenance_subject_digest": WEB_M,
                "source_attribution_status": "SOURCE_ATTRIBUTION_VERIFIED",
                "status": "SOURCE_ATTRIBUTION_VERIFIED",
            },
        ],
        "historical_images": [
            {
                "id": "api",
                "digest": HIST_API_D,
                "index_digest": HIST_API_D,
                "platform_manifest_digest": HIST_API_M,
                "source_commit": None,
                "source_commit_verification": "UNVERIFIABLE",
                "provenance_vcs_revision": HIST_VCS,
                "source_attribution_status": "SOURCE_ATTRIBUTION_PARTIAL",
                "verification_status": "PARTIALLY_VERIFIED",
                "superseded_by": API_D,
                "provenance_attestation_file": HIST_API_PROV,
                "provenance_subject_digest": HIST_API_M,
            },
            {
                "id": "web",
                "digest": HIST_WEB_D,
                "index_digest": HIST_WEB_D,
                "platform_manifest_digest": HIST_WEB_M,
                "source_commit": None,
                "source_commit_verification": "UNVERIFIABLE",
                "provenance_vcs_revision": HIST_VCS,
                "source_attribution_status": "SOURCE_ATTRIBUTION_PARTIAL",
                "verification_status": "PARTIALLY_VERIFIED",
                "superseded_by": WEB_D,
                "provenance_attestation_file": HIST_WEB_PROV,
                "provenance_subject_digest": HIST_WEB_M,
            },
        ],
        "sboms": [
            {
                "id": "api",
                "file": "evidence/sbom/api-image.spdx.json",
                "sha256": _sha(ev / "sbom" / "api-image.spdx.json"),
                "image_digest": API_D,
                "binding_file": "evidence/sbom/api-sbom-binding.json",
                "binding_type": "buildkit-sbom-attestation+external-digest-and-file-hash-reference",
                "attestation_file": "evidence/sbom/api-sbom-attestation.json",
                "cryptographic_attestation": False,
                "verification_status": "PARTIALLY_VERIFIED",
            },
            {
                "id": "web",
                "file": "evidence/sbom/web-image.spdx.json",
                "sha256": _sha(ev / "sbom" / "web-image.spdx.json"),
                "image_digest": WEB_D,
                "binding_file": "evidence/sbom/web-sbom-binding.json",
                "binding_type": "buildkit-sbom-attestation+external-digest-and-file-hash-reference",
                "attestation_file": "evidence/sbom/web-sbom-attestation.json",
                "cryptographic_attestation": False,
                "verification_status": "PARTIALLY_VERIFIED",
            },
        ],
        "attestations": [
            {
                "id": "api-provenance",
                "image_id": "api",
                "file": "evidence/build/api-provenance-attestation.json",
                "predicate_type": "https://slsa.dev/provenance/v1",
                "subject_digest": API_M,
                "signature_verified": False,
                "source": "buildkit-local-build",
                "verification_status": "PARTIALLY_VERIFIED",
            },
            {
                "id": "web-provenance",
                "image_id": "web",
                "file": "evidence/build/web-provenance-attestation.json",
                "predicate_type": "https://slsa.dev/provenance/v1",
                "subject_digest": WEB_M,
                "signature_verified": False,
                "source": "buildkit-local-build",
                "verification_status": "PARTIALLY_VERIFIED",
            },
            {
                "id": "api-sbom",
                "image_id": "api",
                "file": "evidence/sbom/api-sbom-attestation.json",
                "predicate_type": "https://spdx.dev/Document",
                "subject_digest": API_M,
                "signature_verified": False,
                "source": "buildkit-local-build",
                "verification_status": "PARTIALLY_VERIFIED",
            },
            {
                "id": "web-sbom",
                "image_id": "web",
                "file": "evidence/sbom/web-sbom-attestation.json",
                "predicate_type": "https://spdx.dev/Document",
                "subject_digest": WEB_M,
                "signature_verified": False,
                "source": "buildkit-local-build",
                "verification_status": "PARTIALLY_VERIFIED",
            },
        ],
        "security_scans": [
            {
                "image_id": "api",
                "digest": API_D,
                "file": "evidence/scans/api-trivy.json",
                "text_file": "evidence/scans/api-trivy.txt",
                "tool": "trivy 0.77.0",
                "counts": {"critical": 0, "high": 0, "medium": 0, "low": 0, "unknown": 0},
                "unique_cve": 0,
                "verification_status": "FIELD_CONSISTENT",
            },
            {
                "image_id": "web",
                "digest": WEB_D,
                "file": "evidence/scans/web-trivy.json",
                "text_file": "evidence/scans/web-trivy.txt",
                "tool": "trivy 0.77.0",
                "counts": {"critical": 0, "high": 0, "medium": 0, "low": 0, "unknown": 0},
                "unique_cve": 0,
                "verification_status": "FIELD_CONSISTENT",
            },
        ],
        "historical_original_evidence": hist_entries,
        "required_evidence_file": "evidence/REQUIRED_EVIDENCE_FILES.md",
        "evidence_files": ev_files,
        "checksums_file": "checksums/SHA256SUMS",
        "evidence_archive": {"path": archive_rel, "checksum_file": archive_sum_rel},
        "verification_status": "PARTIALLY_VERIFIED",
        "release_authorized": False,
    }
    _dump(base / "manifests" / "provenance-manifest.json", provenance_manifest)

    # Validation report file required by release-manifest path reference.
    _write(base / "VALIDATION_REPORT.md", "# fixture validation report\n")

    _write_required_list(base)
    # Add the required list itself to provenance evidence_files before hashing/archive.
    pp = base / "manifests" / "provenance-manifest.json"
    pm = _load(pp)
    req_rel = "evidence/REQUIRED_EVIDENCE_FILES.md"
    pm["evidence_files"] = [
        e for e in pm["evidence_files"] if e.get("path") != req_rel
    ] + [
        {
            "path": req_rel,
            "sha256": _sha(base / req_rel),
            "size": (base / req_rel).stat().st_size,
        }
    ]
    _save(pp, pm)

    _rebuild_checksums_and_archive(base)

    # Commit the completed evidence set as a distinct candidate evidence commit.
    repo_ev = repo / "docs" / "releases" / "v0.11.1" / "security" / "provenance-correction-01"
    shutil.copytree(base, repo_ev, dirs_exist_ok=True)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "candidate evidence")
    candidate_commit = _git(repo, "rev-parse", "HEAD").strip()
    meta.update(
        {
            "base": base,
            "ev": ev,
            "api_blob": api_blob,
            "web_blob": web_blob,
            "archive": archive_rel,
            "archive_sum": archive_sum_rel,
            "git_dir": repo / ".git",
            "repo": repo,
            "source_commit": SRC_COMMIT,
            "main_base": MAIN_BASE,
            "tree": TREE,
            "candidate_commit": candidate_commit,
        }
    )
    return meta


def _rebuild_checksums_and_archive(base: Path) -> None:
    """Generate checksums/SHA256SUMS and evidence/archive tar.gz + sidecar."""
    cs = base / "checksums" / "SHA256SUMS"
    cs.parent.mkdir(parents=True, exist_ok=True)
    entries = []
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(base)).replace("\\", "/")
        if rel == "checksums/SHA256SUMS" or rel.startswith("evidence/archive/"):
            continue
        entries.append((rel, _sha(p)))
    cs.write_text("\n".join(f"{h}  {rel}" for rel, h in sorted(entries)) + "\n", encoding="utf-8")
    archive_dir = base / "evidence" / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)
    arc = archive_dir / "fixture-evidence.tar.gz"
    with tarfile.open(arc, "w:gz") as tf:
        for rel, _ in sorted(entries):
            tf.add(base / rel, arcname=rel)
        tf.add(cs, arcname="checksums/SHA256SUMS")
    (archive_dir / (arc.name + ".sha256")).write_text(
        f"{_sha(arc)}  {arc.name}\n", encoding="utf-8"
    )


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _save(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _errors(result) -> list[str]:
    return result.errors


def _assert_error(result, substr: str) -> None:
    assert not result.ok(), f"expected failure containing {substr!r}"
    assert any(substr in e for e in result.errors), result.errors


# ---------------------------------------------------------------------------
# Tests


def test_full_chain_passes_strict_cli(tmp_path):
    meta = make_evidence(tmp_path)
    report = tmp_path / "report.json"
    rc = verifier.main(
        [
            "--evidence-dir",
            str(meta["base"]),
            "--strict",
            "--git-dir",
            str(meta["git_dir"]),
            "--candidate-commit",
            meta["candidate_commit"],
            "--json-report",
            str(report),
        ]
    )
    assert rc == 0
    data = _load(report)
    assert data["ok"] is True
    assert data["exit_code"] == 0
    assert data["errors"] == []


def test_valid_fixture_with_all_flags_passes(tmp_path):
    meta = make_evidence(tmp_path)
    res = verifier.verify_evidence(meta["base"])
    assert res.ok(), res.errors


def test_wrong_source_commit(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(p)
    d["images"]["api"]["source_attribution"]["source_commit"] = "9" * 40
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "vcs:revision")


def test_main_baseline_conflated_with_source_commit(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(p)
    d["images"]["api"]["source_attribution"]["source_commit"] = MAIN_BASE
    d["images"]["api"]["source_attribution"]["build_context_commit"] = MAIN_BASE
    d["images"]["api"]["source_attribution"]["provenance_vcs_revision"] = MAIN_BASE
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "conflated with main_baseline")


def test_wrong_dockerfile_blob_sha(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(p)
    d["images"]["api"]["source_attribution"]["dockerfile_blob_sha"] = "0" * 40
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "Dockerfile git blob SHA mismatch")


def test_wrong_image_digest(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "release-manifest.json"
    d = _load(p)
    d["images"]["api"]["digest"] = "sha256:" + "9" * 64
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "release-manifest[api]: digest mismatch")


def test_api_web_digest_swap(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(p)
    d["images"]["api"]["digest"] = WEB_D
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "distinct")


def test_base_image_digest_missing(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(p)
    d["images"]["api"]["base_images"][0].pop("index_digest")
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "index_digest")


def test_base_image_marked_verified_without_digest(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(p)
    d["images"]["api"]["base_images"][0]["index_digest"] = None
    d["images"]["api"]["base_images"][0]["verification_status"] = "VERIFIED"
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "VERIFIED without digests")


def test_sbom_file_missing(tmp_path):
    meta = make_evidence(tmp_path)
    (meta["ev"] / "sbom" / "api-image.spdx.json").unlink()
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "referenced file missing")


def test_sbom_sha_mismatch(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "sbom-manifest.json"
    d = _load(p)
    d["sboms"]["api"]["sha256"] = "0" * 64
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "SBOM file sha256 mismatch")


def test_sbom_bound_to_wrong_image(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["ev"] / "sbom" / "api-sbom-binding.json"
    d = _load(p)
    d["image"]["digest"] = WEB_D
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "binding image digest mismatch")


def test_spdx_format_error(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["ev"] / "sbom" / "api-image.spdx.json"
    d = _load(p)
    d["spdxVersion"] = "SPDX-1.0"
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "SPDX version")


def test_attestation_subject_digest_wrong(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["ev"] / "build" / "api-provenance-attestation.json"
    d = _load(p)
    d["subject"][0]["digest"]["sha256"] = "9" * 64
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "provenance subject digest mismatch")


def test_attestation_signature_verification_failure(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "provenance-manifest.json"
    d = _load(p)
    d["attestations"][0]["signature_verified"] = True
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "signature_verified=true but no valid verified signature")


def test_generated_at_placeholder(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(p)
    d["generated_at"] = "TBD"
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "generated_at must be a real UTC timestamp")


def test_generated_at_invalid_timezone(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(p)
    d["generated_at"] = "2026-12-27T00:00:00+08:00"
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "generated_at must be a real UTC timestamp")


def test_checksums_missing_file(tmp_path):
    meta = make_evidence(tmp_path)
    cs = meta["base"] / "checksums" / "SHA256SUMS"
    cs.write_text(cs.read_text() + f"{'0' * 64}  evidence/missing.txt\n", encoding="utf-8")
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "referenced file missing")


def test_checksums_hash_mismatch(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "VALIDATION_REPORT.md"
    p.write_text(p.read_text() + "tampered\n", encoding="utf-8")
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "hash mismatch for VALIDATION_REPORT.md")


def test_manifest_path_traversal(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(p)
    d["images"]["api"]["image_inspect_file"] = "../outside.json"
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "path traversal not allowed")


def test_symlink_escape(tmp_path):
    meta = make_evidence(tmp_path)
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    target = meta["ev"] / "images" / "api-image-inspect.json"
    target.unlink()
    target.symlink_to(outside)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "symlink not allowed")


def test_release_authorized_true(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "release-manifest.json"
    d = _load(p)
    d["release_authorized"] = True
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "release_authorized must be false")


def test_release_status_released(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "release-manifest.json"
    d = _load(p)
    d["release_status"] = "RELEASED"
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "release_status must be NOT_RELEASED")


def test_historical_evidence_missing_or_modified(tmp_path):
    meta = make_evidence(tmp_path)
    src = meta["base"].parent / "candidate" / "api-trivy.json"
    src.write_text("modified historical evidence\n", encoding="utf-8")
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "historical original source modified")


def test_strict_mode_rejects_unverifiable(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(p)
    d["images"]["api"]["base_images"][0]["verification_status"] = "UNVERIFIABLE"
    _save(p, d)
    res = verifier.verify_evidence(
        meta["base"],
        strict=True,
        verify_checksums=False,
        git_dir=meta["git_dir"],
        candidate_commit=meta["candidate_commit"],
    )
    assert res.unverifiable, res.errors
    rc = verifier.main(
        [
            "--evidence-dir",
            str(meta["base"]),
            "--strict",
            "--verify-manifests",
            "--git-dir",
            str(meta["git_dir"]),
            "--candidate-commit",
            meta["candidate_commit"],
        ]
    )
    assert rc == 3


def test_historical_source_commit_guessed(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(p)
    d["historical_images"]["api"]["source_commit"] = MAIN_BASE
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "historical[api]: source_commit must be null")


def test_unlisted_evidence_file(tmp_path):
    meta = make_evidence(tmp_path)
    extra = meta["ev"] / "extra-unlisted.txt"
    extra.write_text("surprise\n", encoding="utf-8")
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "unlisted evidence files")


def test_archive_hash_mismatch(tmp_path):
    meta = make_evidence(tmp_path)
    sum_path = meta["base"] / meta["archive_sum"]
    sum_path.write_text(f"{'0' * 64}  fixture-evidence.tar.gz\n", encoding="utf-8")
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "archive: sha256 does not match sidecar")


def test_secret_leak_detected(tmp_path):
    meta = make_evidence(tmp_path)
    leak = meta["ev"] / "scans" / "leak.txt"
    leak.write_text("token ghp_" + "A" * 36 + "\n", encoding="utf-8")
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "secret scan")


def test_missing_evidence_dir_returns_2(tmp_path):
    rc = verifier.main(["--evidence-dir", str(tmp_path / "does-not-exist")])
    assert rc == 2


def test_invalid_json_manifest_returns_1(tmp_path):
    meta = make_evidence(tmp_path)
    (meta["base"] / "manifests" / "image-manifest.json").write_text("{broken", encoding="utf-8")
    rc = verifier.main(["--evidence-dir", str(meta["base"]), "--verify-manifests"])
    assert rc == 1


def test_checksums_duplicate_path(tmp_path):
    meta = make_evidence(tmp_path)
    cs = meta["base"] / "checksums" / "SHA256SUMS"
    lines = cs.read_text().splitlines()
    cs.write_text("\n".join(lines + [lines[0]]) + "\n", encoding="utf-8")
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "duplicate path")


def test_sbom_crypto_false_cannot_be_verified(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["ev"] / "sbom" / "api-sbom-binding.json"
    d = _load(p)
    d["cryptographic_attestation"] = False
    d["verification_status"] = "VERIFIED"
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "cryptographic_attestation=false")


def test_manifest_json_too_large_rejected(tmp_path, monkeypatch):
    meta = make_evidence(tmp_path)
    monkeypatch.setattr(verifier, "MAX_JSON_BYTES", 10)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "JSON file too large")


def test_historical_provenance_subject_mismatch(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["ev"] / "original" / "api-original-provenance-attestation.json"
    d = _load(p)
    d["subject"][0]["digest"]["sha256"] = "f" * 64
    _save(p, d)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    _assert_error(res, "image-manifest historical[api]: provenance subject mismatch")


# ---------------------------------------------------------------------------
# JR-01 / JR-02 regression helpers and tests


def _verify_git(meta, **kwargs):
    return verifier.verify_evidence(
        meta["base"],
        git_dir=meta["git_dir"],
        candidate_commit=meta["candidate_commit"],
        **kwargs,
    )


def _repo_evidence(meta):
    return (
        meta["repo"]
        / "docs"
        / "releases"
        / "v0.11.1"
        / "security"
        / "provenance-correction-01"
    )


def _commit_remove_from_repo(meta, rel: str) -> str:
    repo = meta["repo"]
    target = _repo_evidence(meta) / rel
    _git(repo, "rm", "-q", str(target.relative_to(repo)))
    _git(repo, "commit", "-q", "-m", f"remove {rel}")
    return _git(repo, "rev-parse", "HEAD").strip()


def _rewrite_archive(meta, *, drop: str | None = None, tamper: tuple[str, bytes] | None = None):
    base = meta["base"]
    arc = base / meta["archive"]
    members: dict[str, bytes] = {}
    with tarfile.open(arc, "r:gz") as tf:
        for m in tf.getmembers():
            if not m.isfile():
                continue
            f = tf.extractfile(m)
            assert f is not None
            data = f.read()
            if m.name == drop:
                continue
            if tamper and m.name == tamper[0]:
                data = tamper[1]
            members[m.name] = data
    with tarfile.open(arc, "w:gz") as tf:
        for name in sorted(members):
            info = tarfile.TarInfo(name)
            info.size = len(members[name])
            tf.addfile(info, io.BytesIO(members[name]))
    sum_path = base / meta["archive_sum"]
    sum_path.write_text(f"{_sha(arc)}  {arc.name}\n", encoding="utf-8")


def _set_source_commit(meta, new_sha: str) -> None:
    base = meta["base"]
    ip = base / "manifests" / "image-manifest.json"
    d = _load(ip)
    for kind in ("api", "web"):
        sa = d["images"][kind]["source_attribution"]
        sa["source_commit"] = new_sha
        sa["pr_head"] = new_sha
        sa["build_context_commit"] = new_sha
        sa["provenance_vcs_revision"] = new_sha
    _save(ip, d)
    pp = base / "manifests" / "provenance-manifest.json"
    p = _load(pp)
    for image in p["images"]:
        image["source_commit"] = new_sha
    if isinstance(p.get("git"), dict):
        p["git"]["source_commit"] = new_sha
        p["git"]["pr_head"] = new_sha
    _save(pp, p)
    rp = base / "manifests" / "release-manifest.json"
    r = _load(rp)
    r["pr"]["head_sha"] = new_sha
    for kind in ("api", "web"):
        r["images"][kind]["source_commit"] = new_sha
    _save(rp, r)
    for kind in ("api", "web"):
        ap = base / "evidence" / "build" / f"{kind}-provenance-attestation.json"
        a = _load(ap)
        a["predicate"]["buildDefinition"]["externalParameters"]["request"]["root"]["request"]["args"][
            "vcs:revision"
        ] = new_sha
        _save(ap, a)


def test_jr01_required_evidence_missing(tmp_path):
    meta = make_evidence(tmp_path)
    (meta["base"] / "VALIDATION_REPORT.md").unlink()
    res = _verify_git(meta)
    _assert_error(res, "VALIDATION_REPORT.md")
    assert res.git_tree_verified is False


def test_jr01_file_on_disk_but_not_in_git_tree(tmp_path):
    meta = make_evidence(tmp_path)
    rel = "evidence/scans/api-trivy.txt"
    candidate2 = _commit_remove_from_repo(meta, rel)
    assert (meta["base"] / rel).is_file()
    repo_file = (
        meta["repo"]
        / "docs"
        / "releases"
        / "v0.11.1"
        / "security"
        / "provenance-correction-01"
        / rel
    )
    assert not repo_file.exists()
    res = verifier.verify_evidence(
        meta["base"], git_dir=meta["git_dir"], candidate_commit=candidate2
    )
    _assert_error(res, "required file exists on disk but is missing from Git tree")
    assert res.git_tree_verified is False


def test_jr01_git_archive_missing_file_fails_validation(tmp_path):
    meta = make_evidence(tmp_path)
    rel = "evidence/scans/api-trivy.txt"
    candidate2 = _commit_remove_from_repo(meta, rel)
    proc = subprocess.run(
        ["git", "-C", str(meta["repo"]), "archive", "--format=tar", candidate2],
        check=True,
        capture_output=True,
    )
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tf:
        names = set(tf.getnames())
    full_rel = f"docs/releases/v0.11.1/security/provenance-correction-01/{rel}"
    assert full_rel not in names
    res = verifier.verify_evidence(
        meta["base"], git_dir=meta["git_dir"], candidate_commit=candidate2
    )
    _assert_error(res, "missing from Git tree")


def test_jr01_required_file_not_in_checksums(tmp_path):
    meta = make_evidence(tmp_path)
    cs = meta["base"] / "checksums" / "SHA256SUMS"
    lines = [
        ln
        for ln in cs.read_text(encoding="utf-8").splitlines()
        if not ln.endswith("  VALIDATION_REPORT.md")
    ]
    cs.write_text("\n".join(lines) + "\n", encoding="utf-8")
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "required files missing from SHA256SUMS")


def test_jr01_checksum_path_missing(tmp_path):
    meta = make_evidence(tmp_path)
    cs = meta["base"] / "checksums" / "SHA256SUMS"
    cs.write_text(cs.read_text() + f"{'0' * 64}  evidence/missing-required.txt\n", encoding="utf-8")
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "referenced file missing")


def test_jr01_checksum_hash_mismatch(tmp_path):
    meta = make_evidence(tmp_path)
    p = meta["base"] / "VALIDATION_REPORT.md"
    p.write_text(p.read_text() + "changed\n", encoding="utf-8")
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "hash mismatch for VALIDATION_REPORT.md")


def test_jr01_manifest_reference_missing(tmp_path):
    meta = make_evidence(tmp_path)
    pp = meta["base"] / "manifests" / "provenance-manifest.json"
    pm = _load(pp)
    pm["evidence_files"] = [
        e for e in pm["evidence_files"] if e.get("path") != "evidence/scans/api-trivy.txt"
    ]
    _save(pp, pm)
    res = _verify_git(meta)
    _assert_error(
        res,
        "required evidence file not referenced in provenance-manifest.evidence_files",
    )


def test_jr01_archive_missing(tmp_path):
    meta = make_evidence(tmp_path)
    (meta["base"] / meta["archive"]).unlink()
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "referenced file missing")


def test_jr01_archive_member_missing(tmp_path):
    meta = make_evidence(tmp_path)
    _rewrite_archive(meta, drop="evidence/scans/api-trivy.txt")
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "archive: missing required members")


def test_jr01_archive_member_content_mismatch(tmp_path):
    meta = make_evidence(tmp_path)
    _rewrite_archive(
        meta, tamper=("evidence/scans/api-trivy.txt", b"tampered archive content\n")
    )
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "archive: member content differs from source file")


def test_jr01_required_list_path_traversal_rejected(tmp_path):
    meta = make_evidence(tmp_path)
    req = meta["base"] / "evidence" / "REQUIRED_EVIDENCE_FILES.md"
    req.write_text(
        req.read_text()
        + "| `../outside` | bad | fixture | yes | yes | yes | fixture |\n",
        encoding="utf-8",
    )
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "path traversal not allowed")


def test_jr01_required_list_absolute_path_rejected(tmp_path):
    meta = make_evidence(tmp_path)
    req = meta["base"] / "evidence" / "REQUIRED_EVIDENCE_FILES.md"
    req.write_text(
        req.read_text()
        + "| `/etc/passwd` | bad | fixture | yes | yes | yes | fixture |\n",
        encoding="utf-8",
    )
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "absolute path not allowed")


def test_jr01_required_symlink_escape_rejected(tmp_path):
    meta = make_evidence(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    target = meta["ev"] / "scans" / "api-trivy.txt"
    target.unlink()
    target.symlink_to(outside)
    res = verifier.verify_evidence(
        meta["base"],
        verify_manifests=False,
        verify_sboms=False,
        verify_attestations=False,
        verify_checksums=True,
    )
    _assert_error(res, "symlink not allowed")


def test_jr02_source_commit_object_missing(tmp_path):
    meta = make_evidence(tmp_path)
    _set_source_commit(meta, "9" * 40)
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "source commit object missing or not a commit")
    assert res.source_attribution["status"] == "UNVERIFIABLE"
    assert res.source_attribution["images"]["api"]["git_object_verified"] is False


def test_jr02_manifest_provenance_consistent_but_git_object_missing(tmp_path):
    meta = make_evidence(tmp_path)
    _set_source_commit(meta, "8" * 40)
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "source commit object missing or not a commit")
    assert res.source_attribution["status"] == "UNVERIFIABLE"
    assert res.source_attribution["provenance_revision_matched"] is True


def test_jr02_source_commit_not_commit_object(tmp_path):
    meta = make_evidence(tmp_path)
    _set_source_commit(meta, meta["tree"])
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "source commit object missing or not a commit")
    assert res.source_attribution["status"] == "UNVERIFIABLE"


def test_jr02_source_commit_invalid_sha(tmp_path):
    meta = make_evidence(tmp_path)
    _set_source_commit(meta, "not-a-sha")
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "source commit SHA is missing or invalid")
    assert res.source_attribution["status"] == "UNVERIFIABLE"


def test_jr02_repository_identity_mismatch(tmp_path):
    meta = make_evidence(tmp_path)
    _git(meta["repo"], "remote", "set-url", "origin", "https://github.com/evil/repo.git")
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "repository identity mismatch")
    assert res.source_attribution["images"]["api"]["repository_verified"] is False
    assert res.source_attribution["status"] != "SOURCE_ATTRIBUTION_VERIFIED"


def test_jr02_tree_object_missing(tmp_path):
    meta = make_evidence(tmp_path)
    ip = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(ip)
    for kind in ("api", "web"):
        d["images"][kind]["source_attribution"]["build_context_tree"] = "f" * 40
    _save(ip, d)
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "build_context_tree object missing or not a tree")
    assert res.source_attribution["images"]["api"]["tree_verified"] is False


def test_jr02_dockerfile_blob_mismatch_in_git(tmp_path):
    meta = make_evidence(tmp_path)
    ip = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(ip)
    d["images"]["api"]["source_attribution"]["dockerfile_blob_sha"] = "0" * 40
    _save(ip, d)
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "Dockerfile blob SHA mismatch in source commit")
    assert res.source_attribution["images"]["api"]["dockerfile_blob_verified"] is False


def test_jr02_dockerfile_path_missing_in_git(tmp_path):
    meta = make_evidence(tmp_path)
    ip = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(ip)
    d["images"]["api"]["source_attribution"]["dockerfile_path"] = "deploy/Dockerfile.other"
    _save(ip, d)
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "Dockerfile path missing in source commit")
    assert res.source_attribution["status"] != "SOURCE_ATTRIBUTION_VERIFIED"


def test_jr02_provenance_revision_mismatch(tmp_path):
    meta = make_evidence(tmp_path)
    ap = meta["ev"] / "build" / "api-provenance-attestation.json"
    a = _load(ap)
    a["predicate"]["buildDefinition"]["externalParameters"]["request"]["root"]["request"]["args"][
        "vcs:revision"
    ] = meta["main_base"]
    _save(ap, a)
    res = _verify_git(meta, verify_checksums=False)
    assert res.source_attribution["images"]["api"]["provenance_revision_matched"] is False
    assert res.source_attribution["status"] != "SOURCE_ATTRIBUTION_VERIFIED"
    assert any("vcs:revision" in e for e in res.errors), res.errors


def test_jr02_git_object_database_unreadable(tmp_path):
    meta = make_evidence(tmp_path)
    with pytest.raises(verifier.InputError):
        verifier.verify_evidence(
            meta["base"],
            git_dir=tmp_path / "missing-git-dir",
            candidate_commit=meta["candidate_commit"],
        )
    rc = verifier.main(
        [
            "--evidence-dir",
            str(meta["base"]),
            "--strict",
            "--git-dir",
            str(tmp_path / "missing-git-dir"),
            "--candidate-commit",
            meta["candidate_commit"],
        ]
    )
    assert rc == 2


def test_jr02_source_commit_points_to_main_baseline(tmp_path):
    meta = make_evidence(tmp_path)
    _set_source_commit(meta, meta["main_base"])
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "source_commit must not equal main_baseline")
    assert res.source_attribution["status"] != "SOURCE_ATTRIBUTION_VERIFIED"


def test_jr02_source_commit_points_to_candidate_head(tmp_path):
    meta = make_evidence(tmp_path)
    _set_source_commit(meta, meta["candidate_commit"])
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "must not equal candidate evidence commit / PR head")
    assert res.source_attribution["status"] != "SOURCE_ATTRIBUTION_VERIFIED"


def test_jr02_source_commit_merge_commit_rejected(tmp_path):
    meta = make_evidence(tmp_path)
    tree = _git(meta["repo"], "rev-parse", meta["source_commit"] + "^{tree}").strip()
    merge_sha = _git(
        meta["repo"],
        "commit-tree",
        tree,
        "-p",
        meta["source_commit"],
        "-p",
        meta["candidate_commit"],
        "-m",
        "merge fixture",
    ).strip()
    _set_source_commit(meta, merge_sha)
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "source_commit must not be a merge commit")
    assert res.source_attribution["status"] != "SOURCE_ATTRIBUTION_VERIFIED"


def test_jr02_unsigned_claim_cryptographically_verified_rejected(tmp_path):
    meta = make_evidence(tmp_path)
    pp = meta["base"] / "manifests" / "provenance-manifest.json"
    p = _load(pp)
    p["attestations"][0]["verification_status"] = "CRYPTOGRAPHICALLY_VERIFIED"
    _save(pp, p)
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "CRYPTOGRAPHICALLY_VERIFIED")
    assert res.cryptographic_attestation["status"] == "UNVERIFIABLE"
    assert res.cryptographic_attestation["signature_verified"] is False


def test_jr02_image_claim_cryptographically_verified_rejected(tmp_path):
    meta = make_evidence(tmp_path)
    ip = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(ip)
    for field in ("status", "source_attribution_status"):
        d["images"]["api"]["source_attribution"][field] = "CRYPTOGRAPHICALLY_VERIFIED"
    _save(ip, d)
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "CRYPTOGRAPHICALLY_VERIFIED without cryptographic verification")
    assert res.cryptographic_attestation["status"] == "UNVERIFIABLE"


def test_jr02_field_consistency_only_is_not_level2(tmp_path):
    meta = make_evidence(tmp_path)
    res = verifier.verify_evidence(meta["base"], verify_checksums=False)
    assert res.ok(), res.errors
    assert res.source_attribution["status"] == "FIELD_CONSISTENT"
    assert res.source_attribution["git_object_verified"] is False
    assert res.source_attribution["tree_verified"] is False
    assert res.source_attribution["dockerfile_blob_verified"] is False
    assert res.source_attribution["status"] != "SOURCE_ATTRIBUTION_VERIFIED"


def test_jr02_strict_rejects_low_proof_level_without_git(tmp_path):
    meta = make_evidence(tmp_path)
    res = verifier.verify_evidence(meta["base"], strict=True, verify_checksums=False)
    assert not res.ok()
    assert res.source_attribution["status"] == "FIELD_CONSISTENT"
    assert any("strict: source attribution proof level" in e for e in res.errors), res.errors
    rc = verifier.main(
        [
            "--evidence-dir",
            str(meta["base"]),
            "--strict",
            "--verify-manifests",
        ]
    )
    assert rc == 1


def test_jr02_unsigned_attestation_status_unverifiable(tmp_path):
    meta = make_evidence(tmp_path)
    res = _verify_git(meta)
    assert res.ok(), res.errors
    assert res.source_attribution["status"] == "SOURCE_ATTRIBUTION_VERIFIED"
    assert res.cryptographic_attestation["status"] == "UNVERIFIABLE"
    assert res.cryptographic_attestation["signature_present"] is False
    assert res.cryptographic_attestation["signature_verified"] is False
    assert res.cryptographic_attestation["trusted_identity_verified"] is False


def test_jr02_historical_source_commit_null_preserved(tmp_path):
    meta = make_evidence(tmp_path)
    res = _verify_git(meta, verify_checksums=False)
    assert res.source_attribution["status"] == "SOURCE_ATTRIBUTION_VERIFIED"
    im = _load(meta["base"] / "manifests" / "image-manifest.json")
    pm = _load(meta["base"] / "manifests" / "provenance-manifest.json")
    for kind in ("api", "web"):
        assert im["historical_images"][kind]["source_commit"] is None
        assert (
            im["historical_images"][kind]["source_attribution_status"]
            == "SOURCE_ATTRIBUTION_PARTIAL"
        )
    for item in pm["historical_images"]:
        assert item["source_commit"] is None
        assert item["source_attribution_status"] == "SOURCE_ATTRIBUTION_PARTIAL"


def test_jr02_historical_candidate_cannot_be_upgraded(tmp_path):
    meta = make_evidence(tmp_path)
    ip = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(ip)
    d["historical_images"]["api"]["source_attribution_status"] = "SOURCE_ATTRIBUTION_VERIFIED"
    _save(ip, d)
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "historical[api]")


def test_jr02_api_web_source_commit_mismatch(tmp_path):
    meta = make_evidence(tmp_path)
    ip = meta["base"] / "manifests" / "image-manifest.json"
    d = _load(ip)
    d["images"]["web"]["source_attribution"]["source_commit"] = "7" * 40
    _save(ip, d)
    res = _verify_git(meta, verify_checksums=False)
    _assert_error(res, "API/Web source_commit mismatch")
    assert res.source_attribution["status"] != "SOURCE_ATTRIBUTION_VERIFIED"


def test_jr02_strict_with_git_passes_and_reports_scope(tmp_path):
    meta = make_evidence(tmp_path)
    report = tmp_path / "strict.json"
    rc = verifier.main(
        [
            "--evidence-dir",
            str(meta["base"]),
            "--strict",
            "--git-dir",
            str(meta["git_dir"]),
            "--candidate-commit",
            meta["candidate_commit"],
            "--json-report",
            str(report),
        ]
    )
    assert rc == 0
    data = _load(report)
    assert data["verification_scope"] == "COMMITTED_GIT_OBJECTS"
    assert data["source_attribution"]["status"] == "SOURCE_ATTRIBUTION_VERIFIED"
    assert data["cryptographic_attestation"]["status"] == "UNVERIFIABLE"
    assert data["required_files"] > 0
    assert data["required_worktree_files"] == data["required_files"]
    assert data["required_git_tree_files"] == data["required_files"]
    assert data["required_archive_files"] == data["required_files"] - 2
