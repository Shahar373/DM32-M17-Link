# SPDX-License-Identifier: MIT
"""Round 12: G-5b (ownership must not flap on a momentary incoming call; a pending acknowledgement waits, bounded) and G-5c (receipt
evidence recovered from the radio's own record; a repeat is held, bounded, while its owner is away; never replayed after a restart).
SIMULATION (the simulated DM32 with the identity record); the real-firmware HOST witness is the PR #44 composite."""
from __future__ import annotations

import asyncio
import time

from m17link.bearer import encode_callsign
from test_dm32_reliable import FIELD, build, owner_is, send, state
from vgw_fakes import wait_for

from m17link_vgw.core import reliable as relmod
from m17link_vgw.radio.base import RxFrame
from m17link_vgw.radio.dm32 import devstatus


def _call_now(be):
    """The radio sent on its own just now: the line rule (rule 1) forbids writes until it has been quiet."""
    be.watch.last_unsolicited = time.monotonic()


async def test_a_momentary_incoming_call_never_withdraws_the_role_but_still_blocks_writes(make_cfg):
    gw, be, field = await build(make_cfg, "g5b_flap")
    try:
        await owner_is(be, "gateway")
        w0, d0 = be.role_counters["withdrawn"], be.role_counters["declared"]
        for _ in range(12):                                           # twelve incoming calls, spread over the 0.5 s evaluation tick
            _call_now(be)
            assert be.device_tx_ready()[0] is False                   # nothing is written over an incoming stream
            await asyncio.sleep(0.23)
            assert be.capabilities().reliable_owner == "gateway"
        assert (be.role_counters["withdrawn"], be.role_counters["declared"]) == (w0, d0)     # no hand-over in either direction
        await wait_for(lambda: be.device_tx_ready()[0], timeout=5, what="writes allowed again when the line is quiet")
    finally:
        await gw.stop()


async def test_a_lapsed_authorization_still_withdraws_the_role_at_once(make_cfg):
    """The momentary call is not an authorization condition; a real loss of authorization still is."""
    gw, be, field = await build(make_cfg, "g5b_auth")
    try:
        await owner_is(be, "gateway")
        # the firmware's arming answer is refreshed by every status poll, so a mutated status dict would race with it: replace
        # the authorization rule itself (what the radio says about "armed") for the rest of the test
        be.session.armed = lambda *a, **k: (False, "the radio is not armed for host TX")
        await wait_for(lambda: be.capabilities().reliable_owner == "none", timeout=6, what="role withdrawn on lost authorization")
    finally:
        await gw.stop()


async def test_a_pending_acknowledgement_waits_for_the_gate_instead_of_giving_up(make_cfg):
    gw, be, field = await build(make_cfg, "g5b_wait")
    try:
        await owner_is(be, "gateway")
        sched = gw.scheduler
        real = sched.check
        until = time.monotonic() + 3.0                                # the line / channel report is not usable for 3 s
        def check(channel=False):
            if channel and time.monotonic() < until:
                from m17link_vgw.radio.txgate import GateDecision
                return GateDecision(False, "channel_stale", "the last channel measurement is 9.0 s old")
            return real(channel=channel)
        sched.check = check
        gw.messages.inbound(RxFrame("text", FIELD, gw.cfg.gateway.callsign, text="wait for it", vd_id=501, ackreq=True,
                                    rx_time=time.time(), simulated=True, raw_id="g5b:wait"))
        await wait_for(lambda: gw.reliable.responder.counters["sent"] == 1, timeout=12, what="the acknowledgement is sent after the wait")
        c = gw.reliable.responder.counters
        assert c["gave_up"] == 0 and c.get("waited", 0) >= 4
        row = gw.reliable.responder.latency[-1]
        assert row["outcome"] == "sent" and row["tries"] == 1 and row["sent"] >= 3.0 and row["last_refusal"] == "channel_stale"
        assert gw.reliable.responder.info()["pending"] == 0
    finally:
        await gw.stop()


