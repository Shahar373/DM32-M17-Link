# SPDX-License-Identifier: MIT
"""Half-duplex controller over PlutoRadio over the fake device. HOST only; nothing reaches hardware."""
import threading
import time

import numpy as np
import pytest

from m17link_sdr.hw import fakeiio as F
from m17link_sdr.hw import halfduplex as H
from m17link_sdr.hw import pluto as P

S = H.State


class Sink:
    def __init__(self):
        self.fed, self.disc = [], []

    def feed(self, z):
        self.fed.append(len(z))

    def discontinuity(self, why="gap"):
        self.disc.append(why)


def make(faults=None, allow_tx=True, arm=True, wait=None, **kw):
    dev = F.FakeDevice(faults=faults)
    r = P.PlutoRadio(P.PlutoConfig(sample_rate=1_000_000, buffer_s=0.005), adi_module=F.fake_adi_module(dev),
                     allow_tx=allow_tx, sleep=lambda s: None)
    sink = Sink()
    c = H.HalfDuplexController(r, sink, wait=wait or (lambda t, ev: False), **kw)
    c.connect()
    if arm and allow_tx:
        r.arm()
    return dev, r, sink, c


BURST = np.full(20_000, 0.3 + 0j, np.complex64)      # 20 ms at 1 MS/s


def test_transition_table_is_closed_and_complete():
    assert set(H.TRANSITIONS) == set(S)
    for a, bs in H.TRANSITIONS.items():
        assert bs <= set(S) and a not in bs
    # every state can reach FAULT or is FAULT/DISCONNECTED; TX states can only go forward or to FAULT
    for a in S:
        assert a in (S.FAULT, S.DISCONNECTED) or S.FAULT in H.TRANSITIONS[a]
    assert H.TRANSITIONS[S.TX_ACTIVE] == {S.TX_CLEANUP, S.FAULT}
    assert S.TX_PREPARING not in H.TRANSITIONS[S.INITIALIZING] | H.TRANSITIONS[S.INHIBITED] | H.TRANSITIONS[S.FAULT]


def test_illegal_transition_raises_and_is_logged():
    dev, r, sink, c = make()
    with pytest.raises(H.IllegalTransition):
        c._to(S.TX_ACTIVE, "skip prepare")
    assert c.illegal and c.state == S.RX_READY and "ILLEGAL" in c.log[-1][3]


def test_connect_rx_and_shutdown():
    dev, r, sink, c = make()
    assert c.state == S.RX_READY
    assert c.poll_rx() == 0                       # not streaming yet
    c.start_rx()
    assert c.state == S.RX_ACTIVE and c.poll_rx() == 5000 and sink.fed == [5000]
    c.stop_rx()
    assert c.state == S.RX_READY
    c.shutdown()
    assert c.state == S.DISCONNECTED and not r.is_open and dev.tx_log == []
    assert [x[2] for x in c.log] == ["INITIALIZING", "RX_READY", "RX_ACTIVE", "RX_READY", "DISCONNECTED"]


def test_connect_failure_faults_without_tx():
    dev, r, sink, c = make(faults=F.Faults(unavailable=True), arm=False)
    assert c.state == S.FAULT and "open failed" in c.last_error
    res = c.transmit(BURST, max_airtime_s=1)
    assert not res["ok"] and dev.tx_log == []
    dev.faults.unavailable = False
    assert c.connect() == S.RX_READY                 # FAULT -> DISCONNECTED -> INITIALIZING -> RX_READY


def test_no_tx_during_initializing():
    dev, r, sink, c = make()
    c.state = S.INITIALIZING
    res = c.transmit(BURST, max_airtime_s=1)
    assert not res["ok"] and "INITIALIZING" in res["error"] and dev.tx_log == []


