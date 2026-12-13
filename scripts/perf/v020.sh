#!/usr/bin/env bash
# Repeatable v0.2.0 load probe for the core business read endpoints.
# Uses the real compose stack (nginx + FastAPI + PG17 + Redis). No tuning claims.
# Usage: bash scripts/perf/v020.sh
# Requires the stack running at $API_BASE (default http://localhost:8080/api/v1).
# Seeds a tenant + a few projects through the real API, then probes read endpoints.
set -Eeuo pipefail

API_BASE="${API_BASE:-http://localhost:8080/api/v1}"
CONCURRENCY="${CONCURRENCY:-8}"
DURATION_S="${DURATION_S:-10}"
OUT="${OUT:-artifacts/perf-v020-$(date -u +%Y%m%dT%H%M%SZ).json}"
mkdir -p "$(dirname "$OUT")"

python3 - "$API_BASE" "$CONCURRENCY" "$DURATION_S" "$OUT" <<'PY'
import json, random, statistics, sys, threading, time, urllib.request, urllib.error

base, conc, dur, out = sys.argv[1:5]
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
        with urllib.request.urlopen(req, timeout=15) as r:
            r.read(); status = r.status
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

def get_json(method, path, body=None, token=None):
    req = urllib.request.Request(base + path, data=(json.dumps(body).encode() if body else None), method=method)
    req.add_header("content-type", "application/json")
    if token: req.add_header("authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())

# ---- Seed: create tenant + owner + a few projects + tasks/issues -------------
suffix = str(int(time.time()))[-6:]
owner_email = f"perf-{suffix}@example.com"
owner_password = "PerfPass123!"
body = get_json("POST", "/auth/register", {
    "email": owner_email, "password": owner_password, "full_name": "Perf Owner",
    "tenant_name": f"Perf Co {suffix}", "tenant_code": f"pf{suffix}"})
owner_token = body["access_token"]
tenant_id = body["tenant_id"]
# Transition project to active for realistic list
project_ids = []
for i in range(5):
    p = get_json("POST", "/projects", {"code": f"PF-{suffix}-{i}", "name": f"Perf Project {i}"}, owner_token)
    project_ids.append(p["id"])
    get_json("POST", f"/projects/{p['id']}/transition", {"to_status": "planned"}, owner_token)
    get_json("POST", f"/projects/{p['id']}/transition", {"to_status": "active"}, owner_token)
    get_json("POST", f"/projects/{p['id']}/tasks", {"code": f"T-{suffix}-{i}-0", "name": f"task {i}"}, owner_token)
    get_json("POST", f"/projects/{p['id']}/issues", {"code": f"I-{suffix}-{i}-0", "title": f"issue {i}"}, owner_token)
pid = project_ids[0]

# ---- Probe paths (weighted across v0.2.0 read endpoints) ---------------------
paths = [
    ("projects_list",   "GET",  "/projects"),
    ("project_detail",  "GET",  f"/projects/{pid}"),
    ("project_history", "GET",  f"/projects/{pid}/history"),
    ("participants",    "GET",  f"/projects/{pid}/participants"),
    ("milestones",      "GET",  f"/projects/{pid}/milestones"),
    ("tasks",           "GET",  f"/projects/{pid}/tasks"),
    ("issues",          "GET",  f"/projects/{pid}/issues"),
    ("workbench",       "GET",  "/workbench/summary"),
]

stop = time.time() + dur
def worker(i):
    while time.time() < stop:
        name, method, path = paths[i % len(paths)]
        st, ms = call(method, path, None, owner_token)
        record(name, st, ms)

threads = [threading.Thread(target=worker, args=(i,)) for i in range(conc)]
[t.start() for t in threads]
[t.join() for t in threads]

def pct(v, p):
    v = sorted(v); k = max(0, min(len(v)-1, int(round((p/100)*(len(v)-1)))))
    return round(v[k], 2)

report = {
    "api_base": base, "concurrency": conc, "duration_s": dur,
    "seed": {"tenant_id": tenant_id, "projects": len(project_ids)},
    "auth": bool(owner_token), "endpoints": {},
    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "environment": "compose stack nginx+FastAPI+PG17+Redis (local test env)"}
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
