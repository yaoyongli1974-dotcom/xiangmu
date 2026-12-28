# Clean Git Object Acceptance (Stage 8)

## Target commit

`FINAL_CANDIDATE_SHA = 5304730174a266907bb8acfd92cf4d72911d7f2d`

This commit was created on the PR #48 remediation branch after only JR-01/JR-02
related changes. `git diff --check` was clean before commit; no Dockerfile,
business code, dependency, image digest, or historical scan override was staged.

## Clean archive commands and results

```text
git archive --format=tar --output=/tmp/opencode/xiangmu-pr48-final-a.tar 5304730174a266907bb8acfd92cf4d72911d7f2d
# exit 0

# extract to a brand-new directory
rm -rf /tmp/opencode/xiangmu-pr48-final-a-clean
mkdir -p /tmp/opencode/xiangmu-pr48-final-a-clean
tar -xf /tmp/opencode/xiangmu-pr48-final-a.tar -C /tmp/opencode/xiangmu-pr48-final-a-clean
# exit 0

# Git tree vs archive file list diff
diff -u git-tree-files.txt archive-files.txt
# exit 0, empty diff (58 files each)

# clean archive checksum check
cd /tmp/opencode/xiangmu-pr48-final-a-clean/docs/releases/v0.11.1/security/provenance-correction-01
sha256sum -c checksums/SHA256SUMS
# exit 0 (53 entries all OK)

# strict validator with real Git objects (not archive-only .git absence)
python3 scripts/security/verify_v0111_provenance.py \
  --evidence-dir /tmp/opencode/xiangmu-pr48-final-a-clean/docs/releases/v0.11.1/security/provenance-correction-01 \
  --strict \
  --git-dir /tmp/opencode/xiangmu-pr48-jr-remediation/.git \
  --candidate-commit 5304730174a266907bb8acfd92cf4d72911d7f2d \
  --evidence-repo-path docs/releases/v0.11.1/security/provenance-correction-01 \
  --json-report /tmp/opencode/jr01-jr02-evidence/validation-report-a.json
# exit 0, VERIFICATION PASSED (122 checks, strict=True)
```

Git object database provenance: the validator read the local worktree
`.git` object store containing candidate commit `5304730...` and source commit
`d7c7dff...` (`git cat-file -t` both `commit`; source is ancestor of candidate).
`verification_scope = COMMITTED_GIT_OBJECTS`.

## Required set equality

```text
WORKTREE_REQUIRED_FILES = 56
GIT_TREE_REQUIRED_FILES = 56
REQUIRED_ARCHIVE_ROWS    = 54
REQUIRED_ARCHIVE_FILES   = 54 observed in tar
```

The 10 previously missing `evidence/build/*` files, `REQUIRED_EVIDENCE_FILES.md`,
manifests, checksums, and archive are present in both tree and clean archive.
No differences were found; any difference would be P0.

## Test run at candidate commit

`pytest -q backend/tests/security/test_v0111_provenance_verification.py`
ran against the code at candidate commit (and after report docs only docs
change): **70 passed**, exit 0.