def test_full_tx_cycle_trace_overhead_and_rx_recovery():
    dev, r, sink, c = make()
    c.start_rx()
    c.poll_rx()
    res = c.transmit(BURST, max_airtime_s=1)
    assert res["ok"] and res["transmitted"] and res["airtime_s"] == pytest.approx(0.02)
    assert res["state_trace"] == ["TX_PREPARING", "TX_ACTIVE", "TX_CLEANUP", "RX_RECOVERING", "RX_READY", "RX_ACTIVE"]
    assert set(res["software_overhead_ms"]) == {"rx_pause", "tx_prepare", "tx", "tx_cleanup", "rx_recover"}
    assert len(dev.tx_log) == 1 and dev.tx_log[0]["cyclic"] is False
    assert dev.attrs["tx_hardwaregain_chan0"] == -89.75 and dev.tx_lo_powerdown          # idle again
    assert sink.disc == ["tx"] and c.counters["rx_discarded_after_tx"] == 5000           # stale buffer dropped
    assert c.state == S.RX_ACTIVE


def test_refusals_change_nothing():
    dev, r, sink, c = make(arm=False)
    res = c.transmit(BURST, max_airtime_s=1)
    assert not res["ok"] and res["error"] == "radio not armed"
    r.arm()
    res = c.transmit(BURST, max_airtime_s=0.01)
    assert "exceeds max_airtime_s" in res["error"]
    res = c.transmit(np.zeros(0, np.complex64), max_airtime_s=1)
    assert res["error"] == "empty burst"
    c.inhibit("operator")
    assert c.state == S.INHIBITED
    res = c.transmit(BURST, max_airtime_s=1)
    assert not res["ok"] and "INHIBITED" in res["error"]
    assert dev.tx_log == [] and c.counters["tx_refused"] == 4 and c.state == S.INHIBITED
    c.release_inhibit()
    assert c.state == S.RX_READY and c.transmit(BURST, max_airtime_s=1)["ok"]


def test_rx_continues_while_inhibited():
    dev, r, sink, c = make()
    c.start_rx()
    c.inhibit("tx inhibit line")
    assert c.poll_rx() == 5000
    c.release_inhibit()
    assert c.state == S.RX_ACTIVE


def test_cancel_before_tx():
    dev, r, sink, c = make()
    ev = threading.Event()
    ev.set()
    res = c.transmit(BURST, max_airtime_s=1, cancel_event=ev)
    assert not res["ok"] and dev.tx_log == [] and c.counters["tx_cancelled"] == 1 and c.state == S.RX_READY


def test_cancel_during_prepare_no_tx():
    dev, r, sink, c = make()
    ev = threading.Event()
    orig = c._to

    def to(new, why=""):
        orig(new, why)
        if new == S.TX_PREPARING:
            ev.set()                                # cancelled between RX pause and TX start
    c._to = to
    res = c.transmit(BURST, max_airtime_s=1, cancel_event=ev)
    assert res["error"] == "cancelled before TX" and dev.tx_log == []
    assert res["state_trace"] == ["TX_PREPARING", "TX_CLEANUP", "RX_RECOVERING", "RX_READY"]
    assert dev.attrs["tx_hardwaregain_chan0"] == -89.75


def test_cancel_during_airtime_idles_immediately():
    ev = threading.Event()
    seen = {}

    def wait(t, cancel):
        seen["t"] = t
        cancel.set()
        return True
    dev, r, sink, c = make(wait=wait)
    res = c.transmit(BURST, max_airtime_s=1, cancel_event=ev)
    assert not res["ok"] and res["error"] == "cancelled during TX" and res["transmitted"]
    assert dev.attrs["tx_hardwaregain_chan0"] == -89.75 and dev.tx_lo_powerdown and dev.tx_buffers_live == 0
    assert c.state == S.RX_READY and seen["t"] == pytest.approx(0.02)


def test_real_wait_cancel_from_another_thread():
    dev, r, sink, c = make(wait=H._default_wait)
    ev = threading.Event()
    long_burst = np.full(2_000_000, 0.2 + 0j, np.complex64)      # 2 s of airtime
    threading.Timer(0.1, ev.set).start()
    t0 = time.monotonic()
    res = c.transmit(long_burst, max_airtime_s=3, cancel_event=ev)
    assert time.monotonic() - t0 < 1.0 and res["error"] == "cancelled during TX"
    assert dev.attrs["tx_hardwaregain_chan0"] == -89.75


