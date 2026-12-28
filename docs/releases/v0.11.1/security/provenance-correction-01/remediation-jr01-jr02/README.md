# PR #48 JR-01 / JR-02 Remediation Package

Task: `XIANGMU-V0.11.1-PR48-JR01-JR02-EVIDENCE-GIT-OBJECT-INTEGRITY-AND-SOURCE-VERIFICATION-REMEDIATION-01`

This package records the limited remediation of the two PR #48 findings from
`XIANGMU-V0.11.1-PR47-PR48-JOINT-INDEPENDENT-REVIEW-01`. It does not re-open
container vulnerability remediation, rebuild candidate images, change PR #47,
change PR #48 base, move tags, create releases, or push images.

## Scope

- JR-01 (P0): put the 10 previously ignored `evidence/build/*` files into Git,
  add an authoritative required-file inventory, and make checksums, manifests,
  archive membership, and committed Git objects mutually verifiable.
- JR-02 (P1): replace ambiguous `VERIFIED` source-attribution claims with an
  explicit proof-level model and independently verify source commits, trees,
  Dockerfile blobs, repositories, provenance revisions, and subject digests
  against local Git objects.

## Final validation identities

| Role | Value |
|---|---|
| v0.11.1 main baseline | `73f0ace9d7097118e386edd25654f7b4b4dfa58e` |
| PR #47 HEAD / source commit | `d7c7dff1183d140949062bf4e725b1bd31a2c1f2` |
| Source Git tree | `185b9cde8e9eefa527923f205c0881b392c0a6c6` |
| Remediation evidence candidate commit | `5304730174a266907bb8acfd92cf4d72911d7f2d` |
| Candidate archive SHA256 | `49ed4c70e8533b287b61298f65eae87b86e1c9e2a0b31fdac65c70fda0b61757` |
| PR #48 base | `fix/v0.11.1-container-high-cve-remediation@d7c7dff1183d140949062bf4e725b1bd31a2c1f2` |

The remediation evidence candidate commit is the clean Git object used for
Stage 8 validation. The documentation/report commit created from it is the PR
HEAD after this package is committed; CI must then run against that final PR
HEAD, while the evidence candidate remains the source-attached archive identity.

## Main deliverables

- `JR01_ROOT_CAUSE.md`, `JR01_GIT_OBJECT_INTEGRITY.md`
- `JR02_PROOF_LEVEL_MODEL.md`, `SOURCE_ATTRIBUTION_VERIFICATION.md`
- `VALIDATOR_SECURITY_REVIEW.md`, `TEST_COVERAGE.md`, `CI_GATE_REVIEW.md`
- `CLEAN_GIT_ARCHIVE_VALIDATION.md`, `CHECKSUM_ARCHIVE_VALIDATION.md`
- `RISK_REGISTER.md`, `FINAL_REMEDIATION_REPORT.md`
- `evidence/{git,checksums,validation,tests,ci}`

## Authorization boundary

No merge authorization is granted. PR #47 and PR #48 remain unmerged; no tag,
release, candidate registry, or production image mutation is performed by this
package.