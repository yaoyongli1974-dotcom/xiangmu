# JR-01 Root Cause and Fix

## Confirmed root cause

- `.gitignore` line 28 contained the broad rule `build/`, which matched every
  directory named `build` including
  `docs/releases/v0.11.1/security/provenance-correction-01/evidence/build/`.
- `.gitignore` line 47 (`*.log`) additionally matched `api-build.log` and
  `web-build.log`.
- Consequently `git ls-tree -r 1cf665d` contained only 47 files under the
  evidence directory, while the working disk contained 57 files. The 10
  required build-evidence files were present on the developer disk and inside
  the archive, but absent from PR #48 Git objects.
- A clean `git archive 1cf665d` extraction therefore failed:
  - `sha256sum -c checksums/SHA256SUMS` missed the 10 build files;
  - `verify_v0111_provenance.py --strict` failed with 26 errors;
  - the old `verification-report.json` recorded 65 checks/exit 0 from a dirty
    working tree, contradicting the committed PR tree;
  - PR #48 CI 18/18 did not invoke the provenance validator, so it could not
    detect the missing committed files.

## Fix implemented

`.gitignore` now ends with two narrowly scoped negation rules:

```gitignore
!docs/releases/v0.11.1/security/provenance-correction-01/evidence/build/
!docs/releases/v0.11.1/security/provenance-correction-01/evidence/build/**
```

Verification (`git check-ignore -v`) shows the 10 files are unignored by line 59
of `.gitignore`. The broad `build/` rule and `*.log` rule remain intact for the
rest of the repository. No evidence directory migration was needed.

## Required evidence inventory

`evidence/REQUIRED_EVIDENCE_FILES.md` was added with 56 required rows:
each row declares relative path, purpose, source, Git membership, SHA256SUMS
membership, archive membership, and manifest reference. The verifier parses
this file as the authoritative inventory instead of inferring requirements only
from the existing `SHA256SUMS`.

## Integrity invariants now enforced

The validator fails if any of the following occurs:

1. a required file is missing from disk;
2. a required file exists on disk but not in the candidate commit Git tree;
3. a required file differs from the committed Git blob;
4. a required file is missing from `SHA256SUMS`;
5. a file is in `SHA256SUMS` but not declared required;
6. a required file is missing from the archive, differs from the source file,
   or the archive has unexpected members;
7. an evidence file required under `evidence/` is not referenced by
   `provenance-manifest.evidence_files`;
8. a required manifest/archive/checksums reference is missing;
9. path traversal, absolute paths, symlinks, unsafe archive member modes, or
   malformed archive sidecars are present;
10. strict validation is run without `--git-dir` and `--candidate-commit`.

## Result

JR-01 is **CLOSED** for the evidence candidate commit
`5304730174a266907bb8acfd92cf4d72911d7f2d`: all 10 files are tracked in Git,
the clean archive file set equals the Git tree file set, checksums exit 0, and
strict validation against committed Git objects exits 0.