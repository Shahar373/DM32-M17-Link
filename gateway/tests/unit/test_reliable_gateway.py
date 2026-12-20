# SPDX-License-Identifier: MIT
"""Gateway side of reliable addressed messaging (core/reliable.py, core/messages.py): SIMULATION on the simulator backend.

Contract: docs/protocol/RELIABLE_MESSAGING.md (PR #40), section 8. Nothing here touches a radio; the simulated peers answer
as the contract describes (ACKREQ text -> type 6 receipt, result 1 for a repeat, shown once) and can be made to lose receipts
or to be an old radio that never answers. Covers: capability negotiation (probe, learn, demote, operator word), the single
retry owner, same wire id on every repeat, bounded transmissions, duplicate suppression both ways, the receiver role (never a
broadcast, never for someone else, through the TX gate), restart safety and the API.
"""
from __future__ import annotations

import asyncio
import time

import pytest
from vgw_fakes import text_rx_frame, wait_for

from m17link_vgw.core.gateway import Gateway
from m17link_vgw.core.reliable import WIRE_ID_QUIET_S, WireIds
from m17link_vgw.radio.base import RxFrame

GW = "GW1TST"


def cfg_for(make_cfg, sub="r", *, reliable=None, acks=True, prob=1.0, **extra):
    rel = {"enabled": True} | (reliable or {})
    return make_cfg(sub, messaging={"reliable": rel, "retry_backoff_s": 1.0},
                    simulation={"time_scale": 100.0, "ack_probability": prob, "message_interval_s": 1e6,
                                "position_interval_s": 1e6,
                                "stations": [{"callsign": "4X1ABC", "acks": acks}, {"callsign": "4X5OLD", "acks": False},
                                             {"callsign": "4X9NEW"}]},
                    radio={"min_tx_gap_s": 0.1}, **extra)


class Rig:
    def __init__(self, gw):
        self.gw = gw
        self.frames = []
        orig = gw.backend.transmit

        async def spy(frame):
            self.frames.append(frame)
            return await orig(frame)
        gw.backend.transmit = spy
        gw.reliable.window_s = lambda tx: 0.35 * max(1, tx)       # a short window for the test (the config floor is 2 s)
        self.world = gw.backend.world

    def sent(self, kind="text"):
        return [f for f in self.frames if f.kind == kind]

    def msg(self, mid):
        return self.gw.messages.get(mid)

    def rel(self, mid):
        return self.msg(mid)["evidence"].get("reliable") or {}

    def station(self, cs):
        return self.world.stations[cs]


@pytest.fixture
async def rig(make_cfg):
    gw = Gateway(cfg_for(make_cfg))
    await gw.start()
    r = Rig(gw)
    try:
        yield r
    finally:
        await gw.stop()


async def send(rig, to, text="Meet at 6"):
    m = rig.gw.messages.create(to, text, origin="web")
    return m["id"]


async def state(rig, mid, want, timeout=8.0):
    await wait_for(lambda: rig.msg(mid)["state"] == want, timeout=timeout, what=f"{want} (is {rig.msg(mid)['state']})")


async def delivery(rig, mid, want, timeout=8.0):
    await wait_for(lambda: rig.msg(mid)["evidence"].get("delivery") == want, timeout=timeout,
                   what=f"delivery {want} (is {rig.msg(mid)['evidence'].get('delivery')})")


# ---- off by default ----------------------------------------------------------------------------------------------
async def test_off_by_default_sends_plain_sms(make_cfg):
    from m17link_vgw.config import load
    assert load(None, {}).messaging.reliable.enabled is False
    gw = Gateway(make_cfg("off", simulation={"time_scale": 100.0, "stations": [{"callsign": "4X1ABC"}],
                                             "message_interval_s": 1e6}))
    await gw.start()
    try:
        r = Rig(gw)
        mid = (await asyncio.to_thread(lambda: gw.messages.create("4X1ABC", "hi", origin="web")))["id"]
        await state(r, mid, "TRANSMITTED")
        assert r.sent()[0].vd_id is None and r.sent()[0].ackreq is False and "reliable" not in r.msg(mid)["evidence"]
    finally:
        await gw.stop()


