# SPDX-License-Identifier: MIT
"""GW-13: Disarm, TX inhibit, cancellation, shutdown and every other closing of the gate reach the RADIO, and "confirmed" is said only when the radio
said so. INT-03: a packet that waits inside the radio is not a transmission. SIMULATION: a virtual DM32 whose transmit path has the firmware's waiting
slot (radio/dm32/simfixture.queue); no port, no RF, no Telegram.

``radio.keyed`` is what the simulated radio put on air. Before the fix, every "nothing leaves" test here ended with one entry in it."""
from __future__ import annotations

import asyncio
import random
import time

import pytest
from fastapi.testclient import TestClient
from vgw_fakes import wait_for, wait_until

from m17link import kiss as K
from m17link_vgw import _paths
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.core.stopwords import stop_words
from m17link_vgw.radio.base import TxFrame
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend
from m17link_vgw.telegram.transport import MockTransport

pytestmark = pytest.mark.integration
FIELD = "4X1ABC"
hd_here = pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")


class Rig:
    def __init__(self, make_cfg, sub, *, arm=True, hd=False, live=False, tg=False, sim=None, **queue):
        k = {"radio": {"backend": "dm32", "tx_enabled": True, "min_tx_gap_s": 0.1, "channel_clear_timeout_s": 3.0, "dm32": {"voice_tx": True}},
             "messaging": {"ttl_s": 120, "retry_backoff_s": 1}, "field": {"station": FIELD}, "security": {"auth_required": False}, "voice": {"engine": "builtin"}}
        if hd:
            k["hddata"] = {"enabled": True, "source": "dm32", "partner": "N0HD", "transmit": True}
        if live:
            k["hdlive"] = {"enabled": True, "transmit": True}
        if tg:
            k["telegram"] = {"enabled": True, "mode": "mock", "allowed_users": [1], "admin_users": [1], "routes": [{"chat_id": 7, "station": FIELD}]}
        self.api = MockTransport()
        self.cfg, self.arm = make_cfg(sub, **k), arm
        self.be = Dm32SimBackend(self.cfg, stations=(FIELD,), packet_queue=queue, **(sim or {}))
        self.gw = Gateway(self.cfg, backend=self.be, **({"telegram_transport": self.api} if tg else {}))
        self.radio = self.be.world.gateway_radio
        self.ops: list[int] = []                 # what the computer asked of the radio, in order
        ctl = self.radio._on_control
        self.mute: set[int] = set()              # opcodes that this radio does not answer (nor carry out)

        def control(req, now):  # noqa: ANN001
            self.ops.append(req.opcode)
            return None if req.opcode in self.mute else ctl(req, now)
        self.radio._on_control = control

    async def __aenter__(self):
        await self.gw.start()
        await wait_for(lambda: self.be.state == "connected", timeout=10, what="connected")
        if self.arm:
            await self.armed()
        return self

    async def __aexit__(self, *a):
        await self.gw.stop()

    async def armed(self):
        assert self.gw.arm_tx("test").allowed
        await wait_for(lambda: self.gw.scheduler.check(channel=True).allowed, timeout=15, what="armed on both sides")

    async def waiting(self, text="too late", busy=2.0):
        """A text that the radio has taken over and that waits inside it: the channel got busy at that moment. -> message id"""
        inner = self.radio._host_packet

        def taken(p, now):  # noqa: ANN001
            self.radio.medium.occupy(busy)
            self.radio._host_packet = inner
            inner(p, now)
        self.radio._host_packet = taken
        mid = self.gw.messages.create(FIELD, text, origin="web")["id"]
        await wait_for(lambda: self.radio.waiting, timeout=15, what="the packet in the radio's slot")
        return mid

    def msg(self, mid):
        return self.gw.messages.get(mid)

    async def stopped(self, timeout=5.0):
        r = await self.be.stop_settled(timeout, confirmed=True)
        assert r["state"] == "confirmed", r
        return r


async def channel_clears(r, busy=2.0):
    """Longer than the channel stays busy, and longer than a packet waits in the radio's slot after that."""
    await asyncio.sleep(busy + 0.6)
    assert not r.radio.medium.busy()


# ---- a standard M17 packet that waits inside the radio -----------------------------------------------------------------------------
STOPS = {"disarm": lambda gw: gw.disarm_tx("test"), "inhibit": lambda gw: gw.set_inhibit(True, "test"), "emergency": lambda gw: gw.autonomy.emergency_stop("test"),
         "watchdog": lambda gw: gw.gate.disarm("tx_stuck"), "autonomy": lambda gw: gw.gate.disarm("autonomy_ended")}


