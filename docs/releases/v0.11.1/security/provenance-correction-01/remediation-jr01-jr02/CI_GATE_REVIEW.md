# CI Gate Remediation (Stage 7)

## Gap before remediation

PR #48 CI (`ci.yml` and `security.yml`) had 18/18 checks passing but did not
invoke `scripts/security/verify_v0111_provenance.py`, did not run
`sha256sum -c checksums/SHA256SUMS`, and did not verify required evidence files
against the checked-out Git tree. A clean PR archive failure was therefore not
gated.

## Added job: `provenance-evidence-gate`

Added to `.github/workflows/ci.yml` with `CANDIDATE_COMMIT` set to
`${{ github.event.pull_request.head.sha || github.sha }}` and checkout
configured with `ref: ${{ github.event.pull_request.head.sha || github.sha }}`
and `fetch-depth: 0`.

Steps (all blocking; no `continue-on-error`, no `|| true`, no artifact-only
pass):

1. Install backend dev dependencies.
2. Verify candidate commit is a commit and create a clean Git archive:
   `git cat-file -t ...`, `git archive --format=tar`, extract to
   `$RUNNER_TEMP/candidate-clean`.
3. Compare `git ls-tree -r --name-only <candidate> <evidence path>` with files
   found in the clean archive; assert `Dockerfile.api`,
   `api-provenance-attestation.json`, and `REQUIRED_EVIDENCE_FILES.md` are
   present.
4. Run `sha256sum -c checksums/SHA256SUMS` inside the clean archive evidence
   directory.
5. Run strict validator with clean archive evidence and the real checkout Git
   object database:
   `--strict --git-dir "$GITHUB_WORKSPACE/.git" --candidate-commit "$CANDIDATE_COMMIT" --evidence-repo-path ...`
6. Run `pytest -q tests/security/test_v0111_provenance_verification.py`.

Any missing required file, checksum/manifest/archive/provenance failure,
inflated proof level, unsigned cryptographic claim, test failure, or strict
failure makes the job fail.

## CI trigger detail

The checkout uses the PR head SHA (not GitHub's synthetic merge commit) so
`--candidate-commit` and the archived evidence match the actual PR #48 commit.
Full history preserves the `d7c7dff` source object for Level 2 verification.

## Post-push CI status

See `evidence/ci/` and `FINAL_REMEDIATION_REPORT.md` for the final pushed SHA
and GitHub Actions run results (recorded after push).