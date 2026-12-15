"""Phase 16.2G: the 24-hour validation runner. A SIMULATION run of a few seconds, stopped and resumed, then its
summary. Linux only (it reads /proc)."""
import json
import os
import signal
import subprocess
import sys
import time

import pytest

import importlib.util

# the services need FastAPI and uvicorn: installed in the apps and windows-apps jobs, not in the C-focused linux job
SERVICES_INSTALLED = all(importlib.util.find_spec(m) for m in ("fastapi", "uvicorn"))
needs_services = pytest.mark.skipif(not SERVICES_INSTALLED, reason="FastAPI/uvicorn not installed (apps jobs run this)")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TOOL = os.path.join(ROOT, "tools", "phase16_2", "pi_validation.py")
pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")


def free_ports(n):
    import socket
    socks = [socket.socket() for _ in range(n)]
    for s in socks:
        s.bind(("127.0.0.1", 0))
    ports = [s.getsockname()[1] for s in socks]
    for s in socks:
        s.close()
    return ports


@needs_services
def test_simulated_run_survives_interruption_and_summarises(tmp_path):
    out = tmp_path / "run"
    ports = [str(p) for p in free_ports(3)]
    p = subprocess.Popen([sys.executable, TOOL, "run", "--simulated", "--hours", str(40 / 3600), "--interval", "2",
                          "--out", str(out), "--ports", *ports], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    time.sleep(14)
    p.send_signal(signal.SIGINT)                        # the monitoring is interrupted
    first = p.communicate(timeout=60)[0]
    assert "stopped early" in first, first
    st = json.loads((out / "state.json").read_text())
    assert st["finished"] is False and st["label"].startswith(("HOST", "SIMULATION", "HARDWARE"))
    n1 = len((out / "snapshots.jsonl").read_text().splitlines())
    assert n1 >= 2
    time.sleep(8)                                       # a gap longer than 3 intervals
    r = subprocess.run([sys.executable, TOOL, "run", "--out", str(out)], capture_output=True, text=True, timeout=120)
    assert "Continuing the run" in r.stdout and "finished" in r.stdout, r.stdout + r.stderr
    s = json.loads((out / "summary.json").read_text())
    assert s["finished"] and s["resumes"] == 1 and len(s["monitoring_gaps"]) >= 1
    assert set(s["procs"]) == {"gateway", "map", "home"}
    for k, v in s["procs"].items():
        assert v["rss_mb"]["max"] and v["fds"]["max"] and v["threads"]["max"], k
        assert v["restarts"] == 0, k                    # the resume restart is counted apart
        assert v["restarts_across_monitoring_gaps"] == 1, k
    assert all(h["ok"] > 0 for h in s["health"].values())
    assert any(d["last_mb"] for d in s["dbs"].values())
    assert "NOT finished" not in (out / "summary.md").read_text()
    # no demo process is left behind
    left = subprocess.run(["pgrep", "-f", f"--port {ports[1]}"], capture_output=True, text=True).stdout.split()
    assert left == []
    # a finished run is not overwritten by accident
    r = subprocess.run([sys.executable, TOOL, "run", "--out", str(out)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 2 and "--new" in r.stdout
