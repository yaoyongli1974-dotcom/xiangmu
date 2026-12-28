# Baseline Verification (Stage 0)

## Live repository state before remediation

- Working repository: `/home/yao/project/xiangmu` (same Git repository as `/mnt/data/project/xiangmu`).
- Local branch before remediation: `fix/v0.11.1-pr47-provenance-correction`.
- Local HEAD before remediation: `1cf665d0f15423b2e6c34d9d3f66a05c3b0653f8`.
- Untracked pre-existing user file: `docs/releases/v0.11.1/RELEASE_READINESS_REPORT.md` (not modified, reset, cleaned, or stashed).
- Isolated worktree used for remediation: `/tmp/opencode/xiangmu-pr48-jr-remediation`.
- Remediation branch: `fix/v0.11.1-pr48-jr01-jr02-remediation` (created from `1cf665d0f15423b2e6c34d9d3f66a05c3b0653f8`).

## Remote baseline

| Ref | SHA / state |
|---|---|
| `origin/main` | `73f0ace9d7097118e386edd25654f7b4b4dfa58e` |
| PR #47 | OPEN, HEAD `d7c7dff1183d140949062bf4e725b1bd31a2c1f2`, base `main@73f0ace9d7097118e386edd25654f7b4b4dfa58e` |
| PR #48 | OPEN, HEAD `1cf665d0f15423b2e6c34d9d3f66a05c3b0653f8`, base `fix/v0.11.1-container-high-cve-remediation@d7c7dff1183d140949062bf4e725b1bd31a2c1f2` |
| PR #48 linear history | `73f0ace → d7c7dff → ca6dee0 → 1cf665d` |
| Existing local candidate images | unchanged; digests not modified by this task |

The remote PR #48 head matched the historical reference `1cf665d0...` at Stage 0;
JR-01 and JR-02 were therefore still present and applicable. No PR base change
or PR #47 change was made.

## Remediation commits

| Step | Commit |
|---|---|
| Starting PR #48 HEAD | `1cf665d0f15423b2e6c34d9d3f66a05c3b0653f8` |
| JR-01 + JR-02 code/evidence candidate commit | `5304730174a266907bb8acfd92cf4d72911d7f2d` |

`5304730174a266907bb8acfd92cf4d72911d7f2d` is the exact commit used for clean
Git archive and committed-object validation. Its tree is
`8799922093667148ba41f25766d616607c7977bd`. The source build commit remains
`d7c7dff1183d140949062bf4e725b1bd31a2c1f2`, whose Git tree is
`185b9cde8e9eefa527923f205c0881b392c0a6c6`; these two SHAs are intentionally
different and are verified by Git ancestry (`d7c7dff` is an ancestor of the
evidence candidate commit).