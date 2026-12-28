# SPDX-License-Identifier: MIT
"""Messaging through the API and the WebSocket event stream (simulator backend, SIMULATION).

Covers: a Hebrew message sent with POST /messages reaches TRANSMITTED (evidence "simulated", never "delivered");
request_id idempotency; validation errors as JSON 422; search by a Hebrew substring; conversations; message detail
with history; cancel/retry over the API; WebSocket hello, message.new and message.state for a send; a reconnect with
?since=<seq> replays what was missed.
"""
from __future__ import annotations

import time

from vgw_fakes import wait_sent, wait_until


def send(c, station="4X1ABC", text="שלום עולם", **kw):
    r = c.post("/api/v1/messages", json={"station": station, "text": text, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def state_of(c, mid):
    return c.get(f"/api/v1/messages/{mid}").json()["state"]


def test_hebrew_message_reaches_transmitted(client):
    m = send(client, text="שלום, אני בדרך")
    assert m["state"] == "QUEUED" and m["origin"] == "web" and m["simulated"] is True
    d = wait_sent(client, m["id"])
    assert d["text"] == "שלום, אני בדרך"
    assert d["evidence"]["transmitted"] == "simulated" and d["evidence"]["simulated"] is True
    states = [h["state"] for h in d["history"]]
    assert states[:4] == ["CREATED", "QUEUED", "TRANSMITTING", "TRANSMITTED"] and states[4:] in ([], ["ACKNOWLEDGED"])
    tx = client.gw.backend.tx_log
    assert [(t["dst"], t["text"]) for t in tx] == [("4X1ABC", "שלום, אני בדרך")]
    heard = client.gw.backend.world.stations["4X1ABC"].heard
    assert heard and heard[-1][2] == "שלום, אני בדרך"


def test_request_id_idempotent_and_validation(client):
    a = send(client, text="פעם אחת", request_id="req-1")
    b = send(client, text="פעם אחת", request_id="req-1")
    assert a["id"] == b["id"]
    r = client.post("/api/v1/messages", json={"station": "4X1ABC", "text": "א" * 401})
    assert r.status_code == 422 and r.json()["error"] == "too_long"
    r = client.post("/api/v1/messages", json={"station": "bad call", "text": "x"})
    assert r.status_code == 422 and r.json()["error"] == "bad_callsign"
    r = client.post("/api/v1/messages", json={"station": "4X1ABC"})
    assert r.status_code == 422
    assert client.get("/api/v1/messages/nope").status_code == 404


def test_search_and_conversations(client):
    m1 = send(client, "4X1ABC", "נפגשים בצומת הגדול")
    m2 = send(client, "4X5DEF", "see you at the junction")
    for m in (m1, m2):                   # half duplex: a reception while we transmit is lost, so wait until both have left (S4-23)
        wait_sent(client, m["id"])
    client.post("/api/v1/sim", json={"action": "text", "station": "4Z4XYZ", "text": "בצומת יש פקק"})
    r = client.get("/api/v1/messages", params={"q": "בצומת"}).json()
    assert {m["text"] for m in r} == {"נפגשים בצומת הגדול", "בצומת יש פקק"}
    r = client.get("/api/v1/messages", params={"q": "בצומת", "direction": "out"}).json()
    assert [m["id"] for m in r] == [m1["id"]]
    assert client.get("/api/v1/messages", params={"station": "4z4xyz"}).json()[0]["origin"] == "radio"
    conv = {c["station_id"]: c for c in client.get("/api/v1/conversations").json()}
    assert set(conv) == {"4X1ABC", "4X5DEF", "4Z4XYZ"}
    assert conv["4Z4XYZ"]["last"]["direction"] == "in"
    assert len(client.get("/api/v1/messages", params={"limit": 1}).json()) == 1


def test_cancel_and_retry_over_api(sim_app):
    from fastapi.testclient import TestClient
    gw, app = sim_app("cr")
    with TestClient(app) as c:
        c.post("/api/v1/radio/inhibit", params={"on": "true"})       # nothing can go out
        m = send(c, text="hold on")
        r = c.post(f"/api/v1/messages/{m['id']}/cancel")
        assert r.status_code == 200 and r.json()["state"] == "CANCELLED"
        assert c.post(f"/api/v1/messages/{m['id']}/cancel").status_code == 409
        c.post("/api/v1/radio/inhibit", params={"on": "false"})
        assert c.post(f"/api/v1/messages/{m['id']}/retry").json()["state"] == "QUEUED"
        wait_sent(c, m["id"], what="sent after retry", gw=gw)
        assert c.post(f"/api/v1/messages/{m['id']}/confirm-sent").status_code == 409


def _events_until(ws, pred, limit=200):
    seen = []
    for _ in range(limit):
        ev = ws.receive_json()
        seen.append(ev)
        if pred(seen):
            return seen
    raise AssertionError(f"event not seen in {limit} events: {[e['type'] for e in seen]}")


def test_websocket_events_and_replay(client):
    with client.websocket_connect("/api/v1/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        assert "message.state" in hello["data"]["types"] and hello["data"]["status"]["radio"]["backend"] == "simulator"
        m = send(client, text="דרך ה-WebSocket")

        def done(evs):
            return any(e["type"] == "message.state" and e["data"].get("id") == m["id"]
                       and e["data"].get("state") == "TRANSMITTED" for e in evs)
        evs = _events_until(ws, done)
        new = [e for e in evs if e["type"] == "message.new" and e["data"]["id"] == m["id"]]
        assert len(new) == 1 and new[0]["data"]["text"] == "דרך ה-WebSocket"
        states = [e["data"]["state"] for e in evs if e["type"] == "message.state" and e["data"].get("id") == m["id"]]
        assert states == ["QUEUED", "TRANSMITTING", "TRANSMITTED"]
        seqs = [e["seq"] for e in evs]
        assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
        last = seqs[-1]
    # while disconnected
    m2 = send(client, text="פספסת אותי")
    wait_sent(client, m2["id"], what="second sent")
    with client.websocket_connect(f"/api/v1/ws?since={last}") as ws:
        assert ws.receive_json()["type"] == "hello"

        def got(evs):
            return any(e["type"] == "message.state" and e["data"].get("id") == m2["id"]
                       and e["data"].get("state") == "TRANSMITTED" for e in evs)
        evs = _events_until(ws, got)
        assert all(e["seq"] > last for e in evs)
        assert any(e["type"] == "message.new" and e["data"]["id"] == m2["id"] for e in evs)
        assert not any(e["type"] == "message.new" and e["data"]["id"] == m["id"] for e in evs)


def test_quick_messages_and_status(client):
    q = client.get("/api/v1/quick-messages").json()
    assert "הכול תקין" in q
    wait_until(lambda: client.get("/api/v1/status").json()["internet"] == "online", what="internet probe")
    s = client.get("/api/v1/status").json()
    assert s["radio"]["simulated"] is True and s["radio"]["state"] == "connected"
    assert s["radio"]["tx_check"]["allowed"] is True and s["internet"] == "online"
    r = client.get("/api/v1/radio").json()
    assert r["capabilities"]["simulated"] is True and r["physical"] is False
    assert time.time() - s["at"] < 5
