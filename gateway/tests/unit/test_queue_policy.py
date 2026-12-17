# SPDX-License-Identifier: MIT
"""Queue policy and TX budgets (HOST): what a congested gateway does.

Covers: the airtime budget (seconds on air per hour) next to the transmission count; the urgent reserve (normal
traffic stops at 1 - reserve of either budget, urgent goes on to the full budget); urgent before normal, then oldest
first; earlier transmissions loaded with ``load_history`` count but never arm; the queue limit refuses new messages
and never drops queued ones; held messages still expire; queue statistics; voice state transitions are validated.
"""
from __future__ import annotations

import time

import pytest
from vgw_fakes import FakeRadio

from m17link_vgw.core import voice as V
from m17link_vgw.core.messages import MessageError, MessageService
from m17link_vgw.core.stations import StationService
from m17link_vgw.core.voice import VoiceService
from m17link_vgw.events import EventBus
from m17link_vgw.radio.scheduler import RadioScheduler
from m17link_vgw.radio.txgate import TxGate
from m17link_vgw.storage import Database


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


# ---- the gate ---------------------------------------------------------------------------------------------------
def test_airtime_budget_refuses_after_the_limit():
    c = Clock()
    g = TxGate(False, False, 600, 100, clock=c, max_airtime_s_per_hour=60.0)
    g.note_tx(31.0)
    assert g.check().allowed
    g.note_tx(30.0)
    d = g.check()
    assert not d.allowed and d.reason == "airtime_budget"
    c.t += 3601                                    # an hour later both are free again
    assert g.check().allowed and g.airtime_last_hour() == 0


def test_count_budget_still_applies():
    g = TxGate(False, False, 600, 2, max_airtime_s_per_hour=3600)
    g.note_tx(0.3)
    g.note_tx(0.3)
    assert g.check().reason == "budget"


def test_headroom_keeps_the_reserve_for_urgent():
    g = TxGate(False, False, 600, 10, max_airtime_s_per_hour=100.0)
    for _ in range(8):
        g.note_tx(0.5)
    assert g.headroom(0.1)[0]                      # 8 < 9
    g.note_tx(0.5)
    ok, why = g.headroom(0.1)
    assert not ok and "urgent" in why               # 9 of 10: normal stops
    assert g.check().allowed                        # the gate itself still allows the 10th (for urgent)
    assert g.headroom(0.0)[0]                       # no reserve configured: never limits


def test_headroom_on_airtime():
    g = TxGate(False, False, 600, 1000, max_airtime_s_per_hour=100.0)
    g.note_tx(91.0)
    assert not g.headroom(0.1)[0] and g.check().allowed


def test_loaded_history_counts_but_never_arms():
    c = Clock()
    g = TxGate(True, True, 600, 3, clock=c, max_airtime_s_per_hour=3600)
    n = g.load_history([(10.0, 1.0), (100.0, 1.0), (3000.0, 1.0), (4000.0, 1.0)])   # the last is > 1 h ago
    assert n == 3 and g.tx_last_hour() == 3
    assert not g.armed
    d = g.check()
    assert d.reason == "budget"                     # checked before arming: the budget is full
    c.t += 601                                      # the entry from 3000 s ago leaves the window
    assert g.tx_last_hour() == 2


# ---- messages --------------------------------------------------------------------------------------------------
class H:
    def __init__(self, cfg, *, max_tx=120, airtime=3600.0):
        self.cfg = cfg
        self.db = Database(cfg.gateway.data_dir + "/gateway.sqlite3")
        self.bus = EventBus()
        self.be = FakeRadio(physical=False)
        self.gate = TxGate(False, False, 600, max_tx, max_airtime_s_per_hour=airtime)
        self.sched = RadioScheduler(self.be, self.gate, self.bus, max_tx_seconds=10.5, max_voice_seconds=31,
                                    min_gap_s=0.1, channel_clear_timeout_s=0.2)
        self.stations = StationService(self.db, self.bus)
        self.svc = MessageService(cfg, self.db, self.bus, self.stations, self.sched)

    def state(self, mid):
        return self.svc.get(mid)["state"]


