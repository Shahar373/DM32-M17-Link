# SPDX-License-Identifier: MIT
"""Simulator scenarios through POST /api/v1/sim (SIMULATION): what the gateway does with simulated receptions and
faults.

Covers: a received text is stored and forwarded to the Telegram mock; a duplicated reception is stored once; an
invalid position is counted, not stored; an out-of-order pair keeps the newer fix current; radio link down -> radio
'reconnecting' with an alert, and back; Internet down -> status 'offline', Telegram outbox not flushed, Internet
back -> flushed; voice reception; unknown action / station; /sim refused on a non-simulator gateway.
"""
from __future__ import annotations

from vgw_fakes import wait_until


def sim(c, **body):
    r = c.post("/api/v1/sim", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_text_is_received_and_forwarded(client):
    sim(client, action="text", station="4X5DEF", text="שלום מהשטח")
    ms = client.get("/api/v1/messages").json()
    assert [(m["station_id"], m["text"], m["state"], m["simulated"]) for m in ms] == \
        [("4X5DEF", "שלום מהשטח", "RECEIVED", True)]
    api = client.gw.telegram.api
    wait_until(lambda: api.to(5001, "sendMessage"), what="forward to Telegram")
    assert "שלום מהשטח" in api.to(5001, "sendMessage")[0]["text"]
    st = client.get("/api/v1/stations/4X5DEF").json()
    assert st["last_rx_kind"] == "text" and st["rssi_dbm"] is not None


def test_duplicate_stored_once(client):
    sim(client, action="duplicate", station="4X1ABC", text="פעמיים?")
    ms = [m for m in client.get("/api/v1/messages").json() if m["text"] == "פעמיים?"]
    assert len(ms) == 1
    assert client.gw.messages.counters["duplicates"] == 1


def test_invalid_position_counted_not_stored(client):
    sim(client, action="invalid", station="4X1ABC")
    p = client.get("/api/v1/positions").json()
    assert p["counters"]["invalid"] == 1 and p["counters"]["stored"] == 0
    assert client.get("/api/v1/tracks/4X1ABC").json() == []


def test_out_of_order(client):
    sim(client, action="out_of_order", station="4X1ABC")
    p = client.get("/api/v1/positions").json()
    assert p["counters"]["out_of_order"] == 1 and p["counters"]["stored"] == 2
    cur = {s["station_id"]: s for s in p["stations"]}["4X1ABC"]["position"]
    track = client.get("/api/v1/tracks/4X1ABC").json()
    assert len(track) == 2
    assert track[0]["out_of_order"] is True and track[1]["out_of_order"] is False
    assert (cur["lat"], cur["lon"]) == (track[1]["lat"], track[1]["lon"])        # the newer fix stays current
    assert cur["status"] == "valid"


def test_radio_link_down_and_back(client):
    sim(client, action="link", value=0)
    wait_until(lambda: client.get("/api/v1/status").json()["radio"]["state"] == "reconnecting", what="reconnecting")
    s = client.get("/api/v1/status").json()
    radio_alerts = [a for a in s["alerts"] if a["code"] == "radio"]
    assert radio_alerts and "reconnecting" in radio_alerts[0]["text"]
    m = client.post("/api/v1/messages", json={"station": "4X1ABC", "text": "while down"}).json()
    # a radio that is down is a reason to wait: the message stays QUEUED, no attempt is used, nothing is sent
    d = wait_until(lambda: (lambda x: "radio_unavailable" in (x["error"] or "") and x)(
        client.get(f"/api/v1/messages/{m['id']}").json()), what="waiting for the radio")
    assert d["state"] == "QUEUED" and d["attempts"] == 0
    assert client.gw.backend.tx_log == []
    sim(client, action="link", value=1)
    wait_until(lambda: client.get("/api/v1/status").json()["radio"]["state"] == "connected", what="connected")
    assert not [a for a in client.get("/api/v1/status").json()["alerts"] if a["code"] == "radio"]
    assert client.gw.backend.counters["reconnects"] >= 1
    # the waiting message goes out once the radio is back, on its first attempt
    wait_until(lambda: client.get(f"/api/v1/messages/{m['id']}").json()["state"] == "TRANSMITTED",
               what="waiting message sent after reconnect")
    assert client.get(f"/api/v1/messages/{m['id']}").json()["attempts"] == 1
    m2 = client.post("/api/v1/messages", json={"station": "4X1ABC", "text": "after"}).json()
    wait_until(lambda: client.get(f"/api/v1/messages/{m2['id']}").json()["state"] == "TRANSMITTED",
               what="sent after reconnect")


def test_internet_down_outbox_waits_then_flushes(client):
    api = client.gw.telegram.api
    wait_until(lambda: client.get("/api/v1/status").json()["internet"] == "online", what="online")
    sim(client, action="internet", value=0)
    s = client.get("/api/v1/status").json()
    assert s["internet"] == "offline"
    assert any(a["code"] == "internet" for a in s["alerts"])
    n0 = len(api.sent)
    sim(client, action="text", station="4X5DEF", text="אין אינטרנט")
    rows = client.gw.db.all("SELECT state FROM tg_outbox WHERE body LIKE ?", ("%אין אינטרנט%",))
    assert [r["state"] for r in rows] == ["QUEUED"]
    import time
    time.sleep(1.5)                                       # the outbox task wakes at least once
    assert len(api.sent) == n0
    assert client.gw.db.one("SELECT state FROM tg_outbox WHERE body LIKE ?", ("%אין אינטרנט%",))["state"] == "QUEUED"
    sim(client, action="internet", value=1)
    assert client.get("/api/v1/status").json()["internet"] == "online"
    wait_until(lambda: client.gw.db.one("SELECT state FROM tg_outbox WHERE body LIKE ?", ("%אין אינטרנט%",))["state"]
               == "SENT", timeout=10, what="outbox flushed")
    assert any("אין אינטרנט" in x.get("text", "") for x in api.sent[n0:])


def test_voice_reception(client):
    sim(client, action="voice", station="4X1ABC", value=1.5)
    v = wait_until(lambda: client.get("/api/v1/voice").json()["items"], what="voice stored")
    assert v[0]["direction"] == "in" and v[0]["duration_s"] == 1.5 and v[0]["has_audio"]
    a = client.get(f"/api/v1/voice/{v[0]['id']}/audio")
    assert a.status_code == 200 and a.headers["content-type"] == "audio/ogg" and a.content[:4] == b"OggS"


def test_unknown_action_and_station(client):
    r = client.post("/api/v1/sim", json={"action": "explode"})
    assert r.status_code == 422
    r = client.post("/api/v1/sim", json={"action": "text", "station": "NOBODY"})
    assert r.status_code == 404
    assert client.get("/api/v1/sim").json()["auto_traffic"] is False


def test_sim_refused_on_non_simulator(make_cfg):
    from fastapi.testclient import TestClient
    from vgw_fakes import FakeRadio

    from m17link_vgw.api import create_app
    from m17link_vgw.core.gateway import Gateway
    gw = Gateway(make_cfg("nosim", security={"auth_required": False}), backend=FakeRadio())
    with TestClient(create_app(gw, static_dir="/nonexistent")) as c:
        assert c.post("/api/v1/sim", json={"action": "link", "value": 0}).status_code == 404
        assert c.get("/api/v1/sim").status_code == 404


def test_simulated_station_acknowledges_addressed_text(client):
    """An addressed simulated station answers with an ACK (most of the time): only then is a message ACKNOWLEDGED."""
    world = client.gw.backend.world
    world.cfg.ack_probability = 1.0
    m = client.post("/api/v1/messages", json={"station": "4X5DEF", "text": "ack please"}).json()
    d = wait_until(lambda: (lambda x: x["state"] == "ACKNOWLEDGED" and x)(
        client.get(f"/api/v1/messages/{m['id']}").json()), timeout=10, what="ACKNOWLEDGED")
    assert d["evidence"]["ack_from"] == "4X5DEF"
    world.cfg.ack_probability = 0.0
    m2 = client.post("/api/v1/messages", json={"station": "4X5DEF", "text": "this ack is lost"}).json()
    wait_until(lambda: client.get(f"/api/v1/messages/{m2['id']}").json()["state"] == "TRANSMITTED", what="sent")
    import time
    time.sleep(1.0)
    assert client.get(f"/api/v1/messages/{m2['id']}").json()["state"] == "TRANSMITTED"   # no ACK, no delivery claim
    assert world.counters["acks"] >= 1 and world.counters["acks_lost"] >= 1


def test_gps_actions_set_the_fix_explicitly(client):
    """'gps' value 1 = fix, 0 = lost; 'gps_loss' value 1 = lose the fix, 0 = regain; no value toggles."""
    st = client.gw.backend.world.stations["4X1ABC"]
    steps = [({"action": "gps", "value": 0}, False), ({"action": "gps", "value": 1}, True),
             ({"action": "gps_loss", "value": 1}, False), ({"action": "gps_loss", "value": 0}, True),
             ({"action": "gps"}, False), ({"action": "gps_loss"}, True)]
    for body, expected in steps:
        sim(client, station="4X1ABC", **body)
        assert st.gps_ok is expected, body



def test_channel_fault_action(client):
    """SIMULATION (G1): the `channel` action sets the receiver's channel report; an unknown fault name is refused."""
    from m17link_vgw.radio.base import channel_verdict
    b = client.gw.backend
    sim(client, action="channel", text="unknown")
    assert b.channel_fault == "unknown"
    assert channel_verdict(b.channel_state())[0] is False
    sim(client, action="channel", text="")
    assert b.channel_fault == ""
    r = client.post("/api/v1/sim", json={"action": "channel", "text": "sideways"})
    assert r.status_code == 422
    assert b.channel_fault == ""


def test_tx_fail_action(client):
    """SIMULATION: `tx_fail` makes the next N simulated transmissions fail with a reason, counting down."""
    import asyncio

    from m17link_vgw.radio.base import TxFrame
    b = client.gw.backend
    sim(client, action="tx_fail", value=2)
    assert b.fail_next_tx == 2
    f = TxFrame(kind="text", src="4X0GW", dst="4X1ABC", text="x")
    for left in (1, 0):
        r = asyncio.run(b.transmit(f))
        assert r.ok is False and "injected" in r.detail
        assert b.fail_next_tx == left