@pytest.mark.parametrize("how", [*STOPS, "lapsed"])
async def test_a_waiting_packet_does_not_leave_after_the_gate_closed(make_cfg, how):
    async with Rig(make_cfg, f"w_{how}") as r:
        mid = await r.waiting()
        if how == "lapsed":                                   # nobody pressed anything: the arming ran out
            r.gw.gate._last_activity -= r.cfg.radio.arm_timeout_s + 1
        else:
            STOPS[how](r.gw)
        await wait_for(lambda: r.be.stop_status()["reason"] != "connected", timeout=2, what="the request")
        rec = await r.stopped()
        assert rec["packet"] == "taken_back", rec
        assert rec["reason"] == {"disarm": "disarmed", "inhibit": "inhibited", "emergency": "inhibited", "watchdog": "tx_stuck", "autonomy": "autonomy_ended",
                                                                    "lapsed": "arm_expired"}[how]
        assert r.radio.armed is False and r.radio.waiting is None
        await wait_for(lambda: r.msg(mid)["state"] == "DELIVERY_UNKNOWN", timeout=5, what="the message's end")
        assert "took it back" in r.msg(mid)["error"]
        await channel_clears(r)
        assert r.radio.keyed == [] and r.msg(mid)["state"] == "DELIVERY_UNKNOWN" and r.msg(mid)["attempts"] == 1


async def test_control_without_a_stop_the_same_packet_leaves(make_cfg):
    async with Rig(make_cfg, "control") as r:
        await r.waiting()
        await channel_clears(r)
        assert len(r.radio.keyed) == 1


async def test_what_the_gateway_did_before_the_gate_alone_stops_nothing(make_cfg):
    """GW-13 as it was: the same steps without the request to the radio. The packet leaves after Disarm, and the radio stays armed."""
    async with Rig(make_cfg, "before") as r:
        r.gw.gate.on_close = lambda why: None
        await r.waiting()
        r.gw.disarm_tx("test")
        await channel_clears(r)
        assert len(r.radio.keyed) == 1 and r.radio.armed is True and K.OP_TX_DISARM not in r.ops[5:]


async def test_with_contract_revision_4_a_waiting_packet_is_taken_back_and_was_never_counted(make_cfg):
    async with Rig(make_cfg, "rev4", final=True) as r:
        mid = await r.waiting()
        r.gw.disarm_tx("test")
        assert (await r.stopped())["packet"] == "taken_back"
        await wait_for(lambda: r.msg(mid)["state"] == "QUEUED", timeout=5, what="back in the queue: certain that it never left")
        await channel_clears(r)
        assert r.radio.keyed == [] and r.radio.c.tx_bursts == 0 and r.msg(mid)["attempts"] == 0


async def test_with_contract_revision_4_a_cancelled_waiting_packet_is_cancelled_and_not_unknown(make_cfg):
    async with Rig(make_cfg, "rev4c", final=True) as r:
        mid = await r.waiting()
        r.gw.messages.cancel(mid, "test")
        await wait_for(lambda: r.msg(mid)["state"] == "CANCELLED", timeout=5, what="cancelled")
        await channel_clears(r)
        assert r.radio.keyed == [] and r.radio.armed


async def test_an_older_firmware_is_never_said_to_have_stopped_the_packet(make_cfg):
    async with Rig(make_cfg, "old", withdraw=False) as r:
        mid = await r.waiting()
        r.gw.disarm_tx("test")
        rec = await r.stopped()
        assert r.radio.armed is False and rec["packet"] == "may_still_go" and rec["packet_until"] > time.time()
        assert "may still be transmitted" in stop_words(rec)[0] and any(a["code"] == "radio_stop" for a in r.gw.alerts())
        await channel_clears(r)
        assert len(r.radio.keyed) == 1                         # it did leave: that is what the operator was told
        assert r.msg(mid)["state"] == "DELIVERY_UNKNOWN"


