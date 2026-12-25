# SPDX-License-Identifier: MIT
"""FP3.1 S3-3, the gateway's side: the radio may answer a text itself, and the Gateway must not answer it a second time.

SIMULATION: the DM32 simulator and the SDK station of test_dm32_reliable. Ownership of the receipts moves with what the radio says
(here: the operator's role key). Local PTT (refusal 13) and HOST_ATTACH are not covered: the Gateway does not attach."""
from __future__ import annotations

import pytest
from test_dm32_reliable import FIELD, build, field_send, inbound, owner_is, send, state
from vgw_fakes import wait_for

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def repeat(field, gw, first, text):
    """The handheld sends the same message again: the same wire id, as its firmware does when no receipt arrived."""
    again = field.st.m.compose(gw.cfg.gateway.callsign, text, receipt=True)
    field.st.m.find(again).wire_id = field.st.m.find(first).wire_id
    field.st.radio.armed = True
    field.st.m.submit(again)
    return again


async def radio_takes_over(be):
    be.sim_action("role", 0)                                        # the operator sets the radio to handheld
    await owner_is(be, "none", timeout=15)


async def gateway_takes_back(be):
    be.sim_action("role", 1)
    await owner_is(be, "gateway", timeout=20)


async def owned_by_the_radio_then_repeated(make_cfg, sub):
    """A text arrives while the radio owns the receipts; the Gateway takes them back; the same text is repeated."""
    gw, be, field = await build(make_cfg, sub, fw={"device_status": True, "device_role": 1})
    try:
        be.DEVICE_POLL_S = 0.2
        await owner_is(be, "gateway")
        await radio_takes_over(be)
        bursts = be.world.gateway_radio.c.tx_bursts                  # what the Gateway has put on the air
        first = field_send(field, gw, "while the radio owns")
        await wait_for(lambda: len(inbound(gw)) == 1, timeout=20, what="the message")
        await gateway_takes_back(be)
        # nothing was owed by the Gateway, and nothing is sent late (the radio's own receipt is not modelled by the simulator)
        assert be.acks_sent == [] and be.world.gateway_radio.c.tx_bursts == bursts
        repeat(field, gw, first, "while the radio owns")
        await wait_for(lambda: len(be.acks_sent) >= 1, timeout=20, what="the repeat is answered, once the Gateway owns again")
        await wait_for(lambda: gw.reliable.responder.info()["pending"] == 0, timeout=20, what="the answer left")
        return len(be.acks_sent), [r["text"] for r in inbound(gw)]
    finally:
        await gw.stop()


async def test_receipts_move_to_the_radio_and_back_without_a_second_answer(make_cfg):
    answers, _ = await owned_by_the_radio_then_repeated(make_cfg, "move")
    assert answers == 1


@pytest.mark.xfail(strict=True, reason="S4: a text first heard without the gateway role is not recognised when repeated: stored twice")
async def test_the_repeat_of_a_text_heard_while_the_radio_owned_is_shown_once(make_cfg):
    _, shown = await owned_by_the_radio_then_repeated(make_cfg, "move_once")
    assert shown == ["while the radio owns"]


async def test_cable_loss_and_recovery_send_nothing_again(make_cfg):
    gw, be, field = await build(make_cfg, "cable", fw={"device_status": True, "device_role": 1})
    try:
        await owner_is(be, "gateway")
        first = field_send(field, gw, "before the cable")
        await wait_for(lambda: field.st.state_of(first) == "delivered", timeout=20, what="the Gateway's receipt")
        out = send(gw, "in flight")
        await wait_for(lambda: state(gw, out) == "TRANSMITTING" or len(be.sent) == 1, timeout=10, what="handed over")
        be.sim_action("unplug", True)
        await wait_for(lambda: be.state != "connected", timeout=15, what="the loss")
        handed, answered = len(be.sent), len(be.acks_sent)
        be.sim_action("unplug", False)
        await wait_for(lambda: be.state == "connected", timeout=20, what="recovery")
        be.sent_after = []
        m = be.adapter.m
        compose, ack = m.compose_host, m.compose_ack
        m.compose_host = lambda *a: (be.sent_after.append(a), compose(*a))[1]
        m.compose_ack = lambda *a: (be.sent_after.append(a), ack(*a))[1]
        await owner_is(be, "gateway", timeout=20)
        await wait_for(lambda: state(gw, out) not in ("QUEUED", "TRANSMITTING"), timeout=20, what="a final state")
        assert state(gw, out) in ("TRANSMITTED", "DELIVERY_UNKNOWN", "ACKNOWLEDGED", "FAILED")
        assert be.sent_after == [] and (handed, answered) == (1, 1), (be.sent_after, handed, answered)
    finally:
        await gw.stop()
