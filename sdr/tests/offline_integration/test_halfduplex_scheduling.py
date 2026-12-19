# SPDX-License-Identifier: MIT
"""[REAL HalfDuplexController/ModemReceiver + REFERENCE-DOUBLE LBT gate] OFFLINE integration: half-duplex scheduling with the REAL HalfDuplexController, PlutoRadio over the fake IIO device,
the REAL ModemReceiver and ActivityDetector, and a reference LBT scheduler (refmodel.LbtScheduler). Receiver-filtered
synthetic noise (rxfilter) with an occupied-channel episode. SIMULATION/SYNTHETIC; no hardware, no RF."""
import numpy as np
import pytest

pytest.importorskip("m17link.core")

from m17link_sdr import activity, rxfilter  # noqa: E402
from m17link_sdr.hw import fakeiio as F  # noqa: E402
from m17link_sdr.hw import halfduplex as H  # noqa: E402
from m17link_sdr.hw import pluto as P  # noqa: E402
from m17link_sdr.modem_rx import ModemReceiver  # noqa: E402

from .refmodel import LbtScheduler  # noqa: E402

RATE, OFF = 1_000_000, 50_000.0
BURST = np.full(40_000, 0.3 + 0j, np.complex64)         # 40 ms own transmission


class RxSink:
    def __init__(self, rx):
        self.rx = rx

    def feed(self, z):
        self.rx.feed(z)

    def discontinuity(self, why="gap"):
        self.rx.discontinuity(why)


def world(seconds, occupied=(), bw=200e3, lo_offset=OFF):
    z = rxfilter.filtered_noise(int(seconds * RATE), RATE, bw, lo_offset_hz=lo_offset, sigma=0.01, seed=4)
    t = np.arange(len(z)) / RATE
    for a, b in occupied:                                 # another station: a carrier in the channel
        m = (t >= a) & (t < b)
        z[m] += (0.02 * np.exp(2j * np.pi * (lo_offset + 1500) * t[m])).astype(np.complex64)
    return z


def build(z, lo_offset=OFF):
    dev = F.FakeDevice(signal=F.ArraySignal(z))
    radio = P.PlutoRadio(P.PlutoConfig(sample_rate=RATE, buffer_s=0.005), adi_module=F.fake_adi_module(dev),
                         allow_tx=True, sleep=lambda s: None)
    rx = ModemReceiver(RATE, lo_offset, label="SYNTHETIC")
    ctl = H.HalfDuplexController(radio, RxSink(rx), wait=lambda t, ev: False)
    ctl.connect()
    radio.arm()
    ctl.start_rx()
    sig = {"t": 0.0}
    det = activity.ActivityDetector(RATE, clock=lambda: sig["t"]).attach(rx)
    rx.segment_listeners.append(lambda e, en, m: sig.__setitem__("t", e / RATE))
    return dev, ctl, rx, det, sig


def run_until(ctl, sig, t_end, sched=None, want_tx=None, tx_log=None):
    """Pump RX; when ``want_tx`` (request time) has passed and the gate says clear, transmit once."""
    sent = None
    while sig["t"] < t_end:
        if ctl.poll_rx() == 0:
            break
        if want_tx is not None and sent is None and sig["t"] >= want_tx and sched.clear_to_talk(sig["t"]):
            res = ctl.transmit(BURST, max_airtime_s=0.5, sample_rate=RATE)
            sent = {"t": sig["t"], "ok": res["ok"], "res": res}
    return sent


def test_double_lbt_tx_waits_for_an_occupied_channel_then_goes_and_rx_recovers():
    dev, ctl, rx, det, sig = build(world(6.0, occupied=[(0.5, 1.0)]))
    sched = LbtScheduler(det, rx)
    sent = run_until(ctl, sig, 5.0, sched, want_tx=0.8)
    assert sent and sent["ok"], sent
    assert sent["t"] > 1.0 + det.hang_s            # not during the other station's carrier or its hang
    assert len(dev.tx_log) == 1
    t_tx = sent["t"]
    run_until(ctl, sig, t_tx + 1.5)
    assert det.state == activity.IDLE and rx.m["floor_reliable"]    # RX recovered and the channel reads clear again
    assert rx.m["floor_resets"] == 0
    assert ctl.status()["state"] in (H.State.RX_ACTIVE.value, "RX_ACTIVE")


def test_double_lbt_never_transmits_while_occupied_even_if_requested_early():
    dev, ctl, rx, det, sig = build(world(4.0, occupied=[(0.2, 4.0)]))
    sched = LbtScheduler(det, rx)
    sent = run_until(ctl, sig, 3.5, sched, want_tx=0.3)
    assert sent is None and dev.tx_log == []                         # the request expires; nothing was radiated


def test_double_lbt_unknown_channel_is_busy_the_filter_edge_channel_never_transmits():
    # channel on the filter edge: the reference cannot be trusted -> UNKNOWN -> LBT refuses (G1)
    z = world(4.0, bw=200e3, lo_offset=100_000.0)
    dev, ctl, rx, det, sig = build(z, lo_offset=100_000.0)
    sched = LbtScheduler(det, rx)
    sent = run_until(ctl, sig, 3.5, sched, want_tx=0.3)
    assert rx.m["floor_reliable"] is False
    assert sent is None and dev.tx_log == []


def test_double_lbt_gain_change_reads_unknown_then_the_gate_reopens():
    dev, ctl, rx, det, sig = build(world(5.0))
    sched = LbtScheduler(det, rx)
    run_until(ctl, sig, 1.0)
    assert sched.clear_to_talk(sig["t"]) or det.state == activity.IDLE
    rx.notify_gain_change()
    ctl.poll_rx()
    assert det.busy() and not sched.clear_to_talk(sig["t"])           # UNKNOWN right after a gain write
    t0, opened = sig["t"], None
    while sig["t"] < t0 + 2.0 and ctl.poll_rx():
        if sched.clear_to_talk(sig["t"]):
            opened = sig["t"]
            break
    assert opened is not None and opened - t0 < 1.5                    # reopens within the relearn + quiet time


def test_double_lbt_long_steady_carrier_is_never_cleared_while_present_and_errs_on_the_busy_side():
    """CHARACTERISATION (SYNTHETIC): a steady non-M17 carrier longer than the AFC re-estimates is adopted as background.
    LBT must still never see a clear channel while it is present; after it ends the detector may flicker busy for a few
    seconds (safe direction: a delayed transmission, never a collision). Finding recorded in the integration notes."""
    dev, ctl, rx, det, sig = build(world(6.0, occupied=[(0.5, 1.5)]))
    sched = LbtScheduler(det, rx)
    while sig["t"] < 5.0 and ctl.poll_rx():
        if 0.6 < sig["t"] < 1.5:
            assert not sched.clear_to_talk(sig["t"]), sig["t"]
    assert dev.tx_log == []