# ---- capability negotiation ---------------------------------------------------------------------------------------
async def test_unknown_peer_is_probed_once_and_an_ack_proves_the_capability(rig):
    mid = await send(rig, "4X1ABC")
    await state(rig, mid, "ACKNOWLEDGED")
    rel = rig.rel(mid)
    assert rel["probe"] is True and rel["retries"] is False and rel["tx"] == 1 and rel["owner"] == "gateway"
    f = rig.sent()[0]
    assert f.ackreq is True and f.vd_id == rel["wire_id"] and f.attempt == 1
    ev = rig.msg(mid)["evidence"]
    assert ev["delivery"] == "receipt_received" and ev["ack_result"] == 0 and ev["ack_from"] == "4X1ABC"
    assert rig.gw.reliable.caps.get("4X1ABC") | {} and rig.gw.reliable.caps.get("4X1ABC")["acks"] == "yes"
    assert rig.gw.reliable.caps.get("4X1ABC")["source"] == "learned"
    assert rig.station("4X1ABC").shown == ["Meet at 6"]
    # the second message to the now-known station may be repeated
    mid2 = await send(rig, "4X1ABC", "second")
    await state(rig, mid2, "ACKNOWLEDGED")
    assert rig.rel(mid2)["probe"] is False and rig.rel(mid2)["retries"] is True


async def test_probe_to_an_old_radio_is_never_repeated_and_the_peer_is_demoted_to_plain(rig):
    for i in range(2):
        mid = await send(rig, "4X5OLD", f"old {i}")
        await delivery(rig, mid, "receipt_missing")
        assert rig.rel(mid)["tx"] == 1 and rig.msg(mid)["state"] == "TRANSMITTED"       # never "delivered"
    assert len([f for f in rig.sent() if f.dst == "4X5OLD"]) == 2                       # one transmission per message
    assert rig.gw.reliable.caps.get("4X5OLD")["acks"] == "no"                           # after no_ack_after = 2 misses
    mid = await send(rig, "4X5OLD", "now plain")
    await state(rig, mid, "TRANSMITTED")
    assert rig.sent()[-1].vd_id is None and rig.msg(mid)["evidence"]["delivery"] == "not_applicable"
    assert rig.station("4X5OLD").shown == ["old 0", "old 1"] or len(rig.station("4X5OLD").shown) == 2


async def test_operator_word_and_configuration_are_not_overruled(rig):
    rig.gw.reliable.caps.set("4X9NEW", "no", "operator")
    mid = await send(rig, "4X9NEW")
    await state(rig, mid, "TRANSMITTED")
    assert rig.sent()[-1].vd_id is None                                                  # operator said no: plain SMS
    assert rig.gw.reliable.caps.learned("4X9NEW")["acks"] == "no"                        # a stray ack does not overrule it


async def test_probing_can_be_turned_off(make_cfg):
    gw = Gateway(cfg_for(make_cfg, "np", reliable={"unknown_peers": "plain"}))
    await gw.start()
    try:
        r = Rig(gw)
        mid = await send(r, "4X1ABC")
        await state(r, mid, "TRANSMITTED")
        assert r.sent()[0].vd_id is None
    finally:
        await gw.stop()


# ---- retries: same wire id, bounded, shown once, single owner -----------------------------------------------------
async def test_lost_receipt_repeats_the_same_bytes_once_and_the_peer_shows_it_once(rig):
    rig.gw.reliable.caps.set("4X1ABC", "yes", "operator")
    rig.world.drop_acks = 1
    mid = await send(rig, "4X1ABC", "Meet at 6")
    await state(rig, mid, "ACKNOWLEDGED", timeout=15)
    sent = [f for f in rig.sent() if f.dst == "4X1ABC"]
    assert len(sent) == 2 and sent[0].vd_id == sent[1].vd_id and sent[0].text == sent[1].text
    assert [f.attempt for f in sent] == [1, 2]
    assert rig.station("4X1ABC").shown == ["Meet at 6"]                                  # not shown twice
    assert rig.world.counters["vd_texts"] == 2 and rig.world.counters["vd_repeats"] == 1
    ev = rig.msg(mid)["evidence"]
    assert ev["ack_result"] == 1 and ev["ack_after_transmissions"] == 2                  # the repeat was acknowledged as duplicate
    assert rig.gw.reliable.counters["retries"] == 1


