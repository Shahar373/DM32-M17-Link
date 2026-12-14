# SPDX-License-Identifier: MIT
"""Phase 16F: the unified offline demo starts the Gateway, Station Map and Home Station side by side."""
import os
import socket
import subprocess
import sys

import pytest

for _mod in ("fastapi", "uvicorn", "pydantic", "websockets", "serial", "numpy"):
    pytest.importorskip(_mod)       # the apps' own requirements: run in the CI "apps" job

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _free() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def test_launcher_check_all_three_answer():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "demo", "launch_demo.py"), "--check",
                        "--gateway-port", str(_free()), "--map-port", str(_free()), "--home-port", str(_free())],
                       capture_output=True, text=True, timeout=180)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("ANSWERS") == 3 and "SIMULATED" in r.stdout
