# SPDX-License-Identifier: MIT
"""SIMULATION. Consent is asked again before what waited is sent; expiry, restart and link loss never replay anything
uncertain; a stale position is never shown as current."""
import asyncio
import io
import math
import struct
import time
import wave

import pytest
from fastapi.testclient import TestClient

from m17link_vgw.core import operations
from test_fp31_s4_lease import FIELD, Rig
from vgw_fakes import wait_for, wait_until

pytestmark = pytest.mark.integration
ST = "4X1ABC"


@pytest.fixture
def client(sim_app):
    gw, app = sim_app(field={"station": ST})
    with TestClient(app) as c:
        c.gw = gw
        yield c


def tone(seconds=1.0) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 3))) for i in range(int(8000 * seconds))))
    return b.getvalue()


def send(c, text="hello"):
    r = c.post("/api/v1/messages", json={"station": ST, "text": text})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def message(c, mid):
    return c.gw.messages.get(mid)


def block(c, allowed=False):
    c.gw.stations.ensure(ST, simulated=True)
    c.gw.stations.update(ST, {"allow_tx": allowed})


def inhibit(c, on):
    assert c.post(f"/api/v1/radio/inhibit?on={'true' if on else 'false'}").status_code == 200


def test_a_station_blocked_while_a_text_waits_is_not_transmitted_to(client):
    inhibit(client, True)
    mid = send(client)
    block(client)
    inhibit(client, False)
    wait_until(lambda: message(client, mid)["state"] == "FAILED", what="the refusal")
    assert "station_blocked" in message(client, mid)["error"] and message(client, mid)["attempts"] == 0
    assert not client.gw.backend.world.stations[ST].heard


def test_voice_asks_for_the_same_consent(client):
    block(client)
    with pytest.raises(Exception) as e:
        client.gw.voice.create(ST, tone(), origin="web")
    assert getattr(e.value, "code", "") == "station_blocked"
    block(client, True)
    inhibit(client, True)
    vid = client.gw.voice.create(ST, tone(), origin="web")["id"]
    block(client)
    inhibit(client, False)
    wait_until(lambda: client.gw.voice.get(vid)["state"] == "FAILED", what="the refusal")
    assert "station_blocked" in client.gw.voice.get(vid)["error"]


def test_a_delayed_message_expires_and_is_not_sent_late(client):
    inhibit(client, True)
    mid = send(client)
    client.gw.db.execute("UPDATE messages SET expires_at=? WHERE id=?", (time.time() - 1, mid))
    inhibit(client, False)
    wait_until(lambda: message(client, mid)["state"] == "EXPIRED", what="expiry")
    assert not client.gw.backend.world.stations[ST].heard


def test_a_cancelled_waiting_message_stays_cancelled(client):
    inhibit(client, True)
    mid = send(client)
    assert client.post(f"/api/v1/messages/{mid}/cancel").status_code == 200
    inhibit(client, False)
    time.sleep(0.3)
    assert message(client, mid)["state"] == "CANCELLED" and not client.gw.backend.world.stations[ST].heard


def test_a_stale_position_is_said_to_be_stale(client):
    client.gw.set_location_switch("store_history", True, "test")
    assert client.post("/api/v1/sim", json={"action": "position", "station": ST}).status_code == 200
    old = client.gw.cfg.location.lost_after_s + 60
    client.gw.db.execute("UPDATE positions SET rx_time=rx_time-?, fix_time=fix_time-?", (old, old))
    field = client.get("/api/v1/operations").json()["radios"][1]
    assert field["position_status"] in ("stale", "lost") and field["position_age_s"] >= old - 5


async def test_usb_removed_with_a_text_waiting_says_so_and_recovers(make_cfg, tmp_path):
    async with Rig(make_cfg, tmp_path, "usb") as r:
        r.be.sim_action("unplug", True)
        await wait_for(lambda: not r.be.adapter.connected, timeout=10, what="cable gone")
        o = operations.snapshot(r.gw)
        assert o["tx_refusal"]["code"] == "radio_silent"
        assert o["link_mode"]["voice"] == "lost" and o["link_mode"]["data"] == "lost" and o["role"]["effective"] == "unknown"
        m = r.gw.messages.create(FIELD, "waiting for the cable", origin="web")
        await asyncio.sleep(0.5)
        assert r.gw.messages.get(m["id"])["state"] == "QUEUED" and r.gw.messages.get(m["id"])["attempts"] == 0
        r.be.sim_action("unplug", False)
        await wait_for(lambda: r.be.state == "connected", timeout=30, what="the cable back")
        # the arming did not survive the cable: nothing goes out until an administrator arms again
        await asyncio.sleep(0.5)
        assert r.gw.messages.get(m["id"])["state"] == "QUEUED" and not r.gw.gate.armed
