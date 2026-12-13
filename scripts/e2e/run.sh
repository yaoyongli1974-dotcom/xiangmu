#!/usr/bin/env bash
# Bring up the real Xiangmu stack, run the Playwright browser E2E suite, tear it
# down. Artifacts (traces, screenshots, videos, HTML report) are preserved.
#
# Real stack = compose.yaml: nginx web (:8080) -> FastAPI api -> PostgreSQL 17 +
# Redis. This script never touches the local dev PG (xm-pg) or Redis
# (xm-redis-test) containers; it only manages its own COMPOSE_PROJECT_NAME.
#
# Usage:
#   bash scripts/e2e/run.sh                 # full build + run + down
#   E2E_KEEP_UP=1 bash scripts/e2e/run.sh   # leave the stack running afterwards
#   E2E_SKIP_INSTALL=1 bash scripts/e2e/run.sh
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

PROJECT="${E2E_COMPOSE_PROJECT:-xme2e2e}"
PORT="${WEB_PORT:-8080}"
BASE_URL="${E2E_BASE_URL:-http://localhost:$PORT}"
ENV_FILE="$ROOT_DIR/.env"
ENV_CREATED=0
OVERRIDE_FILE="$(mktemp -t xm-e2e-override.XXXXXX.yaml)"

log() { printf '\n[e2e] %s\n' "$*"; }

cleanup() {
  local status=$?
  if [[ "${E2E_KEEP_UP:-0}" != "1" ]]; then
    log "Tearing down compose project $PROJECT"
    docker compose -p "$PROJECT" -f compose.yaml ${OVERRIDE_ARGS:-} down -v || true
  else
    log "E2E_KEEP_UP=1 -> leaving stack $PROJECT running at $BASE_URL"
  fi
  rm -f "$OVERRIDE_FILE"
  if [[ "$ENV_CREATED" == "1" ]]; then
    log "Removing temporary .env"
    rm -f "$ENV_FILE"
  fi
  exit $status
}
trap cleanup EXIT INT TERM

# --- 1. Temporary .env ------------------------------------------------------
if [[ -e "$ENV_FILE" ]]; then
  log "Using existing .env (not creating or deleting it)"
else
  log "Generating temporary .env from .env.example"
  python3 - "$ENV_FILE" <<'PY'
import secrets, sys, re
src = open('.env.example').read()
vals = {
    'COMPOSE_PROJECT_NAME': 'xme2e2e',
    # Plain-HTTP local run: the backend relaxes the Secure refresh cookie for
    # env in {local,test,dev}. Production keeps Secure=True over TLS.
    'ENV': 'local',
    'WEB_PORT': __import__('os').environ.get('WEB_PORT', '8080'),
    'POSTGRES_DB': 'xiangmu',
    'POSTGRES_USER': 'postgres',
    'POSTGRES_PASSWORD': secrets.token_urlsafe(24),
    'MIGRATION_OWNER_PASSWORD': secrets.token_urlsafe(24),
    'APP_RUNTIME_PASSWORD': secrets.token_urlsafe(24),
    'BACKUP_OPERATOR_PASSWORD': secrets.token_urlsafe(24),
    'RESTORE_OPERATOR_PASSWORD': secrets.token_urlsafe(24),
    'JWT_SECRET': secrets.token_urlsafe(48),
    'REDIS_PASSWORD': secrets.token_urlsafe(24),
    'REDIS_MAXMEMORY': '256mb',
    'BACKUP_ENCRYPTION': 'none',
    'AGE_RECIPIENT': '',
}
vals['REDIS_URL'] = f"redis://:{vals['REDIS_PASSWORD']}@redis:6379/0"
# Lower bcrypt cost so ~25 registrations per run stay fast; still real hashing.
vals['BCRYPT_ROUNDS'] = '4'
out = []
seen = set()
for line in src.splitlines():
    key = line.split('=', 1)[0].strip()
    if line.strip() and not line.lstrip().startswith('#') and key in vals:
        out.append(f'{key}={vals[key]}')
        seen.add(key)
    else:
        out.append(line)