async def test_what_the_radio_does_not_have_yet_waits_for_the_next_arming_and_costs_no_attempt(make_cfg):
    async with Rig(make_cfg, "outbox") as r:
        with r.be._lock:                                       # the pump stands still: the text is in the SDK's outbox only
            mid = r.gw.messages.create(FIELD, "still here", origin="web")["id"]
            end = time.monotonic() + 5
            while not r.be._pending and time.monotonic() < end:
                await asyncio.sleep(.01)
            assert r.be._pending
            r.gw.disarm_tx("test")
        await r.stopped()
        await wait_for(lambda: r.msg(mid)["state"] == "QUEUED", timeout=5, what="queued again")
        assert r.msg(mid)["attempts"] == 0 and r.radio.keyed == [] and r.radio.c.tx_bursts == 0
        await asyncio.sleep(1.0)
        assert r.radio.c.tx_bursts == 0
        await r.armed()
        await wait_for(lambda: r.radio.keyed, timeout=10, what="sent after the new arming")


# ---- the permission itself ----------------------------------------------------------------------------------------------------------
def raw_packet(r, text=b"\x05from another program\x00"):
    from m17link.bearer import make_lsf
    lsf = make_lsf("@ALL", r.radio.cfg.callsign, stream=False, data_type=1)
    r.radio.write(K.encode(K.PORT_FULL, K.CMD_DATA, K.full_packet(lsf, text)))


@pytest.mark.parametrize("how", ["disarm", "service_stop"])
async def test_another_program_cannot_use_what_was_armed_for_the_gateway(make_cfg, how):
    r = Rig(make_cfg, f"second_{how}")
    await r.__aenter__()
    try:
        assert r.radio.armed
        if how == "disarm":
            r.gw.disarm_tx("test")
            await r.stopped()
        else:
            await r.gw.stop()
        raw_packet(r)
        assert r.radio.keyed == [] and r.radio.c.last_refusal == 1      # not armed
    finally:
        await r.gw.stop()


async def test_after_a_stop_the_radios_operator_is_asked_again_and_only_for_an_armed_gateway(make_cfg):
    async with Rig(make_cfg, "again") as r:
        r.be.world.gateway_operator_auto = False
        r.gw.disarm_tx("test")
        await r.stopped()
        r.ops.clear()
        for _ in range(20):
            r.gw.scheduler.check(channel=True)
            await asyncio.sleep(.02)
        assert K.OP_TX_ARM_REQUEST not in r.ops and not r.radio.arm_pending
        r.gw.arm_tx("test")
        await wait_for(lambda: r.gw.scheduler.check() and r.radio.arm_pending, timeout=5, what="the question on the radio")
        assert not r.radio.armed and not r.gw.scheduler.check().allowed
        r.be.world.confirm_gateway_tx()
        await wait_for(lambda: r.gw.scheduler.check().allowed, timeout=10, what="both have agreed")


# ---- shutdown -----------------------------------------------------------------------------------------------------------------------
async def test_an_orderly_stop_takes_the_packet_back_and_disarms_before_the_port_closes(make_cfg):
    r = Rig(make_cfg, "down")
    await r.__aenter__()
    mid = await r.waiting()
    t = time.monotonic()
    await r.gw.stop()
    assert time.monotonic() - t < 4
    rec = r.be.stop_status()
    assert rec["state"] == "confirmed" and rec["reason"] == "gateway_stopping"
    assert r.radio.armed is False and r.radio.waiting is None
    for _ in range(30):                                          # the gateway is gone; the radio goes on by itself
        await asyncio.sleep(.1)
        r.radio.medium.advance()
    assert r.radio.keyed == []
    r.gw.db.reopen()
    assert r.msg(mid)["state"] in ("DELIVERY_UNKNOWN", "TRANSMITTING")   # the next start makes the second into the first
    r.gw.db.close()


async def test_a_stop_of_the_service_without_an_answer_is_reported_as_that_and_ends_in_time(make_cfg):
    r = Rig(make_cfg, "downmute")
    await r.__aenter__()
    r.mute = {K.OP_TX_DISARM}
    t = time.monotonic()
    await r.gw.stop()
    assert time.monotonic() - t < 12                              # systemd waits 20 s
    assert r.be.stop_status()["state"] == "unconfirmed" and r.radio.armed is True
    r.gw.db.reopen()
    log = r.gw.db.all("SELECT * FROM events ORDER BY id DESC LIMIT 5")
    assert any("NOT confirmed by the radio" in str(dict(x)) for x in log)
    r.gw.db.close()


