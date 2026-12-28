# SPDX-License-Identifier: MIT
"""SIMULATION. The radio ended a call because its data stopped, and with it the permission to send (S8-01): the queue
stops, the role goes back, and the Gateway does not ask for the permission again. The radio's word is put in where the
host software would hand it over; the firmware and SDK side is S3's."""
from __future__ import annotations

import asyncio
import time

import pytest
from fastapi.testclient import TestClient
from test_hd_live_dm32 import codec, ready, rig  # noqa: F401
from vgw_fakes import wait_until

from m17link_hd.liveif import UNIT


def asked_spy(adapter):
    asked, real = [], adapter.request_arm
    adapter.request_arm = lambda: (asked.append(time.monotonic()), real())[1]
    return asked


def test_hd_live_audio_too_late(rig):  # noqa: F811
    gw, app = rig()
    with TestClient(app) as c:
        ready(gw, c)
        v = gw.backend.hdvoice
        wait_until(lambda: v.ask() and not v.state_problem() and not time.sleep(.2), what="V_INFO armed", timeout=15)
        v.open("4X1ABC")
        m = c.post("/api/v1/messages", json={"station": "4X1ABC", "text": "waits"}).json()
        asked = asked_spy(gw.backend.adapter)
        v._tx(v.host.call, "aborted", "audio_too_late", 3, 0)
        wait_until(lambda: not gw.gate.armed, what="disarmed", timeout=5)
        wait_until(lambda: not gw.backend.world.gateway_radio.armed, what="the radio told", timeout=5)
        time.sleep(1.5)
        assert asked == []
        got = c.get(f"/api/v1/messages/{m['id']}").json()
        assert got["state"] == "QUEUED" and got["held"], got                 # taken back, and it waits for a person
        assert gw.backend.reliable_owner_now()[0] == "none"


def test_hd_live_ended_by_the_radio_for_another_reason(rig):  # noqa: F811
    """At the radio's 30 s limit a starved call ends as time_out, and the permission ends with it."""
    gw, app = rig()
    with TestClient(app) as c:
        ready(gw, c)
        v = gw.backend.hdvoice
        wait_until(lambda: v.ask() and not v.state_problem() and not time.sleep(.2), what="V_INFO armed", timeout=15)
        v.open("4X1ABC")
        gw.backend.world.gateway_radio.armed = False
        v._tx(v.host.call, "aborted", "time_out", 700, 0)
        wait_until(lambda: not gw.gate.armed, what="disarmed", timeout=20)


def test_nothing_goes_out_before_the_gateway_has_disarmed(rig):  # noqa: F811
    """S4-22: the word about the late audio reaches the event loop later than the end of the call; a slow computer makes the gap
    long. Nothing that waits may go out in it."""
    gw, app = rig()
    with TestClient(app) as c:
        ready(gw, c)
        v = gw.backend.hdvoice
        wait_until(lambda: v.ask() and not v.state_problem() and not time.sleep(.2), what="V_INFO armed", timeout=15)
        v.open("4X1ABC")
        m = c.post("/api/v1/messages", json={"station": "4X1ABC", "text": "waits"}).json()
        loop = gw.backend._loop
        gw.backend._call = lambda fn, *a: loop.call_soon_threadsafe(loop.call_later, 2.0, fn, *a)      # the gap, made long
        v._tx(v.host.call, "aborted", "audio_too_late", 3, 0)
        wait_until(lambda: not gw.gate.armed, what="disarmed", timeout=8)
        state = lambda: c.get(f"/api/v1/messages/{m['id']}").json()           # the delay above holds back its return too
        wait_until(lambda: state()["state"] == "QUEUED", what="taken back, never sent", timeout=15)
        assert state()["held"], state()


@pytest.mark.parametrize("role", [False, True], ids=["without-the-role", "with-the-role"])
def test_hd_live_ended_by_the_operator_and_the_radio_still_armed(rig, role):  # noqa: F811
    """S8-62: a radio that does not take the permission back itself keeps saying "armed" after its operator broke in."""
    from m17link import kiss as K
    gw, app = rig()
    with TestClient(app) as c:
        ready(gw, c)
        v = gw.backend.hdvoice
        wait_until(lambda: v.ask() and not v.state_problem() and not time.sleep(.2), what="V_INFO armed", timeout=15)
        if role:
            gw.backend.adapter.info.capabilities |= K.CAP_ROLE_AUTO
        asyncio.run_coroutine_threadsafe(gw.backend._hd_open("4X1ABC"), gw.backend._loop).result(10)
        v._tx(v.host.call, "aborted", "local_ptt", 3, 0)
        time.sleep(1.5)
        assert gw.gate.armed == role


@pytest.mark.parametrize("role", [False, True], ids=["without-the-role", "with-the-role"])
def test_hd_live_when_the_radio_falls_silent(rig, role):  # noqa: F811
    """S8-76.5, S8-75: speech goes out and no word comes back: the permission ends, with either radio."""
    from m17link import kiss as K
    gw, app = rig()
    with TestClient(app) as c:
        ready(gw, c)
        v = gw.backend.hdvoice
        wait_until(lambda: v.ask() and not v.state_problem() and not time.sleep(.2), what="V_INFO armed", timeout=15)
        if role:
            gw.backend.adapter.info.capabilities |= K.CAP_ROLE_AUTO
        asyncio.run_coroutine_threadsafe(gw.backend._hd_open("4X1ABC"), gw.backend._loop).result(10)
        v.received = lambda data: None                         # nothing the radio says arrives any more
        deadline = time.monotonic() + 15
        while v.sending and time.monotonic() < deadline:       # the operator goes on speaking
            v.unit(bytes(UNIT))
            time.sleep(.1)
        assert v.result()["reason"] == "radio_silent" and v.result()["given"] > 0, v.result()
        wait_until(lambda: not gw.gate.armed, what="disarmed", timeout=10)


def test_hd_live_given_up_by_the_gateway_itself_keeps_the_permission(rig):  # noqa: F811
    gw, app = rig()
    with TestClient(app) as c:
        ready(gw, c)
        v = gw.backend.hdvoice
        wait_until(lambda: v.ask() and not v.state_problem() and not time.sleep(.2), what="V_INFO armed", timeout=15)
        asyncio.run_coroutine_threadsafe(gw.backend._hd_open("4X1ABC"), gw.backend._loop).result(10)
        v.close(abort=True)
        wait_until(lambda: not v.sending, what="the call over", timeout=15)
        time.sleep(1.0)
        assert v.result()["state"] == "aborted" and gw.gate.armed, v.result()
