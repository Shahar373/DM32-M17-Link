# SPDX-License-Identifier: MIT
"""The Studio as a real process: one instance, loopback only, a token per run, a clean exit. SIMULATION."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

pytest.importorskip("uvicorn")
from m17link_studio.manager import __main__ as launcher  # noqa: E402

if not os.path.isfile(os.path.join(launcher.web_dir(), "index.html")):
    pytest.skip("the screens were not built", allow_module_level=True)


def env():
    import m17link
    import m17link_studio
    roots = [os.path.dirname(os.path.dirname(m.__file__)) for m in (m17link, m17link_studio)]
    # BROWSER: a second instance "opens" the running one with a program that does nothing
    return {**os.environ, "PYTHONPATH": os.pathsep.join(roots), "BROWSER": f'"{sys.executable}" -c pass %s'}


def start(data):
    p = subprocess.Popen([sys.executable, "-m", "m17link_studio.manager", "--demo", "--window", "none", "--data", data],
                         stdout=subprocess.PIPE, text=True, env=env())
    url = p.stdout.readline().strip()
    base, _, token = url.partition("/#t=")
    return p, base, token


def post(base, path, token):
    req = urllib.request.Request(base + path, data=b"{}", headers={"X-M17-Token": token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status


def test_one_instance_a_new_token_each_run_and_nothing_left_behind(tmp_path):
    data = str(tmp_path / "נתונים עם רווח")
    tokens = []
    for _ in range(2):
        p, base, token = start(data)
        try:
            assert base.startswith("http://127.0.0.1:") and len(token) >= 40
            instance = os.path.join(data, "instance.json")
            with open(instance, encoding="utf-8") as f:
                assert token in json.load(f)["url"]
            if os.name == "posix":
                assert os.stat(instance).st_mode & 0o077 == 0
            second = subprocess.run([sys.executable, "-m", "m17link_studio.manager", "--demo", "--data", data],
                                    env=env(), timeout=30, capture_output=True)
            assert second.returncode == 0 and p.poll() is None
            with pytest.raises(urllib.error.HTTPError) as e:
                post(base, "/api/v1/studio/quit", "x" * 43)
            assert e.value.code == 401
            assert post(base, "/api/v1/studio/quit", token) == 200
            assert p.wait(15) == 0 and not os.path.exists(instance)
        finally:
            if p.poll() is None:
                p.kill()
        port = int(base.rsplit(":", 1)[1])
        end = time.monotonic() + 5
        while socket.socket().connect_ex(("127.0.0.1", port)) == 0:
            assert time.monotonic() < end, "the service still listens"
            time.sleep(0.1)
        tokens.append(token)
    assert tokens[0] != tokens[1]


def test_a_browser_that_cannot_start_falls_back(tmp_path):
    assert launcher.open_app_window(str(tmp_path / "no-such-edge.exe"), "http://127.0.0.1:1/", str(tmp_path)) is None