async def test_a_gateway_that_starts_disarms_a_radio_that_a_crashed_one_left_armed(make_cfg):
    r = Rig(make_cfg, "crash", arm=False)
    r.radio.armed = True
    async with r:
        await wait_for(lambda: not r.radio.armed, timeout=2, what="disarmed at the first contact")
        assert r.be.stop_status()["reason"] == "connected" and r.be.stop_status()["state"] == "confirmed"
        assert not any(a["code"] == "radio_stop" for a in r.gw.alerts())


# ---- communication failures and reconnect -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("mute,why", [({K.OP_TX_DISARM}, "no_answer"), ({K.OP_GET_STATUS}, "no_answer")])
async def test_no_answer_is_never_a_confirmation_and_the_request_is_repeated(make_cfg, mute, why):
    async with Rig(make_cfg, f"mute{min(mute)}") as r:
        r.mute = set(mute)
        r.gw.disarm_tx("test")
        rec = await r.gw.stop_report(3.0)
        assert rec["state"] == "unconfirmed" and rec["why"] == why and rec["ended_at"] is None
        assert "NOT confirmed" in stop_words(rec)[0] and "לא אישר" in stop_words(rec)[1]
        assert any(a["code"] == "radio_stop" and a["level"] == "error" for a in r.gw.alerts())
        r.gw.arm_tx("test")                                       # a new arming does not cancel what is owed
        assert not r.gw.scheduler.check().allowed
        r.mute.clear()
        rec = await r.stopped(12)
        assert rec["attempts"] >= 2
        assert not any(a["code"] == "radio_stop" for a in r.gw.alerts())


async def test_a_radio_that_still_says_armed_has_not_confirmed(make_cfg):
    async with Rig(make_cfg, "liar") as r:
        ctl = r.radio._on_control

        def control(req, now):  # noqa: ANN001
            if req.opcode == K.OP_TX_DISARM:
                return r.radio._reply(req)                        # answers OK and does nothing
            return ctl(req, now)
        r.radio._on_control = control
        r.gw.disarm_tx("test")
        rec = await r.gw.stop_report(3.0)
        assert (rec["state"], rec["why"]) == ("unconfirmed", "still_armed")
        r.radio._on_control = ctl
        await r.stopped(12)
        assert r.radio.armed is False


async def test_a_lost_cable_is_not_a_confirmed_stop_and_the_radio_is_told_first_when_it_is_back(make_cfg):
    async with Rig(make_cfg, "cable") as r:
        mid = await r.waiting(busy=30.0)
        r.be.sim_action("unplug", True)
        r.gw.disarm_tx("test")
        rec = await r.gw.stop_report(1.0)
        assert rec["state"] != "confirmed"
        await wait_for(lambda: r.be.stop_status()["why"] in ("not_connected", "no_answer"), timeout=10, what="the reason")
        await wait_for(lambda: r.be.state != "connected", timeout=15, what="link lost")
        assert r.be.stop_status()["state"] in ("unconfirmed", "not_connected") and r.radio.armed is True
        assert any(a["code"] == "radio_stop" for a in r.gw.alerts())
        r.ops.clear()
        r.be.sim_action("unplug", False)
        rec = await r.stopped(20)
        assert r.radio.armed is False and rec["link_lost"] and "only after the connection came back" in stop_words(rec)[0]
        first = [o for o in r.ops if o not in (K.OP_GET_INFO, K.OP_GET_STATUS)][0]
        assert first == K.OP_TX_DISARM
        await wait_for(lambda: r.msg(mid)["state"] == "DELIVERY_UNKNOWN", timeout=5, what="unknown")
        r.radio.medium.busy_until = 0.0
        await asyncio.sleep(1.0)
        assert r.radio.keyed == []


async def test_disarm_while_disconnected_says_so_and_is_carried_out_on_the_next_connection(make_cfg):
    async with Rig(make_cfg, "offline") as r:
        r.be.sim_action("unplug", True)
        await wait_for(lambda: r.be.state != "connected", timeout=15, what="link lost")
        r.gw.disarm_tx("test")
        rec = await r.gw.stop_report()
        assert rec["state"] == "not_connected" and "no connection" in stop_words(rec)[0]
        r.be.sim_action("unplug", False)
        await r.stopped(20)
        assert r.radio.armed is False


