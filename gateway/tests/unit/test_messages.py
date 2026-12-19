# SPDX-License-Identifier: MIT
"""Text messages (m17link_vgw.core.messages): validation, idempotency, de-duplication and the evidence-based state
machine, driven step by step (``process()`` is called by the test, the pump task is not running).

Covers: validation codes; idempotency key; inbound duplicates (window and VD id); TRANSMITTED carries the backend's
evidence and is never "delivered"; a gate refusal keeps the message QUEUED without using an attempt (both at the
pre-check and at key-up); bounded retries with back-off end FAILED; TTL -> EXPIRED; cancel / retry / confirm-sent;
recover() after a restart; release of held messages; ACK only from the addressed station; illegal transitions raise.
"""
from __future__ import annotations

import time

import pytest
from vgw_fakes import FakeRadio, text_rx_frame

from m17link_vgw.core import messages as M
from m17link_vgw.core.messages import MessageError, MessageService
from m17link_vgw.core.stations import StationService
from m17link_vgw.events import EventBus
from m17link_vgw.radio.scheduler import RadioScheduler
from m17link_vgw.radio.txgate import TxGate
from m17link_vgw.storage import Database


class Harness:
    def __init__(self, cfg, backend: FakeRadio):
        self.cfg, self.be = cfg, backend
        self.db = Database(cfg.gateway.data_dir + "/gateway.sqlite3")
        self.bus = EventBus()
        self.gate = TxGate(backend.physical, cfg.radio.tx_enabled, cfg.radio.arm_timeout_s, cfg.radio.max_tx_per_hour)
        self.sched = RadioScheduler(backend, self.gate, self.bus, max_tx_seconds=cfg.radio.max_tx_seconds,
                                    max_voice_seconds=cfg.radio.max_voice_tx_seconds, min_gap_s=0.1,
                                    channel_clear_timeout_s=0.2)
        self.stations = StationService(self.db, self.bus)
        self.svc = MessageService(cfg, self.db, self.bus, self.stations, self.sched)
        self.states: list[tuple[str, str]] = []
        self.bus.listen(lambda ev: self.states.append((ev.data["id"], ev.data["state"]))
                        if ev.type == "message.state" and "state" in ev.data else None)

    def seq(self, mid: str) -> list[str]:
        return [s for i, s in self.states if i == mid]

    def unblock_backoff(self) -> None:
        self.db.execute("UPDATE messages SET next_attempt_at=NULL")

    async def close(self):
        await self.sched.stop()
        self.db.close()


@pytest.fixture
async def h(make_cfg):
    hh = Harness(make_cfg(), FakeRadio(physical=False))
    hh.sched.start()
    yield hh
    await hh.close()


@pytest.fixture
async def hp(make_cfg):
    """A physical radio with tx_enabled = true, not armed."""
    hh = Harness(make_cfg("phys", radio={"tx_enabled": True}), FakeRadio(physical=True))
    hh.sched.start()
    yield hh
    await hh.close()


# ---- validation --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("station,text,code", [
    ("4X1ABC", "", "empty"),
    ("4X1ABC", "   \n ", "empty"),
    ("4X1ABC", "א" * 401, "too_long"),                 # 802 bytes > 800
    ("not a call", "hi", "bad_callsign"),
    ("TOOLONGCALLSIGN", "hi", "bad_callsign"),
    ("4X1ABC", "a\x00b", "invalid_text"),
    ("4X1ABC", "bell\x07", "invalid_text"),
])
async def test_validation_codes(h, station, text, code):
    with pytest.raises(MessageError) as ei:
        h.svc.create(station, text, origin="web")
    assert ei.value.code == code
    assert ei.value.status == 422
    assert h.db.scalar("SELECT COUNT(*) FROM messages") == 0


async def test_limit_is_bytes_not_characters(h):
    m = h.svc.create("4x1abc", "א" * 400, origin="web")      # 800 bytes exactly
    assert m["state"] == "QUEUED" and m["station_id"] == "4X1ABC"
    assert h.svc.create("@ALL", "to everyone", origin="web")["station_id"] == "@ALL"


async def test_station_blocked(h):
    h.stations.ensure("4X1ABC")
    h.stations.update("4X1ABC", {"allow_tx": False})
    with pytest.raises(MessageError) as ei:
        h.svc.create("4X1ABC", "hi", origin="web")
    assert ei.value.code == "station_blocked"


async def test_queue_limit(make_cfg):
    hh = Harness(make_cfg("ql", messaging={"queue_limit": 2}), FakeRadio())
    hh.svc.create("4X1ABC", "1", origin="web")
    hh.svc.create("4X1ABC", "2", origin="web")
    with pytest.raises(MessageError) as ei:
        hh.svc.create("4X1ABC", "3", origin="web")
    assert ei.value.code == "queue_full" and ei.value.status == 429
    await hh.close()