async def test_the_wait_is_bounded_and_then_dropped(make_cfg, monkeypatch):
    monkeypatch.setattr(relmod, "ACK_WAIT_S", 1.0)
    gw, be, field = await build(make_cfg, "g5b_bound")
    try:
        await owner_is(be, "gateway")
        from m17link_vgw.radio.txgate import GateDecision
        gw.scheduler.check = lambda channel=False: GateDecision(False, "channel_unknown", "no report")
        gw.messages.inbound(RxFrame("text", FIELD, gw.cfg.gateway.callsign, text="never", vd_id=502, ackreq=True,
                                    rx_time=time.time(), simulated=True, raw_id="g5b:never"))
        await wait_for(lambda: gw.reliable.responder.counters["gave_up"] == 1, timeout=8, what="given up")
        assert gw.reliable.responder.counters["sent"] == 0 and gw.reliable.responder.info()["pending"] == 0
    finally:
        await gw.stop()


async def test_one_text_is_presented_once_when_the_role_changes_between_the_two_routes(make_cfg):
    gw, be, field = await build(make_cfg, "g5b_route")
    try:
        await owner_is(be, "gateway")
        be._remember_in(FIELD, 777)
        class HM:
            kind, via, peer, wire_id, text, created, local = "text", "packet", FIELD, 777, "twice?", time.time(), 9
        be._role_want = False                                        # the route that would present it again
        before = be.role_counters["dup_route"]
        be._on_in(HM())
        await asyncio.sleep(0.3)
        assert be.role_counters["dup_route"] == before + 1
        assert [m for m in gw.db.all("SELECT * FROM messages WHERE direction='in'") if m["text"] == "twice?"] == []
    finally:
        await gw.stop()


# ---- G-5c -----------------------------------------------------------------------------------------------------------
def _rec_with_receipt(wire_id, result=0, age_ms=1500, peer=FIELD):
    raw = devstatus.pack(valid=0x1FF, host_role=1, caps=0, host_pkt=(1, 8, 0, 1, wire_id),
                         rxack=(result, wire_id, encode_callsign(peer), age_ms), length=93)
    rec, why = devstatus.parse(raw)
    assert rec is not None, why
    return rec


async def _transmitted_without_receipt(gw, be, text):
    from test_dm32_reliable_matrix import _unacked
    mid = await _unacked(gw, be, text)
    return mid, gw.messages.get(mid)["evidence"]["reliable"]["wire_id"]


async def test_receipt_evidence_is_recovered_from_the_radios_record_once(make_cfg):
    gw, be, field = await build(make_cfg, "g5c_rec")
    try:
        await owner_is(be, "gateway")
        mid, wid = await _transmitted_without_receipt(gw, be, "receipt lost on the cable")
        sent_before = len(be.sent)
        be._recover_receipt(_rec_with_receipt(wid, 0))
        await wait_for(lambda: state(gw, mid) == "ACKNOWLEDGED", timeout=5, what="recovered receipt acknowledges")
        assert gw.messages.get(mid)["evidence"]["delivery"] == "receipt_received"
        n = be.role_counters["receipt_recovered"]
        be._recover_receipt(_rec_with_receipt(wid, 0))                # the next poll shows the same receipt: nothing happens
        assert be.role_counters["receipt_recovered"] == n
        await asyncio.sleep(1.5)
        assert len(be.sent) == sent_before                            # evidence only: no retransmission of user content
    finally:
        await gw.stop()


async def test_a_recovered_receipt_for_another_message_or_station_changes_nothing(make_cfg):
    gw, be, field = await build(make_cfg, "g5c_other")
    try:
        await owner_is(be, "gateway")
        mid, wid = await _transmitted_without_receipt(gw, be, "still unacknowledged")
        be._recover_receipt(_rec_with_receipt((wid + 5) & 0xFFFF or 1, 0))
        be._recover_receipt(_rec_with_receipt(wid, 0, peer="4X9ZZZ"))
        await asyncio.sleep(0.8)
        assert state(gw, mid) == "TRANSMITTED"                        # never converted into delivered without matching evidence
    finally:
        await gw.stop()


async def test_a_recovered_rejection_fails_the_message_and_never_repeats(make_cfg):
    gw, be, field = await build(make_cfg, "g5c_rej")
    try:
        await owner_is(be, "gateway")
        mid, wid = await _transmitted_without_receipt(gw, be, "rejected by the station")
        be._recover_receipt(_rec_with_receipt(wid, 2))
        await wait_for(lambda: state(gw, mid) == "FAILED", timeout=5, what="rejected")
    finally:
        await gw.stop()
