# SPDX-License-Identifier: MIT
"""FP2.1: DM32 failure recovery and identity (SIMULATION: the SDK's virtual radio; no serial port, no RF, no real Telegram).

The rule under test: a message the radio may have transmitted is never sent again by itself (DELIVERY_UNKNOWN), and a
message the radio never got is never left behind in the SDK to leave later without the Gateway knowing."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient
from vgw_fakes import wait_for

from m17link.devlock import DeviceLock
from m17link_vgw import preflight
from m17link_vgw.api import create_app
from m17link_vgw.cli import status_line
from m17link_vgw.config import load
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend

FIELD = "4X1ABC"
PROFILE = Path(__file__).resolve().parents[2] / "deployment" / "raspberry-pi" / "profiles" / "oldsdr-dm32.toml"


def config(make_cfg, sub, **extra):
    return make_cfg(sub, radio={"backend": "dm32", "tx_enabled": True, "min_tx_gap_s": 0.1, "channel_clear_timeout_s": 3.0},
                    messaging={"ttl_s": 120, "retry_backoff_s": 1.0}, field={"station": FIELD},
                    security={"auth_required": False}, voice={"engine": "builtin"}, **extra)


class Rig:
    def __init__(self, cfg, **sim):
        self.cfg = cfg
        self.be = Dm32SimBackend(cfg, stations=(FIELD,), **sim)
        self.gw = Gateway(cfg, backend=self.be)
        self.frames: list[bytes] = []            # what reached the radio's KISS input
        self.lose_report = False
        self.unplug_after_write = False

    async def __aenter__(self):
        await self.gw.start()
        await wait_for(lambda: self.be.state == "connected", timeout=10, what="DM32 connected")
        self.gw.arm_tx("test")
        self.hook()
        return self

    async def __aexit__(self, *a):
        await self.gw.stop()

    def hook(self):
        m = self.be.adapter.m
        inner = m._transmit

        def transmit(msg, now):                  # noqa: ANN001
            client = m._client
            if not getattr(client, "_fp21", False):
                client._fp21 = True
                send = client.send_full_packet

                def send_full_packet(lsf, data):
                    self.frames.append(bytes(data))
                    if self.lose_report:
                        return None              # written to the cable; the radio's counters never move
                    send(lsf, data)
                    if self.unplug_after_write:
                        self.unplug_after_write = False
                        self.be.sim_action("unplug", True)
                client.send_full_packet = send_full_packet
            return inner(msg, now)
        m._transmit = transmit

    def send(self, text="hello field"):
        return self.gw.messages.create(FIELD, text, origin="web")["id"]

    def msg(self, mid):
        return self.gw.messages.get(mid)

    def heard(self):
        return [t["text"] for t in self.be.world.station(FIELD).log.received]


async def reaches(rig, mid, state, timeout=40):
    ok = {state, "ACKNOWLEDGED"} if state == "TRANSMITTED" else {state}      # the peer's receipt may win the race
    await wait_for(lambda: rig.msg(mid)["state"] in ok, timeout=timeout, what=state)


async def test_hebrew_both_ways(make_cfg):
    async with Rig(config(make_cfg, "heb")) as r:
        mid = r.send("שלום מהרכב 123")
        await reaches(r, mid, "TRANSMITTED")
        await wait_for(lambda: "שלום מהרכב 123" in r.heard(), timeout=10, what="heard")
        r.be.world.station(FIELD).send("GW1TST", "קיבלתי, בדרך")
        await wait_for(lambda: any(m["text"] == "קיבלתי, בדרך" for m in r.gw.messages.list(direction="in")),
                       timeout=20, what="inbound Hebrew")


async def test_a_transmission_the_radio_never_reports_is_unknown_and_not_repeated(make_cfg):
    async with Rig(config(make_cfg, "noreport")) as r:
        r.lose_report = True
        mid = r.send()
        await reaches(r, mid, "DELIVERY_UNKNOWN")
        await asyncio.sleep(2.0)                       # longer than the retry back-off
        assert len(r.frames) == 1 and r.msg(mid)["attempts"] == 1 and r.msg(mid)["state"] == "DELIVERY_UNKNOWN"


async def test_cable_pulled_during_a_transmission_is_unknown_and_not_repeated_after_reconnect(make_cfg):
    async with Rig(config(make_cfg, "midflight")) as r:
        r.unplug_after_write = True
        mid = r.send()
        await reaches(r, mid, "DELIVERY_UNKNOWN")
        assert r.be.state != "connected"               # the end of TX never paints a lost link as connected
        r.be.sim_action("unplug", False)
        await wait_for(lambda: r.be.state == "connected", timeout=20, what="reconnected")
        r.hook()
        await asyncio.sleep(2.0)
        assert len(r.frames) == 1 and r.msg(mid)["state"] == "DELIVERY_UNKNOWN"


async def test_a_message_still_in_the_sdk_when_the_cable_drops_is_withdrawn_then_sent_exactly_once(make_cfg):
    async with Rig(config(make_cfg, "queued")) as r:
        m = r.be.adapter.m
        real, m._transmit = m._transmit, lambda msg, now: None          # submitted, not yet written
        mid = r.send("only once")
        await wait_for(lambda: r.be._pending, timeout=10, what="handed to the SDK")
        r.be.sim_action("unplug", True)
        await wait_for(lambda: r.msg(mid)["state"] == "QUEUED", timeout=10, what="back in the gateway's queue")
        m._transmit = real
        assert r.frames == [] and not [x for x in m.messages if x.direction == "out"]   # nothing left in the SDK outbox
        r.be.sim_action("unplug", False)
        await wait_for(lambda: r.be.state == "connected", timeout=20, what="reconnected")
        r.hook()
        r.gw.arm_tx("test")
        await reaches(r, mid, "TRANSMITTED", timeout=60)
        await asyncio.sleep(1.0)
        assert len(r.frames) == 1 and r.heard().count("only once") == 1


async def test_the_wrong_handheld_on_the_cable_cannot_transmit(make_cfg):
    async with Rig(config(make_cfg, "wrong"), callsign=FIELD + "-1") as r:
        assert "TX is blocked" in r.be.identity_problem()
        ok, why = r.be.device_tx_ready()
        assert not ok and "TX is blocked" in why
        mid = r.send()
        await asyncio.sleep(2.0)
        assert r.frames == [] and r.msg(mid)["state"] == "QUEUED"


async def test_wire_ids_continue_after_a_gateway_restart(make_cfg):
    cfg = config(make_cfg, "wire")
    async with Rig(cfg) as r:
        mid = r.send("OK")
        await reaches(r, mid, "TRANSMITTED")
        used = r.be.adapter.next_wire
    assert used > 1
    async with Rig(cfg) as r:
        assert r.be.adapter.next_wire >= used


async def test_a_restart_never_sends_what_was_waiting(make_cfg):
    cfg = config(make_cfg, "restart")
    async with Rig(cfg) as r:
        r.gw.disarm_tx("test") if hasattr(r.gw, "disarm_tx") else r.gw.gate.disarm()
        mid = r.send("waiting")
    async with Rig(cfg) as r:
        await asyncio.sleep(2.0)
        assert r.msg(mid)["held"] and r.msg(mid)["state"] == "QUEUED" and r.frames == []


async def test_readiness_separates_web_link_data_and_tx(make_cfg):
    async with Rig(config(make_cfg, "ready")) as r:
        await wait_for(lambda: r.gw.readiness()["receive"]["ok"], timeout=15, what="KISS data")
        x = r.gw.readiness()
        assert x["ready"] and x["web"]["ok"] and x["radio"]["link_ok"] and x["receive"]["basis"] == "kiss"
        r.be.sim_action("unplug", True)
        await wait_for(lambda: not r.gw.readiness()["radio"]["link_ok"], timeout=20, what="link lost")
        x = r.gw.readiness()
        assert x["web"]["ok"] and not x["ready"] and not x["receive"]["ok"] and not x["tx"]["ready"]
        assert "web up" in status_line(r.gw) and "NO DATA" in status_line(r.gw)


async def test_an_answering_radio_is_not_a_station_heard(make_cfg):
    async with Rig(config(make_cfg, "heard")) as r:
        await wait_for(lambda: r.gw.readiness()["receive"]["ok"], timeout=15, what="KISS data")
        assert r.gw.readiness()["heard"] is None            # data on the cable, nobody on the air
        r.gw.stations.touch(FIELD, kind="text")
        x = r.gw.readiness()["heard"]
        assert x["station"] == FIELD and x["age_s"] < 5


async def test_readiness_is_authenticated_and_health_is_unchanged(make_cfg):
    cfg = config(make_cfg, "api")
    cfg.security.auth_required = True
    r = Rig(cfg)
    with TestClient(create_app(r.gw)) as c:
        assert c.get("/api/v1/readiness").status_code == 401
        assert set(c.get("/api/v1/health").json()) == {"ok", "version", "uptime_s"}


async def test_switching_between_dm32_and_rsp1b_keeps_the_data_and_sends_nothing_old(make_cfg, tmp_path):
    cfg = config(make_cfg, "switch")
    async with Rig(cfg) as r:
        sent = r.send("before the switch")
        await reaches(r, sent, "TRANSMITTED")
        r.gw.gate.disarm()
        waiting = r.send("still waiting")
    rx = make_cfg("switch", radio={"backend": "rsp1b", "tx_enabled": False,
                                   "rsp1b": {"rx_source": "synthetic"}}, field={"station": FIELD})
    assert rx.gateway.data_dir == cfg.gateway.data_dir
    g = Gateway(rx)
    await g.start()
    try:
        await asyncio.sleep(1.5)
        assert g.messages.get(sent)["text"] == "before the switch" and g.messages.get(waiting)["state"] == "QUEUED"
        assert g.stations.get(FIELD)
    finally:
        await g.stop()
    async with Rig(cfg) as r:
        await asyncio.sleep(2.0)
        assert r.msg(waiting)["held"] and r.frames == []


def test_preflight_is_read_only_and_names_what_is_missing(make_cfg, tmp_path):
    cfg = config(make_cfg, "pre")
    cfg.radio.tx_enabled = False
    cfg.radio.dm32.port = str(tmp_path / "no-such-port")
    res = {n: lv for lv, n, _ in preflight.run(cfg, is_active=lambda *_: False)}
    assert res["port"] == "FAIL" and res["tx"] == "PASS" and res["queued_after_restart"] == "PASS"
    cfg.radio.dm32.port = "/dev/null"                     # a character device that is safe to look at
    cfg.radio.dm32.lock_dir = str(tmp_path / "locks")
    held = DeviceLock(cfg.radio.dm32.lock_dir, "null", "another program").acquire()
    try:
        res = {n: (lv, d) for lv, n, d in preflight.run(cfg, is_active=lambda s, u: u == "m17link-rsp1b-rx.service")}
    finally:
        held.release()
    assert res["port_lock"][0] == "FAIL" and "another program" in res["port_lock"][1]
    assert res["other_gateway"][0] == "FAIL"
    assert preflight.report(preflight.run(cfg, is_active=lambda *_: False))[1] == 0


def test_the_dm32_profile_loads_and_is_fail_closed(tmp_path):
    cfg = load(str(PROFILE), {"gateway": {"data_dir": str(tmp_path)}})
    assert cfg.radio.backend == "dm32" and cfg.gateway.callsign == "SHAHARG1" and cfg.field.station == "SHAHAR-1"
    assert not (cfg.radio.tx_enabled or cfg.radio.dm32.voice_tx or cfg.messaging.reliable.allow_physical)
    assert cfg.messaging.hold_queued_after_restart and cfg.server.host == "127.0.0.1"
    assert ("FAIL", "port") in {(lv, n) for lv, n, _ in preflight.run(cfg, is_active=lambda *_: False)}