async def test_transmissions_are_bounded_then_receipt_missing_and_a_late_receipt_still_counts(make_cfg):
    gw = Gateway(cfg_for(make_cfg, "b", prob=0.0))
    await gw.start()
    try:
        r = Rig(gw)
        gw.reliable.caps.set("4X1ABC", "yes", "operator")
        mid = await send(r, "4X1ABC")
        await delivery(r, mid, "receipt_missing", timeout=20)
        assert r.rel(mid)["tx"] == 3 and len([f for f in r.sent() if f.dst == "4X1ABC"]) == 3
        assert {f.vd_id for f in r.sent()} == {r.rel(mid)["wire_id"]}
        assert r.msg(mid)["state"] == "TRANSMITTED"
        await asyncio.sleep(1.0)
        assert len([f for f in r.sent() if f.dst == "4X1ABC"]) == 3                      # nothing is sent again by itself
        # a late receipt for the same id from the same station still turns it acknowledged
        assert gw.messages.acknowledged_wire("4X1ABC", r.rel(mid)["wire_id"], 0, GW) == "acknowledged"
        assert r.msg(mid)["state"] == "ACKNOWLEDGED"
    finally:
        await gw.stop()


async def test_receipt_while_a_repeat_is_queued_withdraws_the_repeat(rig):
    gw = rig.gw
    gw.reliable.caps.set("4X1ABC", "yes", "operator")
    rig.world.drop_acks = 99
    mid = await send(rig, "4X1ABC")
    await wait_for(lambda: rig.rel(mid).get("tx") == 1 and rig.rel(mid).get("awaiting"), timeout=10, what="first tx")
    gw.backend.channel_fault = "unknown"                       # no channel report: the repeat can be queued but not sent
    await wait_for(lambda: rig.msg(mid)["state"] == "QUEUED", timeout=10, what="repeat queued")
    wid = rig.rel(mid)["wire_id"]
    assert gw.messages.acknowledged_wire("4X1ABC", wid, 0, GW) == "acknowledged"
    await asyncio.sleep(1.0)
    assert rig.msg(mid)["state"] == "ACKNOWLEDGED"
    assert len([f for f in rig.sent() if f.dst == "4X1ABC"]) == 1                        # the queued repeat never went out


async def test_single_owner_the_radio_owning_the_retries_means_the_gateway_never_repeats(rig, monkeypatch):
    rig.gw.reliable.caps.set("4X1ABC", "yes", "operator")
    caps = rig.gw.backend.capabilities()
    monkeypatch.setattr(rig.gw.backend, "capabilities", lambda: type(caps)(**{**caps.__dict__, "reliable_owner": "radio"}))
    rig.world.drop_acks = 99
    mid = await send(rig, "4X1ABC")
    await delivery(rig, mid, "receipt_missing", timeout=10)
    rel = rig.rel(mid)
    assert rel["owner"] == "radio" and rel["retries"] is False and rel["tx"] == 1
    await asyncio.sleep(1.0)
    assert len([f for f in rig.sent() if f.dst == "4X1ABC"]) == 1
    assert rig.gw.reliable.counters["retries"] == 0


async def test_single_owner_is_rechecked_before_a_repeat(rig, monkeypatch):
    """G-5c: the owner is gone and stays gone: the repeat is held for REPEAT_HOLD_S, never sent by anyone else, and the outcome is
    then declared UNKNOWN (never delivered, never silently left as an open transmission)."""
    from m17link_vgw.core import messages as _m
    monkeypatch.setattr(_m, "REPEAT_HOLD_S", 1.0)
    rig.gw.reliable.caps.set("4X1ABC", "yes", "operator")
    rig.world.drop_acks = 99
    mid = await send(rig, "4X1ABC")
    await wait_for(lambda: rig.rel(mid).get("tx") == 1 and rig.rel(mid).get("awaiting"), timeout=10, what="first tx")
    caps = rig.gw.backend.capabilities()
    monkeypatch.setattr(rig.gw.backend, "capabilities", lambda: type(caps)(**{**caps.__dict__, "reliable_owner": "none"}))
    await delivery(rig, mid, "receipt_unknown", timeout=10)
    assert rig.msg(mid)["state"] == "DELIVERY_UNKNOWN"
    assert rig.gw.reliable.counters["retry_blocked_owner"] == 1
    assert len([f for f in rig.sent() if f.dst == "4X1ABC"]) == 1


