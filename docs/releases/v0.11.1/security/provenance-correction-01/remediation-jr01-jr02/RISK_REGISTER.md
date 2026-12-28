# Risk Register after JR-01 / JR-02 Remediation

| ID | Level | Status | Fact / evidence | Impact | Disposition | Blocks merge? | Blocks release? |
|---|---|---|---|---|---|---|---|
| JR-01 | P0 | **CLOSED** | 10 `evidence/build/*` files tracked; clean `git archive` strict/checksum checks exit 0; 56 required rows = 56 worktree = 56 Git tree; archive 54 required members | Previously PR #48 could not be reproduced from committed Git objects | Fixed with exact `.gitignore` negation, required inventory, strict validator and CI gate | No (remediated candidate) | No (for this finding) |
| JR-02 | P1 | **CLOSED** | Explicit proof levels; Git commit/tree/Dockerfile blob/repository/provenance revision/subject verified; 35 new regression tests; unsigned remains Level 0 crypto | Previously field consistency was overstated as VERIFIED | Fixed with read-only Git object verification and computed report; strict fails low proof levels | No (remediated candidate) | No (for this finding) |
| PC01-R01 / historical source attribution | P1 | Retained as documented limitation | Historical candidates `3b1578...` / `0ab192...` remain `superseded`, `source_commit=null`, `SOURCE_ATTRIBUTION_PARTIAL` | Historical artifacts cannot be fully source-attributed | Keep as historical evidence; do not reuse as release candidates | No (current candidate separate) | Yes until owner decides historical disposal |
| PC01-R02 / unsigned BuildKit provenance | P1 | Retained | API/Web provenance and SBOM attestations have no signatures; `cryptographic_attestation.status=UNVERIFIABLE` | Cannot claim cryptographic publisher identity | Preserve `PARTIALLY_VERIFIED` / Level 0 crypto; owner decision DEC-JR-03 | Not automatically blocking if risk accepted; must not be described as signed proof | Yes until release policy accepts limitation |
| PC01-R03 / floating base tags + apk upgrade | P2 | Retained | Dockerfiles unchanged; digest recorded per build but tags remain floating | Rebuild not fully reproducible | Keep P2; future digest-pinning specialty | No | Yes until accepted/planned |
| PC01-R04 / candidate not pushed | P2 | Retained | Candidate images remain local; no registry push authorized/executed | Candidate not independently pullable yet | Keep local; DEC-JR-05 | No | Yes for formal release |
| PC01-R05 / GHCR old tags + release | P2 | Retained | GHCR `v0.11.1` still points old vulnerable digests; Tag peel old main; no Release | Version identity conflict if released now | No mutation in this task; DEC-JR-06 | No | Yes |
| PC01-R06 / historical SBOM external binding | P3 | Retained | Historical SBOMs use Syft 1.31.0 and external digest/file hash reference | Historical SBOM weaker than new build | Keep historical explanation; do not conflate with new SBOM | No | No (if documented) |
| PC01-R07 / Web Trivy OS label difference | P3 | Retained | Trivy reports OS 3.23.4 vs `/etc/alpine-release` 3.23.8; first review explained layer merge; original investigation retained | Potential future scanner interpretation confusion | Retain P3 and original evidence | No | No |
| PC01-R08 / temporary worktree cleanup | P3 | Retained | Isolated worktree `/tmp/opencode/xiangmu-pr48-jr-remediation` may be removed on host restart | Local-only workspace disappears | All committed evidence preserved in Git; no reliance on temp path | No | No |
| PC01-R09 / runtime verification scope | P3 | Retained | Historical runtime evidence scope unchanged; this task did not rebuild/re-run containers | Limited storage/load coverage | Preserve P3, do not claim expanded runtime testing | No | No |
| JR-03 / report-doc commit after evidence candidate | P2 (process) | New, controlled | Evidence candidate `5304730...` validated by clean archive; report/docs commit follows and CI must rerun strict gate on PR HEAD | Report commit SHA differs from evidence candidate SHA | Stage 11 checks final PR HEAD CI; report explains two-stage relationship | No, if final CI passes | No |
| JR-04 / CI dependency on final PR head archive | P2 (process) | Closed for CI-validated SHA; re-check after docs commit | `provenance-evidence-gate` executed on `6979dd9` and passed 19/19 | Further docs-only commits still need final CI confirmation | Block on final PR HEAD CI; do not bypass | Recheck final head | No |

## Target assessment

- JR-01 and JR-02 are closed by committed evidence and automated tests.
- No new P0 remains in the remediation candidate.
- Retained risks are documented non-blocking-for-second-review items except
  release readiness remains `NOT_READY` pending owner decisions and final CI.