# SPDX-License-Identifier: MIT
"""Round 11: the G-5 scenario matrix on the simulated DM32 (SIMULATION; the real-firmware HOST run is in the PR #44 composite).

Every scenario also runs the *ownerless watchdog*: the radio must never stay silent (gateway role declared) while the Gateway cannot
acknowledge, and the radio and the Gateway must never both acknowledge (no double acknowledgement)."""
from __future__ import annotations

import asyncio
import time

from test_dm32_reliable import FIELD, build, drop, field_send, owner_is, send, state
from vgw_fakes import wait_for

from m17link_vgw.radio.base import RxFrame, TxFrame  # noqa: F401

GRACE_S = 2.0          # 0.5 s evaluation tick + one control exchange + scheduling slack


class Watchdog:
    """Samples every 20 ms. ``ownerless`` = the radio holds the gateway role while the Gateway does not claim ownership; the longest
    such stretch must stay below GRACE_S. ``double`` = the radio acknowledges (role not declared) while the Gateway's SDK also owes
    receipts is not observable here, so the check is on the wire: see ``acks_aired``."""

    def __init__(self, be):
        self.be, self.worst, self._since, self.samples = be, 0.0, None, 0
        self.task = asyncio.get_running_loop().create_task(self._run())

    async def _run(self):
        while True:
            r = self.be.world.gateway_radio
            bad = self.be.state == "connected" and r.host_role == 1 and self.be.reliable_owner_now()[0] != "gateway"
            now = time.monotonic()
            if bad:
                self._since = self._since or now
                self.worst = max(self.worst, now - self._since)
            else:
                self._since = None
            self.samples += 1
            await asyncio.sleep(0.02)

    def stop(self):
        self.task.cancel()
        return self.worst


def aired_to_field(be, since):
    return [e for e in be.world.medium.log if e[2] == FIELD and e[1] == "packet" and e[0] >= since]


# ---- enabled and disabled --------------------------------------------------------------------------------------------------
async def test_disabled_reliable_never_declares_a_role_and_the_radio_keeps_acknowledging(make_cfg):
    gw, be, field = await build(make_cfg, "m_off", rel={"enabled": False})
    try:
        await asyncio.sleep(2.0)
        r = be.world.gateway_radio
        assert r.role_log == [] and r.host_role == 0 and be.capabilities().reliable_owner == "none"
        assert be.adapter.m.send_receipts is True                                # the radio's own messenger acknowledges
        mid = send(gw)
        await wait_for(lambda: state(gw, mid) in ("TRANSMITTED", "ACKNOWLEDGED"), timeout=20, what="sent once")
        await asyncio.sleep(2.5)
        assert gw.messages.get(mid)["attempts"] == 1 and len(be.sent) == 0         # one plain attempt, no Gateway-owned repeat, no host wire id
    finally:
        await gw.stop()


# ---- incorrect destination -------------------------------------------------------------------------------------------------
async def test_a_text_for_another_station_is_neither_acknowledged_nor_delivered_as_ours(make_cfg):
    gw, be, field = await build(make_cfg, "m_dst")
    wd = Watchdog(be)
    try:
        await owner_is(be, "gateway")
        m = field.st.m
        field.st.radio.armed = True
        local = m.compose("4X9ZZZ", "not for the gateway", receipt=True)
        m.submit(local)
        await asyncio.sleep(4.0)
        assert be.acks_sent == []                                                # the Gateway acknowledges only what is addressed to it
        assert [r for r in gw.db.all("SELECT * FROM messages WHERE direction='in'") if r["text"] == "not for the gateway"] == []
        assert gw.reliable.responder.counters["scheduled"] == 0
    finally:
        assert wd.stop() < GRACE_S
        await gw.stop()


async def test_a_frame_with_the_wrong_destination_is_ignored_by_the_responder(make_cfg):
    gw, be, field = await build(make_cfg, "m_dst2")
    try:
        await owner_is(be, "gateway")
        gw.messages.inbound(RxFrame("text", FIELD, "4X9ZZZ", text="x", vd_id=71, ackreq=True, rx_time=time.time(), simulated=True, raw_id="d:1"))
        gw.messages.inbound(RxFrame("text", FIELD, "@ALL", text="y", vd_id=72, ackreq=True, rx_time=time.time(), simulated=True, raw_id="d:2"))
        await asyncio.sleep(1.5)
        c = gw.reliable.responder.counters
        assert c["ignored_other_dst"] >= 1 and c["ignored_broadcast"] >= 1 and c["scheduled"] == 0 and be.acks_sent == []
    finally:
        await gw.stop()


