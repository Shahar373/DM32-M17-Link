# SPDX-License-Identifier: MIT
"""DM32 serial-line discipline (radio/dm32/line.py): the cable's host data line is the radio's PTT line, and the
firmware session found (PR #26, source review, untested on a DM32) that traffic in both directions at once latched
that line on another radio. Polling every 250 ms during a received call is therefore not assumed safe.

Covered: the pure rule (``decide``), the wire recorder (``LineWatch``), and the whole backend against the SDK's
virtual radio (m17link.peer_sim) while the radio sends a stream of unsolicited KISS frames every 40 ms, as it does
while it forwards a received M17 call: the gateway writes nothing until the line is quiet, a message submitted
meanwhile waits, and is sent afterwards. SIMULATION: says nothing about the DM32's electrical behaviour (H3).
"""
from __future__ import annotations

import asyncio
import threading
import time

import pytest
from vgw_fakes import wait_for

from m17link_vgw.radio.dm32.line import IDLE, PRE_TX, QUIET, RX_ACTIVE, LineConfig, LineState, LineWatch, decide

CFG = LineConfig()


def d(now, **kw):
    a = {"last_unsolicited": None, "want_fresh_until": 0.0, "rx_active": None, "last_write": None} | kw
    return decide(now, CFG, **a)


# ---- the rule ------------------------------------------------------------------------------------------------------
def test_idle_polls_slowly_and_well_inside_the_session():
    r = d(100.0)
    assert (r.mode, r.may_write) == (IDLE, True)
    assert r.interval_s == CFG.idle_interval_s and r.interval_s <= CFG.session_s / 3


def test_idle_interval_is_bounded_by_the_session():
    r = decide(0.0, LineConfig(idle_interval_s=60.0, session_s=9.0), last_unsolicited=None, want_fresh_until=0,
               rx_active=None, last_write=None)
    assert r.interval_s == 3.0


def test_pre_tx_polls_faster_but_not_faster_than_the_answer_window():
    r = d(100.0, want_fresh_until=101.0)
    assert (r.mode, r.interval_s) == (PRE_TX, 0.5)
    r = decide(100.0, LineConfig(pre_tx_interval_s=0.01), last_unsolicited=None, want_fresh_until=101.0,
               rx_active=None, last_write=None)
    assert r.interval_s >= CFG.answer_window_s + 0.1


def test_rx_active_polls_slowly_even_when_a_transmission_waits():
    r = d(100.0, rx_active=True, want_fresh_until=101.0)
    assert (r.mode, r.may_write, r.interval_s) == (RX_ACTIVE, True, 2.0)


@pytest.mark.parametrize("ago,quiet", [(0.0, True), (0.39, True), (0.41, False), (5.0, False)])
def test_quiet_after_the_radio_speaks_on_its_own(ago, quiet):
    r = d(100.0, last_unsolicited=100.0 - ago, want_fresh_until=101.0, rx_active=True)
    assert (r.mode == QUIET) is quiet
    assert r.may_write is not quiet
    if quiet:
        assert r.interval_s == float("inf")


def test_line_state_counts_quiet_periods():
    st = LineState()
    st.note(d(0.0), 0.0)
    st.note(d(1.0, last_unsolicited=1.0), 1.0)
    st.note(d(1.2, last_unsolicited=1.0), 1.2)
    st.note(d(2.0, last_unsolicited=1.0), 2.0)
    x = st.to_dict()
    assert x["quiet_periods"] == 1 and x["quiet_s"] == 1.0 and x["mode"] == IDLE
    assert x["session_retention"] is False


# ---- the wire recorder ---------------------------------------------------------------------------------------------
class Wire:
    is_open = True

    def __init__(self):
        self.rx = []
        self.tx = []

    def open(self): ...
    def close(self): ...

    def write(self, b):
        self.tx.append(b)

    def read(self, timeout):
        return self.rx.pop(0) if self.rx else b""


def test_watch_tells_answers_from_unsolicited_bytes():
    t = [0.0]
    w = LineWatch(Wire(), CFG, clock=lambda: t[0])
    w.write(b"\xc0req\xc0")
    t[0] = 0.05
    w.inner.rx.append(b"\xc0answer\xc0")
    assert w.read(0.1)
    assert w.last_unsolicited is None                           # inside the answer window: our request's answer
    t[0] = 1.0
    w.inner.rx.append(b"\xc0stream\xc0")
    w.read(0.1)
    assert w.last_unsolicited == 1.0 and w.counters["unsolicited_reads"] == 1
    t[0] = 1.1
    w.write(b"x")                                               # a write while the radio sends: counted as evidence
    assert w.counters["writes_while_radio_sending"] == 1
    t[0] = 2.0
    w.write(b"y")
    assert w.counters["writes_while_radio_sending"] == 1
    s = w.snapshot()
    assert s["counters"]["writes"] == 3 and s["since_unsolicited_s"] == 1.0
    assert w.describe() == "Wire"


