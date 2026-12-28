# Checksum, Manifest, and Archive Validation

## SHA256SUMS

- `checksums/SHA256SUMS` has 53 entries: 53 required files marked
  `In SHA256SUMS=yes` (the archive and sidecar are excluded to prevent circular
  hashing; `SHA256SUMS` does not hash itself).
- Clean archive validation from the provenance directory:
  `sha256sum -c checksums/SHA256SUMS` -> exit 0, 53 OK.
- No duplicate entries, absolute paths, `../` paths, archive-directory entries,
  or self-hash entries; validator also rejects these.

## Manifest consistency

- `manifests/image-manifest.json` and `manifests/provenance-manifest.json`
  candidate images now use `status: SOURCE_ATTRIBUTION_VERIFIED` without the
  ambiguous legacy `verification_status: VERIFIED`.
- Base-image status is `FIELD_CONSISTENT`; security-scan status is
  `FIELD_CONSISTENT`; SBOM/attestation status remains `PARTIALLY_VERIFIED`.
- Candidate API/Web digests remain exactly:
  - API `sha256:54d26bacbbe075be42923f68f6a1c404f45459f6efb4f0c0fa108822c9cffd97`
  - Web `sha256:e31e677bd1fd07159c01c1074ebc95d90778964c97d26d0aafcdbc5ae61987ff`
- Historical candidates remain `source_commit=null`,
  `SOURCE_ATTRIBUTION_PARTIAL`, `PARTIALLY_VERIFIED`.
- Release flags remain `release_status=NOT_RELEASED`, `release_authorized=false`,
  `tag_mutation_authorized=false`, `registry_push_authorized=false`.

## Archive

| Item | Value |
|---|---|
| Archive path | `evidence/archive/xiangmu-v0.11.1-provenance-correction-01-evidence.tar.gz` |
| Archive SHA256 | `49ed4c70e8533b287b61298f65eae87b86e1c9e2a0b31fdac65c70fda0b61757` |
| Sidecar | `...tar.gz.sha256` matches archive (validator + shell) |
| Members | 54 (53 checksummed required files + `checksums/SHA256SUMS`) |
| Member path safety | no absolute paths, no `..`, no symlinks/hardlinks, no duplicates |
| Content comparison | each member byte/hash compared against source file on disk |

The previous archive (`931,267 bytes`, SHA `c5d90d23...`) is superseded by
this JR-01 remediation archive; historical original evidence under
`evidence/original/` is unchanged and retained. The archive was regenerated
from the updated required file set and checksums, not copied from the old
archive.

Derived archive validation outputs (`archive-verification.txt`,
`verification-report.json`) are outside the required immutable set and are not
hashed by `SHA256SUMS`; the updated verification report is bound to
`COMMITTED_GIT_OBJECTS` and candidate `5304730174a266907bb8acfd92cf4d72911d7f2d`.