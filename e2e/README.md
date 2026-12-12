# Xiangmu browser E2E (Playwright)

Real browser (Chromium) tests against the **real stack**: nginx edge (`:8080`)
→ FastAPI → PostgreSQL 17 + Redis, as defined by the repository root
`compose.yaml`. Nothing is mocked or stubbed; every assertion reads a real HTTP
response, cookie, or rendered DOM node.

## Prerequisites

- Docker Engine + Compose v2/v5
- Node.js >= 20.19
- Python 3 (only for generating the temporary `.env` in `run.sh`)

The E2E stack is a **separate compose project** (`xme2e2e` by default). It never
touches the local dev database (host `:55432`) or Redis (host `:56379`).

## One command

```bash
bash scripts/e2e/run.sh
```

This script:

1. creates a temporary `.env` from `.env.example` with strong placeholder
   passwords and `ENV=local` (plain-HTTP local run, so the refresh cookie's
   `Secure` flag is relaxed — production keeps it on over TLS);
2. builds and starts `docker compose -p xme2e2e up -d --build`;
3. deploys a **same-origin** SPA build into the running `web` container (see
   *Known deploy bug* below);
4. waits for `/readyz == ready`;
5. installs Chromium and runs `npx playwright test`;
6. tears the stack down (`docker compose down -v`) and removes the temp `.env`;
   artifacts in `e2e/test-results/` and `e2e/playwright-report/` are preserved.

Useful flags (environment variables):

| Variable            | Effect                                                        |
|---------------------|---------------------------------------------------------------|
| `E2E_KEEP_UP=1`     | Leave the stack running after the run (for debugging).        |
| `E2E_SKIP_INSTALL=1`| Skip `npm install` + browser download.                        |
| `E2E_SKIP_OVERLAY=1`| Do **not** overlay the same-origin build (reproduces the bug).|
| `E2E_RELAX_CAPS=1`  | Keep Redis capabilities (needed on restricted sandbox kernels).|
| `WEB_PORT`          | Edge port (default `8080`).                                   |
| `E2E_COMPOSE_PROJECT`| Compose project name (default `xme2e2e`).                    |

## Running against an already-running stack

```bash
# stack already up at http://localhost:8080
cd e2e
npm install
npm run e2e:install         # playwright install --with-deps chromium
E2E_BASE_URL=http://localhost:8080 npx playwright test
```

`global-setup.ts` calls `/healthz`, `/readyz` and `/api/v1/version` first and
fails fast with an actionable message if the stack is not healthy.

## Test layout

| Spec                          | Covers |
|-------------------------------|--------|
| `auth.spec.ts`                | client-side validation (no request), unified wrong-password error, login → dashboard via real `/auth/me`, logout → `/login`, unauthenticated 401 shape. |
| `tenant-isolation.spec.ts`    | two tenants; A sees only its tenant, cannot switch to B (403 `tenant_forbidden`), cannot read B project (404, no data) in API + UI, cannot read B memberships. |
| `project-workflow.spec.ts`    | create org + project, add member with `role_codes`, project detail member row, org tree, audit shows `org.create`/`project.create` (server-side filter). |
| `session-security.spec.ts`    | cookie attrs (HttpOnly/Strict/path), no tokens in localStorage/sessionStorage/`document.cookie`, reload recovers session, refresh-token replay → 401 `refresh_reuse`, logout revokes refresh. |
| `audit.spec.ts`               | table renders, action filter is server-side, pagination (page size + page 2) hits the backend. |

Configuration (`playwright.config.ts`): `baseURL` = `E2E_BASE_URL` (default
`http://localhost:8080`), one Chromium project, `trace: retain-on-failure`,
`screenshot: only-on-failure`, `video: retain-on-failure`, `retries: 1` under
CI else `0`, list + html reporters, `fullyParallel: false`, a single worker
(specs share one database).

## Known deploy bug (workaround in `run.sh`, not fixed in product code)

`deploy/Dockerfile.web` runs `npm run build` without setting
`VITE_API_BASE_URL`, and `.dockerignore` excludes `frontend/.env*` (only
`.env.example` is kept). With no `.env` present, `frontend/src/api/client.ts`
falls back to `http://localhost:8000`, so the packaged bundle makes cross-origin
calls that nginx's CSP (`connect-src 'self'`) blocks — login in the real
stack is broken in a browser.

`run.sh` works around this by building the SPA with `VITE_API_BASE_URL=""`
(same-origin `/api/v1`) and copying that `dist` into the running `web`
container. This exercises the genuine nginx config, FastAPI, PostgreSQL and
Redis. The fix belongs in the web build (set `VITE_API_BASE_URL=` at build time
or ship a checked-in `frontend/.env.production` with an empty base URL).

## Sandbox notes

- On kernels that reject `setpriv` privilege dropping once all capabilities are
  dropped, Redis's healthcheck fails under `cap_drop: ALL`. `E2E_RELAX_CAPS=1`
  adds a local-only compose override. This is an environment limitation, not a
  product defect.