async def test_during_a_reception_the_stop_waits_for_the_line_and_says_so(make_cfg):
    """The cable's data line is the PTT line: nothing is written while the radio is handing a reception over (line.py, rule 1)."""
    async with Rig(make_cfg, "rx") as r:
        writes = r.be.watch.counters
        talk = True

        async def forwarded():
            while talk:
                with r.radio.medium.lock:
                    r.radio._emit(K.PORT_STREAM, bytes(10))
                await asyncio.sleep(.04)
        t = asyncio.create_task(forwarded())
        await wait_for(lambda: not r.be.line_decision().may_write, timeout=5, what="a busy line")
        await asyncio.sleep(.2)
        before = writes["writes"]
        r.gw.disarm_tx("test")
        rec = await r.gw.stop_report(1.0)
        assert (rec["state"], rec["why"]) == ("pending", "receiving") and writes["writes"] == before and "NOT confirmed" in stop_words(rec)[0]
        assert not r.gw.scheduler.check().allowed
        talk = False
        await t
        await r.stopped(3)
        assert r.radio.armed is False


# ---- cancellation -------------------------------------------------------------------------------------------------------------------
async def test_cancelling_one_message_takes_it_back_and_keeps_the_permission(make_cfg):
    async with Rig(make_cfg, "cancel") as r:
        mid = await r.waiting()
        r.gw.messages.cancel(mid, "test")
        rec = await r.stopped()
        assert rec["kind"] == "abort" and rec["packet"] == "taken_back" and r.radio.armed is True
        assert K.OP_ABORT in r.ops
        await wait_for(lambda: r.msg(mid)["state"] == "DELIVERY_UNKNOWN", timeout=5, what="its end")
        await channel_clears(r)
        assert r.radio.keyed == []
        other = r.gw.messages.create(FIELD, "the next one", origin="web")["id"]
        await wait_for(lambda: r.msg(other)["state"] in ("TRANSMITTED", "ACKNOWLEDGED"), timeout=15, what="the next message")


async def test_cancelling_before_the_radio_has_it_is_a_plain_cancellation(make_cfg):
    async with Rig(make_cfg, "cancel0") as r:
        with r.be._lock:
            mid = r.gw.messages.create(FIELD, "never mind", origin="web")["id"]
            end = time.monotonic() + 5
            while not r.be._pending and time.monotonic() < end:
                await asyncio.sleep(.01)
            r.gw.messages.cancel(mid, "test")
        await wait_for(lambda: r.msg(mid)["state"] == "CANCELLED", timeout=5, what="cancelled")
        assert r.radio.c.tx_bursts == 0 and r.radio.armed


async def test_cancelling_while_it_waits_in_the_gateway_for_the_channel(make_cfg):
    async with Rig(make_cfg, "cancelq") as r:
        r.radio.medium.occupy(2.0)
        await asyncio.sleep(.7)
        mid = r.gw.messages.create(FIELD, "never mind", origin="web")["id"]
        await asyncio.sleep(.3)
        r.gw.messages.cancel(mid, "test")
        await wait_for(lambda: r.msg(mid)["state"] == "CANCELLED", timeout=5, what="cancelled")
        await channel_clears(r)
        assert r.radio.c.tx_bursts == 0


# ---- a Codec 2 stream ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("how", ["disarm", "inhibit", "cancel"])
async def test_a_codec2_stream_ends_at_once_and_not_at_its_last_frame(make_cfg, how):
    async with Rig(make_cfg, f"c2_{how}", arm=False) as r:
        r.be.adapter.info.capabilities |= K.CAP_VOICE_3200           # as a firmware with a Codec 2 path announces it
        await r.armed()
        # two segments: nothing of the second may be sent either
        t = asyncio.create_task(r.be.transmit(f := TxFrame("voice", "GW1TST", FIELD, voice_frames=bytes(16 * 400), voice_mode=3200, ref="v1")))
        await wait_for(lambda: r.radio.c.frames_aired > 20 or t.done(), timeout=10, what="on air")
        assert not t.done(), t.result()
        if how == "cancel":
            f.stopped = True
            r.be.request_stop("cancelled", kind="abort")
        else:
            STOPS[how](r.gw)
        t0 = time.monotonic()
        rec = await r.stopped()
        assert time.monotonic() - t0 < 1.0 and not r.radio.on_air()
        aired = r.radio.c.frames_aired
        res = await asyncio.wait_for(t, 6)
        assert not res.ok and res.ambiguous and rec["state"] == "confirmed"
        await asyncio.sleep(1.0)
        assert r.radio.c.frames_aired == aired < 200 and r.radio.armed is (how == "cancel")