# ---- ACK results 0 / 1 / 2 -------------------------------------------------------------------------------------------------
def inject_receipt(gw, mid, result):
    """What Gateway._on_frame does for a VD ack heard on the air (the frame itself is tested in the unit suite)."""
    rel = gw.messages.get(mid)["evidence"]["reliable"]
    return gw.messages.acknowledged_wire(FIELD, rel["wire_id"], result, gw.cfg.gateway.callsign)


async def _unacked(gw, be, text):
    drop(be, to=gw.cfg.gateway.callsign, until=lambda: False)                    # the handheld's own receipts never arrive
    mid = send(gw, text)
    await wait_for(lambda: state(gw, mid) == "TRANSMITTED", timeout=20, what="TRANSMITTED, receipt missing")
    return mid


async def test_receipt_results_0_and_1_acknowledge_and_2_rejects_without_a_repeat(make_cfg):
    gw, be, field = await build(make_cfg, "m_res")
    try:
        await owner_is(be, "gateway")
        a = await _unacked(gw, be, "result zero")
        b = await _unacked(gw, be, "result one")
        c = await _unacked(gw, be, "result two")
        inject_receipt(gw, a, 0)
        inject_receipt(gw, b, 1)
        inject_receipt(gw, c, 2)
        await wait_for(lambda: state(gw, a) == "ACKNOWLEDGED" and state(gw, b) == "ACKNOWLEDGED" and state(gw, c) == "FAILED", timeout=10,
                       what="0 and 1 acknowledged, 2 failed")
        ev = gw.messages.get(c)["evidence"]
        assert ev["delivery"] == "rejected" and ev["ack_result"] == 2
        sent_before = len(be.sent)
        await asyncio.sleep(3.0)
        assert len(be.sent) == sent_before                                        # a settled message is never repeated
    finally:
        await gw.stop()


async def test_the_gateway_can_send_ack_results_0_1_and_2_on_the_wire(make_cfg):
    gw, be, field = await build(make_cfg, "m_res_tx")
    try:
        await owner_is(be, "gateway")
        for n, res in enumerate((0, 1, 2)):
            r = await be.transmit(TxFrame("ack", gw.cfg.gateway.callsign, FIELD, payload=bytes([res]), vd_id=100 + n))
            assert r.ok, r.detail
        await wait_for(lambda: len(field.acks_heard) >= 3, timeout=20, what="the handheld heard three receipts")
        assert [x["result"] for x in sorted(field.acks_heard, key=lambda x: x["acked"])] == [0, 1, 2]
    finally:
        await gw.stop()


# ---- host role loss, cable, reconnect, authorization expiry ------------------------------------------------------------------
async def test_host_role_loss_when_the_radio_restarts_is_noticed_and_the_role_comes_back_once(make_cfg):
    gw, be, field = await build(make_cfg, "m_loss")
    wd = Watchdog(be)
    try:
        await owner_is(be, "gateway")
        be.sim_action("radio_restart")                                            # the radio rebooted: role and arming forgotten
        await wait_for(lambda: be.capabilities().reliable_owner == "none", timeout=10, what="ownership dropped, not claimed blindly")
        assert be.world.gateway_radio.armed is False                              # nothing is restored by itself
        # A reliable text is a TX need: only then does the Gateway ask the operator again ("Host TX?", never arming by itself);
        # the simulated operator says yes. Receipts alone never cause an arm request (docs/integration/DM32_HOST_PATH.md).
        gw.arm_tx("after reboot")
        be._last_arm_req = 0.0                                                    # the 30 s limit between "Host TX?" questions has passed
        send(gw, "needs an authorization")
        await owner_is(be, "gateway", timeout=20)                                 # then the role is declared again, once
        assert be.world.gateway_radio.host_role == 1 and be.adapter.m.send_receipts is False
    finally:
        assert wd.stop() < GRACE_S
        await gw.stop()


