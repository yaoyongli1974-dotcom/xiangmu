# JR-01 Git Object Integrity Evidence

## Ten restored evidence/build files

All 10 files were copied byte-for-byte from the original working-tree evidence
(also present in the historical archive) into the isolated worktree, then
committed. No empty, synthesized, or overwritten evidence was used.

| Path (under provenance-correction-01) | SHA256 |
|---|---|
| `evidence/build/Dockerfile.api` | `78563def090dc9ec1ac383a28f46c4f756e7e93084d50c670f26d365793e92a2` |
| `evidence/build/Dockerfile.web` | `881666460559553e4b68e3f52599e5e00ff0122ab926ec6f3fc14ad532655aee` |
| `evidence/build/api-build.log` | `147b3b2ff03bfa030345a315148a20c29aecfa10aafed3e65f9d75d59fc2bc47` |
| `evidence/build/web-build.log` | `19f769185f2b8294aa58eaeb117fb8683f09233c3ab26c210505c835cd923b0f` |
| `evidence/build/api-provenance-attestation.json` | `767e3fb5708a3d784e852f914c8c87a9dea51305bc91389097e0d28db1b308c3` |
| `evidence/build/web-provenance-attestation.json` | `6e275a1502e0447337998c2e06fb5d6adbab527e786be65e4e893bce4e768b8a` |
| `evidence/build/base-image-resolution.txt` | `53af1900966df77e21b2bc22726eda5710a6351772f553b9639ab7a157ea6ae9` |
| `evidence/build/build-context.json` | `525f6de791bf22efa888b575266fd018eabc069d963f9a0b00d452d5663f7ff0` |
| `evidence/build/compose-config.txt` | `bc36f37225762a65faad5fced21ffea68355862da47a74a44b2d0056502ec153` |
| `evidence/build/runtime-verification.txt` | `422ef8acd81f122864a7b127943fb4762dc8f9c7881d7368108b395c9c77fa80` |

These hashes match the original `checksums/SHA256SUMS` entries for those files.

## Clean archive file-set equality

For evidence candidate `5304730174a266907bb8acfd92cf4d72911d7f2d`:

- Git tree files under `docs/releases/v0.11.1/security/provenance-correction-01`: 58.
- Files extracted from `git archive --format=tar 530473...` under the same path: 58.
- `diff -u` of sorted lists: exit 0 (empty diff), file `evidence/git/git-vs-archive.diff`.
- Required evidence list rows: 56; required set present in worktree: 56;
  required set present in candidate Git tree: 56; required archive members: 54
  (the 56-row inventory includes the archive and sidecar, which are deliberately
  outside the archive).

## Set consistency result

```text
WORKTREE_REQUIRED_FILES  = 56
GIT_TREE_REQUIRED_FILES  = 56
ARCHIVE_REQUIRED_FILES   = 54 (archive + sidecar excluded by design)
REQUIRED_ARCHIVE_ROWS    = 54
```

No required-file differences exist between disk, committed Git tree, and clean
archive. Raw lists are in `evidence/git/git-tree-files.txt` and
`evidence/git/archive-files.txt`.