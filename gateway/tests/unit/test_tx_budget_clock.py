# SPDX-License-Identifier: MIT
"""K50: the hourly TX budget on a SIMULATED clock (no sleeping, no radio): exhaustion, the urgent reserve, renewal as the one-hour
window slides, delivery of a queued message after renewal, and expiry while the budget stays exhausted. The limit is the default
``max_tx_per_hour = 120`` (108 for normal traffic, the last 10 % kept for urgent messages); nothing here changes a safety rule."""
from __future__ import annotations

import pytest
from vgw_fakes import FakeRadio

from m17link_vgw.core import messages as M
from m17link_vgw.core.messages import MessageService
from m17link_vgw.core.stations import StationService
from m17link_vgw.events import EventBus
from m17link_vgw.radio.scheduler import RadioScheduler
from m17link_vgw.radio.txgate import TxGate
from m17link_vgw.storage import Database

T0 = 1_800_000_000.0


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


@pytest.fixture
async def rig(make_cfg, monkeypatch):
    clk = Clock()
    monkeypatch.setattr(M, "_now", clk)
    cfg = make_cfg("budget")
    assert cfg.radio.max_tx_per_hour == 120 and cfg.messaging.urgent_reserve == 0.1      # the defaults are unchanged
    db = Database(cfg.gateway.data_dir + "/gateway.sqlite3")
    be = FakeRadio(physical=False)
    gate = TxGate(False, cfg.radio.tx_enabled, cfg.radio.arm_timeout_s, cfg.radio.max_tx_per_hour, clock=clk)
    sched = RadioScheduler(be, gate, EventBus(), max_tx_seconds=cfg.radio.max_tx_seconds,
                           max_voice_seconds=cfg.radio.max_voice_tx_seconds, min_gap_s=0.0, channel_clear_timeout_s=0.2)
    sched.start()
    svc = MessageService(cfg, db, EventBus(), StationService(db, EventBus()), sched)
    for i in range(108):                                  # 108 transmissions, one per second
        gate.note_tx(0.1)
        clk.t += 1.0
    clk.t = T0 + 120.0                                    # 2 minutes after the first
    yield clk, gate, svc, db, be
    await sched.stop()
    db.close()


async def test_normal_traffic_waits_at_108_urgent_uses_the_reserve_and_nothing_passes_120(rig):
    clk, gate, svc, db, be = rig
    m = svc.create("4X1ABC", "normal", origin="web")
    await svc.process()
    assert svc.get(m["id"])["state"] == "QUEUED" and svc.wait_reason == "budget_reserved"
    u = svc.create("4X1ABC", "urgent", origin="web", priority="urgent")
    await svc.process()
    assert svc.get(u["id"])["state"] != "QUEUED"          # the reserve is for urgent messages
    assert gate.tx_last_hour() == 109
    for _ in range(11):
        gate.note_tx(0.1)
    assert gate.tx_last_hour() == 120 and gate.check().reason == "budget"          # at the hard limit nothing is allowed


async def test_budget_renews_as_the_window_slides_and_the_queued_message_is_then_sent(rig):
    clk, gate, svc, db, be = rig
    m = svc.create("4X1ABC", "waits", origin="web")
    await svc.process()
    assert svc.get(m["id"])["state"] == "QUEUED"
    clk.t = T0 + 3600.0 + 1.5                             # the first two transmissions are older than an hour: 106 left
    assert gate.tx_last_hour() == 106
    sent_before = len(be.sent) if hasattr(be, "sent") else None
    await svc.process()
    assert svc.get(m["id"])["state"] != "QUEUED" and svc.get(m["id"])["attempts"] == 1
    assert svc.wait_reason == ""
    if sent_before is not None:
        assert len(be.sent) == sent_before + 1


async def test_a_message_expires_while_the_budget_stays_exhausted_and_never_transmits(rig):
    clk, gate, svc, db, be = rig
    m = svc.create("4X1ABC", "too late", origin="web")
    await svc.process()
    assert svc.get(m["id"])["state"] == "QUEUED"
    clk.t = T0 + 120.0 + svc.cfg.messaging.ttl_s + 1.0     # past the message's time to live
    for _ in range(108):                                   # and the budget is full again at that moment (steady heavy traffic)
        gate.note_tx(0.1)
    assert gate.tx_last_hour() >= 108
    await svc.process()
    row = svc.get(m["id"])
    assert row["state"] == "EXPIRED" and row["attempts"] == 0
    assert "never transmitted" in svc._expiry_note(m["id"]) or "waiting" in (row.get("error") or "")
