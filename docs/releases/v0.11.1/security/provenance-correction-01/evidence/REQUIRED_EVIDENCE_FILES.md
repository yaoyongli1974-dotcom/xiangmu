# Required Evidence Files (JR-01/JR-02)

This file is the authoritative required-file inventory for the provenance-correction-01 evidence directory. The verifier parses the table rows below and requires every row to exist in the worktree, in the committed Git tree of `--candidate-commit`, in the declared checksum/archive/manifest locations, and for required archive members to match byte-for-byte.

Columns: `Path` (relative to provenance-correction-01) | `Purpose` | `Source` | `In Git` | `In SHA256SUMS` | `In Archive` | `Manifest reference`. `checksums/SHA256SUMS`, the archive and its sidecar are intentionally not self-hashed; the archive and sidecar live outside the archive itself to avoid circular hashes.

Files under `evidence/archive/` except the archive and sidecar (`archive-verification.txt`, `verification-report.json`) are derived validation outputs and are not part of the required immutable evidence set. Remediation reports under `remediation-jr01-jr02/` are derived review material and are not part of this original evidence archive.

| Path | Purpose | Source | In Git | In SHA256SUMS | In Archive | Manifest reference |
|---|---|---|---|---|---|---|
| `BASELINE.md` | provenance-correction supporting report | PR48 evidence package | yes | yes | yes | supporting documentation (checksummed) |
| `BASE_IMAGE_DIGESTS.md` | provenance-correction supporting report | PR48 evidence package | yes | yes | yes | supporting documentation (checksummed) |
| `BUILD_PROVENANCE.md` | provenance-correction supporting report | PR48 evidence package | yes | yes | yes | supporting documentation (checksummed) |
| `MANIFEST_SCHEMA.md` | provenance-correction supporting report | PR48 evidence package | yes | yes | yes | supporting documentation (checksummed) |
| `README.md` | provenance-correction supporting report | PR48 evidence package | yes | yes | yes | supporting documentation (checksummed) |
| `RISK_REGISTER.md` | provenance-correction supporting report | PR48 evidence package | yes | yes | yes | supporting documentation (checksummed) |
| `SBOM_BINDING.md` | provenance-correction supporting report | PR48 evidence package | yes | yes | yes | supporting documentation (checksummed) |
| `SOURCE_ATTRIBUTION.md` | provenance-correction supporting report | PR48 evidence package | yes | yes | yes | supporting documentation (checksummed) |
| `VALIDATION_REPORT.md` | original provenance-correction validation report (historical, superseded by remediation report) | PR48 original evidence | yes | yes | yes | release-manifest.validation_report |
| `evidence/build/Dockerfile.api` | Dockerfile copy from build source commit (deploy/Dockerfile.api) | git commit d7c7dff / evidence build | yes | yes | yes | image-manifest.images.api.source_attribution.dockerfile_* |
| `evidence/build/Dockerfile.web` | Dockerfile copy from build source commit (deploy/Dockerfile.web) | git commit d7c7dff / evidence build | yes | yes | yes | image-manifest.images.web.source_attribution.dockerfile_* |
| `evidence/build/api-build.log` | candidate image build log | candidate build output | yes | yes | yes | provenance-manifest.evidence_files / audit trail |
| `evidence/build/api-provenance-attestation.json` | BuildKit SLSA v1 provenance attestation (unsigned) | candidate build output | yes | yes | yes | image-manifest.images.api.source_attribution.provenance_attestation_file |
| `evidence/build/base-image-resolution.txt` | resolved base image index/platform digests | buildx imagetools + provenance materials | yes | yes | yes | image-manifest.*.base_images / evidence_ref |
| `evidence/build/build-context.json` | build context commit/tree/blob capture | clean worktree d7c7dff | yes | yes | yes | image-manifest.*.source_attribution build context fields |
| `evidence/build/compose-config.txt` | compose config snapshot for build/runtime review | docker compose config | yes | yes | yes | provenance-manifest.evidence_files |
| `evidence/build/runtime-verification.txt` | candidate container runtime verification log | isolated runtime verification | yes | yes | yes | provenance-manifest.evidence_files |
| `evidence/build/web-build.log` | candidate image build log | candidate build output | yes | yes | yes | provenance-manifest.evidence_files / audit trail |
| `evidence/build/web-provenance-attestation.json` | BuildKit SLSA v1 provenance attestation (unsigned) | candidate build output | yes | yes | yes | image-manifest.images.web.source_attribution.provenance_attestation_file |
| `evidence/images/api-image-inspect.json` | image inspect / OCI index descriptor evidence | docker image inspect / OCI descriptor | yes | yes | yes | image-manifest.*.image_inspect_file or descriptor_file |
| `evidence/images/api-index-descriptor.json` | image inspect / OCI index descriptor evidence | docker image inspect / OCI descriptor | yes | yes | yes | image-manifest.*.image_inspect_file or descriptor_file |
| `evidence/images/web-image-inspect.json` | image inspect / OCI index descriptor evidence | docker image inspect / OCI descriptor | yes | yes | yes | image-manifest.*.image_inspect_file or descriptor_file |
| `evidence/images/web-index-descriptor.json` | image inspect / OCI index descriptor evidence | docker image inspect / OCI descriptor | yes | yes | yes | image-manifest.*.image_inspect_file or descriptor_file |
| `evidence/original/api-original-image.spdx.json` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/api-original-provenance-attestation.json` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/api-original-trivy.json` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/baseline-api-trivy.json` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/baseline-web-trivy.json` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/original-checksums.sha256` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/original-evidence-archive.tar.gz.sha256` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/original-image-manifest.json` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/original-release-manifest.json` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/original-sbom-manifest.json` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/web-original-image.spdx.json` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/web-original-provenance-attestation.json` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/original/web-original-trivy.json` | historical original evidence (read-only copy per manifest) | previous release baseline/candidate evidence | yes | yes | yes | release-manifest.historical_original_evidence / provenance-manifest.evidence_files |
| `evidence/sbom/api-historical-sbom-binding.json` | SBOM / binding / attestation evidence | buildkit syft scanner or historical binding | yes | yes | yes | sbom-manifest / provenance-manifest.evidence_files |
| `evidence/sbom/api-image.spdx.json` | SBOM / binding / attestation evidence | buildkit syft scanner or historical binding | yes | yes | yes | sbom-manifest / provenance-manifest.evidence_files |
| `evidence/sbom/api-sbom-attestation.json` | SBOM / binding / attestation evidence | buildkit syft scanner or historical binding | yes | yes | yes | sbom-manifest / provenance-manifest.evidence_files |
| `evidence/sbom/api-sbom-binding.json` | SBOM / binding / attestation evidence | buildkit syft scanner or historical binding | yes | yes | yes | sbom-manifest / provenance-manifest.evidence_files |
| `evidence/sbom/web-historical-sbom-binding.json` | SBOM / binding / attestation evidence | buildkit syft scanner or historical binding | yes | yes | yes | sbom-manifest / provenance-manifest.evidence_files |
| `evidence/sbom/web-image.spdx.json` | SBOM / binding / attestation evidence | buildkit syft scanner or historical binding | yes | yes | yes | sbom-manifest / provenance-manifest.evidence_files |
| `evidence/sbom/web-sbom-attestation.json` | SBOM / binding / attestation evidence | buildkit syft scanner or historical binding | yes | yes | yes | sbom-manifest / provenance-manifest.evidence_files |
| `evidence/sbom/web-sbom-binding.json` | SBOM / binding / attestation evidence | buildkit syft scanner or historical binding | yes | yes | yes | sbom-manifest / provenance-manifest.evidence_files |
| `evidence/scans/api-trivy.json` | Trivy scan evidence for candidate digest | Trivy 0.77.0 scan | yes | yes | yes | image-manifest.*.security_scan / security_scans |
| `evidence/scans/api-trivy.txt` | Trivy scan evidence for candidate digest | Trivy 0.77.0 scan | yes | yes | yes | image-manifest.*.security_scan / security_scans |
| `evidence/scans/web-trivy.json` | Trivy scan evidence for candidate digest | Trivy 0.77.0 scan | yes | yes | yes | image-manifest.*.security_scan / security_scans |
| `evidence/scans/web-trivy.txt` | Trivy scan evidence for candidate digest | Trivy 0.77.0 scan | yes | yes | yes | image-manifest.*.security_scan / security_scans |
| `manifests/image-manifest.json` | evidence manifest JSON | provenance correction evidence set | yes | yes | yes | release-manifest manifest references |
| `manifests/provenance-manifest.json` | evidence manifest JSON | provenance correction evidence set | yes | yes | yes | release-manifest manifest references |
| `manifests/release-manifest.json` | evidence manifest JSON | provenance correction evidence set | yes | yes | yes | release-manifest manifest references |
| `manifests/sbom-manifest.json` | evidence manifest JSON | provenance correction evidence set | yes | yes | yes | release-manifest manifest references |
| `evidence/REQUIRED_EVIDENCE_FILES.md` | machine-readable + human required evidence inventory | remediation JR-01/JR-02 | yes | yes | yes | provenance-manifest.required_evidence_file / evidence_files |
| `checksums/SHA256SUMS` | SHA256 checksums for required non-archive files | remediation evidence generation | yes | no | yes | provenance-manifest.checksums_file / release-manifest.checksums_file |
| `evidence/archive/xiangmu-v0.11.1-provenance-correction-01-evidence.tar.gz` | immutable evidence archive | deterministic tar.gz generated from checksummed required files | yes | no | no | release-manifest.evidence_archive.path / provenance-manifest.evidence_archive.path |
| `evidence/archive/xiangmu-v0.11.1-provenance-correction-01-evidence.tar.gz.sha256` | external SHA256 sidecar for evidence archive | generated outside archive | yes | no | no | release-manifest.evidence_archive.checksum_file / provenance-manifest.evidence_archive.checksum_file |
