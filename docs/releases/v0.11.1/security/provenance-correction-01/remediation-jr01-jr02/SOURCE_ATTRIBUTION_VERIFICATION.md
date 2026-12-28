# Independent Source Attribution Verification

## Inputs and contract

The verifier accepts explicit, local, read-only inputs:

- `--git-dir PATH`: local Git object database (bare repo, `.git` directory, or
  gitdir file). It never fetches from a remote URL and never executes commands
  or downloads artifacts named in a manifest.
- `--candidate-commit SHA`: 40-char commit containing the committed evidence
  tree (the PR HEAD / evidence candidate).
- `--evidence-repo-path PATH`: repository-relative path to
  `docs/releases/v0.11.1/security/provenance-correction-01`.

It reads Git objects with `git --git-dir <PATH> cat-file`, `ls-tree -z`,
`merge-base --is-ancestor`, and `config` only. If the object database is not
provided, the verifier cannot claim Level 2.

## Source commit verification executed

For both API and Web:

1. `source_commit` is a valid 40-char SHA and is not `main_baseline`.
2. `git cat-file -t d7c7dff...` returns `commit`.
3. Source commit has only one parent (not a merge commit), and is not the
   candidate evidence commit.
4. `merge-base --is-ancestor d7c7dff... 5304730...` returns 0.
5. Source commit tree is
   `185b9cde8e9eefa527923f205c0881b392c0a6c6`, matching
   `build_context_tree` and present as a Git tree object.
6. Repository identity matches the Git remote URL and manifest/provenance
   repository after normalization (`https://github.com/yaoyongli1974-dotcom/xiangmu`).
7. `git ls-tree` and `git cat-file -p` on source commit yield:
   - `deploy/Dockerfile.api` blob
     `902fb86df8717a3db322d80aa412a72b17a72a38`, SHA256
     `78563def...92a2`;
   - `deploy/Dockerfile.web` blob
     `5312a02d7e8fba9d47f2333ea1e0d2f77ffc45d1`, SHA256
     `88166646...5aee`.
   Both blobs equal the committed evidence copies and their content SHA256.
8. Provenance attestation `vcs:revision` equals `d7c7dff...`; `vcs:source`
   matches the repository; subject digest equals the platform manifest digest
   (`api` `5f0cb510...14d78b`, `web` `c7544769...873b6d`) and the descriptor
   verifies index/platform relationships. API/Web source commits are equal.

## Output observed

From `evidence/validation/validation-report-candidate-a.json`:

- `source_attribution.status = SOURCE_ATTRIBUTION_VERIFIED`.
- Per-image booleans `git_object_verified`, `repository_verified`,
  `tree_verified`, `dockerfile_blob_verified`,
  `provenance_revision_matched`, `subject_digest_matched` are all `true` for
  API and Web.
- `cryptographic_attestation.status = UNVERIFIABLE`; all signature/trusted
  identity booleans are `false`.

## Historical candidates

Historical API `sha256:3b157823...d7fbc` and Web
`sha256:0ab19219...ca027` remain untouched in manifests with
`source_commit=null`, `SOURCE_ATTRIBUTION_PARTIAL`, and
`PARTIALLY_VERIFIED`; the verifier rejects attempts to promote historical
candidates to `SOURCE_ATTRIBUTION_VERIFIED`.

## Candidate digests preserved

No image was rebuilt or retagged. Candidate identities remain:

- API `sha256:54d26bacbbe075be42923f68f6a1c404f45459f6efb4f0c0fa108822c9cffd97`
- Web `sha256:e31e677bd1fd07159c01c1074ebc95d90778964c97d26d0aafcdbc5ae61987ff`