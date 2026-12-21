"""Scheduling loop tests for scripts/alert_scan/loop.sh (stubbed scanner command)."""

from __future__ import annotations

import os
import signal
import stat
import subprocess
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
LOOP = REPO_ROOT / "scripts/alert_scan/loop.sh"


def _stub_bin(tmp_path: Path, body: str) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    python = bin_dir / "python"
    python.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    python.chmod(python.stat().st_mode | stat.S_IXUSR)
    return bin_dir


def _run_loop(tmp_path: Path, body: str, env_extra: dict[str, str], total: float) -> str:
    bin_dir = _stub_bin(tmp_path, body)
    log = tmp_path / "out.log"
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env.update(env_extra)
    with log.open("w", encoding="utf-8") as fh:
        proc = subprocess.Popen(
            ["/bin/sh", str(LOOP)],
            stdout=fh,
            stderr=subprocess.STDOUT,
            env=env,
        )
        time.sleep(total)
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:  # pragma: no cover
            proc.kill()
            proc.wait()
        assert proc.returncode == 0
    return log.read_text(encoding="utf-8")


def test_loop_runs_cycles_without_overlap(tmp_path: Path) -> None:
    body = """
echo "$$ start $(date +%s%N)" >> "$LOOP_LOG"
if [ -e "$LOOP_RUNNING" ]; then echo "OVERLAP" >> "$LOOP_LOG"; fi
touch "$LOOP_RUNNING"
sleep 0.4
rm -f "$LOOP_RUNNING"
echo "$$ end $(date +%s%N)" >> "$LOOP_LOG"
"""
    log_path = tmp_path / "stub.log"
    out = _run_loop(
        tmp_path,
        body,
        {
            "LOOP_LOG": str(log_path),
            "LOOP_RUNNING": str(tmp_path / "running"),
            "ALERT_SCAN_ENABLED": "true",
            "ALERT_SCAN_INTERVAL_SECONDS": "1",
            "ALERT_SCAN_TRIGGER_TYPE": "scheduled",
        },
        total=2.6,
    )
    stub_log = log_path.read_text(encoding="utf-8")
    assert "OVERLAP" not in stub_log
    starts = [line for line in stub_log.splitlines() if " start " in line]
    assert len(starts) >= 2
    assert '"message":"business_alert_scan_loop_stopping"' in out


def test_loop_skips_execution_when_disabled(tmp_path: Path) -> None:
    log_path = tmp_path / "stub.log"
    out = _run_loop(
        tmp_path,
        'echo called >> "$LOOP_LOG"\n',
        {
            "LOOP_LOG": str(log_path),
            "ALERT_SCAN_ENABLED": "false",
            "ALERT_SCAN_INTERVAL_SECONDS": "1",
        },
        total=1.4,
    )
    assert not log_path.exists()
    assert '"message":"business_alert_scan_disabled"' in out


def test_loop_rejects_invalid_interval(tmp_path: Path) -> None:
    env = dict(os.environ)
    env["ALERT_SCAN_INTERVAL_SECONDS"] = "abc"
    proc = subprocess.run(
        ["/bin/sh", str(LOOP)], env=env, capture_output=True, text=True, timeout=10
    )
    assert proc.returncode == 1
    assert "invalid ALERT_SCAN_INTERVAL_SECONDS" in proc.stderr

    env["ALERT_SCAN_INTERVAL_SECONDS"] = "0"
    proc = subprocess.run(
        ["/bin/sh", str(LOOP)], env=env, capture_output=True, text=True, timeout=10
    )
    assert proc.returncode == 1


def test_loop_forwards_sigterm_to_running_child(tmp_path: Path) -> None:
    marker = tmp_path / "child.pid"
    bin_dir = _stub_bin(
        tmp_path,
        f'echo $$ > "{marker}"\nexec sleep 30\n',
    )
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["ALERT_SCAN_ENABLED"] = "true"
    env["ALERT_SCAN_INTERVAL_SECONDS"] = "30"
    proc = subprocess.Popen(
        ["/bin/sh", str(LOOP)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    deadline = time.time() + 5
    while not marker.exists() and time.time() < deadline:
        time.sleep(0.05)
    assert marker.exists()
    pid = int(marker.read_text().strip())
    proc.send_signal(signal.SIGTERM)
    out, _ = proc.communicate(timeout=8)
    assert proc.returncode == 0
    assert '"message":"business_alert_scan_loop_stopping"' in out
    # child was terminated via forwarded SIGTERM
    time.sleep(0.2)
    alive = True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        alive = False
    assert alive is False


def test_loop_restarts_after_previous_run_exits(tmp_path: Path) -> None:
    """A crashed/failed cycle does not stop later cycles (container-style recovery)."""
    body = """
n=$(cat "$LOOP_COUNT" 2>/dev/null || echo 0)
n=$((n + 1))
echo "$n" > "$LOOP_COUNT"
if [ "$n" -eq 1 ]; then exit 1; fi
echo "ok-$n" >> "$LOOP_LOG"
"""
    log_path = tmp_path / "stub.log"
    count_path = tmp_path / "count"
    _run_loop(
        tmp_path,
        body,
        {
            "LOOP_LOG": str(log_path),
            "LOOP_COUNT": str(count_path),
            "ALERT_SCAN_ENABLED": "true",
            "ALERT_SCAN_INTERVAL_SECONDS": "1",
        },
        total=2.4,
    )
    log = log_path.read_text(encoding="utf-8")
    assert "ok-2" in log