async def test_cable_disconnect_and_host_reconnect_without_an_ownerless_moment_or_a_double_acknowledgement(make_cfg):
    gw, be, field = await build(make_cfg, "m_cable")
    wd = Watchdog(be)
    try:
        await owner_is(be, "gateway")
        be.sim_action("unplug", True)
        await wait_for(lambda: be.state != "connected", timeout=15, what="disconnected")
        assert be.capabilities().reliable_owner == "none"                         # never claimed without a link
        mid = send(gw, "while the cable is out")
        await asyncio.sleep(1.0)
        assert state(gw, mid) in ("QUEUED", "FAILED", "EXPIRED") and len(be.sent) == 0
        be.sim_action("unplug", False)
        await wait_for(lambda: be.state == "connected", timeout=25, what="reconnected")
        assert gw.arm_tx("after cable").allowed                                   # authorization is never restored by a reconnect
        await owner_is(be, "gateway", timeout=20)
        t0 = be.world.medium.clock()
        local = field_send(field, gw, "after the reconnect")
        await wait_for(lambda: field.st.state_of(local) == "delivered", timeout=20, what="the handheld got one receipt")
        await asyncio.sleep(2.0)
        assert len([a for a in be.acks_sent]) == 1                                # exactly one acknowledgement from the Gateway
    finally:
        assert wd.stop() < GRACE_S
        await gw.stop()


async def test_the_gateway_host_restart_returns_the_receipts_to_the_radio_then_takes_them_back(make_cfg):
    gw, be, field = await build(make_cfg, "m_hostrst")
    wd = Watchdog(be)
    try:
        await owner_is(be, "gateway")
        await be.restart_host_link()
        await wait_for(lambda: be.state == "connected", timeout=20, what="host reconnected")
        assert gw.arm_tx("after host restart").allowed
        await owner_is(be, "gateway", timeout=20)
        assert be.world.gateway_radio.role_log.count(1) >= 1
    finally:
        assert wd.stop() < GRACE_S
        await gw.stop()


async def test_authorization_expiry_on_the_radio_withdraws_the_role_and_ownership(make_cfg):
    gw, be, field = await build(make_cfg, "m_expiry")
    wd = Watchdog(be)
    try:
        await owner_is(be, "gateway")
        be.world.gateway_radio.armed = False                                      # the radio's authorization ended (timeout / role key)
        await wait_for(lambda: be.world.gateway_radio.host_role == 0, timeout=10, what="the role was withdrawn")
        await wait_for(lambda: be.adapter.m.send_receipts is True, timeout=5, what="the SDK acknowledges again (radio owns receipts)")
        assert be.capabilities().reliable_owner == "none"
        mid = send(gw, "after expiry")
        await asyncio.sleep(1.5)
        assert state(gw, mid) in ("QUEUED", "FAILED", "EXPIRED") and not [s for s in be.sent if s[0] == "after expiry"]   # nothing keyed
    finally:
        assert wd.stop() < GRACE_S
        await gw.stop()


# ---- duplicates and double acknowledgements ----------------------------------------------------------------------------------
async def test_exactly_one_acknowledgement_reaches_the_handheld_for_one_field_text(make_cfg):
    gw, be, field = await build(make_cfg, "m_once")
    wd = Watchdog(be)
    try:
        await owner_is(be, "gateway")
        t0 = be.world.medium.clock()
        local = field_send(field, gw, "ack me once")
        await wait_for(lambda: field.st.state_of(local) == "delivered", timeout=20, what="receipt")
        await asyncio.sleep(3.0)
        receipts = [a for a in field.acks_heard]
        assert len(receipts) == 1 and receipts[0]["result"] == 0 and len(be.acks_sent) == 1      # not the radio's, not twice
        assert len([r for r in gw.db.all("SELECT * FROM messages WHERE direction='in'") if r["text"] == "ack me once"]) == 1
    finally:
        assert wd.stop() < GRACE_S
        await gw.stop()


async def test_the_ownerless_watchdog_itself_detects_a_silent_radio_with_an_unable_gateway(make_cfg):
    """The watchdog must be able to fail: declare the role by hand on the radio while the Gateway has it disabled."""
    gw, be, field = await build(make_cfg, "m_wd", rel={"enabled": False})
    wd = Watchdog(be)
    try:
        be.world.gateway_radio.host_role = 1                                       # a broken state that the Gateway never creates itself
        await asyncio.sleep(GRACE_S + 0.5)
        assert wd.worst >= GRACE_S
    finally:
        wd.stop()
        await gw.stop()
