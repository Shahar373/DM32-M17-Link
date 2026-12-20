# SPDX-License-Identifier: MIT
"""G1 (SDR hand-off): unknown channel occupancy inhibits transmission.

Every way a channel report can be missing or wrong must block TX, and the queued message must wait, not burn its
attempts: no report (None), a report that is too old, a device that is not connected, a report that is not a yes/no
answer, a report that contradicts itself, a report that raises, and a channel that turns busy while the scheduler
waits out the minimum gap. Covered for the verdict function, the scheduler, the simulator, the Pluto and split-SDR
backends, the demodulator and a DM32 with and without the firmware's channel report (F1).
Labels: HOST (pure functions), SIMULATION (backends against fakes and virtual radios).
"""
from __future__ import annotations

import asyncio
import math
import sys

import numpy as np
import pytest
from vgw_fakes import FakeRadio, fake_adi_module, wait_for

from m17link_vgw.events import EventBus
from m17link_vgw.radio.base import CHANNEL_MAX_AGE_S, ChannelState, RadioBackend, TxFrame, channel_verdict
from m17link_vgw.radio.scheduler import RadioScheduler, TxRefused, TxRejected
from m17link_vgw.radio.txgate import TxGate


# ---- the verdict --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("cs, code", [
    (None, "channel_unknown"),                                                        # no report object at all
    ("idle", "channel_unknown"),                                                      # not a ChannelState
    (ChannelState(None, "x"), "channel_unknown"),                                     # "don't know"
    (ChannelState(None, "x", age_s=0.0, state="IDLE"), "channel_unknown"),            # an age does not make it known
    (ChannelState(False, "x"), "channel_stale"),                                      # idle, but no measurement age
    (ChannelState(False, "x", age_s=CHANNEL_MAX_AGE_S + 0.01, state="IDLE"), "channel_stale"),
    (ChannelState(False, "x", age_s=math.nan, state="IDLE"), "channel_stale"),
    (ChannelState(False, "x", age_s=-1.0, state="IDLE"), "channel_stale"),
    (ChannelState(False, "x", age_s="0", state="IDLE"), "channel_stale"),
    (ChannelState(0, "x", age_s=0.0, state="IDLE"), "channel_inconsistent"),         # 0 is not False
    (ChannelState("no", "x", age_s=0.0), "channel_inconsistent"),
    (ChannelState(False, "x", age_s=0.0, rx_active=1), "channel_inconsistent"),
    (ChannelState(False, "dm32", age_s=0.1, state="IDLE", rx_active=True), "channel_inconsistent"),
    (ChannelState(False, "x", age_s=0.0, state="OTHER_ACTIVITY"), "channel_inconsistent"),
    (ChannelState(False, "x", age_s=0.0, state="M17_DETECTED"), "channel_inconsistent"),
    (ChannelState(True, "x", age_s=0.0, state="M17_DETECTED"), "channel_busy"),
    (ChannelState(True, "x", age_s=99.0), "channel_stale"),                           # old "busy" is still not fresh
])
def test_only_a_fresh_consistent_idle_is_clear(cs, code):
    clear, got, why = channel_verdict(cs)
    assert (clear, got) == (False, code), why
    assert why


@pytest.mark.parametrize("cs", [ChannelState(False, "x", age_s=0.0),
                                ChannelState(False, "x", age_s=CHANNEL_MAX_AGE_S, state="IDLE"),
                                ChannelState(False, "dm32", age_s=0.4, state="IDLE", rx_active=False)])
def test_fresh_idle_is_clear(cs):
    assert channel_verdict(cs) == (True, "", "")


def test_base_backend_knows_nothing_and_blocks():
    class Bare(RadioBackend):
        kind = "bare"

        def identity(self): ...
        def capabilities(self): ...
        async def start(self): ...
        async def stop(self): ...
        async def transmit(self, frame): ...
    b = Bare()
    assert b.channel_state().busy is None
    assert b.channel_busy() is True
    assert b.health()["channel"]["verdict"] == "channel_unknown"


def test_a_report_that_raises_is_busy_not_clear():
    b = FakeRadio()
    b.channel_report = lambda: (_ for _ in ()).throw(RuntimeError("driver gone"))
    assert b.channel_busy() is True
    assert b.health()["channel"]["clear"] is False


# ---- the scheduler -------------------------------------------------------------------------------------------------------
def make(be, timeout=0.3, gap=0.0):
    g = TxGate(be.physical, True, 600, 1000)
    return RadioScheduler(be, g, EventBus(), max_tx_seconds=10.5, max_voice_seconds=31.0, min_gap_s=gap,
                          channel_clear_timeout_s=timeout), g


