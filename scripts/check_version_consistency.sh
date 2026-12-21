#!/usr/bin/env bash
# Assert one version across: VERSION, backend/pyproject.toml,
# frontend/package.json and the current git tag (when HEAD is tagged).
#
# Usage: check_version_consistency.sh [--allow-missing-frontend] [--tag vX.Y.Z]
# Exit 0 only when every present source agrees.
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
ALLOW_MISSING_FRONTEND=0
EXPLICIT_TAG="${GIT_TAG:-}"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --allow-missing-frontend) ALLOW_MISSING_FRONTEND=1; shift ;;
    --tag) EXPLICIT_TAG="${2:?}"; shift 2 ;;
    -h | --help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

[ -f "${REPO_ROOT}/VERSION" ] || { echo "FAIL: VERSION file missing" >&2; exit 1; }
[ -f "${REPO_ROOT}/backend/pyproject.toml" ] || { echo "FAIL: backend/pyproject.toml missing" >&2; exit 1; }
command -v python3 >/dev/null || { echo "FAIL: python3 required" >&2; exit 1; }

VERSION_FILE="$(tr -d '[:space:]' <"${REPO_ROOT}/VERSION")"
PYPROJECT_VERSION="$(python3 - "${REPO_ROOT}/backend/pyproject.toml" <<'PY'
import sys, tomllib
with open(sys.argv[1], "rb") as fh:
    print(tomllib.load(fh)["project"]["version"])
PY
)"

STATUS=0
printf '%-28s %s\n' "VERSION" "${VERSION_FILE}"
printf '%-28s %s\n' "backend/pyproject.toml" "${PYPROJECT_VERSION}"
if [ "${VERSION_FILE}" != "${PYPROJECT_VERSION}" ]; then
  echo "FAIL: VERSION (${VERSION_FILE}) != backend pyproject (${PYPROJECT_VERSION})" >&2
  STATUS=1
fi

PACKAGE_JSON="${REPO_ROOT}/frontend/package.json"
LOCK_JSON="${REPO_ROOT}/frontend/package-lock.json"
FRONTEND_VERSION_AVAILABLE=1
if [ -f "${PACKAGE_JSON}" ]; then
  PACKAGE_STATUS=0
PACKAGE_VERSION="$(python3 - "${PACKAGE_JSON}" <<'PY' || PACKAGE_STATUS=$?
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    print(json.load(fh)["version"])
PY
)"
if [ "${PACKAGE_STATUS}" -ne 0 ]; then
  PACKAGE_VERSION="<invalid>"
fi
  printf '%-28s %s\n' "frontend/package.json" "${PACKAGE_VERSION}"
  if [ "${VERSION_FILE}" != "${PACKAGE_VERSION}" ]; then
    echo "FAIL: VERSION (${VERSION_FILE}) != frontend package.json (${PACKAGE_VERSION})" >&2
    STATUS=1
  fi
else
  if [ "${ALLOW_MISSING_FRONTEND}" -eq 1 ]; then
    printf '%-28s %s\n' "frontend/package.json" "SKIP (not present yet)"
    FRONTEND_VERSION_AVAILABLE=0
  else
    echo "FAIL: frontend/package.json missing (use --allow-missing-frontend only before frontend exists)" >&2
    STATUS=1
    FRONTEND_VERSION_AVAILABLE=0
  fi
fi

# Frontend lockfile versions must match package.json. This is a read-only
# check: never rewrite the manifest or the lockfile.
LOCK_STATUS=0
LOCK_VERSIONS="$(python3 - "${PACKAGE_JSON}" "${LOCK_JSON}" "${FRONTEND_VERSION_AVAILABLE}" <<'PY'
import json, sys
package_path, lock_path, available = sys.argv[1], sys.argv[2], sys.argv[3] == "1"

def load(path, label):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        print(f"FAIL: {label} missing: {path}")
        raise SystemExit(1)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FAIL: invalid {label} JSON: {path}: {exc}")
        raise SystemExit(1)

if not available:
    print("SKIP: frontend lockfile (package.json not present)")
    raise SystemExit(0)
package = load(package_path, "frontend/package.json")
lock = load(lock_path, "frontend/package-lock.json")
package_version = package.get("version") if isinstance(package, dict) else None
lock_version = lock.get("version") if isinstance(lock, dict) else None
packages = lock.get("packages") if isinstance(lock, dict) else None
root_entry = packages.get("") if isinstance(packages, dict) else None
root_version = root_entry.get("version") if isinstance(root_entry, dict) else None
for label, value in (
    ("frontend/package.json", package_version),
    ("frontend/package-lock.json", lock_version),
    ('frontend/package-lock.json packages[""]', root_version),
):
    print(f"frontend version: {label}: {value if value is not None else '<missing>'}")
    if not isinstance(value, str) or not value:
        print(f"FAIL: {label} missing or invalid version field")
        raise SystemExit(1)
if not (package_version == lock_version == root_version):
    print("FAIL: frontend version consistency check failed")
    raise SystemExit(1)
print("PASS: frontend version consistency check")
PY
)" || LOCK_STATUS=$?
printf '%s\n' "${LOCK_VERSIONS}"
if [ "${LOCK_STATUS}" -ne 0 ]; then
  STATUS=1
fi

if [ -z "${EXPLICIT_TAG}" ] && git -C "${REPO_ROOT}" rev-parse --git-dir >/dev/null 2>&1; then
  EXPLICIT_TAG="$(git -C "${REPO_ROOT}" describe --tags --exact-match HEAD 2>/dev/null || true)"
fi
if [ -n "${EXPLICIT_TAG}" ]; then
  TAG_VERSION="${EXPLICIT_TAG#v}"
  printf '%-28s %s\n' "git tag" "${EXPLICIT_TAG}"
  if [ "${VERSION_FILE}" != "${TAG_VERSION}" ]; then
    echo "FAIL: VERSION (${VERSION_FILE}) != git tag (${EXPLICIT_TAG})" >&2
    STATUS=1
  fi
else
  printf '%-28s %s\n' "git tag" "SKIP (HEAD is not tagged)"
fi

if [ "${STATUS}" -eq 0 ]; then
  echo "version consistency: PASS (${VERSION_FILE})"
else
  echo "version consistency: FAIL" >&2
fi
exit "${STATUS}"
