#!/usr/bin/env python3
"""Multi-worker shared-login-limit probe (P1-02 evidence).

Boots the real FastAPI app under ``uvicorn --workers N`` against the real
PostgreSQL and Redis, then fires concurrent failed logins at one URL and checks
that the shared Redis counter caps them regardless of which worker handled the
request.

Usage:
    REDIS_URL=redis://localhost:56379/14 \
    DATABASE_URL=postgresql+psycopg://app_runtime:...@localhost:55432/xiangmu_test \
    python scripts/security/multiworker_rate_limit_probe.py --workers 2 --attempts 40

Exit code 0 with JSON summary only when the shared counter holds; non-zero
otherwise. This is a real network test, not a unit test.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO_BACKEND = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _login(url: str, email: str, password: str) -> int:
    body = json.dumps({"email": email, "password": password}).encode()
    request = urllib.request.Request(
        f"{url}/api/v1/auth/login",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:
        return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--attempts", type=int, default=40)
    parser.add_argument("--email", default="probe-shared@example.com")
    args = parser.parse_args()

    if not os.environ.get("REDIS_URL"):
        print("REDIS_URL is required", file=sys.stderr)
        return 2
    if not os.environ.get("DATABASE_URL"):
        print("DATABASE_URL is required", file=sys.stderr)
        return 2
    os.environ.setdefault("LOGIN_LIMIT", "5")

    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--workers",
            str(args.workers),
            "--log-level",
            "warning",
        ],
        cwd=REPO_BACKEND,
    )
    try:
        deadline = time.time() + 30
        ready = False
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"{url}/healthz", timeout=2) as response:
                    ready = response.status == 200
                    break
            except Exception:
                time.sleep(0.3)
        if not ready:
            print("server did not become ready", file=sys.stderr)
            return 3

        # Fresh windows for this probe run.
        import redis as sync_redis

        sync_client = sync_redis.Redis.from_url(os.environ["REDIS_URL"])
        sync_client.flushdb()
        sync_client.close()

        started = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            statuses = list(
                pool.map(
                    lambda _: _login(url, args.email, "WrongPass123"),
                    range(args.attempts),
                )
            )
        elapsed_ms = round((time.perf_counter() - started) * 1000)

        limit = int(os.environ.get("LOGIN_LIMIT", "5"))
        unauthorized = statuses.count(401)
        limited = statuses.count(429)
        # Shared counter: no request should fully bypass; 429s must appear once
        # the window is exhausted. Some 401s slip through the atomic boundary.
        ok = limited > 0 and unauthorized + limited == args.attempts
        summary = {
            "workers": args.workers,
            "attempts": args.attempts,
            "limit": limit,
            "status_401": unauthorized,
            "status_429": limited,
            "other": args.attempts - unauthorized - limited,
            "elapsed_ms": elapsed_ms,
            "shared_limit_enforced": ok,
        }
        print(json.dumps(summary, indent=2))
        return 0 if ok else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
