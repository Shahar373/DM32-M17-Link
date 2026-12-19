# SPDX-License-Identifier: MIT
"""The TX gate (m17link_vgw.radio.txgate): every rule that stands between a queued message and a keyed transmitter.

Covers: physical + tx_enabled false refuses arming (``tx_disabled``); not armed / arm lapse with an injected clock
(``arm_expired``); transmissions extend the arming; inhibit blocks and disarms, and refuses arming; hourly budget
with a sliding window; device_inhibited / device_ready inputs; the simulator gate; a new gate (as after a restart)
starts disarmed even when the previous one was armed; the gateway persists the inhibit but not the arming.
"""
from __future__ import annotations

from m17link_vgw.radio.txgate import TxGate


class Clock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


def gate(clock=None, *, physical=True, tx_enabled=True, timeout=600, per_hour=120, inhibited=False) -> TxGate:
    return TxGate(physical, tx_enabled, timeout, per_hour, inhibited=inhibited, clock=clock or Clock())


def test_physical_tx_disabled_refuses_arming_and_transmission():
    g = gate(tx_enabled=False)
    d = g.arm("admin")
    assert not d.allowed and d.reason == "tx_disabled"
    assert g.armed is False
    c = g.check()
    assert not c.allowed and c.reason == "tx_disabled"


def test_new_gate_starts_disarmed():
    clk = Clock()
    g1 = gate(clk)
    assert g1.check().reason == "not_armed"
    assert g1.arm("admin").allowed and g1.armed
    assert g1.check().allowed
    g2 = gate(clk)                                   # what a restarted gateway builds: arming is memory-only
    assert g2.armed is False
    assert g2.check().reason == "not_armed"
    assert g2.to_dict()["armed"] is False and g2.to_dict()["armed_by"] == ""


def test_arming_lapses_after_timeout():
    clk = Clock()
    g = gate(clk, timeout=600)
    g.arm("op")
    clk.advance(599)
    assert g.check().allowed
    assert 0 < g.arm_remaining_s() <= 1
    clk.advance(2)
    d = g.check()
    assert not d.allowed and d.reason == "arm_expired"
    assert g.armed is False
    assert g.check().reason == "not_armed"           # lapsed arming is gone, not resumable


def test_transmission_extends_arming():
    clk = Clock()
    g = gate(clk, timeout=600)
    g.arm("op")
    clk.advance(500)
    g.note_tx()
    clk.advance(500)
    assert g.check().allowed                         # 500 s since the last transmission
    clk.advance(101)
    assert g.check().reason == "arm_expired"


def test_inhibit_blocks_disarms_and_refuses_arming():
    clk = Clock()
    g = gate(clk)
    g.arm("op")
    g.set_inhibit(True)
    assert g.armed is False
    assert g.check().reason == "inhibited"
    d = g.arm("op")
    assert not d.allowed and d.reason == "inhibited"
    g.set_inhibit(False)
    assert g.check().reason == "not_armed"           # clearing the inhibit does not re-arm
    assert g.arm("op").allowed


def test_inhibit_applies_to_the_simulator_too():
    g = gate(physical=False, inhibited=True)
    assert g.check().reason == "inhibited"


def test_hourly_budget_sliding_window():
    clk = Clock()
    g = gate(clk, per_hour=3, timeout=86400)
    g.arm("op")
    for _ in range(3):
        assert g.check().allowed
        g.note_tx()
        clk.advance(10)
    d = g.check()
    assert not d.allowed and d.reason == "budget"
    assert g.tx_last_hour() == 3
    clk.advance(3600 - 25)                           # the first one leaves the window
    assert g.check().allowed
    assert g.tx_last_hour() == 2


def test_device_inputs():
    g = gate()
    g.arm("op")
    assert g.check(device_inhibited=True).reason == "device_inhibited"
    d = g.check(device_ready=(False, "waiting for Host TX"))
    assert not d.allowed and d.reason == "device_not_ready" and "Host TX" in d.detail
    assert g.check(device_inhibited=False, device_ready=(True, "")).allowed
    assert g.check(device_inhibited=None).allowed
    # device inhibit beats everything except the gateway's own inhibit
    g2 = gate()
    assert g2.check(device_inhibited=True).reason == "device_inhibited"


def test_simulator_gate_always_allowed_without_arming():
    g = gate(physical=False, tx_enabled=False)
    assert g.armed is True
    assert g.check().allowed and g.check().detail == "simulated"
    assert g.arm("x").allowed
    assert g.arm_remaining_s() is None


def test_simulator_gate_still_has_a_budget():
    clk = Clock()
    g = gate(clk, physical=False, per_hour=1)
    g.note_tx()
    assert g.check().reason == "budget"


def test_gateway_persists_inhibit_but_not_arming(make_cfg):
    from vgw_fakes import FakeRadio

    from m17link_vgw.core.gateway import Gateway
    cfg = make_cfg(radio={"tx_enabled": True})
    gw = Gateway(cfg, backend=FakeRadio(physical=True))
    assert gw.arm_tx("admin").allowed and gw.gate.armed
    gw.db.close()
    gw2 = Gateway(cfg, backend=FakeRadio(physical=True))
    assert gw2.gate.armed is False                   # a reboot comes back disarmed
    gw2.set_inhibit(True, "admin")
    gw2.db.close()
    gw3 = Gateway(cfg, backend=FakeRadio(physical=True))
    assert gw3.gate.inhibited is True                # the inhibit survives the restart
    assert gw3.scheduler.check().reason == "inhibited"
    gw3.db.close()