# ---- the backend against the virtual radio -------------------------------------------------------------------------
class Chatty:
    """PeerTransport plus a forwarded 'stream': while ``streaming`` is set, a port-2 KISS frame every 40 ms, as the
    radio sends while it forwards a received M17 call. Records when the gateway's bytes reach the radio."""

    def __init__(self, inner):
        self.inner = inner
        self.streaming = threading.Event()
        self._next = 0.0
        self.writes: list[float] = []

    @property
    def is_open(self):
        return self.inner.is_open

    def open(self):
        self.inner.open()

    def close(self):
        self.inner.close()

    def describe(self):
        return "chatty-peer"

    def write(self, b):
        self.writes.append(time.monotonic())
        self.inner.write(b)

    def read(self, timeout):
        now = time.monotonic()
        if self.streaming.is_set() and now >= self._next:
            self._next = now + 0.04
            return b"\xc0\x20" + bytes(16) + b"\xc0"
        return self.inner.read(timeout)


class LineRig:
    def __init__(self, make_cfg, sub):
        from m17link.peer_sim import PeerTransport
        from m17link_gateway.simworld import SimWorld

        from m17link_vgw.core.gateway import Gateway
        from m17link_vgw.radio.dm32 import Dm32SerialBackend
        self.cfg = make_cfg(sub, radio={"backend": "dm32", "tx_enabled": True})
        self.world = SimWorld("GW1TST", ["4X1ABC"], seed=3, gateway_operator_auto=True,
                              gateway_radio={"report_channel": True})
        self.chatty: Chatty | None = None

        def factory():
            self.chatty = Chatty(PeerTransport(self.world.gateway_radio))
            return self.chatty
        self.be = Dm32SerialBackend(self.cfg, transport_factory=factory, describe="peer_sim", device_simulated=True)
        self.gw = Gateway(self.cfg, backend=self.be)

    async def __aenter__(self):
        async def ticker():
            while True:
                self.world.tick()
                await asyncio.sleep(0.02)
        self._tick = asyncio.create_task(ticker())
        await self.gw.start()
        await wait_for(lambda: self.be.state == "connected", timeout=10, what="DM32 connected")
        return self

    async def __aexit__(self, *a):
        self._tick.cancel()
        await self.gw.stop()
        self.world.close()


async def test_no_write_while_the_radio_forwards_a_stream_and_the_message_waits(make_cfg):
    async with LineRig(make_cfg, "l1") as r:
        gw, c = r.gw, r.chatty
        assert gw.arm_tx("test").allowed
        await asyncio.sleep(0.5)
        c.streaming.set()
        t_start = time.monotonic()
        await asyncio.sleep(0.2)
        m = gw.messages.create("4X1ABC", "during a received call", origin="web")
        await asyncio.sleep(2.3)
        t_end = time.monotonic()
        c.streaming.clear()
        # nothing reached the radio while it was sending to us (a write already in flight when the first
        # unsolicited frame arrived is allowed for one answer window)
        during = [t for t in c.writes if t_start + CFG.answer_window_s < t < t_end]
        assert during == []
        assert r.be.watch.counters["writes_while_radio_sending"] == 0
        assert gw.messages.get(m["id"])["state"] == "QUEUED"
        assert r.be.health()["line"]["quiet_periods"] >= 1
        done = await wait_for(lambda: gw.messages.get(m["id"])["state"] in ("TRANSMITTED", "ACKNOWLEDGED")
                              and gw.messages.get(m["id"]), timeout=20, what="sent after the stream")
        assert done["attempts"] == 1
        first_after = min(t for t in c.writes if t >= t_end)
        assert first_after - t_end >= CFG.quiet_resume_s + CFG.guard_s - 0.05
        assert r.be.watch.counters["writes_while_radio_sending"] == 0


async def test_idle_line_is_polled_slowly(make_cfg):
    async with LineRig(make_cfg, "l2") as r:
        await asyncio.sleep(4.5)       # settle: the connect-time arm request opens one 3 s pre-TX polling window
        n0 = len(r.chatty.writes)
        await asyncio.sleep(4.0)
        # 0.25 s polling (the SDK default) would be 16 requests; the idle rule allows one every 10 s
        assert len(r.chatty.writes) - n0 <= 2
        h = r.be.health()["line"]
        assert h["mode"] == IDLE and h["rules"]["idle_interval_s"] == 10.0
