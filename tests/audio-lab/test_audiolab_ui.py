# SPDX-License-Identifier: MIT
"""Drives the real UI in headless Chromium (Playwright for Node). Skipped where Node or Playwright is missing."""
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from audiolab.server import make_server

HERE = Path(__file__).resolve().parent


def _node_env():
    node = shutil.which("node")
    if not node:
        return None
    env = dict(os.environ)
    try:
        root = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True, timeout=20).stdout.strip()
        env["NODE_PATH"] = root
    except Exception:  # noqa: BLE001
        pass
    ok = subprocess.run([node, "-e", "require('playwright')"], env=env, capture_output=True).returncode == 0
    return (node, env) if ok else None


@pytest.mark.skipif(_node_env() is None, reason="Node + Playwright not available")
def test_ui_in_headless_browser(tmp_path):
    node, env = _node_env()
    s = make_server(0, tmp_path / "results")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        r = subprocess.run([node, str(HERE / "ui_test.js"), f"http://127.0.0.1:{s.server_address[1]}/"], env=env,
                           capture_output=True, text=True, timeout=180)
        assert r.returncode == 0, r.stderr
        out = json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        s.shutdown()
        s.server_close()
    assert out["tracks"] == ["original", "c3200", "c1600"]
    assert abs(out["posAfterSwitch"] - 2.5) < 0.01 and out["active"] == "c3200"
    assert out["activeKey3"] == "c1600" and abs(out["posAfterKey"] - 2.5) < 0.01
    assert out["playing"] is True and out["stopped"] is True
    assert "Microphone access was refused" in out["micToast"] and out["recStartEnabled"]
    assert out["monDisabled"] is True and out["monEnabled"] is True
    assert out["dir"] == "rtl" and "מעבדת" in out["heTitle"]
    assert out["errors"] == []
