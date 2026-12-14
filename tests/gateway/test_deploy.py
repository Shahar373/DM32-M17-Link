# SPDX-License-Identifier: MIT
"""Deployment: the systemd unit, the Type=notify protocol, SIGTERM and the packaging metadata."""
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GW = ROOT / "gateway"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_notify_ready_sigterm_clean_exit(tmp_path):
    port = _free_port()
    conf = tmp_path / "gateway.toml"
    conf.write_text(f'[gateway]\ndata_dir = "{tmp_path / "data"}"\ncallsign = "4X1GW"\n'
                    f'[api]\nport = {port}\n[simulation]\nstations = ["4X1AAA"]\n')
    sock_path = str(tmp_path / "notify.sock")
    ns = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    ns.bind(sock_path)
    ns.settimeout(30)
    env = dict(os.environ, NOTIFY_SOCKET=sock_path, PYTHONPATH=str(GW))
    p = subprocess.Popen([sys.executable, "-m", "m17link_gateway", "--config", str(conf), "run"],
                         env=env, cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        assert ns.recv(256) == b"READY=1"
        # the API answers (health needs no token)
        import urllib.request
        for _ in range(100):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/livez", timeout=2) as r:
                    assert r.status == 200 and b"true" in r.read()
                    break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail("the API did not answer")
        t0 = time.monotonic()
        p.send_signal(signal.SIGTERM)
        assert p.wait(timeout=20) == 0
        assert time.monotonic() - t0 < 10
        assert ns.recv(256) == b"STOPPING=1"
    finally:
        if p.poll() is None:
            p.kill()
        ns.close()
    # the database is consistent after the stop
    import sqlite3
    con = sqlite3.connect(tmp_path / "data" / "gateway.sqlite3")
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


@pytest.mark.skipif(shutil.which("systemd-analyze") is None, reason="systemd-analyze is not installed")
def test_unit_verifies(tmp_path):
    exe = tmp_path / "m17link-gateway"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    unit = (GW / "deploy" / "m17link-gateway.service").read_text()
    assert "/opt/m17link-gateway/venv/bin/m17link-gateway" in unit
    (tmp_path / "m17link-gateway.service").write_text(
        unit.replace("/opt/m17link-gateway/venv/bin/m17link-gateway", str(exe)))
    r = subprocess.run(["systemd-analyze", "verify", str(tmp_path / "m17link-gateway.service")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_unit_hardening_present():
    unit = (GW / "deploy" / "m17link-gateway.service").read_text()
    for line in ("Type=notify", "User=m17gw", "NoNewPrivileges=yes", "ProtectSystem=strict",
                 "ProtectHome=yes", "CapabilityBoundingSet=\n", "DevicePolicy=closed",
                 "StateDirectory=m17link-gateway", "RuntimeDirectory=m17link-gateway",
                 "ConfigurationDirectory=m17link-gateway", "WatchdogSec="):
        assert line in unit, line
    assert "0.0.0.0" not in unit


def test_packaging_metadata():
    meta = tomllib.loads((GW / "pyproject.toml").read_text())
    assert meta["project"]["scripts"]["m17link-gateway"] == "m17link_gateway.cli:main"
    assert meta["project"]["requires-python"] == ">=3.11"
    static = GW / "m17link_gateway" / "web" / "static"
    for f in ("index.html", "app.js", "app.css", "i18n.js"):
        assert (static / f).exists()
