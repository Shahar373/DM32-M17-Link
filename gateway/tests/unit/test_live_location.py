# SPDX-License-Identifier: MIT
"""Telegram native live location (m17link_vgw.telegram.live) against MockTransport, reconciled step by step.

Covers: off by default (no sendLocation); one sendLocation with live_period when enabled; edits only after
min_edit_interval_s and only for a new current fix; an out-of-order fix never edits; a lost position stops the live
message; "message can't be edited" expires the entry and the next fix starts a new message; "message is not
modified" is not an error; the Telegram message id is persisted (a new manager on the same database edits the same
message); after a network outage one reconcile makes at most one edit per station/chat (no burst); sharing switched
off stops the message; a station with allow_location false is never shared. Time passing is simulated by moving the
stored ``last_edit_at`` back, the fixes themselves use real time stamps.
"""
from __future__ import annotations

import time

import pytest
from vgw_fakes import location_rx_frame as pos

from m17link_vgw.core.gateway import Gateway
from m17link_vgw.telegram.live import LiveLocationManager
from m17link_vgw.telegram.transport import MockTransport

CHAT = 5001
SID = "4X1ABC"


def cfg_for(make_cfg, sub="g", sharing=True, **loc):
    return make_cfg(sub, telegram={"enabled": True, "mode": "mock", "allowed_users": [1001],
                                   "routes": [{"chat_id": CHAT, "station": SID}]},
                    location={"sharing_enabled": sharing, "min_edit_interval_s": 10, "store_history": True, **loc})


@pytest.fixture
def gw(make_cfg):
    g = Gateway(cfg_for(make_cfg), telegram_transport=MockTransport())
    yield g
    g.db.close()


def calls(g, method):
    return g.telegram.api.to(CHAT, method)


def age_last_edit(g, s: float = 30.0):
    g.db.execute("UPDATE live_locations SET last_edit_at=last_edit_at-?", (s,))


def entry(g):
    return g.db.one("SELECT * FROM live_locations WHERE station_id=? AND chat_id=?", (SID, CHAT))


async def test_disabled_by_default_no_send(make_cfg):
    g = Gateway(cfg_for(make_cfg, "off", sharing=False), telegram_transport=MockTransport())
    assert g.cfg.location.sharing_enabled is False
    g.location.ingest(pos(SID, 31.90, 35.00))
    await g.live.reconcile()
    assert g.telegram.api.sent == []
    assert g.live.entries() == []
    g.db.close()


async def test_default_config_has_sharing_off(make_cfg):
    assert make_cfg("d").location.sharing_enabled is False


async def test_start_then_edits_only_after_interval_and_new_fix(gw):
    gw.location.ingest(pos(SID, 31.900, 35.000, age=2))
    await gw.live.reconcile()
    s = calls(gw, "sendLocation")
    assert len(s) == 1 and s[0]["live_period"] == gw.cfg.location.live_period_s
    assert (s[0]["lat"], s[0]["lon"]) == (31.9, 35.0)
    e = entry(gw)
    assert e["state"] == "live" and e["message_id"] == s[0]["message_id"]
    await gw.live.reconcile()                                       # same fix: nothing
    gw.location.ingest(pos(SID, 31.901, 35.001, age=1))
    await gw.live.reconcile()                                       # new fix but within min_edit_interval_s
    assert calls(gw, "editMessageLiveLocation") == []
    age_last_edit(gw)
    await gw.live.reconcile()
    ed = calls(gw, "editMessageLiveLocation")
    assert len(ed) == 1 and (ed[0]["lat"], ed[0]["lon"]) == (31.901, 35.001)
    assert ed[0]["message_id"] == s[0]["message_id"]
    age_last_edit(gw)
    await gw.live.reconcile()                                       # interval passed, but no new fix
    assert len(calls(gw, "editMessageLiveLocation")) == 1
    assert len(calls(gw, "sendLocation")) == 1
    assert gw.live.counters["started"] == 1 and gw.live.counters["edits"] == 1


async def test_out_of_order_fix_never_edits(gw):
    gw.location.ingest(pos(SID, 31.900, 35.000, age=1))
    await gw.live.reconcile()
    gw.location.ingest(pos(SID, 31.950, 35.050, age=60))           # older than the current one, arrives late
    age_last_edit(gw)
    await gw.live.reconcile()
    assert calls(gw, "editMessageLiveLocation") == []
    assert gw.live.counters["edits"] == 0


async def test_stale_position_leaves_message(gw):
    gw.location.ingest(pos(SID, 31.900, 35.000, age=1))
    await gw.live.reconcile()
    gw.db.execute("UPDATE positions SET fix_time=fix_time-120")      # stale (90..180 s)
    age_last_edit(gw)
    await gw.live.reconcile()
    assert calls(gw, "stopMessageLiveLocation") == [] and calls(gw, "editMessageLiveLocation") == []
    assert entry(gw)["state"] == "live"


