# SPDX-License-Identifier: MIT
"""HD DATA received over the simulated DM32's own KISS connection, and what the gateway does with it. SIMULATION: no port, no radio, no Telegram."""
from __future__ import annotations

import time

import pytest
from conftest import TG, tokens_for
from fastapi.testclient import TestClient
from vgw_fakes import wait_until

from m17link_vgw import _paths
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.core.hddata import HdDataService
from m17link_vgw.radio.dm32.hdraw import HdLink, HdTap
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend

pytestmark = [pytest.mark.integration, pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")]
HD = {"enabled": True, "source": "dm32", "partner": "N0HD"}


def hd(c):
    return c.get("/api/v1/hddata").json()


@pytest.fixture
def dm32(make_cfg):
    """make(sub, **sections) -> (gateway, app): a gateway over the simulated DM32."""
    def make(sub="hd32", hdraw=None, **k):
        k.setdefault("hddata", HD)
        k["security"] = {"auth_required": False, "api_rate_per_min": 100000} | k.get("security", {})
        k.setdefault("telegram", TG | {"routes": [{"chat_id": 5001, "station": s, "forward_location": True} for s in ("N0HD", "4X1ABC")]})
        cfg = make_cfg(sub, radio={"backend": "dm32", "tx_enabled": True}, location={"sharing_enabled": True}, field={"station": "4X1ABC"}, **k)
        gw = Gateway(cfg, backend=Dm32SimBackend(cfg, hdraw=hdraw))
        return gw, create_app(gw, static_dir="/nonexistent")
    return make


def listening(c):
    wait_until(lambda: hd(c).get("radio", {}).get("state") == "listening", what="the radio's answer to HELLO", timeout=15)


def receive(c, kind, n=1):
    r = c.post(f"/api/v1/hddata/sim/{kind}")
    assert r.status_code == 201, r.text
    wait_until(lambda: len(hd(c)["received"]) == n, what=kind, timeout=15)
    return hd(c)["received"][-1]


# ---- the byte stream ----
def test_the_tap_takes_port_3_and_nothing_else():
    """Whatever the pieces, the SDK's decoder sees exactly the frames it would have seen, and the HD side gets the rest."""
    import random

    from m17link import kiss
    from m17link_hd import rawif
    rng = random.Random(1)
    frames, want, hdwant = [], [], []
    for _ in range(300):
        port, cmd, p = rng.choice([0, 1, 2, 3, 3, 3]), rng.choice([0, 0, 0, 6]), rng.randbytes(rng.randrange(1, 60)) + rng.choice([b"", b"\xc0\xdb\x30"])
        frames.append(kiss.encode(port, cmd, p))
        (hdwant if (port, cmd) == (3, 0) else want).append((port, cmd, p))
    joined = b"".join(f if rng.random() < .5 else f[:-1] for f in frames) + b"\xc0"        # half of them share their FEND with the next one
    for _ in range(20):
        got = []
        link = HdLink(True)
        link.on_read = got.append
        tap, out, i = HdTap(None, link), b"", 0
        while i < len(joined):
            n = rng.randrange(1, 90)
            out, i = out + tap.split(joined[i:i + n]), i + n
        d = [(f.port, f.cmd, f.payload) for f in kiss.Decoder().feed(b"noise" + out)]
        assert d == want and out.replace(b"\xc0", b"") == b"".join(kiss.encode(*w) for w in want).replace(b"\xc0", b"")
        assert [(f.port, f.cmd, f.payload) for f in kiss.Decoder().feed(b"".join(got))] == hdwant
    assert HdTap(None, link).split(b"text \x30 without frames") == b"text \x30 without frames"
    with pytest.raises(RuntimeError, match="receive only"):
        link.write(rawif.pack(rawif.TX_BEGIN, b"\0\1\3"))
    with pytest.raises(RuntimeError):
        link.write(kiss.encode(1, 0, b"x"))


def test_without_hd_data_the_line_is_untouched(make_cfg):
    cfg = make_cfg("hdno", radio={"backend": "dm32"})
    b = Dm32SimBackend(cfg)
    a = b._make_adapter()
    assert b.hdraw is None and b.hd_radio is None and type(a.factory()).__name__ == "LineWatch"


def test_configuration(make_cfg):
    for backend in ("simulator", "pluto", "split_sdr", "rsp1b"):
        with pytest.raises(ValueError, match="hddata.enabled"):
            make_cfg("hdx", radio={"backend": backend}, hddata=HD)
    cfg = make_cfg("hdy", radio={"backend": "simulator"})
    cfg.hddata.enabled, cfg.hddata.source = True, "dm32"
    s = HdDataService(cfg, None, None)
    s.start()
    assert s.session is None and "DM32" in s.why


# ---- reception ----
def test_everything_arrives_and_nothing_is_sent(dm32):
    gw, app = dm32()
    with TestClient(app) as c:
        listening(c)
        d = hd(c)
        assert d["info"]["stage"] == "receive_only" and d["info"]["simulated"] and d["info"]["real_transmission"] is False
        assert d["receive_only"] and not d["receipts"] and d["label"] == "SIMULATION" and c.get("/api/v1/status").json()["hddata"]["receive_only"]
        r = receive(c, "text")
        assert r["from"] == "N0HD" and "שלום" in r["value"]["text"]
        codecs, n = d["info"]["voice_codecs"], 1
        for kind, codec in (("voice_imbe", "imbe_4400"), ("voice_opus", "opus_8000")):
            if codecs[codec]:
                n += 1
                r = receive(c, kind, n)
                wav = c.get(f"/api/v1/hddata/received/{r['id']}/content")
                assert wav.headers["content-type"] == "audio/wav" and wav.content[:4] == b"RIFF" and len(wav.content) > 30000
        r = receive(c, "file", n + 1)
        assert "לדוגמה" in c.get(f"/api/v1/hddata/received/{r['id']}/content").content.decode()
        for path, body in (("text", {"text": "x"}), ("position", {"lat": 1, "lon": 2}), ("telemetry", {"battery_pct": 5}), ("link/weak", None), ("1/resume", None)):
            x = c.post(f"/api/v1/hddata/{path}", json=body)
            assert x.status_code == 409 and x.json()["error"] == "receive_only", path
        assert c.post("/api/v1/hddata/file", files={"file": ("a", b"x")}).status_code == 409
        radio = gw.backend.hd_radio
        assert radio.stats["tx_refused"] == 0 and radio.stats["messages"] >= 2 and gw.backend.hdraw.counters["refused_writes"] == 0
        assert gw.backend.world.gateway_radio.c.protocol_violations == 0 and hd(c)["transfers"] == []
        assert gw.backend.watch.counters["writes_while_radio_sending"] == 0


def test_m17_goes_on_beside_it(dm32):
    """M17 texts in both directions while HD receptions are running on the same cable."""
    gw, app = dm32()
    with TestClient(app) as c:
        listening(c)
        wait_until(lambda: gw.backend.state == "connected", what="connected")
        assert c.post("/api/v1/radio/arm").status_code == 200
        c.post("/api/v1/hddata/sim/file")
        gw.backend.world.station("4X1ABC").send("GW1TST", "M17 בזמן HD")
        m = c.post("/api/v1/messages", json={"text": "and back"}).json()
        c.post("/api/v1/hddata/sim/text")
        wait_until(lambda: len(hd(c)["received"]) == 2, what="both objects", timeout=40)
        wait_until(lambda: {x["text"] for x in c.get("/api/v1/messages").json() if x["state"] in ("RECEIVED", "ACKNOWLEDGED")} == {"M17 בזמן HD", "and back"},
                   what="both M17 texts", timeout=40)
        assert m["state"] != "FAILED" and hd(c)["radio"]["bad_messages"] == 0 and hd(c)["radio"]["rx_gaps"] == 0
        assert gw.backend.world.gateway_radio.c.protocol_violations == 0


def test_a_radio_without_the_interface(dm32):
    gw, app = dm32(hdraw=False)
    with TestClient(app) as c:
        wait_until(lambda: hd(c)["radio"]["state"] == "no_answer", what="no answer", timeout=25)
        assert gw.backend.state == "connected" and hd(c)["received"] == []


def test_radio_restart_and_cable(dm32):
    _, app = dm32()
    with TestClient(app) as c:
        listening(c)
        for action, value in (("radio_restart", None), ("unplug", 1), ("unplug", 0)):
            assert c.post("/api/v1/radio/dm32/sim", json={"action": action, "value": value}).status_code == 200
            time.sleep(.5)
        n = hd(c)["radio"]["hellos"]
        wait_until(lambda: hd(c)["radio"]["hellos"] > n, what="a new greeting", timeout=25)
        receive(c, "text")


# ---- the gateway's own tables ----
def test_position_and_telemetry_are_stored_once_and_marked(dm32):
    gw, app = dm32()
    gw.set_location_switch("store_history", True, "test")       # with it off a restart has no position to read again
    with TestClient(app) as c:
        listening(c)
        receive(c, "position")
        receive(c, "telemetry", 2)
        wait_until(lambda: hd(c)["info"]["ingested"] == {"position_stored": 1, "telemetry_stored": 1}, what="ingest")
        p = next(s for s in c.get("/api/v1/positions").json()["stations"] if s["station_id"] == "N0HD")
        assert p["simulated"] and p["position"]["source"] == "hd-data/gps" and p["position"]["simulated"] and p["position"]["fix_known"]
        t = gw.rc23.latest("N0HD", "dt1")
        assert (t["path"], t["simulated"], t["fields"]["battery_pct"], t["local_rssi_dbm"]) == ("hd_data", 1, 76, None)
        assert c.get("/api/v1/messages").json() == []                                 # HD is not M17 history
    gw, app = dm32()                                                        # a restart reads the last day again
    with TestClient(app) as c:
        wait_until(lambda: hd(c)["info"]["ingested"] == {"position_duplicates": 1, "telemetry_duplicates": 1}, what="catch-up")
        assert gw.db.scalar("SELECT COUNT(*) FROM positions") == 1 and gw.db.scalar("SELECT COUNT(*) FROM rc23_reports") == 1


@pytest.mark.parametrize("allows", [True, False])
def test_a_station_that_says_no_has_no_position_in_the_hd_store(dm32, allows):
    gw, app = dm32()
    gw.set_location_switch("store_history", True, "test")
    gw.stations.ensure("N0HD", simulated=True)
    gw.stations.update("N0HD", {"allow_location": allows})
    with TestClient(app) as c:
        listening(c)
        receive(c, "position")
        wait_until(lambda: gw.hddata.session.received(), what="received")           # it is shown, either way
        on_disk = gw.hddata.session.store.db.execute("SELECT COUNT(*) FROM inbox WHERE data IS NOT NULL").fetchone()[0]
        assert on_disk == int(allows)
        assert gw.hddata.session.store.keep_positions() is True                  # a sent one follows the switch alone


def test_simulated_reports_never_reach_a_real_station(dm32):
    gw, app = dm32()
    with TestClient(app) as c:
        gw.stations.touch("N0HD", kind="text", simulated=False)
        listening(c)
        receive(c, "position")
        receive(c, "telemetry", 2)
        wait_until(lambda: hd(c)["info"]["ingested"] == {"position_refused_mixed": 1, "telemetry_refused_mixed": 1}, what="refusal")
        assert gw.db.scalar("SELECT COUNT(*) FROM positions") == 0 and gw.rc23.latest("N0HD", "dt1") is None
        assert len(hd(c)["received"]) == 2                                  # still on the HD DATA page


def test_an_hd_position_does_not_hide_an_m17_one(dm32):
    from m17link_vgw.radio.base import RxFrame
    gw, app = dm32()
    gw.set_location_switch("store_history", True, "test")
    with TestClient(app) as c:
        listening(c)
        receive(c, "position")
        wait_until(lambda: hd(c)["info"]["ingested"], what="ingest")
        p, now = hd(c)["received"][0]["value"], time.time()
        for lat, fix in ((p["latitude"], p["fix_time"]), (31.5, p["fix_time"] - 60)):          # the same fix over M17, and an older one
            gw.location.ingest(RxFrame("location", "N0HD", location={"lat": lat, "lon": p["longitude"], "fix_time": fix, "protocol": "m17"}, rx_time=now, simulated=True))
        assert gw.location.current("N0HD", hd=False)["source"] == "m17" and gw.db.scalar("SELECT COUNT(*) FROM positions") == 3


def test_malformed_objects_are_refused(dm32):
    from m17link_hd import objects as O
    gw, app = dm32()
    with TestClient(app) as c:
        listening(c)
        b = gw.backend
        for o in (O.Object(O.POSITION, 1, 0, b"\1\2\3"), O.Object(O.TELEMETRY, 2, 0, b"\xff" * 12), O.Object(O.TEXT, 3, 0, b"\xff\xfe"), O.Object(77, 4, 0, b"x")):
            b.hd_receive(o)
        n = "refused"
        wait_until(lambda: hd(c)["stats"][n] >= 4, what="refusals", timeout=30)
        assert hd(c)["received"] == [] and gw.db.scalar("SELECT COUNT(*) FROM positions") == 0


def test_nothing_of_hd_data_reaches_telegram(dm32):
    """Location sharing on, both stations routed with forward_location: the M17 position is forwarded, the HD one never."""
    from m17link_vgw.radio.base import RxFrame
    gw, app = dm32()
    gw.set_location_switch("store_history", True, "test")
    with TestClient(app) as c:
        listening(c)
        for sid in ("N0HD", "4X1ABC"):
            gw.stations.ensure(sid, simulated=True)
            gw.stations.update(sid, {"allow_location": True, "allow_telegram": True})
        codecs, n = hd(c)["info"]["voice_codecs"], 0
        for kind in ("text", "position", "telemetry", "file", "voice_imbe", "voice_opus"):
            if kind.startswith("voice") and not codecs["imbe_4400" if kind == "voice_imbe" else "opus_8000"]:
                continue
            n += 1
            receive(c, kind, n)
        wait_until(lambda: hd(c)["info"]["ingested"].get("position_stored"), what="ingest")
        assert gw.location.current("N0HD")["status"] == "valid"
        api = gw.telegram.api
        gw.location.ingest(RxFrame("location", "4X1ABC", location={"lat": 32.5, "lon": 34.9, "protocol": "m17"}, simulated=True))      # the control
        wait_until(lambda: "32.5" in repr(api.sent), what="the M17 position in Telegram", timeout=15)
        for text in ("/location N0HD", "/stations"):
            api.user_says(1000, text)
        # (callsigns are isolated with U+2066/2069 inside Hebrew; repr shows them as escapes)
        said = lambda: repr(api.sent).replace("\\u2066", "").replace("\\u2069", "")      # noqa: E731
        wait_until(lambda: "N0HD: אין מיקום" in said() and "N0HD: נשמעה" in said(), what="the bot's answers", timeout=15)
        time.sleep(6)                                                       # one more round of the live-location loop
        sent = repr(api.sent) + repr(gw.db.all("SELECT * FROM tg_outbox"))
        assert "32.08" not in sent and "34.78" not in sent and "HD example" not in sent and "example-simulation" not in sent and "hd-voice" not in sent


def test_every_endpoint_needs_a_token(dm32):
    gw, app = dm32(sub="hdauth", security={"auth_required": True})
    with TestClient(app) as c:
        view = {"Authorization": "Bearer " + tokens_for(gw).create("v", "viewer")}
        adm = {"Authorization": "Bearer " + tokens_for(gw).create("a", "admin")}
        reads = [("GET", "/api/v1/hddata"), ("GET", "/api/v1/hddata/received/1/content")]
        writes = [("POST", "/api/v1/hddata/" + p) for p in ("sim/text", "text", "position", "telemetry", "file", "voice", "link/weak", "1/cancel")] + \
                 [("DELETE", "/api/v1/hddata/received/1")]
        for m, p in reads + writes:
            assert c.request(m, p).status_code == 401, p
        for m, p in writes:
            assert c.request(m, p, headers=view).status_code == 403, p
        assert c.get(reads[0][1], headers=view).status_code == 200 and c.post("/api/v1/hddata/sim/nothing", headers=adm).status_code == 422
        listening_ = lambda: c.get("/api/v1/hddata", headers=view).json()["radio"]["state"] == "listening"      # noqa: E731
        wait_until(listening_, what="listening", timeout=15)
        assert c.post("/api/v1/hddata/sim/text", headers=adm).status_code == 201


def test_no_simulated_partner_behind_a_real_radio(dm32):
    gw, app = dm32()
    with TestClient(app) as c:
        listening(c)
        gw.backend.device_simulated = False                                 # as if the cable led to a real radio
        try:
            assert c.post("/api/v1/hddata/sim/text").json()["error"] == "not_simulated"
        finally:
            gw.backend.device_simulated = True
