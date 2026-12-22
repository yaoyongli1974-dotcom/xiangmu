#!/usr/bin/env python3
"""Build release evidence files (manifests, checksums) for release workflow.

All inputs come from real build/scan outputs produced by the release workflow;
nothing here fabricates digests, scan results or SBOM contents.  Kept separate
from ``release_tools.py`` only to keep the validation/CLI tool readable.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import release_tools  # noqa: E402
from release_tools import ReleaseToolError  # noqa: E402


def _load_json(path: Path) -> Any:
    if not path.is_file():
        raise ReleaseToolError(f"required input missing: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReleaseToolError(f"invalid JSON input {path}: {exc}") from exc


def image_manifest_from_buildx(
    *,
    release_version: str,
    source_commit: str,
    api_meta_path: Path,
    web_meta_path: Path,
    api_repository: str,
    web_repository: str,
    platforms: list[str] | None = None,
) -> dict[str, Any]:
    """Build image-manifest content from build-push-action metadata files."""

    def entry(meta_path: Path, repository: str) -> dict[str, Any]:
        meta = _load_json(meta_path)
        digest = meta.get("containerimage.digest") if isinstance(meta, dict) else None
        if not isinstance(digest, str) or not digest.startswith("sha256:"):
            raise ReleaseToolError(f"buildx metadata missing containerimage.digest: {meta_path}")
        tag = f"v{release_version}"
        commit_tag = f"sha-{source_commit}"
        return {
            "repository": repository,
            "version_tag": tag,
            "commit_tag": commit_tag,
            "digest": digest,
            "platforms": platforms or ["linux/amd64"],
        }

    images = {
        "api": entry(api_meta_path, api_repository),
        "web": entry(web_meta_path, web_repository),
    }
    return release_tools.build_image_manifest(
        release_version=release_version,
        source_commit=source_commit,
        images=images,
    )


def vulnerability_summary(api_report: Path, web_report: Path, *, api_digest: str, web_digest: str) -> dict[str, Any]:
    """Aggregate trivy JSON reports and verify they belong to expected digests."""
    summary: dict[str, Any] = {"images": {}}
    for name, path, digest in (("api", api_report, api_digest), ("web", web_report, web_digest)):
        report = _load_json(path)
        counts = release_tools.parse_vuln_counts(report)
        artifact = report.get("ArtifactName") if isinstance(report, dict) else None
        if isinstance(artifact, str) and digest not in artifact and "@" in artifact:
            raise ReleaseToolError(
                f"{name} trivy report artifact {artifact!r} does not match expected digest {digest}"
            )
        summary["images"][name] = {
            "digest": digest,
            "artifact": artifact,
            "counts": counts,
        }
    return summary


def sbom_manifest(
    *,
    release_version: str,
    source_commit: str,
    source_sbom: Path,
    api_sbom: Path,
    web_sbom: Path,
    api_digest: str,
    web_digest: str,
    syft_version: str,
    generated_at: str,
) -> dict[str, Any]:
    """Build sbom-manifest.json after validating each SBOM file."""
    source_doc = release_tools.validate_spdx_document(
        source_sbom, expected_source_sha=source_commit, min_packages=1
    )
    api_doc = release_tools.validate_spdx_document(
        api_sbom, expected_digest=api_digest, min_packages=1
    )
    web_doc = release_tools.validate_spdx_document(
        web_sbom, expected_digest=web_digest, min_packages=1
    )
    return {
        "release_version": release_version,
        "source_commit": source_commit,
        "syft_version": syft_version,
        "generated_at": generated_at,
        "source_sbom": {
            "file": source_sbom.name,
            "sha256": release_tools.sha256_file(source_sbom),
            "packages": source_doc["packages"],
            "spdx_version": source_doc["spdx_version"],
        },
        "api_image": {
            "digest": api_digest,
            "sbom_file": api_sbom.name,
            "sbom_sha256": release_tools.sha256_file(api_sbom),
            "packages": api_doc["packages"],
        },
        "web_image": {
            "digest": web_digest,
            "sbom_file": web_sbom.name,
            "sbom_sha256": release_tools.sha256_file(web_sbom),
            "packages": web_doc["packages"],
        },
    }


def release_manifest(
    *,
    release_version: str,
    tag_name: str,
    tag_validation_path: Path,
    source_commit: str,
    main_baseline: str,
    workflow_run_id: str,
    image_manifest_path: Path,
    sbom_manifest_path: Path,
    evidence_files: list[str],
    generated_at: str,
) -> dict[str, Any]:
    tag_validation = _load_json(tag_validation_path)
    if not isinstance(tag_validation, dict) or tag_validation.get("tag_object_type") != "tag":
        raise ReleaseToolError("release manifest requires an annotated tag validation record")
    if tag_validation.get("peeled_commit") != source_commit:
        raise ReleaseToolError("release manifest source commit does not match peeled tag commit")
    image_manifest = _load_json(image_manifest_path)
    sbom = _load_json(sbom_manifest_path)
    return {
        "release_version": release_version,
        "tag_name": tag_name,
        "tag_object_type": tag_validation.get("tag_object_type"),
        "tag_object_sha": tag_validation.get("tag_object_sha"),
        "source_commit_sha": source_commit,
        "main_baseline": main_baseline,
        "workflow_run_id": workflow_run_id,
        "images": image_manifest.get("images"),
        "sbom_files": [
            sbom["source_sbom"]["file"],
            sbom["api_image"]["sbom_file"],
            sbom["web_image"]["sbom_file"],
        ],
        "scan_files": ["api-trivy.json", "api-trivy.txt", "web-trivy.json", "web-trivy.txt", "vulnerability-summary.json"],
        "evidence_files": evidence_files,
        "checks": sorted(f for f in evidence_files if f.startswith("checks/")),
        "generated_at": generated_at,
    }


def _main(argv: list[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("image-manifest")
    p1.add_argument("--version", required=True)
    p1.add_argument("--source-commit", required=True)
    p1.add_argument("--api-meta", required=True)
    p1.add_argument("--web-meta", required=True)
    p1.add_argument("--api-repository", required=True)
    p1.add_argument("--web-repository", required=True)
    p1.add_argument("--platforms", default="linux/amd64")
    p1.add_argument("--output", required=True)
    p2 = sub.add_parser("vuln-summary")
    p2.add_argument("--api-report", required=True)
    p2.add_argument("--web-report", required=True)
    p2.add_argument("--api-digest", required=True)
    p2.add_argument("--web-digest", required=True)
    p2.add_argument("--output", required=True)
    p3 = sub.add_parser("sbom-manifest")
    p3.add_argument("--version", required=True)
    p3.add_argument("--source-commit", required=True)
    p3.add_argument("--source-sbom", required=True)
    p3.add_argument("--api-sbom", required=True)
    p3.add_argument("--web-sbom", required=True)
    p3.add_argument("--api-digest", required=True)
    p3.add_argument("--web-digest", required=True)
    p3.add_argument("--syft-version", required=True)
    p3.add_argument("--generated-at", required=True)
    p3.add_argument("--output", required=True)
    p4 = sub.add_parser("release-manifest")
    p4.add_argument("--version", required=True)
    p4.add_argument("--tag", required=True)
    p4.add_argument("--tag-validation", required=True)
    p4.add_argument("--source-commit", required=True)
    p4.add_argument("--main-baseline", required=True)
    p4.add_argument("--run-id", required=True)
    p4.add_argument("--image-manifest", required=True)
    p4.add_argument("--sbom-manifest", required=True)
    p4.add_argument("--generated-at", required=True)
    p4.add_argument("--output", required=True)
    sub.add_parser("bundle").add_argument("--dir", required=True)
    p6 = sub.add_parser("archive")
    p6.add_argument("--dir", required=True)
    p6.add_argument("--output", required=True)

    args = parser.parse_args(argv)
    try:
        if args.cmd == "image-manifest":
            data = image_manifest_from_buildx(
                release_version=args.version,
                source_commit=args.source_commit,
                api_meta_path=Path(args.api_meta),
                web_meta_path=Path(args.web_meta),
                api_repository=args.api_repository,
                web_repository=args.web_repository,
                platforms=[p for p in args.platforms.split(",") if p],
            )
            Path(args.output).parent.mkdir(parents=True, exist_ok=True)
            Path(args.output).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        elif args.cmd == "vuln-summary":
            data = vulnerability_summary(
                Path(args.api_report), Path(args.web_report),
                api_digest=args.api_digest, web_digest=args.web_digest,
            )
            Path(args.output).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        elif args.cmd == "sbom-manifest":
            data = sbom_manifest(
                release_version=args.version,
                source_commit=args.source_commit,
                source_sbom=Path(args.source_sbom),
                api_sbom=Path(args.api_sbom),
                web_sbom=Path(args.web_sbom),
                api_digest=args.api_digest,
                web_digest=args.web_digest,
                syft_version=args.syft_version,
                generated_at=args.generated_at,
            )
            Path(args.output).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        elif args.cmd == "release-manifest":
            evidence_root = Path(args.output).parent
            files = sorted(
                p.relative_to(evidence_root).as_posix()
                for p in evidence_root.rglob("*")
                if p.is_file() and p.name not in {"checksums.sha256", Path(args.output).name}
            )
            data = release_manifest(
                release_version=args.version,
                tag_name=args.tag,
                tag_validation_path=Path(args.tag_validation),
                source_commit=args.source_commit,
                main_baseline=args.main_baseline,
                workflow_run_id=args.run_id,
                image_manifest_path=Path(args.image_manifest),
                sbom_manifest_path=Path(args.sbom_manifest),
                evidence_files=files,
                generated_at=args.generated_at,
            )
            Path(args.output).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        elif args.cmd == "bundle":
            release_tools.write_evidence_bundle(Path(args.dir))
        elif args.cmd == "archive":
            release_tools.write_evidence_bundle(Path(args.dir), archive_path=Path(args.output))
    except ReleaseToolError as exc:
        print(f"release evidence failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main(sys.argv[1:]))