# ---- HD DATA ------------------------------------------------------------------------------------------------------------------------
@hd_here
@pytest.mark.parametrize("how", ["disarm", "inhibit"])
async def test_an_hd_burst_inside_the_radio_ends(make_cfg, how):
    async with Rig(make_cfg, f"hd_{how}", hd=True) as r:
        hd = r.be.hd_radio
        await wait_for(lambda: r.gw.hddata.session and r.gw.hddata.session.radio_state() == "listening", timeout=15, what="HELLO")
        r.gw.hddata.send("text", text="x" * 1500)
        await wait_for(lambda: hd.radio.load is not None, timeout=20, what="a burst in the radio")
        STOPS[how](r.gw)
        await r.stopped()
        await wait_for(lambda: hd.radio.load is None, timeout=1, what="the burst is gone")
        n = hd.radio.stats["bursts"]
        await asyncio.sleep(2.5)
        assert hd.radio.stats["bursts"] == n and not r.gw.hddata.session.sending


@hd_here
@pytest.mark.parametrize("how", ["disarm", "cancel"])
async def test_an_hd_burst_that_waits_for_the_line_is_dropped(make_cfg, how):
    """Up to 3 s a burst waits in the Gateway for a free line; it used to be written after the stop."""
    from m17link_hd import rawif
    async with Rig(make_cfg, f"hdq_{how}", hd=True) as r:
        link, sent = r.be.hdraw, r.be.hd_radio.stats["messages"]
        link.on_drop = (dropped := []).append
        with r.be._lock:                                          # no free line
            link.write(rawif.pack(rawif.TX_BEGIN, (77).to_bytes(2, "big") + bytes(8)) + rawif.pack(rawif.TX_COMMIT, (77).to_bytes(2, "big") + bytes(4)))
            assert link.waiting()
            if how == "disarm":
                r.gw.disarm_tx("test")
            else:
                link.write(rawif.pack(rawif.TX_ABORT, (77).to_bytes(2, "big")))
        if how == "disarm":
            await r.stopped()
        await asyncio.sleep(.3)
        assert dropped == [77] and not link.waiting() and link.counters["bursts"] == 0
        assert sent <= r.be.hd_radio.stats["messages"]


# ---- HD LIVE ------------------------------------------------------------------------------------------------------------------------
@hd_here
@pytest.mark.parametrize("how", ["disarm", "inhibit", "cancel"])
async def test_an_hd_live_call_ends_at_once(make_cfg, how):
    async with Rig(make_cfg, f"hl_{how}", live=True) as r:
        live = r.be.live_radio
        live.echo = False
        await wait_for(lambda: not r.be.hd_live_problem("tx"), timeout=15, what="V_INFO")
        units = random.Random(5).randbytes(22 * 200)              # 8 s
        t = asyncio.create_task(r.be.transmit(f := TxFrame("voice", "GW1TST", FIELD, voice_frames=units, voice_mode=4400, ref="v2")))
        await wait_for(lambda: live.call and live.call["air"] is not None and live.call["got"] > 10, timeout=10, what="on air")
        if how == "cancel":
            f.stopped = True
            r.be.request_stop("cancelled", kind="abort")
        else:
            STOPS[how](r.gw)
        await r.stopped()
        await wait_for(lambda: live.call is None, timeout=.5, what="the end of the call")
        res = await asyncio.wait_for(t, 5)
        assert not res.ok and res.ambiguous and res.airtime_s < 3
        assert len(live.on_air_calls[0]["units"]) < 100 and r.radio.armed is (how == "cancel")
        n = live.stats["begins"]
        await asyncio.sleep(1.0)
        assert live.call is None and live.stats["begins"] == n


# ---- INT-03: what the radio has is not what was on air ------------------------------------------------------------------------------
async def test_a_packet_dropped_after_a_busy_channel_is_not_shown_as_transmitted(make_cfg):
    """The firmware of today: "queued" is its last word. The Gateway does not know, and says that."""
    async with Rig(make_cfg, "int03") as r:
        mid = await r.waiting(busy=6.0)
        await wait_for(lambda: r.msg(mid)["state"] != "TRANSMITTING", timeout=10, what="its state")
        assert r.msg(mid)["state"] == "DELIVERY_UNKNOWN" and "does not report" in r.msg(mid)["error"]
        await wait_for(lambda: r.radio.dropped, timeout=8, what="dropped by the radio")
        assert r.radio.keyed == [] and r.msg(mid)["state"] == "DELIVERY_UNKNOWN"