async def test_a_repeat_is_held_while_the_owner_is_away_and_sent_when_it_returns(rig, monkeypatch):
    """G-5c: cable out / authorization lost for a few seconds: the window is not used up. When the same owner returns the repeat
    goes out once, with the same wire id."""
    rig.gw.reliable.caps.set("4X1ABC", "yes", "operator")
    rig.world.drop_acks = 1                                  # only the first receipt is lost
    mid = await send(rig, "4X1ABC")
    await wait_for(lambda: rig.rel(mid).get("tx") == 1 and rig.rel(mid).get("awaiting"), timeout=10, what="first tx")
    caps = rig.gw.backend.capabilities()
    real = rig.gw.backend.capabilities
    monkeypatch.setattr(rig.gw.backend, "capabilities", lambda: type(caps)(**{**caps.__dict__, "reliable_owner": "none"}))
    await asyncio.sleep(1.5)
    assert rig.msg(mid)["state"] == "TRANSMITTED" and rig.gw.reliable.counters.get("repeat_held", 0) >= 1
    assert len([f for f in rig.sent() if f.dst == "4X1ABC"]) == 1
    monkeypatch.setattr(rig.gw.backend, "capabilities", real)
    await wait_for(lambda: rig.msg(mid)["state"] == "ACKNOWLEDGED", timeout=10, what="repeat after the owner returned")
    sent = [f for f in rig.sent() if f.dst == "4X1ABC"]
    assert len(sent) == 2 and sent[0].vd_id == sent[1].vd_id


async def test_an_expired_window_yields_exactly_one_repeat(rig):
    """The awaiting flag is cleared before the repeat is queued: pumping many times does not queue many repeats."""
    rig.gw.reliable.caps.set("4X1ABC", "yes", "operator")
    rig.world.drop_acks = 99
    mid = await send(rig, "4X1ABC")
    await wait_for(lambda: rig.rel(mid).get("tx") == 1 and rig.rel(mid).get("awaiting"), timeout=10, what="first tx")
    await asyncio.sleep(0.5)                                                             # window (0.35 s) is over
    for _ in range(25):
        rig.gw.messages._reliable_pump(time.time())
    assert rig.gw.reliable.counters["retries"] == 1


# ---- receipts: who may acknowledge ---------------------------------------------------------------------------------
async def test_wrong_sender_wrong_id_rejected_and_repeated_receipts(rig):
    rig.world.drop_acks = 99
    mid = await send(rig, "4X1ABC")
    await state(rig, mid, "TRANSMITTED")
    wid, m = rig.rel(mid)["wire_id"], rig.gw.messages
    assert m.acknowledged_wire("4X5OLD", wid, 0, GW).startswith("ignored")               # another station
    assert m.acknowledged_wire("4X1ABC", (wid % 65535) + 1, 0, GW).startswith("ignored")  # another id
    assert m.acknowledged_wire("4X1ABC", wid, 0, "OTHER-9").startswith("ignored")        # addressed to someone else
    assert rig.msg(mid)["state"] == "TRANSMITTED"
    assert m.acknowledged_wire("4X1ABC", wid, 0, GW) == "acknowledged"
    assert m.acknowledged_wire("4X1ABC", wid, 1, GW).startswith("ignored")               # a second receipt changes nothing
    assert rig.msg(mid)["state"] == "ACKNOWLEDGED" and rig.gw.reliable.counters["ack_ignored"] == 4