async def test_lost_position_stops_live_message(gw):
    gw.location.ingest(pos(SID, 31.900, 35.000, age=1))
    await gw.live.reconcile()
    mid = entry(gw)["message_id"]
    gw.db.execute("UPDATE positions SET fix_time=fix_time-500, rx_time=rx_time-500")   # older than lost_after_s
    await gw.live.reconcile()
    st = calls(gw, "stopMessageLiveLocation")
    assert len(st) == 1 and st[0]["message_id"] == mid
    e = entry(gw)
    assert e["state"] == "stopped" and e["error"] == "position lost"
    await gw.live.reconcile()
    assert len(calls(gw, "stopMessageLiveLocation")) == 1          # once
    gw.location.ingest(pos(SID, 31.910, 35.010, age=1))            # heard again: a new live message
    await gw.live.reconcile()
    s = calls(gw, "sendLocation")
    assert len(s) == 2 and s[1]["message_id"] != mid


async def test_cant_be_edited_expires_and_restarts(gw):
    gw.location.ingest(pos(SID, 31.900, 35.000, age=1))
    await gw.live.reconcile()
    first = entry(gw)["message_id"]
    gw.telegram.api.live[(CHAT, first)]["stopped"] = True          # the user stopped it in Telegram
    gw.location.ingest(pos(SID, 31.901, 35.001, age=0.5))
    age_last_edit(gw)
    await gw.live.reconcile()
    e = entry(gw)
    assert e["state"] == "expired" and "can't be edited" in e["error"]
    assert gw.live.counters["expired"] == 1
    gw.location.ingest(pos(SID, 31.902, 35.002, age=0.1))
    await gw.live.reconcile()
    s = calls(gw, "sendLocation")
    assert len(s) == 2 and s[1]["message_id"] != first
    assert entry(gw)["state"] == "live" and entry(gw)["message_id"] == s[1]["message_id"]


async def test_live_period_over_starts_new_message(gw):
    gw.location.ingest(pos(SID, 31.900, 35.000, age=1))
    await gw.live.reconcile()
    gw.db.execute("UPDATE live_locations SET expires_at=?", (time.time() - 1,))
    gw.location.ingest(pos(SID, 31.901, 35.001, age=0.5))
    await gw.live.reconcile()
    assert len(calls(gw, "sendLocation")) == 2
    assert gw.live.counters["expired"] == 1


async def test_not_modified_is_not_an_error(gw):
    gw.location.ingest(pos(SID, 31.900, 35.000, age=1))
    await gw.live.reconcile()
    mid = entry(gw)["message_id"]
    gw.telegram.api.live[(CHAT, mid)].update(lat=31.901, lon=35.001)   # Telegram already shows these coordinates
    gw.location.ingest(pos(SID, 31.901, 35.001, age=0.5))
    age_last_edit(gw)
    before = entry(gw)["last_edit_at"]
    await gw.live.reconcile()
    e = entry(gw)
    assert gw.live.counters["not_modified"] == 1 and gw.live.counters["errors"] == 0
    assert e["state"] == "live" and e["last_edit_at"] > before
    assert len(calls(gw, "sendLocation")) == 1


async def test_message_id_persisted_across_restart(gw):
    gw.location.ingest(pos(SID, 31.900, 35.000, age=1))
    await gw.live.reconcile()
    mid = entry(gw)["message_id"]
    # a new manager (as after a restart) on the same database and Telegram
    m2 = LiveLocationManager(gw.cfg, gw.db, gw.bus, gw.telegram, gw.location, gw.stations)
    gw.location.ingest(pos(SID, 31.905, 35.005, age=0.5))
    age_last_edit(gw)
    await m2.reconcile()
    assert len(calls(gw, "sendLocation")) == 1                       # no new message
    ed = calls(gw, "editMessageLiveLocation")
    assert len(ed) == 1 and ed[0]["message_id"] == mid


async def test_network_outage_no_burst_afterwards(gw):
    gw.location.ingest(pos(SID, 31.900, 35.000, age=10))
    await gw.live.reconcile()
    api = gw.telegram.api
    api.online = False
    for i in range(1, 6):
        gw.location.ingest(pos(SID, 31.900 + i * 0.001, 35.0, age=10 - i))
        age_last_edit(gw)
        await gw.live.reconcile()
    assert gw.live.counters["errors"] >= 1
    api.online = True
    age_last_edit(gw)
    await gw.live.reconcile()
    await gw.live.reconcile()
    ed = calls(gw, "editMessageLiveLocation")
    assert len(ed) == 1                                             # one edit, to the latest fix only
    assert (ed[0]["lat"], ed[0]["lon"]) == (31.905, 35.0)


async def test_sharing_turned_off_stops(gw):
    gw.location.ingest(pos(SID, 31.900, 35.000, age=1))
    await gw.live.reconcile()
    gw.live.set_enabled(False)
    await gw.live.reconcile()
    assert len(calls(gw, "stopMessageLiveLocation")) == 1
    assert entry(gw)["state"] == "stopped"
    gw.location.ingest(pos(SID, 31.901, 35.001, age=0.5))
    await gw.live.reconcile()
    assert len(calls(gw, "sendLocation")) == 1


async def test_station_allow_location_false(gw):
    gw.stations.ensure(SID)
    gw.stations.update(SID, {"allow_location": False})
    gw.location.ingest(pos(SID, 31.900, 35.000, age=1))
    await gw.live.reconcile()
    assert gw.telegram.api.sent == []


async def test_no_internet_no_calls(gw):
    class Net:
        internet_ok = False
    gw.network = Net()
    gw.location.ingest(pos(SID, 31.900, 35.000, age=1))
    await gw.live.reconcile()
    assert gw.telegram.api.calls == 0