@pytest.fixture
async def h(make_cfg):
    hh = H(make_cfg(messaging={"urgent_reserve": 0.2}), max_tx=5)
    hh.sched.start()
    yield hh
    await hh.sched.stop()
    hh.db.close()


async def test_urgent_goes_first_and_uses_the_reserve(h):
    normal = [h.svc.create("4X1ABC", f"normal {i}", origin="web")["id"] for i in range(6)]
    urgent = h.svc.create("4X1ABC", "צריך עזרה", origin="web", priority="urgent")["id"]
    await h.svc.process()                           # sends up to 5 per pass
    # urgent first, then normal until 4 of 5 (1 - 0.2) are used
    assert h.state(urgent) == "TRANSMITTED"
    sent = [m for m in normal if h.state(m) == "TRANSMITTED"]
    assert sent == normal[:3]
    assert h.svc.get(normal[3])["error"] == "waiting: budget_reserved"
    assert h.svc.get(normal[3])["attempts"] == 0
    # the reserved 5th transmission is still there for another urgent message
    u2 = h.svc.create("4X1ABC", "urgent 2", origin="web", priority="urgent")["id"]
    await h.svc.process()
    assert h.state(u2) == "TRANSMITTED"
    assert h.gate.check().reason == "budget"


def test_bad_priority_refused(h):
    with pytest.raises(MessageError) as e:
        h.svc.create("4X1ABC", "x", origin="web", priority="flash")
    assert e.value.code == "bad_priority"


async def test_queue_limit_refuses_new_and_keeps_old(make_cfg):
    hh = H(make_cfg(messaging={"queue_limit": 3}), max_tx=1)
    ids = [hh.svc.create("4X1ABC", f"m{i}", origin="web")["id"] for i in range(3)]
    with pytest.raises(MessageError) as e:
        hh.svc.create("4X1ABC", "one too many", origin="web")
    assert e.value.code == "queue_full" and e.value.status == 429
    assert [hh.state(i) for i in ids] == ["QUEUED"] * 3
    hh.db.close()


async def test_held_messages_expire_too(make_cfg):
    hh = H(make_cfg())
    mid = hh.svc.create("4X1ABC", "before the reboot", origin="web")["id"]
    hh.svc.recover()                                 # as after a restart: held
    assert hh.svc.get(mid)["held"]
    hh.db.execute("UPDATE messages SET expires_at=?", (time.time() - 1,))
    await hh.svc.process()
    assert hh.state(mid) == "EXPIRED"
    hh.db.close()


def test_queue_stats(make_cfg):
    hh = H(make_cfg())
    hh.svc.create("4X1ABC", "a", origin="web")
    hh.svc.create("4X1ABC", "b", origin="web", priority="urgent")
    hh.db.execute("UPDATE messages SET created_at=created_at-120")
    q = hh.svc.queue_stats()
    assert q["depth"] == 2 and q["urgent"] == 1 and q["limit"] == 200 and q["oldest_wait_s"] >= 119
    hh.db.close()


# ---- voice transitions -----------------------------------------------------------------------------------------
def test_voice_refuses_an_illegal_transition(make_cfg):
    cfg = make_cfg()
    db = Database(cfg.gateway.data_dir + "/gateway.sqlite3")
    bus = EventBus()
    gate = TxGate(False, False, 600, 100)
    sched = RadioScheduler(FakeRadio(physical=False), gate, bus, max_tx_seconds=10.5, max_voice_seconds=31,
                           min_gap_s=0.1, channel_clear_timeout_s=0.2)
    vs = VoiceService(cfg, db, bus, StationService(db, bus), sched)
    now = time.time()
    db.insert("voice", {"id": "v1", "direction": "out", "station_id": "4X1ABC", "origin": "web", "state": V.TRANSMITTED,
                        "created_at": now, "updated_at": now, "expires_at": now + 60, "duration_s": 1.0,
                        "codec_mode": 3200, "frames": 50, "peaks": "[]", "simulated": 1})
    with pytest.raises(MessageError) as e:
        vs._set("v1", V.QUEUED, "")
    assert e.value.code == "bad_transition"
    with pytest.raises(MessageError):
        vs.retry("v1")                                # TRANSMITTED is final: retry is refused as a conflict
    db.close()