async def test_idempotency_key_returns_same_message(h):
    a = h.svc.create("4X1ABC", "once", origin="telegram", idempotency_key="tg:42")
    b = h.svc.create("4X1ABC", "once", origin="telegram", idempotency_key="tg:42")
    assert a["id"] == b["id"]
    assert h.db.scalar("SELECT COUNT(*) FROM messages") == 1
    c = h.svc.create("4X1ABC", "once", origin="telegram", idempotency_key="tg:43")
    assert c["id"] != a["id"]


# ---- inbound --------------------------------------------------------------------------------------------------------
async def test_inbound_dedup_within_window(h):
    t = time.time()
    m1 = h.svc.inbound(text_rx_frame("4X5DEF", "שלום", rx_time=t))
    assert m1["state"] == "RECEIVED" and m1["direction"] == "in" and m1["origin"] == "radio"
    assert h.svc.inbound(text_rx_frame("4X5DEF", "שלום", rx_time=t + 2)) is None
    assert h.svc.counters["duplicates"] == 1
    # another station, or another text, is not a duplicate
    assert h.svc.inbound(text_rx_frame("4X1ABC", "שלום", rx_time=t + 3)) is not None
    assert h.svc.inbound(text_rx_frame("4X5DEF", "שלום!", rx_time=t + 3)) is not None
    # outside the window it is a new message (the same words said again later)
    w = h.cfg.messaging.dedup_window_s
    assert h.svc.inbound(text_rx_frame("4X5DEF", "שלום", rx_time=t + 2 * w + 5)) is not None
    assert h.svc.counters["received"] == 4
    st = h.stations.get("4X5DEF")
    assert st["last_message_at"] is not None


