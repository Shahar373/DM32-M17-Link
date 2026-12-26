# SPDX-License-Identifier: MIT
"""HD DATA in both directions through the DM32 backend, against a simulated radio that behaves as the HDRAW contract asks. SIMULATION: no port, no
radio, no Telegram."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from conftest import TG
from fastapi.testclient import TestClient
from vgw_fakes import wait_until

from m17link_vgw import _paths
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.dm32.hdraw import HdLink
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend

pytestmark = [pytest.mark.integration, pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")]
HD = {"enabled": True, "source": "dm32", "partner": "N0HD", "transmit": True}


def hd(c):
    return c.get("/api/v1/hddata").json()


def sim(c, action, value=None):
    r = c.post("/api/v1/radio/dm32/sim", json={"action": action, "value": value})
    assert r.status_code == 200, r.text


@pytest.fixture
def trx(make_cfg):
    def make(sub="hdtrx", hd_tx=None, hddata=None, **k):
        k["security"] = {"auth_required": False, "api_rate_per_min": 100000}
        k.setdefault("telegram", TG)
        cfg = make_cfg(sub, radio={"backend": "dm32", "tx_enabled": True}, field={"station": "4X1ABC"}, hddata=HD | (hddata or {}), **k)
        gw = Gateway(cfg, backend=Dm32SimBackend(cfg, hd_tx=hd_tx))
        return gw, create_app(gw, static_dir="/nonexistent")
    return make


def ready(c):
    wait_until(lambda: hd(c)["radio"]["state"] == "listening", what="HELLO", timeout=15)
    assert c.post("/api/v1/radio/arm").status_code == 200


def send(c, text="שלום מהשער", **k):
    r = c.post("/api/v1/hddata/text", json={"text": text} | k)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def transfer(c, i):
    return next(t for t in hd(c)["transfers"] if t["id"] == i)


def final(c, i, timeout=30):
    wait_until(lambda: transfer(c, i)["final"], what="the end of the transfer", timeout=timeout)
    return transfer(c, i)


def test_both_directions_and_the_steps_in_between(trx):
    gw, app = trx()
    with TestClient(app) as c:
        i = None
        wait_until(lambda: hd(c)["radio"]["state"] == "listening", what="HELLO", timeout=15)
        # every stage as it is announced: looking at the transfer now and then can miss the short ones (S4-21)
        seen, publish = set(), gw.bus.publish
        gw.bus.publish = lambda t, d=None, *a: (seen.add((d.get("id"), d.get("stage"))) if t == "hddata.update" else None,
                                                publish(t, d, *a))[1]
        i = send(c)
        wait_until(lambda: transfer(c, i)["blocked"] == "not_armed", what="the gate's reason", timeout=10)
        assert transfer(c, i)["stage"] == "queued" and gw.backend.hd_radio.radio.stats["bursts"] == 0       # nothing leaves before a person armed TX
        assert c.post("/api/v1/radio/arm").status_code == 200
        wait_until(lambda: transfer(c, i)["final"], what="delivery", timeout=30)
        t = transfer(c, i)
        assert (t["state"], t["stage"], t["percent"]) == ("DELIVERED", "delivered", 100) and (i, "on_air") in seen
        # the partner's text comes back and is answered
        wait_until(lambda: len(hd(c)["received"]) == 1, what="the reply", timeout=30)
        assert "שלום מהשער" in hd(c)["received"][0]["value"]["text"]
        peer = gw.backend.hd_radio.remote
        wait_until(lambda: [x["state"] for x in peer.transfers()] == ["DELIVERED"], what="our receipt at the partner", timeout=20)
        wait_until(lambda: gw.gate.tx_last_hour() >= 2, what="both counted", timeout=9)
        assert gw.gate.tx_last_hour() >= 2 and gw.db.scalar("SELECT COUNT(*) FROM tx_log WHERE kind='hddata'") >= 2
        assert gw.backend.world.gateway_radio.c.protocol_violations == 0 and gw.backend.watch.counters["writes_while_radio_sending"] == 0
        assert hd(c)["info"]["real_transmission"] is False


def test_a_file_survives_missing_fragments(trx):
    gw, app = trx(hddata={"link": "weak"})
    with TestClient(app) as c:
        ready(c)
        body = bytes(range(256)) * 14                                                              # two blocks
        r = c.post("/api/v1/hddata/file", files={"file": ("../../etc/דוח.bin", body)}, data={"mcs": "3"})
        assert r.status_code == 201, r.text
        t = final(c, r.json()["id"], 110)
        assert t["state"] == "DELIVERED" and t["repeats"] > 0, t
        o = gw.backend.hd_radio.remote.inbox()[0]
        from m17link_hd import objects
        v = objects.unpack(o["data"]).value()
        assert v["content"] == body and "/" not in v["name"]


def test_the_cable_goes_during_a_burst(trx):
    gw, app = trx()
    with TestClient(app) as c:
        ready(c)
        i = c.post("/api/v1/hddata/file", files={"file": ("a.bin", b"x" * 2900)}).json()["id"]
        j = send(c, "waits behind it")
        wait_until(lambda: transfer(c, i)["stage"] == "on_air", what="on air", timeout=20)
        sim(c, "unplug", 1)
        wait_until(lambda: transfer(c, i)["final"], what="an honest end", timeout=10)
        assert transfer(c, i)["state"] in ("UNKNOWN", "INTERRUPTED") and transfer(c, j)["state"] == "HELD"
        assert c.post("/api/v1/hddata/text", json={"text": "x"}).status_code == 409
        bursts = gw.backend.hd_radio.radio.stats["bursts"]
        sim(c, "unplug", 0)
        wait_until(lambda: hd(c)["tx"]["problem"] == "", what="the radio is back", timeout=25)
        time.sleep(3)
        assert gw.backend.hd_radio.radio.stats["bursts"] == bursts                                  # reconnecting sends nothing
        assert transfer(c, j)["state"] == "HELD"
        assert c.post(f"/api/v1/hddata/{j}/release").status_code == 200
        assert final(c, j)["state"] == "DELIVERED"


def test_a_restart_sends_nothing(trx):
    gw, app = trx()
    with TestClient(app) as c:
        wait_until(lambda: hd(c)["radio"]["state"] == "listening", what="HELLO", timeout=15)
        i = send(c)                                                                                 # not armed: it waits
    gw, app = trx()
    with TestClient(app) as c:
        ready(c)
        time.sleep(3)
        assert transfer(c, i)["state"] == "HELD" and gw.backend.hd_radio.radio.stats["bursts"] == 0


def test_the_operator_takes_the_radio(trx):
    gw, app = trx()
    with TestClient(app) as c:
        ready(c)
        time.sleep(4)       # the partner has been on for a while: from host contract revision 1 on, its "not seen" must prove more than our transfer's age
        i = c.post("/api/v1/hddata/file", files={"file": ("a.bin", b"x" * 2900)}).json()["id"]
        wait_until(lambda: transfer(c, i)["stage"] == "on_air", what="on air", timeout=20)
        sim(c, "ptt", 1)
        wait_until(lambda: transfer(c, i)["blocked"] == "operator_took_over", what="the reason", timeout=5)
        assert not transfer(c, i)["final"] and not hd(c)["tx"]["sending"]
        assert final(c, i, 40)["state"] == "DELIVERED"                                              # later, after the pause


def test_cancel_stops_the_burst(trx):
    gw, app = trx()
    with TestClient(app) as c:
        ready(c)
        i = c.post("/api/v1/hddata/file", files={"file": ("a.bin", b"x" * 2900)}).json()["id"]
        wait_until(lambda: transfer(c, i)["stage"] == "on_air", what="on air", timeout=20)
        assert c.post(f"/api/v1/hddata/{i}/cancel").json()["state"] == "CANCELLED"
        wait_until(lambda: not gw.backend.hd_radio.radio.keyed, what="silence", timeout=3)
        assert hd(c)["stats"]["aborted"] == 1


def test_receive_only_firmware_refuses(trx):
    gw, app = trx(hd_tx=False)
    with TestClient(app) as c:
        ready(c)
        wait_until(lambda: hd(c)["info"]["tx"]["problem"] == "tx_not_in_this_firmware", what="flags", timeout=5)
        r = c.post("/api/v1/hddata/text", json={"text": "x"})
        assert r.status_code == 409 and r.json()["error"] == "tx_not_in_this_firmware" and hd(c)["transfers"] == []
        assert hd(c)["info"]["tx"]["locked"] and not hd(c)["receipts"]
        assert c.post("/api/v1/hddata/sim/text").status_code == 201                                 # receiving goes on
        wait_until(lambda: len(hd(c)["received"]) == 1, what="reception", timeout=20)
        assert gw.backend.hd_radio.stats["tx_refused"] == 0


def test_a_real_radio_stays_locked(trx):
    """Whatever the configuration says: a line that is not simulated has no way to carry a burst."""
    from m17link_hd import rawif
    assert rawif.HOST_RADIO_TX_ENABLED is False
    link = HdLink(simulated=False, transmit=True)
    assert link.transmit is False
    with pytest.raises(RuntimeError, match="receive only"):
        link.write(rawif.pack(rawif.TX_BEGIN, b"\0" * 9))
    gw, app = trx()
    with TestClient(app) as c:
        ready(c)
        gw.backend.hdraw.simulated = False                                                          # as if the cable led to a real radio
        try:
            r = c.post("/api/v1/hddata/text", json={"text": "x"})
            assert r.status_code == 409 and r.json()["error"] in ("real_tx_off", "radio_not_ready")
        finally:
            gw.backend.hdraw.simulated = True


def test_destinations_and_configuration(trx, make_cfg):
    gw, app = trx()
    with TestClient(app) as c:
        ready(c)
        for to in ("@ALL", "GW1TST"):
            assert c.post("/api/v1/hddata/text", json={"text": "x", "to": to}).status_code == 422
        i = send(c, "nobody is there", to="4X9OUT")
        t = final(c, i, 40)
        assert t["state"] == "UNKNOWN" and t["reason"] == "no_answer" and t["peer"] == "4X9OUT"
    for bad in ({"radio": {"backend": "dm32"}, "hddata": HD}, {"radio": {"backend": "simulator"}, "hddata": {"enabled": True, "transmit": True}}):
        with pytest.raises(ValueError, match="hddata.transmit"):
            make_cfg("hdbad", **bad)


def test_m17_and_hd_take_turns(trx):
    gw, app = trx()
    with TestClient(app) as c:
        ready(c)
        i = c.post("/api/v1/hddata/file", files={"file": ("a.bin", b"x" * 2500)}).json()["id"]
        wait_until(lambda: transfer(c, i)["stage"] == "on_air", what="on air", timeout=20)
        m = c.post("/api/v1/messages", json={"text": "between bursts"}).json()
        both = []

        def check():
            both.append(gw.scheduler.tx_active is not None and gw.hddata.session.sending)
            return transfer(c, i)["final"] and c.get(f"/api/v1/messages/{m['id']}").json()["state"] in ("TRANSMITTED", "ACKNOWLEDGED")
        wait_until(check, what="both", timeout=60)
        assert not any(both) and transfer(c, i)["state"] == "DELIVERED"


def test_a_full_store_refuses(trx):
    gw, app = trx()
    with TestClient(app) as c:
        ready(c)
        gw.cfg.hddata.max_store_mb = 0
        gw.hddata._limit_store()
        c.post("/api/v1/hddata/sim/text")
        peer = gw.backend.hd_radio.remote
        wait_until(lambda: [x["state"] for x in peer.transfers()] == ["REJECTED"], what="the refusal at the partner", timeout=20)
        assert hd(c)["received"] == []


def test_what_waited_too_long_is_not_sent_the_first_in_the_queue_too(trx):
    """Finding HD-02 of the review."""
    gw, app = trx("ttl", hddata={"queue_ttl_s": 60})
    with TestClient(app) as c:
        wait_until(lambda: hd(c)["radio"]["state"] == "listening", what="HELLO", timeout=15)
        ids = [send(c, "one"), send(c, "two")]
        wait_until(lambda: transfer(c, ids[0])["blocked"] == "not_armed", what="the first one waits for arming", timeout=10)
        st = gw.hddata.session.station
        for i in ids:
            st.jobs[i].since -= 61
        wait_until(lambda: [transfer(c, i)["state"] for i in ids] == ["HELD"] * 2, what="both are held", timeout=15)
        assert {transfer(c, i)["blocked"] for i in ids} == {"waited_too_long"}
        assert c.post("/api/v1/radio/arm").status_code == 200
        time.sleep(2)
        assert gw.backend.hd_radio.radio.stats["bursts"] == 0 and gw.backend.hd_radio.remote.inbox() == []
        assert final(c, send(c, "three"))["state"] == "DELIVERED"
        assert c.post(f"/api/v1/hddata/{ids[0]}/release").status_code == 200              # the operator still wants it
        assert final(c, ids[0])["state"] == "DELIVERED" and transfer(c, ids[1])["state"] == "HELD"


def test_one_bad_object_does_not_end_hd_data(trx, monkeypatch):
    """Finding CT-02 of the review: an error in the HD DATA thread used to stop it until the next restart of the gateway."""
    gw, app = trx("bad")
    with TestClient(app) as c:
        ready(c)
        ss = gw.hddata.session
        real, hit = ss.station.radio.transmit, []
        monkeypatch.setattr(ss.station.radio, "transmit", lambda *a, **k: hit.append(1) or (_ for _ in ()).throw(ValueError("burst length")))
        i = send(c, "breaks")
        assert final(c, i, 10)["state"] in ("INTERRUPTED", "UNKNOWN") and hit and real
        wait_until(lambda: hd(c)["radio"]["state"] == "listening", what="listening again", timeout=15)
        assert final(c, send(c, "goes"))["state"] == "DELIVERED" and ss.errors == 1


def test_the_radio_is_asked_before_every_burst(trx):
    gw, app = trx("ask")
    with TestClient(app) as c:
        ready(c)
        r, seen = gw.backend.hd_radio.radio, []
        take = r._message
        r._message = lambda op, b: (seen.append(op), take(op, b))[1]
        i = c.post("/api/v1/hddata/file", files={"file": ("a.bin", b"x" * 3500)}).json()["id"]
        assert final(c, i, 60)["state"] == "DELIVERED"
        from m17link_hd import rawif
        ops = [o for o in seen if o in (rawif.STATUS_GET, rawif.TX_BEGIN)]
        assert ops.count(rawif.TX_BEGIN) >= 2
        assert all(ops[i - 1] == rawif.STATUS_GET for i, o in enumerate(ops) if o == rawif.TX_BEGIN)
        assert hd(c)["tx"]["status"]["mode"] == "hd_data"


def test_the_mode_of_the_radio_is_its_operators(trx):
    gw, app = trx("mode")
    with TestClient(app) as c:
        ready(c)
        sim(c, "hd_mode", "standard")
        i = send(c, "waits")
        wait_until(lambda: transfer(c, i)["blocked"] == "hd_data_off", what="the radio's reason", timeout=10)
        assert gw.backend.hd_radio.radio.stats["bursts"] == 0 and gw.backend.hd_radio.radio.stats["refused"] == 0      # it was not even offered
        sim(c, "hd_mode", "hd_data")
        assert final(c, i)["state"] == "DELIVERED"


def test_a_lost_final_report_is_asked_for(trx, monkeypatch):
    from m17link import kiss
    from m17link_vgw.radio.dm32 import hdtrx
    # the burst id is random; 0x00C0 is one that KISS escapes on the wire, so the report has to be decoded, not read by its offsets
    monkeypatch.setattr(hdtrx, "random", SimpleNamespace(randrange=lambda n: 0x00BF))
    gw, app = trx("lost")
    with TestClient(app) as c:
        ready(c)
        from m17link_hd import rawif
        r, dropped = gw.backend.hd_radio.radio, []
        gw.backend.hd_radio.replies = False
        say = r.transport.write

        def write(b):
            op, body = rawif.unpack(kiss.Decoder().feed(b)[0].payload)
            if op == rawif.TX_STATE and body[2] == rawif.DONE and not dropped:
                dropped.append(body[:2])
                return
            say(b)
        r.transport.write = write
        i = send(c, "one burst")
        t = final(c, i, 25)
        assert dropped == [b"\x00\xc0"] and t["state"] == "DELIVERED" and t["stage"] == "delivered" and t["repeats"] == 0 and t["bursts"] == 1       # a question may follow, the data is not sent again


class RealWire:
    """A line that is not marked as simulated, with the package's radio model behind it that does not say so either. No port is opened."""
    simulated = False

    def __init__(self):
        from m17link_hd import rawif, sim
        self.world = sim.World("strong", 3)
        self.on_read = None
        outer = self

        class Radio:
            on_read = None

            def write(self, b):
                from m17link import kiss
                f = kiss.Decoder().feed(b)[0]
                op, body = rawif.unpack(f.payload)
                if op == rawif.HELLO_REPLY:
                    b = rawif.pack(op, bytes([body[0], body[1] & ~rawif.CAP_SIMULATED, 64, 4]))
                outer.on_read(b)
        self.radio = rawif.SimRadio(self.world, Radio())
        self.write = self.radio.feed