for key, value in vals.items():
    if key not in seen:
        out.append(f'{key}={value}')
open(sys.argv[1], 'w').write('\n'.join(out) + '\n')
PY
  ENV_CREATED=1
fi

# --- 2. Compose files -------------------------------------------------------
# Sandbox note: Redis's alpine entrypoint uses setpriv to drop privileges, which
# the kernel may reject if all capabilities are dropped. When E2E_RELAX_CAPS=1 we
# add an override that keeps Redis's capabilities. This never applies to the
# product compose file; it is a local hardening relaxation for restricted hosts.
OVERRIDE_ARGS=""
if [[ "${E2E_RELAX_CAPS:-0}" == "1" ]]; then
  cat > "$OVERRIDE_FILE" <<'YAML'
services:
  redis:
    cap_drop: !reset []
    security_opt: !reset []
YAML
  OVERRIDE_ARGS="-f $OVERRIDE_FILE"
  log "E2E_RELAX_CAPS=1 -> applying sandbox capability override for redis"
fi
COMPOSE_FILES=(-f compose.yaml)
[[ -n "$OVERRIDE_ARGS" ]] && COMPOSE_FILES+=(-f "$OVERRIDE_FILE")

# --- 3. Build + up ----------------------------------------------------------
log "Building and starting compose project $PROJECT"
E2E_WEB_PORT="$PORT" docker compose -p "$PROJECT" "${COMPOSE_FILES[@]}" up -d --build

# --- 4. Deploy a same-origin SPA build --------------------------------------
# KNOWN DEPLOY BUG (reported to the owner, not fixed here): deploy/Dockerfile.web
# does not set VITE_API_BASE_URL, and .dockerignore excludes frontend/.env*, so
# the packaged bundle defaults to http://localhost:8000 which nginx CSP's
# `connect-src 'self'` blocks -> browser login does not work in the real stack.
# To still exercise the real nginx + FastAPI + PG + Redis, build the SPA with an
# empty API base (same-origin /api/v1) and place it in the running web container.
# Skip with E2E_SKIP_OVERLAY=1 (the suite will then fail on login, as expected).
if [[ "${E2E_SKIP_OVERLAY:-0}" != "1" ]]; then
  log "Building SPA with same-origin API base and overlaying it into the web container"
  ( cd frontend && VITE_API_BASE_URL="" VITE_API_PROXY_TARGET="" npm run build )
  WEB_CID="$(docker compose -p "$PROJECT" "${COMPOSE_FILES[@]}" ps -q web)"
  docker cp frontend/dist/. "$WEB_CID:/usr/share/nginx/html/"
fi

# --- 5. Wait for health -----------------------------------------------------
log "Waiting for $BASE_URL/readyz"
ready=0
for _ in $(seq 1 90); do
  if curl -fsS "$BASE_URL/readyz" 2>/dev/null | grep -q '"status":"ready"'; then
    ready=1
    break
  fi
  sleep 2
done
if [[ "$ready" != "1" ]]; then
  log "Stack did not become ready in time; recent logs:"
  docker compose -p "$PROJECT" "${COMPOSE_FILES[@]}" logs --tail=60 api web || true
  exit 1
fi
curl -fsS "$BASE_URL/healthz" >/dev/null
curl -fsS "$BASE_URL/api/v1/version" >/dev/null
log "Stack ready at $BASE_URL"

# --- 6. Playwright ----------------------------------------------------------
if [[ "${E2E_SKIP_INSTALL:-0}" != "1" ]]; then
  log "Installing Chromium for Playwright"
  ( cd e2e && npm install --no-audit --no-fund && npm run e2e:install )
fi

log "Running Playwright E2E"
( cd e2e && E2E_BASE_URL="$BASE_URL" npx playwright test "$@" )
status=$?
log "Playwright finished with exit code $status (artifacts in e2e/test-results and e2e/playwright-report)"
exit $status