async def test_on_a_clear_channel_today_firmware_supports_handed_over_and_no_more(make_cfg):
    async with Rig(make_cfg, "handed") as r:
        res = await r.be.transmit(TxFrame("text", "GW1TST", "@ALL", text="hello", airtime_s=.5))
        assert res.ok and res.evidence == "handed_over" and "does not report" in res.detail


async def test_a_radio_that_reports_the_end_is_believed(make_cfg):
    async with Rig(make_cfg, "final", final=True) as r:
        res = await r.be.transmit(TxFrame("text", "GW1TST", "@ALL", text="hello", airtime_s=.5))
        assert res.ok and res.evidence == "radio_reported"
        # it waits while the packet waits
        mid = await r.waiting(busy=1.5)
        await asyncio.sleep(.8)
        assert r.msg(mid)["state"] == "TRANSMITTING"
        await wait_for(lambda: r.msg(mid)["state"] in ("TRANSMITTED", "ACKNOWLEDGED"), timeout=5, what="its end")
        assert len(r.radio.keyed) == 2


async def test_a_reported_drop_is_a_deferral_and_not_an_attempt(make_cfg):
    async with Rig(make_cfg, "drop", final=True) as r:
        mid = await r.waiting(busy=5.5)
        await wait_for(lambda: r.msg(mid)["state"] == "QUEUED", timeout=10, what="back in the queue")
        assert r.msg(mid)["attempts"] == 0 and "busy" in r.msg(mid)["error"] and len(r.radio.dropped) == 1
        await wait_for(lambda: r.msg(mid)["state"] in ("TRANSMITTED", "ACKNOWLEDGED"), timeout=20, what="sent when the channel is free")
        assert len(r.radio.keyed) == 1


async def test_a_message_reported_as_handed_over_is_corrected_when_the_stop_took_it_back(make_cfg):
    async with Rig(make_cfg, "correct") as r:
        mid = await r.waiting()
        # the status that was read saw a clear channel; the radio's own look a moment later did not
        r.radio.cfg.report_channel, real = True, r.radio.medium.busy
        r.radio.medium.busy = lambda exclude=None: False
        slot, r.radio.waiting = r.radio.waiting, None
        await wait_for(lambda: r.msg(mid)["state"] == "TRANSMITTED", timeout=5, what="handed over")
        r.radio.medium.busy, r.radio.waiting = real, slot
        r.radio.medium.occupy(2.0)
        r.gw.disarm_tx("test")
        assert (await r.stopped())["packet"] == "taken_back"
        await wait_for(lambda: r.msg(mid)["state"] == "DELIVERY_UNKNOWN", timeout=3, what="corrected")
        assert r.radio.keyed == []


# ---- what the operator is told ------------------------------------------------------------------------------------------------------
def test_the_api_and_the_log_say_what_the_radio_said(make_cfg):
    r = Rig(make_cfg, "api")
    with TestClient(create_app(r.gw, static_dir="/nonexistent")) as c:
        wait_until(lambda: r.be.state == "connected", timeout=10, what="connected")
        assert c.post("/api/v1/radio/arm").status_code == 200
        wait_until(lambda: r.gw.scheduler.check().allowed, timeout=15, what="armed")
        d = c.post("/api/v1/radio/disarm").json()
        assert d["armed"] is False and d["radio_stop"]["state"] == "confirmed" and r.radio.armed is False
        assert c.get("/api/v1/radio").json()["stop"]["state"] == "confirmed" == c.get("/api/v1/status").json()["radio"]["stop"]["state"]
        r.mute = {K.OP_TX_DISARM}
        d = c.post("/api/v1/radio/inhibit?on=true").json()
        assert d["inhibited"] is True and d["radio_stop"]["state"] == "unconfirmed"
        assert any(a["code"] == "radio_stop" for a in c.get("/api/v1/status").json()["alerts"])
        r.mute.clear()
        wait_until(lambda: r.be.stop_status()["state"] == "confirmed", timeout=12, what="confirmed")
        assert c.post("/api/v1/radio/inhibit?on=false").json()["radio_stop"] is None