def text(ref="m1"):
    return TxFrame("text", "GW1TST", "4X1ABC", text="hello", ref=ref)


@pytest.mark.parametrize("setup, code", [
    (lambda b: setattr(b, "busy", None), "channel_unknown"),
    (lambda b: setattr(b, "channel_age", CHANNEL_MAX_AGE_S * 5), "channel_stale"),
    (lambda b: setattr(b, "channel_report", ChannelState(False, "x", age_s=0.0, rx_active=True)),
     "channel_inconsistent"),
    (lambda b: setattr(b, "channel_report", lambda: 1 / 0), "channel_unknown"),
])
async def test_scheduler_never_keys_up_without_a_clear_channel(setup, code):
    be = FakeRadio(physical=True)
    setup(be)
    s, g = make(be)
    assert g.arm("op").allowed
    s.start()
    try:
        with pytest.raises(TxRefused) as ei:            # a reason to wait (not an attempt), like a radio that is down
            await s.submit(text())
        assert ei.value.decision.reason == code
        assert be.transmissions == []
        assert s.stats["channel_unknown_refusals"] == 1
        assert s.check(channel=True).reason == code      # the services see it before they submit
    finally:
        await s.stop()


async def test_check_without_channel_does_not_look():
    """The dashboard's tx_check must not make a DM32 poll faster: only the services ask with channel=True."""
    be = FakeRadio(physical=True)
    be.busy = None
    s, g = make(be)
    assert g.arm("op").allowed
    assert s.check().allowed
    assert s.check(channel=True).reason == "channel_unknown"


async def test_channel_that_turns_busy_during_the_gap_is_waited_for():
    be = FakeRadio(physical=True)
    calls = {"n": 0}

    def busy():
        calls["n"] += 1
        return calls["n"] in (2, 3, 4)                   # clear, then busy right after the gap, then clear again
    be.busy_fn = busy
    s, g = make(be, timeout=2.0, gap=0.05)
    assert g.arm("op").allowed
    s.start()
    try:
        r = await s.submit(text())
        assert r.ok and len(be.transmissions) == 1
        assert calls["n"] >= 5                           # it looked again before key-up and waited
    finally:
        await s.stop()


async def test_busy_channel_is_still_an_attempt_and_times_out():
    be = FakeRadio(physical=True)
    be.busy = True
    s, g = make(be, timeout=0.2)
    assert g.arm("op").allowed
    s.start()
    try:
        with pytest.raises(TxRejected) as ei:
            await s.submit(text())
        assert ei.value.code == "channel_busy" and be.transmissions == []
    finally:
        await s.stop()


async def test_message_waits_and_keeps_its_attempts_while_the_channel_is_unknown(make_cfg):
    from m17link_vgw.core.gateway import Gateway
    be = FakeRadio(physical=True)
    be.busy = None
    cfg = make_cfg("g1", radio={"tx_enabled": True, "channel_clear_timeout_s": 0.2})
    gw = Gateway(cfg, backend=be)
    await gw.start()
    try:
        assert gw.arm_tx("admin").allowed
        m = gw.messages.create("4X1ABC", "waits for a known channel", origin="web")
        q = await wait_for(lambda: (gw.messages.get(m["id"]) or {}).get("error") == "waiting: channel_unknown"
                           and gw.messages.get(m["id"]), what="waiting: channel_unknown")
        await asyncio.sleep(0.5)
        q = gw.messages.get(m["id"])
        assert q["state"] == "QUEUED" and q["attempts"] == 0 and be.transmissions == []
        be.busy = False                                  # the receiver measures the channel: idle
        await wait_for(lambda: gw.messages.get(m["id"])["state"] == "TRANSMITTED", what="sent once known")
        assert len(be.transmissions) == 1
    finally:
        await gw.stop()


# ---- the simulator ------------------------------------------------------------------------------------------------------
async def test_simulator_reports_and_injects_channel_faults(make_cfg):
    from m17link_vgw.radio.simulator import SimulatorBackend
    be = SimulatorBackend(make_cfg("s1"))
    await be.start()
    try:
        assert channel_verdict(be.channel_state())[0] is True
        for fault, code in (("unknown", "channel_unknown"), ("stale", "channel_stale"),
                            ("inconsistent", "channel_inconsistent"), ("busy", "channel_busy")):
            be.channel_fault = fault
            assert channel_verdict(be.channel_state())[1] == code
        be.channel_fault = "raise"
        assert be.channel_busy() is True
        be.channel_fault = ""
        be.set_link(False)                                       # radio link down: the receiver is not running
        await wait_for(lambda: be.state == "reconnecting", what="sim link down")
        assert channel_verdict(be.channel_state())[1] == "channel_unknown"
    finally:
        await be.stop()


