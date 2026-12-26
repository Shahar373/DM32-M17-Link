# SPDX-License-Identifier: MIT
"""The Studio's local service: token, Host check, gateway setting, start-up. No window, SYNTHETIC radios."""
import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from m17link_studio.manager import __main__ as launcher  # noqa: E402
from m17link_studio.manager import server  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
H = {"X-M17-Token": "tok"}


@pytest.fixture
def client(tmp_path):
    return TestClient(server.create_app(str(tmp_path), token="tok", simulated=True), base_url="http://127.0.0.1:1")


def test_every_api_call_needs_the_token_and_a_loopback_host(client):
    assert client.get("/api/v1/cps/targets").status_code == 401
    assert client.get("/api/v1/cps/targets", headers={"X-M17-Token": "nope"}).status_code == 401
    assert client.get("/api/v1/cps/targets", headers={**H, "host": "evil.example"}).status_code == 403
    r = client.get("/api/v1/cps/targets", headers=H)
    assert r.status_code == 200 and "access-control-allow-origin" not in r.headers
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_system_reports_that_no_updater_is_connected(client):
    s = client.get("/api/v1/studio/system", headers=H).json()
    assert "update" not in s


@pytest.mark.parametrize("url", ["ftp://x", "file:///etc/passwd", "http://u:p@x", "http://x?a=1", "http://x:99999", "x"])
def test_bad_gateway_addresses_are_refused(client, url):
    assert client.post("/api/v1/studio/gateway", json={"url": url}, headers=H).status_code == 422


def test_an_unreachable_gateway_is_reported_not_an_error(client):
    assert client.post("/api/v1/studio/gateway", json={"url": "http://127.0.0.1:1/"}, headers=H).json() == \
        {"url": "http://127.0.0.1:1"}
    assert client.post("/api/v1/studio/gateway/test", headers=H).json() == {"reachable": False}


def test_launcher_starts_serves_the_screens_and_stops(tmp_path):
    if not (ROOT / "build" / "studio-web" / "index.html").is_file():
        pytest.skip("the screens are not built (npx vite build, see docs/fp31/s2)")
    assert launcher.main(["--check", "--demo", "--data", str(tmp_path)]) == 0


def test_studio_screens_contain_no_english_sentence():
    """HE-1 for the S2 catalogs: every value is Hebrew or a name/acronym."""
    base = ROOT / "gateway/frontend/src/features/cps"
    for f in (base / "he.ts", base / "studio/he.ts"):
        for value in re.findall(r":\s*'((?:[^'\\]|\\.)*)'", f.read_text(encoding="utf-8")):
            assert re.search("[\u0590-\u05ff]", value) or re.fullmatch(r"[A-Z0-9 ()]+", value), (f.name, value)


def test_start_up_and_the_system_page_open_no_serial_port(tmp_path, monkeypatch):
    serial = pytest.importorskip("serial")

    def no(*a, **kw):
        raise AssertionError("a serial port was opened")
    monkeypatch.setattr(serial, "Serial", no)
    monkeypatch.setattr(serial, "serial_for_url", no)
    with TestClient(server.create_app(str(tmp_path), token="t"), base_url="http://127.0.0.1") as c:
        for path in ("/api/v1/studio/system", "/api/v1/studio/features", "/api/v1/cps/targets"):
            assert c.get(path, headers={"X-M17-Token": "t"}).status_code == 200
