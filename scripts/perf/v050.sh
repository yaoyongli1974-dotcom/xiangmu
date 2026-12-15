#!/usr/bin/env bash
# Repeatable v0.5.0 load probe for the execution-workline endpoints:
# WBS tree, quantities, task page, execution workbench summary, GC dry-run.
# Uses the real compose stack. Seeds through the real API. No tuning claims.
# Usage: bash scripts/perf/v050.sh
set -Eeuo pipefail

API_BASE="${API_BASE:-http://localhost:8080/api/v1}"
CONCURRENCY="${CONCURRENCY:-8}"
DURATION_S="${DURATION_S:-10}"
OUT="${OUT:-artifacts/perf-v050-$(date -u +%Y%m%dT%H%M%SZ).json}"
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

def get_json(method, path, body=None, token=None):
    req = urllib.request.Request(base + path, data=(json.dumps(body).encode() if body else None), method=method)
    req.add_header("content-type", "application/json")
    if token: req.add_header("authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())

# ---- Seed: tenant + project + WBS tree + quantities + tasks ------------------
suffix = str(int(time.time()))[-6:]
owner_email = f"perf50-{suffix}@example.com"
body = get_json("POST", "/auth/register", {
    "email": owner_email, "password": "PerfPass123!", "full_name": "Perf 50",
    "tenant_name": f"Perf50 Co {suffix}", "tenant_code": f"p5{suffix}"})
tok = body["access_token"]
p = get_json("POST", "/projects", {"code": f"P5-{suffix}", "name": "Perf50 Project"}, tok)
pid = p["id"]
get_json("POST", f"/projects/{pid}/transition", {"to_status": "planned"}, tok)
get_json("POST", f"/projects/{pid}/transition", {"to_status": "active"}, tok)

wbs_ids = []
def wbs(parent, code, name):
    n = get_json("POST", f"/projects/{pid}/wbs/nodes",
                 {"code": code, "name": name, "node_type": "work_package",
                  **({"parent_id": parent} if parent else {})}, tok)
    wbs_ids.append(n["id"])
    return n["id"]

roots = []
for r in range(10):
    root = wbs(None, f"R{r}", f"系统 {r}")
    roots.append(root)
    for c in range(4):
        leaf = wbs(root, f"R{r}C{c}", f"工作包 {r}-{c}")
        wbs(leaf, f"R{r}C{c}L", f"单元 {r}-{c}-L")
for i in range(50):
    get_json("POST", f"/projects/{pid}/quantities", {
        "code": f"Q-{suffix}-{i}", "name": f"工程量 {i}", "unit": "m",
        "wbs_node_id": wbs_ids[i % len(wbs_ids)], "planned_quantity": "100"}, tok)
for i in range(100):
    get_json("POST", f"/projects/{pid}/tasks", {
        "code": f"T-{suffix}-{i}", "name": f"任务 {i}",
        "wbs_node_id": wbs_ids[i % len(wbs_ids)]}, tok)

paths = [
    ("wbs_tree",       "GET",  f"/projects/{pid}/wbs/tree"),
    ("quantities",     "GET",  f"/projects/{pid}/quantities"),
    ("task_page",      "GET",  f"/projects/{pid}/tasks/page"),
    ("exec_workbench", "GET",  f"/workbench/projects/{pid}/execution"),
    ("project_summary","GET",  f"/workbench/projects/{pid}"),
    ("tasks_list",     "GET",  f"/projects/{pid}/tasks"),
]

stop = time.time() + dur
def worker(i):
    while time.time() < stop:
        name, method, path = paths[i % len(paths)]
        st, ms = call(method, path, None, tok)
        record(name, st, ms)

def record(name, status, ms):
    with lock:
        s = samples.setdefault(name, {"ok": 0, "err": 0, "ms": []})
        if 200 <= status < 400: s["ok"] += 1
        else: s["err"] += 1
        s["ms"].append(ms)

threads = [threading.Thread(target=worker, args=(i,)) for i in range(conc)]
[t.start() for t in threads]
[t.join() for t in threads]

def pct(v, p):
    v = sorted(v); k = max(0, min(len(v)-1, int(round((p/100)*(len(v)-1)))))
    return round(v[k], 2)

report = {
    "api_base": base, "concurrency": conc, "duration_s": dur,
    "seed": {"tenant_id": body["tenant_id"], "project_id": pid,
             "wbs_nodes": len(wbs_ids), "quantities": 50, "tasks": 100},
    "endpoints": {},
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