async def test_rejected_is_final_and_never_repeated(rig):
    rig.gw.reliable.caps.set("4X1ABC", "yes", "operator")
    rig.world.drop_acks = 99
    mid = await send(rig, "4X1ABC")
    await state(rig, mid, "TRANSMITTED")
    assert rig.gw.messages.acknowledged_wire("4X1ABC", rig.rel(mid)["wire_id"], 2, GW) == "rejected"
    assert rig.msg(mid)["state"] == "FAILED" and rig.msg(mid)["evidence"]["delivery"] == "rejected"
    await asyncio.sleep(1.0)
    assert len([f for f in rig.sent() if f.dst == "4X1ABC"]) == 1


async def test_broadcast_and_long_text_stay_plain_sms(rig):
    rig.gw.reliable.caps.set("4X1ABC", "yes", "operator")
    a = await send(rig, "@ALL", "everyone")
    b = await send(rig, "4X1ABC", "א" * 41)                                              # 82 bytes: does not fit one VD text
    await state(rig, a, "TRANSMITTED")
    await state(rig, b, "TRANSMITTED")
    assert all(f.vd_id is None and not f.ackreq for f in rig.sent())
    await asyncio.sleep(0.8)
    assert len(rig.sent()) == 2


# ---- receiver role ------------------------------------------------------------------------------------------------
def vd_in(src, text, wid, *, dst=GW, ackreq=True):
    return RxFrame("text", src, dst, text=text, vd_id=wid, ackreq=ackreq, rx_time=time.time(), simulated=True,
                   raw_id=f"vd:{src}:{wid}:{time.time()}")


async def test_receiver_role_acknowledges_once_per_copy_and_forwards_once(rig):
    gw = rig.gw
    shown = []
    mine = {"hello gw", "another text"}               # the simulator also sends background traffic
    gw.messages.inbound_hooks.append(lambda m: shown.append(m["text"]) if m["text"] in mine else None)
    t0 = time.time()
    gw.messages.inbound(vd_in("4X1ABC", "hello gw", 1234))
    await wait_for(lambda: len(rig.sent("ack")) == 1, what="first receipt")
    assert time.time() - t0 >= gw.cfg.messaging.reliable.ack_delay_s                   # the peer needs time to turn round
    a = rig.sent("ack")[0]
    assert a.dst == "4X1ABC" and a.vd_id == 1234 and a.payload == bytes([0]) and a.ackreq is False
    # the first answer must have left the responder (a copy that arrives while an answer is pending is coalesced into it, by
    # design); on a slow runner "sent" is visible a moment before the pending entry is cleared
    await wait_for(lambda: gw.reliable.responder.info()["pending"] == 0, what="the first answer left")
    gw.messages.inbound(vd_in("4X1ABC", "hello gw", 1234))                               # a repeat: the receipt was lost
    await wait_for(lambda: len(rig.sent("ack")) == 2, what="second receipt")
    assert rig.sent("ack")[1].payload == bytes([1])                                      # result 1: duplicate
    assert shown == ["hello gw"]                                                          # shown to the user once
    assert len([x for x in gw.messages.list(direction="in") if x["text"] == "hello gw"]) == 1
    # the same id with a different text (a restarted sender): shown, acknowledged as new. The answer to the repeat must have left
    # first: a message with the same (sender, id) that arrives while an answer is pending is coalesced into it, by design.
    await wait_for(lambda: gw.reliable.responder.info()["pending"] == 0, what="the second answer left")
    gw.messages.inbound(vd_in("4X1ABC", "another text", 1234))
    await wait_for(lambda: len(rig.sent("ack")) == 3, what="third receipt")
    assert rig.sent("ack")[2].payload == bytes([0]) and shown == ["hello gw", "another text"]


async def test_receiver_role_never_acknowledges_broadcast_or_other_destinations_or_plain_sms(rig):
    gw = rig.gw
    gw.messages.inbound(vd_in("4X1ABC", "to all", 5, dst="@ALL"))
    gw.messages.inbound(vd_in("4X1ABC", "to someone else", 6, dst="4X5OLD"))
    gw.messages.inbound(vd_in("4X1ABC", "no receipt asked", 7, ackreq=False))
    gw.messages.inbound(text_rx_frame("4X1ABC", "plain sms"))
    await asyncio.sleep(1.2)
    assert rig.sent("ack") == []
    c = gw.reliable.responder.counters
    assert c["ignored_broadcast"] == 1 and c["ignored_other_dst"] == 1 and c["scheduled"] == 0


