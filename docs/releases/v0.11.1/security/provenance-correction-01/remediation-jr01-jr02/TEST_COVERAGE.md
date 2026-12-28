# Test Coverage (Stage 6)

## Counts

| Metric | Count |
|---|---:|
| Original tests (preserved) | 35 |
| New JR-01 / JR-02 regression tests | 35 |
| Total collected | 70 |
| Passed | 70 |
| Failed | 0 |
| Skipped | 0 |
| Xfailed | 0 |

Evidence: `evidence/tests/pytest.txt` and `evidence/tests/collect-only.txt`.
No original test was deleted and no assertion was weakened; the old strict CLI
test was updated to supply real Git objects so it exercises the new proof-level
contract.

## JR-01 coverage added

- required evidence missing on disk;
- required file present on disk but absent from the candidate Git tree;
- required file present on disk but not in `SHA256SUMS`;
- checksum path missing and checksum hash mismatch;
- manifest required-file reference missing;
- archive missing, archive member missing, archive member content mismatch;
- real `git archive` missing file + validator failure;
- required list `../` traversal, absolute path, symlink escape.

## JR-02 coverage added

- valid SHA format but missing Git object;
- manifest/provenance fields consistent but Git object missing;
- source commit points to a non-commit object;
- invalid source commit SHA format;
- repository identity mismatch via real Git remote change;
- source commit tree missing;
- Dockerfile blob mismatch and Dockerfile path missing in source commit;
- provenance revision mismatch;
- unreadable/missing Git object database (`InputError` / CLI exit 2);
- source commit equals main baseline; source commit equals candidate/PR HEAD;
- merge commit rejected as source commit (real `git commit-tree` two-parent object);
- unsigned declaration of `CRYPTOGRAPHICALLY_VERIFIED` rejected;
- field-consistency only yields `FIELD_CONSISTENT`, not Level 2;
- strict mode rejects low proof level without Git objects;
- unsigned attestations yield cryptographic `UNVERIFIABLE`;
- historical `source_commit=null` / `SOURCE_ATTRIBUTION_PARTIAL` preserved and
  cannot be promoted;
- API/Web source_commit mismatch rejected;
- strict CLI with real Git objects reports `COMMITTED_GIT_OBJECTS` scope and
  matching required counts.

## Test design independence

The fixture creates a real temporary Git repository (`git init`, commits,
trees, blobs, remote URL), commits Dockerfiles in a source commit, commits the
evidence set in a separate candidate commit, and uses real `git archive`,
`git cat-file`, filesystem paths, malicious paths, and malformed manifests.
Assertions check specific statuses, booleans, error substrings, exit codes, and
report fields—not merely successful calls. No test mocks the Git verification
results as true.