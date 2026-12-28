# Validator Security Review (`scripts/security/verify_v0111_provenance.py`)

## Changes made

1. Added strict proof-level model (`UNVERIFIABLE`, `FIELD_CONSISTENT`,
   `SOURCE_ATTRIBUTION_VERIFIED`, `CRYPTOGRAPHICALLY_VERIFIED`) and computed
   `source_attribution` / `cryptographic_attestation` report sections.
2. Added read-only `GitObjectDB`: only local `--git-dir` is accepted; commands
   are fixed Git inspection calls (`cat-file`, `ls-tree`, `config`,
   `merge-base`), bounded by a 15-second timeout. No network fetch, no manifest
   command execution, no artifact download.
3. Added `REQUIRED_EVIDENCE_FILES.md` parsing and cross-set validation:
   required list, worktree files, candidate Git tree blobs, `SHA256SUMS`, and
   archive members/content must all agree. Added explicit unsafe path checks,
   duplicate checks, symlink/member mode checks, and archive member content
   comparison against source files.
4. Fixed previously observed robustness gaps:
   - `sbom.file` and `historical_original_evidence.source_path` now go through
     `safe_resolve` instead of direct path joins;
   - empty archive sidecar now reports an error instead of raising
     `IndexError`;
   - `strict` is used by verification and report flow;
   - legacy/ambiguous `VERIFIED` and unsupported cryptographic claims are
     rejected;
   - `provenance-manifest`/image/descriptor/base/SBOM/attestation cross-checks
     reject misleading status combinations.
5. CLI additions: `--git-dir`, `--candidate-commit`, `--evidence-repo-path`.
   JSON report schema 1.1 records verifier version, verification scope, required
   counts, Git tree/object flags, source attribution and cryptographic state.

## Residual limitations (documented, not hidden)

- The verifier is not a cryptographic signature verification engine. Signature
  booleans only become true when explicit verified-signature/identity evidence
  exists; current unsigned evidence remains `UNVERIFIABLE`, never Level 3.
- Repository identity is matched against locally configured remote URLs and
  manifest declarations; it does not contact the network to prove remote
  ownership.
- Git history verification proves object/tree/blob relationships in the supplied
  local object database; it is the caller's responsibility (CI checkout/archive
  contract) to supply the intended repository object database.

## Local static/runtime checks

See `evidence/validation/final-automation.txt`:

- `python3 -m compileall -q scripts/security`: exit 0
- `ruff check --config backend/pyproject.toml ...`: exit 0
- `mypy scripts/security/verify_v0111_provenance.py`: exit 0
- strict validator against clean archive + committed Git objects: exit 0,
  122 checks executed
- `sha256sum -c checksums/SHA256SUMS`: exit 0, 53 entries