def test_tx_exception_goes_fault_and_idles():
    dev, r, sink, c = make(faults=F.Faults(tx_error=True))
    res = c.transmit(BURST, max_airtime_s=1)
    assert not res["ok"] and "TX error" in res["error"] and c.state == S.FAULT
    assert res["state_trace"][-1] == "FAULT"
    assert dev.attrs["tx_hardwaregain_chan0"] == -89.75 and dev.tx_lo_powerdown
    assert c.transmit(BURST, max_airtime_s=1)["ok"] is False          # nothing more from FAULT
    assert len(dev.tx_log) == 1


def test_exception_in_wait_goes_fault():
    def wait(t, cancel):
        raise RuntimeError("scheduler died")
    dev, r, sink, c = make(wait=wait)
    res = c.transmit(BURST, max_airtime_s=1)
    assert c.state == S.FAULT and "scheduler died" in res["error"]
    assert dev.attrs["tx_hardwaregain_chan0"] == -89.75 and dev.tx_lo_powerdown


def test_rx_recovery_failure_faults():
    dev, r, sink, c = make(faults=F.Faults(disconnect_after_reads=0, reconnect_fail_times=99))
    r.max_reconnects = 2
    res = c.transmit(BURST, max_airtime_s=1)
    assert not res["ok"] and c.state == S.FAULT and "rx recovery" in c.last_error


def test_rx_device_loss_faults_and_reconnect_reported():
    dev, r, sink, c = make(faults=F.Faults(disconnect_after_reads=2))
    c.start_rx()
    c.poll_rx(), c.poll_rx()
    assert c.poll_rx() == 0 and sink.disc == ["reconnect"] and c.state == S.RX_ACTIVE
    assert ["RX_RECOVERING", "RX_ACTIVE"] == [x[2] for x in c.log][-2:]
    dev.faults.disconnect_after_reads = dev.reads
    dev.faults.reconnect_fail_times = 99
    r.max_reconnects = 1
    c.poll_rx()
    assert c.state == S.FAULT and dev.tx_log == []


def test_no_overlapping_hardware_operations():
    """RX polling and TX from two threads: the radio never sees two calls at once."""
    dev, r, sink, c = make(wait=lambda t, ev: (time.sleep(0.002), False)[1])
    active, peak = [0], [0]
    lock = threading.Lock()

    def wrap(fn):
        def w(*a, **k):
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            try:
                time.sleep(0.0005)
                return fn(*a, **k)
            finally:
                with lock:
                    active[0] -= 1
        return w
    r.read, r.transmit, r.tx_idle = wrap(r.read), wrap(r.transmit), wrap(r.tx_idle)
    c.start_rx()
    stop = threading.Event()

    def rx_loop():
        while not stop.is_set():
            c.poll_rx()
    t = threading.Thread(target=rx_loop)
    t.start()
    oks = [c.transmit(BURST, max_airtime_s=1)["ok"] for _ in range(20)]
    stop.set()
    t.join()
    assert all(oks) and peak[0] == 1 and len(dev.tx_log) == 20 and c.state == S.RX_ACTIVE


def test_lock_timeout_reports_busy():
    dev, r, sink, c = make(lock_timeout_s=0.05)
    got = threading.Event()
    release = threading.Event()

    def hold():
        with c._locked():
            got.set()
            release.wait(2)
    th = threading.Thread(target=hold)
    th.start()
    got.wait(1)
    with pytest.raises(TimeoutError):
        c.transmit(BURST, max_airtime_s=1)
    release.set()
    th.join()
    assert dev.tx_log == []


def test_repeated_connect_shutdown_and_bounded_log():
    dev, r, sink, c = make(log_len=64)
    for _ in range(100):
        c.shutdown()
        c.connect()
        c.start_rx()
        c.poll_rx()
    assert len(c.log) == 64 and c.state == S.RX_ACTIVE and dev.tx_log == []
    c.shutdown()
    assert dev.live_handles == 0 and not c.illegal


def test_status_dict():
    dev, r, sink, c = make()
    st = c.status()
    assert st["state"] == "RX_READY" and st["armed"] and "physical switching latency" in st["note"]
