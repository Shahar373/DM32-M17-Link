# SPDX-License-Identifier: MIT
"""DM32 session/arming policy against the firmware session-hold handoff (docs/post-rc1/GATEWAY_VOICE_HANDOFF.md,
SESSION_HOLD_AND_PTT_LINE.md). SIMULATION / HOST only: a fake clock and the SDK's virtual radio. Says nothing about
the DM32's electrical behaviour or the real firmware (hardware checks H2b/H7/H8).

The conflict: 0.25 s SDK polling vs the adapter's 3 s stale test vs the radio's 30 s session and TX-rights lapse."""
from __future__ import annotations

import asyncio
import time

from test_dm32_line import CFG, Chatty, LineRig  # noqa: F401  (the rig is shared)
from vgw_fakes import wait_for

from m17link.transport import TransportError
from m17link_vgw.radio.dm32.line import IDLE, POST_CALL, QUIET, decide
from m17link_vgw.radio.dm32.session import SessionPolicy, SessionTracker

QUIET_S = CFG.quiet_resume_s + CFG.guard_s


def obs(t: SessionTracker, now, **kw):
    a = {"last_write": None, "last_unsolicited": None, "quiet_s": QUIET_S, "status_at": 0.0, "status_armed": False}
    t.observe(now, **(a | kw))


def armed(t, now, **kw):
    a = {"connected": True, "status_armed": True, "status_at": now, "in_call": False}
    return t.armed(now, **(a | kw))


def test_an_8_second_old_status_still_arms_although_the_adapter_would_call_it_stale():
    t = SessionTracker()
    ok, _ = armed(t, 100.0, status_at=92.0)                       # adapter: stale after 3 s -> armed False
    assert ok
    ok, why = armed(t, 100.0, status_at=80.0)                     # 20 s: beyond the default 15 s
    assert not ok and "not current" in why


def test_no_tx_while_a_call_is_received():
    ok, why = armed(SessionTracker(), 10.0, in_call=True)
    assert not ok and "call" in why


def test_rights_lapse_after_30_s_of_host_silence_and_need_a_newer_armed_status():
    t = SessionTracker()
    obs(t, 0.0, last_write=0.0, status_at=0.0, status_armed=True)
    obs(t, 29.0, last_write=0.0, status_at=0.0, status_armed=True)
    assert not t.lapsed
    obs(t, 30.5, last_write=0.0, status_at=0.0, status_armed=True)
    assert t.lapsed and t.lapses == 1
    assert not armed(t, 30.6, status_at=0.0)[0]
    # the next write/status says 'armed' false (the radio disarmed at the hold): still lapsed
    obs(t, 31.0, last_write=31.0, status_at=31.0, status_armed=False)
    assert t.lapsed
    # the operator confirms on the radio: a status NEWER than the lapse shows armed again
    obs(t, 40.0, last_write=40.0, status_at=40.0, status_armed=True)
    assert not t.lapsed and armed(t, 40.0, status_at=40.0)[0]


def test_a_60_s_call_needs_a_fresh_arm_and_one_keepalive_follows_the_call():
    t = SessionTracker(SessionPolicy(has_hold=True))
    obs(t, 0.0, last_write=0.0, status_at=0.0, status_armed=True)
    for s in range(1, 61):                                        # the radio forwards for 60 s, host silent
        obs(t, float(s), last_write=0.0, last_unsolicited=float(s), status_at=0.0, status_armed=True)
    assert t.lapsed and t.calls == 1
    obs(t, 61.0, last_write=0.0, last_unsolicited=60.0, status_at=0.0, status_armed=True)   # still inside quiet_s? no
    obs(t, 61.0 + QUIET_S, last_write=0.0, last_unsolicited=60.0, status_at=0.0, status_armed=True)
    assert t.keepalive_pending and t.long_calls == 1
    d = decide(61.0 + QUIET_S, CFG, last_unsolicited=60.0, want_fresh_until=0, rx_active=None, last_write=0.0,
               keepalive_pending=True)
    assert d.mode == POST_CALL and d.may_write and d.interval_s <= CFG.answer_window_s + 0.11
    # the keepalive goes out 0.5 s after the end: inside the radio's 2 s window
    obs(t, 62.0, last_write=61.9, last_unsolicited=60.0, status_at=62.0, status_armed=False)
    assert not t.keepalive_pending and t.keepalives_after_call == 1 and t.keepalive_late == 0
    assert t.lapsed                                                # the arm is still required


def test_a_late_keepalive_is_counted():
    t = SessionTracker()
    obs(t, 0.0, last_write=0.0, last_unsolicited=0.0)
    obs(t, 1.0, last_write=0.0, last_unsolicited=0.0)             # call over
    obs(t, 6.0, last_write=5.9, last_unsolicited=0.0)
    assert t.keepalives_after_call == 1 and t.keepalive_late == 1


