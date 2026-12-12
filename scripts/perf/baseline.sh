#!/usr/bin/env bash
# Repeatable baseline load probe for v0.1.0 (no tuning claims, just numbers).
# Usage: DATABASE_URL=... API_BASE=http://localhost:8080/api/v1 bash scripts/perf/baseline.sh
# Requires: k6 not required; uses python3 stdlib threads so it runs anywhere.
set -Eeuo pipefail

API_BASE="${API_BASE:-http://localhost:8080/api/v1}"
CONCURRENCY="${CONCURRENCY:-8}"
DURATION_S="${DURATION_S:-10}"
EMAIL="${PERF_EMAIL:-}"
PASSWORD="${PERF_PASSWORD:-}"
OUT="${OUT:-artifacts/perf-$(date -u +%Y%m%dT%H%M%SZ).json}"
mkdir -p "$(dirname "$OUT")"

[ -n "$API_BASE" ] || { echo "API_BASE required"; exit 1; }

python3 - "$API_BASE" "$CONCURRENCY" "$DURATION_S" "$EMAIL" "$PASSWORD" "$OUT" <<'PY'
import json, random, statistics, sys, threading, time, urllib.request, urllib.error

base, conc, dur, email, password, out = sys.argv[1:7]
conc, dur = int(conc), float(dur)
samples = {}
lock = threading.Lock()

def call(method, path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("content-type", "application/json")
    if token:
        req.add_header("authorization", "Bearer " + token)
    t0 = time.perf_counter()
    status = 0
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        e.read(); status = e.code
    except Exception:
        status = -1
    return status, (time.perf_counter() - t0) * 1000

def record(name, status, ms):
    with lock:
        s = samples.setdefault(name, {"ok": 0, "err": 0, "ms": []})
        if 200 <= status < 400: s["ok"] += 1
        else: s["err"] += 1
        s["ms"].append(ms)

token = None
if email and password:
    st, ms = call("POST", "/auth/login", {"email": email, "password": password})
    record("login", st, ms)
    if st == 200:
        # grab token with a second direct call (body already consumed above)
        req = urllib.request.Request(base + "/auth/login",
            data=json.dumps({"email": email, "password": password}).encode(),
            method="POST", headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            token = json.loads(r.read())["access_token"]

paths = [("me", "GET", "/auth/me"), ("projects", "GET", "/projects"),
         ("tenants_memberships", "GET", "/auth/memberships"),
         ("audit", "GET", "/audit")]

stop = time.time() + dur
def worker(i):
    while time.time() < stop:
        name, method, path = paths[i % len(paths)]
        st, ms = call(method, path, None, token)
        record(name, st, ms)

threads = [threading.Thread(target=worker, args=(i,)) for i in range(conc)]
[t.start() for t in threads]
[t.join() for t in threads]

def pct(v, p):
    v = sorted(v); k = max(0, min(len(v)-1, int(round((p/100)*(len(v)-1)))))
    return round(v[k], 2)

report = {"api_base": base, "concurrency": conc, "duration_s": dur,
          "auth": bool(token), "endpoints": {}, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
for name, s in samples.items():
    report["endpoints"][name] = {
        "requests": s["ok"] + s["err"], "ok": s["ok"], "errors": s["err"],
        "error_rate": round(s["err"] / max(1, s["ok"] + s["err"]), 4),
        "p50_ms": pct(s["ms"], 50), "p95_ms": pct(s["ms"], 95), "p99_ms": pct(s["ms"], 99),
        "mean_ms": round(statistics.fmean(s["ms"]), 2) if s["ms"] else None}
open(out, "w").write(json.dumps(report, indent=2))
print(json.dumps(report, indent=2))
PY
echo "PERF_REPORT=$OUT"