async def test_telegram_says_what_the_radio_said_and_follows_up(make_cfg):
    async with Rig(make_cfg, "tg", tg=True) as r:
        async def command(text):
            r.api.user_says(1, text, chat_id=7)
            for u in await r.api.get_updates(r.gw.telegram.offset, 0):
                await r.gw.telegram.handle_update(u)
                r.gw.telegram.offset = max(r.gw.telegram.offset, int(u["update_id"]) + 1)
            return await said()

        async def said():
            await r.gw.telegram.flush()
            return str(r.api.to(7)[-1])
        assert "The radio confirmed that it is disarmed" in await command("/disarm")
        r.mute = {K.OP_TX_DISARM}
        assert "NOT confirmed by the radio" in (t := await command("/inhibit")) and "TX INHIBITED" in t and "לא אישר" in t
        r.mute.clear()
        await r.stopped(12)
        await asyncio.sleep(.1)
        assert "The radio confirmed" in await said()


def test_the_end_of_an_autonomous_session_closes_the_gate_and_says_why(make_cfg):
    """Both ways to its end, the manager's and the gate's own hard end time (test_autonomy.py covers when they come)."""
    from m17link_vgw.radio.txgate import TxGate
    now = [0.0]
    g = TxGate(False, True, 900, 100, clock=lambda: now[0], enforce_arming=True)
    why = []
    g.on_close = why.append
    g._auto_until = 5.0
    now[0] = 6.0
    g.check()
    assert why == ["autonomy_ended"]


# ---- host contract revision 4: ask right before you send; who answers HD DATA -------------------------------------------------------
async def test_everything_that_is_sent_follows_a_status_request(make_cfg):
    """The simulated radio refuses what comes more than 0.8 s after a request with the next number. Nothing of ours may be refused for that."""
    async with Rig(make_cfg, "asked", hd=True, final=True) as r:
        r.be.adapter.info.capabilities |= K.CAP_VOICE_3200
        await wait_for(lambda: r.gw.hddata.session and r.gw.hddata.session.radio_state() == "listening", timeout=15, what="HELLO")
        res = await r.be.transmit(TxFrame("voice", "GW1TST", FIELD, voice_frames=bytes(16 * 50), voice_mode=3200))
        assert res.ok, res
        r.gw.hddata.send("text", text="by HD DATA")
        await wait_for(lambda: r.be.hd_radio.radio.stats["bursts"] > 0, timeout=20, what="a burst on air")
        mid = r.gw.messages.create(FIELD, "a text", origin="web")["id"]
        await wait_for(lambda: r.msg(mid)["state"] in ("TRANSMITTED", "ACKNOWLEDGED"), timeout=20, what="the text")
        assert r.radio.not_asked == 0


async def test_a_packet_that_was_refused_because_the_question_got_lost_is_tried_again(make_cfg):
    async with Rig(make_cfg, "lostask", final=True) as r:
        real, r.radio.status_asked = r.radio._tx_allowed, None

        def once(lsf, kind=""):  # noqa: ANN001
            r.radio._tx_allowed = real
            r.radio._refuse(12, kind)
            return False
        r.radio._tx_allowed = once
        mid = r.gw.messages.create(FIELD, "again", origin="web")["id"]
        await wait_for(lambda: r.msg(mid)["state"] in ("TRANSMITTED", "ACKNOWLEDGED"), timeout=20, what="sent")
        assert len(r.radio.keyed) == 1 and r.msg(mid)["attempts"] == 1


@hd_here
async def test_the_gateway_answers_hd_data_only_while_its_gate_is_open(make_cfg):
    """INT-01: it says so with RX_ENABLE 2, and takes it back when the gate closes; the radio then answers by itself."""
    k = {"hd": True}
    r = Rig(make_cfg, "int01", arm=False, **k)
    r.cfg.hddata.real_transmit = True
    sim = r.be.hd_radio.radio
    async with r:
        await wait_for(lambda: r.gw.hddata.session and r.gw.hddata.session.radio_state() == "listening", timeout=15, what="HELLO")
        await asyncio.sleep(.6)
        assert sim.rx_on and not sim.host_answers and not r.gw.hddata.session.station.rx.answer
        await r.armed()
        await wait_for(lambda: sim.host_answers, timeout=5, what="the gateway answers")
        assert r.gw.hddata.session.station.rx.answer
        r.gw.disarm_tx("test")
        await wait_for(lambda: not sim.host_answers, timeout=5, what="the radio answers again")
        assert sim.rx_on and not r.gw.hddata.session.station.rx.answer