def test_a_faded_call_without_a_loss_frame_is_closed_by_silence():
    t = SessionTracker()
    for s in (0.0, 0.04, 0.08):
        obs(t, s, last_write=0.0, last_unsolicited=s)
    assert t.call_ended_at is None
    obs(t, 0.08 + QUIET_S + 0.01, last_write=0.0, last_unsolicited=0.08)
    assert t.call_ended_at is not None and t.keepalive_pending


def test_a_radio_restart_lapses_the_rights():
    t = SessionTracker()
    obs(t, 0.0, last_write=0.0, status_at=0.0, status_armed=True, restarts_seen=0)
    obs(t, 1.0, last_write=1.0, status_at=1.0, status_armed=True, restarts_seen=1)
    assert t.lapsed and "restart" in t.lapse_reason


def test_the_warning_for_a_radio_without_session_hold():
    assert "SESSION_HOLD" in SessionTracker(SessionPolicy(has_hold=False)).to_dict()["warning"]
    assert SessionTracker(SessionPolicy(has_hold=True)).to_dict()["warning"] == ""


def test_quiet_then_post_call_then_idle_sequence():
    kw = {"want_fresh_until": 0.0, "rx_active": None, "last_write": 0.0}
    assert decide(10.0, CFG, last_unsolicited=9.9, keepalive_pending=True, **kw).mode == QUIET
    assert decide(10.5, CFG, last_unsolicited=9.9, keepalive_pending=True, **kw).mode == POST_CALL
    assert decide(10.5, CFG, last_unsolicited=9.9, keepalive_pending=False, **kw).mode == IDLE


# ---- the whole backend against the virtual radio, with fault injection ------------------------------------------
async def test_arming_survives_the_gap_between_idle_polls(make_cfg):
    async with LineRig(make_cfg, "s1") as r:
        assert r.gw.arm_tx("test").allowed
        a = r.be.adapter
        await wait_for(lambda: a.state.status.get("armed"), timeout=10, what="radio armed")
        a.state.last_status_at = time.time() - 8.0               # the status is 8 s old (between two idle polls)
        assert a.armed is False                                  # the adapter's 3 s test would refuse
        ok, why = r.be.armed_effective()
        assert ok, why
        assert r.be.device_tx_ready() == (True, "")


async def test_one_keepalive_follows_a_received_call_inside_the_radios_window(make_cfg):
    async with LineRig(make_cfg, "s2") as r:
        c = r.chatty
        await asyncio.sleep(1.0)
        c.streaming.set()
        await asyncio.sleep(1.5)
        n_during = len(c.writes)
        t_end = time.monotonic()
        c.streaming.clear()
        await wait_for(lambda: len(c.writes) > n_during, timeout=3.0, what="keepalive after the call")
        t_first = min(t for t in c.writes if t >= t_end)
        assert t_first - t_end <= 2.0, "the keepalive must come inside the radio's 2 s window"
        assert r.be.watch.counters["writes_while_radio_sending"] == 0
        await wait_for(lambda: r.be.session.keepalives_after_call >= 1, timeout=3.0, what="counted")
        assert r.be.session.keepalive_late == 0
        assert r.be.health()["session"]["calls_seen"] >= 1


async def test_no_tx_during_a_call_even_if_the_radio_is_armed(make_cfg):
    async with LineRig(make_cfg, "s3") as r:
        assert r.gw.arm_tx("test").allowed
        await wait_for(lambda: r.be.adapter.state.status.get("armed"), timeout=10, what="radio armed")
        r.chatty.streaming.set()
        await asyncio.sleep(0.3)
        ok, why = r.be.device_tx_ready()
        assert not ok and "call" in why
        r.chatty.streaming.clear()


async def test_a_transport_error_during_a_call_reconnects_without_a_write_burst(make_cfg):
    async with LineRig(make_cfg, "s4") as r:
        c = r.chatty
        c.streaming.set()
        await asyncio.sleep(0.5)
        base = r.be.watch.counters["writes_while_radio_sending"]
        orig, orig_open = c.read, c.open

        def broken(timeout):
            raise TransportError("cable pulled")
        def gone():
            raise TransportError("no such device")
        c.read, c.open = broken, gone                             # the adapter is unplugged: reads fail, reopen fails
        c.streaming.clear()                                       # the call ended with the cable event
        await wait_for(lambda: r.be.state != "connected", timeout=10, what="link loss seen")
        c.read, c.open = orig, orig_open                          # plugged in again
        await wait_for(lambda: r.be.state == "connected", timeout=40, what="reconnected")
        assert r.be.watch.counters["writes_while_radio_sending"] == base
