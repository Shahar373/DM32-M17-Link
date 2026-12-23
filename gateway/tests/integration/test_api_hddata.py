# SPDX-License-Identifier: MIT
"""HD DATA through the real API on the simulator (SIMULATION): the prototype's own ARQ and coding, a simulated radio, a simulated partner."""
from __future__ import annotations

import io
import wave

import pytest
from fastapi.testclient import TestClient
from vgw_fakes import wait_until

from m17link_vgw import _paths
from m17link_vgw.core.hddata import HdDataService

pytestmark = [pytest.mark.integration, pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")]


@pytest.fixture
def hd(sim_app):
    gw, app = sim_app("hd", hddata={"enabled": True, "speed": 0})
    with TestClient(app) as c:
        c.gw = gw
        yield c


def state(c, i):
    return next(t for t in c.get("/api/v1/hddata").json()["transfers"] if t["id"] == i)


def wait_state(c, i, *want):
    wait_until(lambda: state(c, i)["state"] in want, what=f"{want}", timeout=20)
    return state(c, i)


def test_off_by_default(client):
    d = client.get("/api/v1/hddata").json()
    assert d["info"]["enabled"] is False and d["info"]["running"] is False and d["transfers"] == []
    assert client.post("/api/v1/hddata/text", json={"text": "x"}).status_code == 409


@pytest.mark.parametrize("backend", ["pluto", "dm32", "split_sdr"])
def test_refused_with_a_physical_backend(make_cfg, backend):
    with pytest.raises(ValueError, match="hddata.enabled"):
        make_cfg("hdp", radio={"backend": backend}, hddata={"enabled": True})
    cfg = make_cfg("hdq", radio={"backend": backend})
    cfg.hddata.enabled = True                                    # even if somebody goes around the configuration
    s = HdDataService(cfg, None, None)
    s.start()
    assert s.session is None and "simulator" in s.why


def test_every_kind(hd):
    ids = [hd.post("/api/v1/hddata/text", json={"text": "שלום HD"}), hd.post("/api/v1/hddata/position", json={"lat": 32.1, "lon": 34.8}),
           hd.post("/api/v1/hddata/telemetry", json={"battery_pct": 80}), hd.post("/api/v1/hddata/file", files={"file": ("a.bin", bytes(3000))})]
    assert [r.status_code for r in ids] == [201] * 4, [r.text for r in ids]
    for r in ids:
        assert wait_state(hd, r.json()["id"], "DELIVERED")["meaning"].startswith("The receiving station checked")
    wait_until(lambda: hd.get("/api/v1/hddata").json()["received"], what="the partner's reply", timeout=10)
    d = hd.get("/api/v1/hddata").json()
    assert d["label"] == "SIMULATION" and d["info"]["real_transmission"] is False and d["received"][0]["value"]["text"].endswith("שלום HD")
    assert hd.gw.gate.tx_last_hour() > 0 and hd.gw.bus.published
    i = d["received"][0]["id"]
    assert hd.get(f"/api/v1/hddata/received/{i}/content").status_code == 422
    assert hd.delete(f"/api/v1/hddata/received/{i}").json() == {"deleted": i} and hd.delete(f"/api/v1/hddata/received/{i}").status_code == 404


def test_voice(hd):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(bytes(16000))
    codecs = hd.get("/api/v1/hddata").json()["info"]["voice_codecs"]
    assert "imbe_4400" in codecs
    for name in ("imbe_4400", "opus_8000"):
        r = hd.post("/api/v1/hddata/voice", files={"audio": ("a.wav", b.getvalue())}, data={"codec": name})
        assert r.status_code == (201 if codecs[name] else 503), r.text
        if codecs[name]:
            wait_state(hd, r.json()["id"], "DELIVERED")
    assert hd.post("/api/v1/hddata/voice", files={"audio": ("a.wav", b"no wav")}).status_code in (422, 503)


def test_interrupted_resume_cancel_and_errors(hd):
    assert hd.post("/api/v1/hddata/link/off").status_code == 200 and hd.post("/api/v1/hddata/link/nice").status_code == 422
    i = hd.post("/api/v1/hddata/file", files={"file": ("a.bin", bytes(5000))}).json()["id"]
    t = wait_state(hd, i, "INTERRUPTED", "UNKNOWN")
    assert t["can_resume"] and t["reason"] == "no_answer"
    hd.post("/api/v1/hddata/link/strong")
    assert hd.post(f"/api/v1/hddata/{i}/resume").status_code == 200
    wait_state(hd, i, "DELIVERED")
    assert hd.post(f"/api/v1/hddata/{i}/resume").status_code == 409 and hd.post("/api/v1/hddata/999/cancel").status_code == 404
    assert hd.post(f"/api/v1/hddata/{i}/explode").status_code == 422
    assert hd.post("/api/v1/hddata/text", json={"text": ""}).status_code == 422 and hd.post("/api/v1/hddata/text", json={"text": "a\0"}).status_code == 422
    assert hd.post("/api/v1/hddata/file", files={"file": ("a.bin", bytes(40000))}).status_code == 413


def test_the_transmit_gate_holds_it(hd):
    hd.gw.gate.set_inhibit(True)
    i = hd.post("/api/v1/hddata/text", json={"text": "x"}).json()["id"]
    wait_until(lambda: state(hd, i)["blocked"] == "inhibited", what="blocked", timeout=10)
    assert state(hd, i)["air_s"] == 0 and not state(hd, i)["final"]
    assert hd.post(f"/api/v1/hddata/{i}/cancel").json()["state"] == "CANCELLED"


def test_restart_keeps_transfers_and_sends_nothing_by_itself(sim_app):
    gw, app = sim_app("hdr", hddata={"enabled": True, "speed": 0})
    with TestClient(app) as c:
        gw.gate.set_inhibit(True)
        i = c.post("/api/v1/hddata/text", json={"text": "later"}).json()["id"]
        wait_until(lambda: state(c, i)["blocked"], what="blocked", timeout=10)
    gw, app = sim_app("hdr", hddata={"enabled": True, "speed": 0})
    with TestClient(app) as c:
        t = state(c, i)
        assert t["state"] in ("HELD", "INTERRUPTED") and t["air_s"] == 0
        assert c.post(f"/api/v1/hddata/{i}/{'release' if t['state'] == 'HELD' else 'resume'}").status_code == 200
        wait_state(c, i, "DELIVERED")


def test_missing_package(make_cfg, monkeypatch):
    monkeypatch.setattr(_paths, "have", lambda p: False)
    s = HdDataService(make_cfg("hdm", hddata={"enabled": True}), None, None)
    s.start()
    assert s.session is None and "not installed" in s.info()["reason"]