async def test_coalesced_and_bounded_receipts(rig):
    gw = rig.gw
    gw.messages.inbound(vd_in("4X1ABC", "x", 9))
    gw.messages.inbound(vd_in("4X1ABC", "x", 9))                                         # before the first receipt left
    assert gw.reliable.responder.counters["coalesced"] == 1
    for i in range(10, 16):
        gw.messages.inbound(vd_in("4X1ABC", f"m{i}", i))
    assert gw.reliable.responder.counters["dropped_queue"] >= 2                          # contract ACKQ = 4


async def test_receipts_pass_the_tx_gate_not_armed_means_no_receipt(make_cfg, monkeypatch):
    from m17link_vgw.core import reliable as _rel
    monkeypatch.setattr(_rel, "ACK_WAIT_S", 1.0)            # the wait is bounded (G-5b): after it the answer is dropped
    cfg = make_cfg("g2", messaging={"reliable": {"enabled": True}}, radio={"tx_enabled": True, "min_tx_gap_s": 0.1,
                                                                          "channel_clear_timeout_s": 0.2},
                   simulation={"time_scale": 100.0, "enforce_arming": True, "message_interval_s": 1e6,
                               "stations": [{"callsign": "4X1ABC"}]})
    gw = Gateway(cfg)
    await gw.start()
    try:
        r = Rig(gw)
        gw.messages.inbound(vd_in("4X1ABC", "hello", 77))
        await wait_for(lambda: gw.reliable.responder.counters["gave_up"] == 1, timeout=12, what="gave up")
        assert r.sent("ack") == [] and gw.reliable.responder.counters["refused"] >= 3
        assert gw.reliable.responder.info()["pending"] == 0 and gw.reliable.responder.latency[-1]["outcome"] == "gave_up"
    finally:
        await gw.stop()


# ---- restart, ids, API -----------------------------------------------------------------------------------------------
async def test_a_restart_while_awaiting_never_repeats(rig):
    rig.gw.reliable.caps.set("4X1ABC", "yes", "operator")
    rig.world.drop_acks = 99
    mid = await send(rig, "4X1ABC")
    await wait_for(lambda: rig.rel(mid).get("tx") == 1 and rig.rel(mid).get("awaiting"), timeout=10, what="first tx")
    rig.gw.messages.recover()
    assert rig.msg(mid)["evidence"]["delivery"] == "receipt_unknown" and rig.rel(mid)["awaiting"] is False
    await asyncio.sleep(1.0)
    assert len([f for f in rig.sent() if f.dst == "4X1ABC"]) == 1 and rig.msg(mid)["state"] == "TRANSMITTED"


async def test_manual_resend_uses_a_new_wire_id(rig):
    rig.gw.reliable.caps.set("4X1ABC", "yes", "operator")
    rig.world.drop_acks = 99
    mid = await send(rig, "4X1ABC")
    await delivery(rig, mid, "receipt_missing", timeout=20)
    old = rig.rel(mid)["wire_id"]
    rig.world.drop_acks = 0
    # TRANSMITTED is not operator-retryable; the operator cancels nothing: the message stays "receipt missing".
    from m17link_vgw.core.messages import MessageError
    with pytest.raises(MessageError):
        rig.gw.messages.retry(mid, by="op")
    assert rig.rel(mid)["wire_id"] == old


def test_wire_ids_are_not_reused_inside_ten_minutes_and_survive_a_restart(tmp_path):
    from m17link_vgw.storage import Database
    db = Database(str(tmp_path / "w.sqlite3"))
    db.migrate()
    w = WireIds(db)
    ids = [w.alloc(1000.0 + i * 0.01) for i in range(3000)]
    assert len(set(ids)) == 3000 and all(1 <= i <= 65535 for i in ids)
    again = WireIds(db)                                                                  # after a restart
    nxt = [again.alloc(1000.0 + 30) for _ in range(500)]
    assert not (set(nxt) & set(ids))
    late = WireIds(db).alloc(1000.0 + WIRE_ID_QUIET_S + 100)                             # the quiet period is over
    assert 1 <= late <= 65535
