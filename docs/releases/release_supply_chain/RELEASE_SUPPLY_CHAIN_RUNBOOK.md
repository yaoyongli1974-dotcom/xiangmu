# Release Supply Chain Runbook

Formal release workflow (`.github/workflows/release.yml`) runs only on an **annotated** tag `vX.Y.Z` pushed to a commit whose tree matches `VERSION=X.Y.Z` and the required main CI checks.

## Gates (in order)

1. `version-gate`: `GITHUB_REF_TYPE == tag`; tag format `vX.Y.Z`; annotated tag object (`git cat-file -t <tag> == tag`) pointing at the pushed commit; tag == VERSION; version consistency (`VERSION` / pyproject / package.json / lockfile / tag).
2. `ci`: full `ci.yml` gate.
3. `images`: build+push `ghcr.io/<repo>/api` and `/web` with tags `vX.Y.Z` and `sha-<commit>`; digests exposed as job outputs.
4. `evidence` (pinned Syft 1.31.0, Trivy 0.77.0; read-only GHCR pull):
   - Source SBOM: `release-evidence/sbom/source.spdx.json`
   - Image SBOMs (digest-pinned): `api-image.spdx.json`, `web-image.spdx.json`
   - Trivy image scans by digest (`--severity CRITICAL,HIGH --exit-code 1`): `security/api-trivy.{json,txt}`, `web-trivy.{json,txt}`; vulnerability gate fails on any Critical/High (no `--ignore-unfixed`, no automatic allowlist); `vulnerability-summary.json`
   - SBOM validation (SPDX structure, unique SPDXID, packages>0, digest/source binding) and `sbom-manifest.json` (file sha256 + digest binding)
   - Structured check records: `checks/version-validation.json` (re-runs version/tag gates, stores per-check statuses, errors, source SHA/VERSION/tag and annotated tag object vs peel commit SHAs) and `checks/release-notes-validation.json` (reuses release-notes resolution, stores actual source path, content sha256 and UTF-8 byte length). Both are generated in the `evidence` job, fail the job on validation errors, are listed in `release-manifest.json`, covered by `checksums.sha256`, and included in the evidence tarball.
   - `image-manifest.json`, `release-manifest.json`, `checksums.sha256`, archive `xiangmu-<tag>-release-evidence.tar.gz` (+ `.sha256`)
5. `publish` (contents: write only): re-verify annotated tag → resolve release notes (`docs/releases/<tag>/RELEASE_NOTES.md` preferred, legacy root path compatible, conflict fails) → `validate-check-evidence` (both structured JSON records present, parseable, passed, source SHA/tag/version matching and all named checks passed) → verify evidence checksums → `gh release create` (idempotent; existing release skipped; drafts rejected) with all evidence assets → readback `verify-assets` (not draft, tag matches, required assets present and non-empty).

## Manual release steps (owner-authorized only)

1. Ensure main CI is green and owner has authorized the release commit.
2. `git tag -a vX.Y.Z <commit> -m "Release vX.Y.Z"` (never lightweight; never move/delete an existing tag).
3. `git push origin vX.Y.Z` and let the Release workflow complete; all jobs must be green.
4. Verify the GitHub Release is Published with the evidence archive, manifests and scan/SBOM assets; verify image digests in `image-manifest.json` match registry tags.
5. If `publish` fails after images were pushed, fix cause and re-run the failed job — publish is idempotent and never recreates existing releases or moves tags.

## Failure handling

- Any gate failure stops later jobs; no Release is created from partial success.
- Image scan Critical/High findings block release; exceptions require explicit owner approval recorded outside the workflow.
