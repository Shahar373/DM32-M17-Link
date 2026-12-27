# SPDX-License-Identifier: MIT
"""HD DATA through the real API on the simulator (SIMULATION): the prototype's own ARQ and coding, a simulated radio, a simulated partner."""
from __future__ import annotations

import io
import time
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


def test_turns_with_m17(sim_app):
    """An M17 message waits for the HD burst that is on air, at most, and goes before the next one."""
    gw, app = sim_app("hdt", hddata={"enabled": True, "speed": 1})
    with TestClient(app) as c:
        s = gw.scheduler
        assert s.channel()[0] and gw.hddata._permit(3.0) == "" and s.channel()[1:] == ("channel_busy", "an HD DATA burst is on air")
        gw.hddata._sent(3.0)
        s._refs["m17"] = object()
        assert gw.hddata._permit(3.0) == "m17_turn" and s.channel()[0]
        s._refs.clear()
        t = []
        gw.scheduler.tx_hooks.append(lambda f, r, a: t.append((r.started_at, s.hold())) if f.kind == "text" else None)
        i = c.post("/api/v1/hddata/file", files={"file": ("a.bin", bytes(6000))}).json()["id"]          # three blocks, about 11 s on air
        wait_until(s.hold, what="the first HD burst", timeout=10)
        asked = time.time()
        assert c.post("/api/v1/messages", json={"text": "M17 first", "station": "4X1ABC"}).status_code == 201
        wait_until(lambda: t, what="the M17 message", timeout=10)
        assert .5 < t[0][0] - asked < 5 and t[0][1] == ""
        assert not state(c, i)["final"]                                     # it went between two HD bursts, not after the transfer
        wait_until(lambda: state(c, i)["state"] == "DELIVERED", what="the file", timeout=60)


def test_received_objects_from_the_simulated_partner(hd):
    hd.gw.set_location_switch("store_history", True, "test")
    for n, kind in enumerate(("text", "position", "telemetry", "file"), 1):
        assert hd.post(f"/api/v1/hddata/sim/{kind}").status_code == 201
        wait_until(lambda: len(hd.get("/api/v1/hddata").json()["received"]) == n, what=kind, timeout=10)
    wait_until(lambda: hd.get("/api/v1/hddata").json()["info"]["ingested"] == {"position_stored": 1, "telemetry_stored": 1}, what="ingest")
    p = hd.gw.location.current("N0CALL-2")
    assert p["simulated"] and p["source"] == "hd-data/gps" and hd.gw.location.current("N0CALL-2", hd=False) is None
    assert hd.get("/api/v1/hddata").json()["receipts"] is True


def test_progress_is_visible(sim_app):
    gw, app = sim_app("hdg", hddata={"enabled": True, "speed": 10})
    with TestClient(app) as c:
        i = c.post("/api/v1/hddata/file", files={"file": ("a.bin", bytes(9000))}).json()["id"]
        seen = []
        wait_until(lambda: seen.append(state(c, i)) or seen[-1]["final"], what="the end", timeout=30)
        mid = [t for t in seen if 0 < t["percent"] < 100]
        assert mid and all(t["blocks"] == 4 and 1 <= t["block"] <= 4 and 0 < t["bytes_confirmed"] < t["bytes"] and t["rate_bps"] > 1000 for t in mid)
        assert (seen[-1]["state"], seen[-1]["percent"], seen[-1]["bytes_confirmed"]) == ("DELIVERED", 100, seen[-1]["bytes"])


def test_a_partner_that_refuses(hd):
    assert hd.post("/api/v1/hddata/link/refusing").status_code == 200
    t = wait_state(hd, hd.post("/api/v1/hddata/text", json={"text": "x"}).json()["id"], "REJECTED")
    assert t["reason"] == "not_accepted" and t["final"] and not t["can_resume"] and t["can_send_again"]
    hd.post("/api/v1/hddata/link/strong")
    wait_state(hd, hd.post(f"/api/v1/hddata/{t['id']}/send-again").json()["id"], "DELIVERED")


def test_interrupted_restarted_resumed(sim_app):
    """The gateway stops in the middle of a file. Afterwards nothing goes out by itself; Resume sends the rest, and the file arrives once."""
    opt = {"enabled": True, "speed": 20}
    gw, app = sim_app("hdi", hddata=opt)
    with TestClient(app) as c:
        i = c.post("/api/v1/hddata/file", files={"file": ("a.bin", bytes(range(256)) * 60)}).json()["id"]
        wait_until(lambda: state(c, i)["percent"] >= 20, what="part of the file", timeout=20)
        assert not state(c, i)["final"]
    gw, app = sim_app("hdi", hddata=opt)
    with TestClient(app) as c:
        t = state(c, i)
        time.sleep(1)
        assert t["state"] in ("INTERRUPTED", "UNKNOWN") and t["can_resume"] and state(c, i)["air_s"] == t["air_s"] and 20 <= t["percent"] < 100
        assert c.post(f"/api/v1/hddata/{i}/resume").status_code == 200
        # the simulated partner was restarted too and has forgotten its part: the sender finds that out and does not claim delivery
        t = wait_state(c, i, "DELIVERED", "INTERRUPTED", "UNKNOWN")
        if t["state"] != "DELIVERED":
            j = c.post(f"/api/v1/hddata/{i}/send-again").json()["id"]
            wait_state(c, j, "DELIVERED")
        assert len(gw.hddata.session.remote.inbox()) == 1