# ---- Pluto / split SDR: a receiver that is not running is unknown --------------------------------------------------------
async def test_pluto_channel_unknown_until_the_receiver_runs(make_cfg, monkeypatch):
    from m17link_vgw.radio.pluto import PlutoBackend
    monkeypatch.setitem(sys.modules, "adi", fake_adi_module())
    cfg = make_cfg("pl", radio={"backend": "pluto", "pluto": {"sample_rate": 1_000_000, "lo_offset_hz": 100_000}})
    be = PlutoBackend(cfg)
    assert channel_verdict(be.channel_state())[1] == "channel_unknown"          # not started
    await be.start()
    try:
        await wait_for(lambda: be.state == "connected", what="Pluto connected")
        be.set_state("reconnecting", "USB gone")                                 # a disconnected device
        assert channel_verdict(be.channel_state())[1] == "channel_unknown"
    finally:
        await be.stop()
    assert channel_verdict(be.channel_state())[1] == "channel_unknown"          # stopped


def test_split_sdr_channel_unknown_when_not_running(make_cfg):
    from m17link_vgw.radio.split_sdr import SplitSdrBackend
    be = SplitSdrBackend(make_cfg("sp", radio={"backend": "split_sdr"}))
    assert channel_verdict(be.channel_state())[1] == "channel_unknown"


# ---- the demodulator ----------------------------------------------------------------------------------------------------
def test_demodulator_is_unknown_before_iq_and_stale_after_it_stops():
    from m17link_vgw.radio.modem import M17Demodulator
    d = M17Demodulator(250_000, 50_000, lambda f: None)
    assert channel_verdict(d.channel_state())[1] == "channel_unknown"
    rng = np.random.default_rng(1)
    noise = ((rng.standard_normal(250_000) + 1j * rng.standard_normal(250_000)) * 0.01).astype(np.complex64)
    d.feed(noise)
    clear, code, why = channel_verdict(d.channel_state())
    assert clear, (code, why)                                       # noise only, just measured: idle
    if d.modem:
        d.activity.wall -= 10                                       # the SDR detector's last measurement is old
    else:
        d._last_feed -= 10                                          # the IQ stopped (USB stall, thread stuck)
    assert channel_verdict(d.channel_state())[1] in ("channel_stale", "channel_unknown")
    d.blank(1000)                                                   # our own transmission
    if d.modem:
        assert channel_verdict(d.channel_state())[1] == "channel_unknown"   # the floor must be learned again
    d.close()


# ---- DM32: the firmware's own report (F1), or nothing ---------------------------------------------------------------------
async def test_dm32_rc1_firmware_without_channel_report_never_transmits(make_cfg):
    from test_backends import Dm32Rig
    async with Dm32Rig(make_cfg, auto=True, sub="g1rc1", report_channel=False) as r:
        gw = r.gw
        assert not r.be.capabilities().channel_occupancy
        assert gw.arm_tx("test").allowed
        m = gw.messages.create("4X1ABC", "RC1: channel unknown", origin="web")
        q = await wait_for(lambda: (gw.messages.get(m["id"]) or {}).get("error") == "waiting: channel_unknown"
                           and gw.messages.get(m["id"]), timeout=10, what="waiting: channel_unknown")
        await asyncio.sleep(1.0)
        q = gw.messages.get(m["id"])
        assert q["state"] == "QUEUED" and q["attempts"] == 0
        assert r.world.gateway_radio.c.tx_bursts == 0                    # nothing reached the virtual radio's air
        assert "F1" in r.be.channel_state().detail


async def test_dm32_disconnected_is_unknown(make_cfg):
    from test_backends import Dm32Rig
    async with Dm32Rig(make_cfg, auto=True, sub="g1dc") as r:
        await wait_for(lambda: channel_verdict(r.be.channel_state())[0], timeout=10, what="F1 report: clear")
        r.world.unplug_gateway(True)                                     # the cable is pulled
        await wait_for(lambda: channel_verdict(r.be.channel_state())[1] in ("channel_unknown", "channel_stale"),
                       timeout=15, what="unknown after the cable is pulled")