@pytest.mark.parametrize("real", [False, True])
def test_a_real_radio_needs_the_written_decision(real):
    from m17link_hd import objects

    from m17link_vgw.radio.dm32.hdtrx import TrxSession
    w = RealWire()
    link = HdLink(False, True, real)
    asked = []

    class Line:                                              # what the pump thread does
        simulated = False
        on_read = property(lambda self: link.on_read, lambda self, f: setattr(link, "on_read", f))
        write = staticmethod(link.write)
    w.on_read = link.received
    s = TrxSession("GW1TST", Line(), clock=lambda: w.world.now, thread=False, permit=lambda t: asked.append(t) or "", real_tx=real)

    class Client:
        get_status = staticmethod(lambda: {})                # asked right before each burst (host contract revision 4)

        @staticmethod
        def send_frame(port, payload):
            from m17link import kiss
            w.write(kiss.encode(port, kiss.CMD_DATA, payload))

    def run(t):
        end = w.world.now + t
        while w.world.now < end:
            w.world.run(w.world.now + .05)
            link.step(Client)
            s.tick()
    run(5)
    assert s.tx_problem() == ("" if real else "real_tx_off")
    i = s.send(objects.text("hello", 1), "N0HD")
    run(5)
    t = next(t for t in s.transfers() if t["id"] == i)
    assert (w.radio.stats["bursts"] > 0) == real and (t["blocked"] == "real_tx_off") != real
    assert not real or asked                                 # the gateway's gate was asked as well
    s.close()


def test_the_written_decision_is_off_and_needs_the_others(make_cfg):
    dm = {"backend": "dm32", "tx_enabled": True}
    assert make_cfg("d1", radio=dm, hddata=HD).hddata.real_transmit is False
    assert make_cfg("d2", radio=dm, hddata=HD | {"real_transmit": True}).hddata.real_transmit
    for radio, h in ((dm, HD | {"transmit": False, "real_transmit": True}), (dm | {"tx_enabled": False}, HD | {"real_transmit": True})):
        with pytest.raises(ValueError):
            make_cfg("d3", radio=radio, hddata=h)
