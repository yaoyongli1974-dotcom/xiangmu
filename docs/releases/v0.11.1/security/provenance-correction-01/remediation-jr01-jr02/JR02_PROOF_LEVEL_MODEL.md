# JR-02 Proof-Level Model

## Explicit levels

The verifier defines exactly four ordered proof levels:

| Level | State | Meaning |
|---:|---|---|
| 0 | `UNVERIFIABLE` | Required objects/evidence are missing, unreadable, contradictory, or verification could not be completed. |
| 1 | `FIELD_CONSISTENT` | Manifest/provenance fields agree with each other, but no independent Git-object source verification was performed. |
| 2 | `SOURCE_ATTRIBUTION_VERIFIED` | Source commit, repository identity, tree, Dockerfile blob/content, provenance revision, and subject digest were verified against a read-only local Git object database. |
| 3 | `CRYPTOGRAPHICALLY_VERIFIED` | Signature presence, signature verification, and trusted identity verification all independently succeed. |

## Ambiguous status removal

The previous candidate source-attribution field
`verification_status: "VERIFIED"` was removed from `image-manifest.json` and
`provenance-manifest.json`. The verifier now rejects the legacy token `VERIFIED`
as ambiguous for candidate evidence, base-image status, attestation status, and
SBOM status. Historical candidate files retain their existing
`PARTIALLY_VERIFIED` / `SOURCE_ATTRIBUTION_PARTIAL` semantics.

## Computed report structure

The validator computes (not hard-codes) this report shape:

```json
{
  "source_attribution": {
    "status": "UNVERIFIABLE | FIELD_CONSISTENT | SOURCE_ATTRIBUTION_VERIFIED | CRYPTOGRAPHICALLY_VERIFIED",
    "declared_source_commit": "...",
    "git_object_verified": true,
    "repository_verified": true,
    "tree_verified": true,
    "dockerfile_blob_verified": true,
    "provenance_revision_matched": true,
    "subject_digest_matched": true,
    "images": {
      "api": {"status": "...", "...": "per-image booleans"},
      "web": {"status": "...", "...": "per-image booleans"}
    }
  },
  "cryptographic_attestation": {
    "status": "UNVERIFIABLE",
    "signature_present": false,
    "signature_verified": false,
    "trusted_identity_verified": false,
    "attestations": {"api-provenance": {"...": "..."}}
  }
}
```

Every boolean is produced by an independent check. In the current unsigned
build, each boolean is `false`: no signature payloads exist, signature
verification is not asserted, and no trusted identity evidence is present.

## Strict-mode behavior

- If candidate manifest declares `SOURCE_ATTRIBUTION_VERIFIED` but no Git object
  database/candidate commit is supplied, strict mode fails (`exit 1`).
- If the computed level is `FIELD_CONSISTENT` or `UNVERIFIABLE` under strict
  mode, verification fails.
- A claim of `CRYPTOGRAPHICALLY_VERIFIED` or unsupported
  `trusted_identity_verified: true` fails without cryptographic evidence.
- Non-strict mode may return `ok` for field-consistency with warnings, but it
  never upgrades the computed status to Level 2 or Level 3.
- Strict + valid Git objects + unsigned attestations passes with
  `source_attribution.status=SOURCE_ATTRIBUTION_VERIFIED` and
  `cryptographic_attestation.status=UNVERIFIABLE`; unsigned status is not
  silently promoted to cryptographic trust.

## Current result

For API and Web candidate images:

- `source_attribution.status = SOURCE_ATTRIBUTION_VERIFIED`.
- `cryptographic_attestation.status = UNVERIFIABLE`.
- Four attestations (`api-provenance`, `web-provenance`, `api-sbom`,
  `web-sbom`) have `signature_present=false`, `signature_verified=false`,
  `trusted_identity_verified=false`; declared status remains
  `PARTIALLY_VERIFIED`.

JR-02 is **CLOSED** for the remediation candidate commit.