async def test_inbound_dedup_across_bucket_boundary(h):
    w = h.cfg.messaging.dedup_window_s
    edge = (int(time.time() // w) + 1) * w
    assert h.svc.inbound(text_rx_frame("4X5DEF", "edge", rx_time=edge - 1)) is not None
    assert h.svc.inbound(text_rx_frame("4X5DEF", "edge", rx_time=edge + 1)) is None


async def test_inbound_vd_id_dedup(h):
    t = time.time()
    assert h.svc.inbound(text_rx_frame("4X5DEF", "first copy", rx_time=t, vd_id=77)) is not None
    assert h.svc.inbound(text_rx_frame("4X5DEF", "first copy", rx_time=t + 900, vd_id=77)) is None
    assert h.svc.inbound(text_rx_frame("4X5DEF", "first copy", rx_time=t + 1, vd_id=78)) is not None
    assert h.svc.counters["duplicates"] == 1


async def test_inbound_hooks_called_once(h):
    seen = []
    h.svc.inbound_hooks.append(seen.append)
    f = text_rx_frame("4X5DEF", "hook")
    h.svc.inbound(f)
    h.svc.inbound(f)
    assert len(seen) == 1 and seen[0]["text"] == "hook"


# ---- outbound state machine ------------------------------------------------------------------------------------------
async def test_transmitted_carries_evidence_never_delivered(h):
    m = h.svc.create("4X1ABC", "שלום עולם", origin="web")
    await h.svc.process()
    m = h.svc.get(m["id"])
    assert m["state"] == "TRANSMITTED"
    assert m["evidence"]["transmitted"] == "iq_sent"             # what the backend reported
    assert m["evidence"]["airtime_s"] > 0 and m["evidence"]["tx_ended"] >= m["evidence"]["tx_started"]
    assert "delivered" not in {k.lower() for k in m["evidence"]}
    assert "DELIVERED" not in M.STATES
    assert h.seq(m["id"]) == ["QUEUED", "TRANSMITTING", "TRANSMITTED"]
    assert h.be.refs == [m["id"]]
    assert h.be.transmissions[0]["text"] == "שלום עולם"
    assert h.be.transmissions[0]["frame"].src == "GW1TST"
    hist = [r["state"] for r in h.svc.history(m["id"])]
    assert hist == ["CREATED", "QUEUED", "TRANSMITTING", "TRANSMITTED"]


async def test_gate_refusal_keeps_queued_without_attempt(hp):
    m = hp.svc.create("4X1ABC", "wait for arming", origin="web")
    for _ in range(3):
        await hp.svc.process()
    m = hp.svc.get(m["id"])
    assert m["state"] == "QUEUED" and m["attempts"] == 0
    assert m["error"] == "waiting: not_armed"
    assert hp.be.transmissions == []
    hp.gate.arm("op")
    await hp.svc.process()
    m = hp.svc.get(m["id"])
    assert m["state"] == "TRANSMITTED" and m["attempts"] == 1


async def test_gate_closing_at_key_up_is_not_an_attempt(hp):
    hp.gate.arm("op")
    calls = {"n": 0}

    def ready():
        calls["n"] += 1
        return (True, "") if calls["n"] == 1 else (False, "radio operator said no")

    hp.be.ready_fn = ready                     # open at the pump's pre-check, closed at the scheduler's key-up check
    m = hp.svc.create("4X1ABC", "x", origin="web")
    await hp.svc.process()
    m = hp.svc.get(m["id"])
    assert m["state"] == "QUEUED"
    assert m["attempts"] == 0
    assert m["error"] == "waiting: device_not_ready"
    assert hp.be.transmissions == []
    assert hp.seq(m["id"]) == ["QUEUED", "TRANSMITTING", "QUEUED"]


async def test_bounded_retries_end_failed(h):
    h.be.result_ok = False
    m = h.svc.create("4X1ABC", "doomed", origin="web")
    t0 = time.time()
    await h.svc.process()
    r = h.svc.get(m["id"])
    assert r["state"] == "QUEUED" and r["attempts"] == 1 and r["error"] == "fake radio failure"
    assert r["next_attempt_at"] >= t0 + h.cfg.messaging.retry_backoff_s - 1
    await h.svc.process()                                       # back-off: nothing happens yet
    assert len(h.be.transmissions) == 1
    h.unblock_backoff()
    await h.svc.process()
    r = h.svc.get(m["id"])
    assert r["attempts"] == 2
    assert r["next_attempt_at"] >= time.time() + 2 * h.cfg.messaging.retry_backoff_s - 2   # doubled
    h.unblock_backoff()
    await h.svc.process()
    r = h.svc.get(m["id"])
    assert r["state"] == "FAILED" and r["attempts"] == 3 == h.cfg.messaging.max_attempts
    h.unblock_backoff()
    for _ in range(3):
        await h.svc.process()
    assert len(h.be.transmissions) == 3                          # never more than max_attempts


async def test_ttl_expires_queued(hp):
    m = hp.svc.create("4X1ABC", "too late", origin="web")
    hp.db.execute("UPDATE messages SET expires_at=? WHERE id=?", (time.time() - 1, m["id"]))
    hp.gate.arm("op")
    await hp.svc.process()
    assert hp.svc.get(m["id"])["state"] == "EXPIRED"
    assert hp.be.transmissions == []


async def test_cancel_and_retry(h):
    m = h.svc.create("4X1ABC", "cancel me", origin="web")
    c = h.svc.cancel(m["id"], "op")
    assert c["state"] == "CANCELLED"
    await h.svc.process()
    assert h.be.transmissions == []
    with pytest.raises(MessageError) as ei:
        h.svc.cancel(m["id"])
    assert ei.value.code == "conflict" and ei.value.status == 409
    r = h.svc.retry(m["id"], "op")
    assert r["state"] == "QUEUED" and r["attempts"] == 0
    with pytest.raises(MessageError):
        h.svc.retry(m["id"])                                    # QUEUED is not retryable
    await h.svc.process()
    assert h.svc.get(m["id"])["state"] == "TRANSMITTED"
    with pytest.raises(MessageError):
        h.svc.cancel(m["id"])                                   # cannot cancel what went out
    with pytest.raises(MessageError) as nf:
        h.svc.cancel("nope")
    assert nf.value.status == 404


async def test_inbound_cannot_be_retried(h):
    m = h.svc.inbound(text_rx_frame("4X5DEF", "in"))
    with pytest.raises(MessageError):
        h.svc.retry(m["id"])


async def test_confirm_sent_only_from_delivery_unknown(h):
    m = h.svc.create("4X1ABC", "maybe", origin="web")
    with pytest.raises(MessageError) as ei:
        h.svc.confirm_sent(m["id"], "op")
    assert ei.value.code == "conflict"
    h.db.execute("UPDATE messages SET state='TRANSMITTING' WHERE id=?", (m["id"],))
    h.svc.recover()
    assert h.svc.get(m["id"])["state"] == "DELIVERY_UNKNOWN"
    c = h.svc.confirm_sent(m["id"], "op")
    assert c["state"] == "TRANSMITTED"
    assert c["evidence"]["transmitted"] == "operator_confirmed"
    assert h.be.transmissions == []


async def test_recover_after_restart(h):
    q = h.svc.create("4X1ABC", "queued before restart", origin="web")
    t = h.svc.create("4X1ABC", "on air at restart", origin="web")
    h.db.execute("UPDATE messages SET state='TRANSMITTING' WHERE id=?", (t["id"],))
    r = h.svc.recover()
    assert r == {"delivery_unknown": 1, "held": 1}
    tq, tt = h.svc.get(q["id"]), h.svc.get(t["id"])
    assert tq["state"] == "QUEUED" and tq["held"] is True
    assert tt["state"] == "DELIVERY_UNKNOWN" and tt["evidence"]["delivery_unknown"] == "restart"
    for _ in range(2):
        await h.svc.process()
    assert h.be.transmissions == []                               # nothing goes out on its own
    assert h.svc.held_count() == 1
    assert h.svc.release(by="op") == 1
    await h.svc.process()
    assert h.svc.get(q["id"])["state"] == "TRANSMITTED"
    assert h.svc.get(t["id"])["state"] == "DELIVERY_UNKNOWN"     # never re-sent automatically
    assert h.be.refs == [q["id"]]


async def test_recover_without_hold(make_cfg):
    hh = Harness(make_cfg("nohold", messaging={"hold_queued_after_restart": False}), FakeRadio())
    m = hh.svc.create("4X1ABC", "x", origin="web")
    assert hh.svc.recover()["held"] == 0
    assert hh.svc.get(m["id"])["held"] is False
    await hh.close()


async def test_release_single(h):
    a = h.svc.create("4X1ABC", "a", origin="web")
    b = h.svc.create("4X1ABC", "b", origin="web")
    h.svc.recover()
    assert h.svc.release(a["id"]) == 1
    assert h.svc.release(a["id"]) == 0
    await h.svc.process()
    assert h.be.refs == [a["id"]]
    assert h.svc.get(b["id"])["held"] is True


async def test_ack_only_from_addressed_station(h):
    m = h.svc.create("4X1ABC", "ack me", origin="web")
    assert h.svc.acknowledged("4X1ABC", m["id"]) is False         # still QUEUED: nothing to acknowledge
    await h.svc.process()
    assert h.svc.acknowledged("4X5DEF", m["id"]) is False         # someone else
    assert h.svc.get(m["id"])["state"] == "TRANSMITTED"
    assert h.svc.acknowledged("4x1abc", m["id"]) is True
    r = h.svc.get(m["id"])
    assert r["state"] == "ACKNOWLEDGED" and r["evidence"]["ack_from"] == "4X1ABC"
    assert r["evidence"]["transmitted"] == "iq_sent"
    assert h.svc.acknowledged("4X1ABC", "unknown-id") is False


async def test_illegal_transitions_raise(h):
    m = h.svc.create("4X1ABC", "x", origin="web")
    with pytest.raises(MessageError) as ei:
        h.svc._set(m["id"], "ACKNOWLEDGED")
    assert ei.value.code == "bad_transition"
    with pytest.raises(MessageError):
        h.svc._set(m["id"], "TRANSMITTED")
    i = h.svc.inbound(text_rx_frame("4X5DEF", "in"))
    for s in ("QUEUED", "TRANSMITTED", "CANCELLED"):
        with pytest.raises(MessageError):
            h.svc._set(i["id"], s)
    await h.svc.process()
    h.svc.acknowledged("4X1ABC", m["id"])
    with pytest.raises(MessageError):
        h.svc._set(m["id"], "QUEUED")                             # ACKNOWLEDGED is final
    assert M.TRANSITIONS["ACKNOWLEDGED"] == set() and M.TRANSITIONS["RECEIVED"] == set()


async def test_outcome_hooks_on_final_states(h):
    seen = []
    h.svc.outcome_hooks.append(lambda m: seen.append(m["state"]))
    h.svc.create("4X1ABC", "x", origin="web")
    await h.svc.process()
    assert seen == ["TRANSMITTED"]


async def test_list_search_and_conversations(h):
    h.svc.create("4X1ABC", "נפגשים בצומת", origin="web")
    h.svc.inbound(text_rx_frame("4X5DEF", "100% sure_thing"))
    assert [m["text"] for m in h.svc.list(q="בצומת")] == ["נפגשים בצומת"]
    assert [m["text"] for m in h.svc.list(q="%")] == ["100% sure_thing"]          # LIKE wildcards escaped
    assert len(h.svc.list(q="_")) == 1
    assert len(h.svc.list(direction="in")) == 1
    assert len(h.svc.list(station="4x1abc")) == 1
    conv = {c["station_id"]: c for c in h.svc.conversations()}
    assert set(conv) == {"4X1ABC", "4X5DEF"}
    assert conv["4X5DEF"]["last"]["text"] == "100% sure_thing"
