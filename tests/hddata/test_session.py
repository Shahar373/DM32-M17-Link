# SPDX-License-Identifier: MIT
"""SIMULATION. The threaded session that the Gateway and Studio use."""
import json
import time

import pytest
from m17link_hd import sim
from m17link_hd.session import SimSession


def until(f, s=15):
    t = time.monotonic() + s
    while time.monotonic() < t:
        if f():
            return True
        time.sleep(.01)
    raise AssertionError("timeout")


@pytest.fixture
def s():
    x = SimSession("N0CALL", speed=None)
    yield x
    x.close()


def test_text_and_reply(s):
    ev = []
    s.on_event(lambda k, i: ev.append((k, i)))
    s.send_text("שלום")
    until(lambda: s.received())
    until(lambda: s.transfers()[0]["final"])
    assert s.transfers()[0]["state"] == "DELIVERED" and s.received()[0]["value"]["text"].endswith("שלום") and s.received()[0]["from"] == "N0CALL-2"
    json.dumps(s.snapshot())
    until(lambda: any(k == "received" for k, _ in ev))
    assert s.snapshot()["label"] == "SIMULATION"


def test_interrupt_resume_and_delete(s):
    s.set_link(None)
    i = s.send_file("a.bin", bytes(5000))
    until(lambda: s.transfers()[0]["final"])
    assert s.transfers()[0]["state"] in ("INTERRUPTED", "UNKNOWN")
    s.set_link("strong")
    s.resume(i)
    until(lambda: s.transfers()[0]["state"] == "DELIVERED")
    s.send_text("x")
    until(lambda: s.received())
    assert s.delete_received(s.received()[0]["id"]) and s.received() == []


def test_noted_air_time():
    air = []
    s = SimSession("N0CALL", speed=None, note_tx=air.append)
    s.send_text("x")
    until(lambda: s.transfers()[0]["final"] and air)
    s.close()
    assert sum(air) == pytest.approx(s.station.stats["tx_air_s"])
    with pytest.raises(RuntimeError):
        s.send_text("y")


def test_real_time_speed():
    s = SimSession("N0CALL", speed=20)
    s.send_text("x")
    until(lambda: s.transfers()[0]["final"])
    assert s.world.now >= .5
    s.close()


def test_loss_curves_are_the_measured_ones():
    assert sim.frame_loss("mcs1", 60) < .01 and sim.frame_loss("mcs3", 41) == 1 and .15 < sim.frame_loss("mcs3", 47) < .35
    t = sim.Trace(50, 4, 1)
    m = sum(10 ** (t.cn0(i / 10) / 10) for i in range(20000)) / 20000
    assert abs(10 * __import__("math").log10(m) - 50) < 1
