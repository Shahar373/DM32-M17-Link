# SPDX-License-Identifier: MIT
"""CR-002 (cancel with OP_ABORT) and CR-005 (a transfer ends when the radio has finished) in the SDK's stream
bearer, through the real KissClient and two virtual radios. PROTOCOL SIMULATION, real time."""
import pathlib
import sys
import threading
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import kiss as K, peer_sim as S  # noqa: E402
from m17link.bearer import TransferState  # noqa: E402
from m17link.client import KissClient  # noqa: E402
from m17link.data_only import DataOnly  # noqa: E402

DATA = bytes(range(256)) * 4          # 1024 B, 65 frames, ~2.7 s on air


class Rig:
    def __init__(self, arm=True, **radio_kw):
        self.medium, self.ra, self.rb = S.pair("N0AAA", "N0BBB", **radio_kw)
        self.ca = KissClient(S.PeerTransport(self.ra), reconnect_attempts=1, reconnect_backoff=0.01).start()
        self.cb = KissClient(S.PeerTransport(self.rb)).start()
        self.la = DataOnly(self.ca, "N0AAA", completion_margin_s=0.5).open()
        self.lb = DataOnly(self.cb, "N0BBB").open()
        if arm:
            self.ra.armed = True
        self.stream_writes = 0
        self.hooks = {}                     # stream frame count -> callable
        orig = self.ca.send_frame

        def send_frame(port, payload, cmd=K.CMD_DATA):
            orig(port, payload, cmd)
            if port == K.PORT_STREAM and cmd == K.CMD_DATA:
                self.stream_writes += 1
                h = self.hooks.pop(self.stream_writes, None)
                if h:
                    h()
        self.ca.send_frame = send_frame

    def close(self):
        for x in (self.la, self.lb, self.ca, self.cb):
            x.close()

    def wait_idle(self, timeout=3.0):
        end = time.monotonic() + timeout
        while self.ra.burst is not None and time.monotonic() < end:
            time.sleep(0.01)
        return self.ra.burst is None


@pytest.fixture
def rig():
    r = Rig()
    yield r
    r.close()


def _next_transfer_is_clean(r):
    t = r.la.submit("N0BBB", b"after")
    assert t.wait(10) and t.state == TransferState.SENT, t.error
    end = time.monotonic() + 2
    while time.monotonic() < end:
        d = r.lb.receive(0.1)
        if d is not None and d.payload == b"after":
            return
    raise AssertionError("the transfer after the cancel did not arrive")


# ---- CR-002: cancel at every point --------------------------------------------------------------------------------
def test_cancel_before_transmission_never_keys(rig):
    gate = threading.Event()
    rig.hooks[1] = gate.wait                     # hold the first transfer's LSF write until we have queued the second
    t1 = rig.la.submit("N0BBB", b"first")
    t2 = rig.la.submit("N0BBB", DATA)
    t2.cancel()
    gate.set()
    assert t1.wait(10) and t2.wait(10)
    assert t1.state == TransferState.SENT and t2.state == TransferState.CANCELLED
    assert rig.ra.c.tx_bursts == 1 and "started" not in t2.milestones


@pytest.mark.parametrize("point", ["after_lsf", "first_frame", "middle", "last_frame"])
def test_cancel_during_the_stream_aborts_the_radio(rig, point):
    n = -(-(len(DATA) + 4) // 16)
    t = {}
    at = {"after_lsf": 1, "first_frame": 2, "middle": n // 2, "last_frame": n}[point]
    rig.hooks[at] = lambda: t["t"].cancel()
    t["t"] = rig.la.submit("N0BBB", DATA)
    assert t["t"].wait(10)
    x = t["t"]
    assert x.state == TransferState.CANCELLED, (x.state, x.error)
    assert x.info["abort"].startswith("confirmed")
    assert rig.wait_idle(1.0)                    # the radio stopped (OP_ABORT), it did not air the rest
    assert rig.ra.c.protocol_violations == 0     # no legacy empty frame
    assert rig.lb.receive(0.5) is None           # nothing complete arrived
    _next_transfer_is_clean(rig)


def test_cancel_while_the_radio_drains(rig):
    t = rig.la.submit("N0BBB", DATA)
    end = time.monotonic() + 10
    while "frames_handed" not in t.milestones and time.monotonic() < end:
        time.sleep(0.005)
    t.cancel()
    assert t.wait(5) and t.state == TransferState.CANCELLED
    assert t.info["abort"].startswith("confirmed") and rig.wait_idle(1.0)
    _next_transfer_is_clean(rig)


def test_cancel_with_a_queued_transfer_behind_it(rig):
    """Cancelling one transfer does not cancel or start anything else on its own: the queued one was submitted
    explicitly and is sent next, after the radio has stopped."""
    t1 = rig.la.submit("N0BBB", DATA)
    t2 = rig.la.submit("N0BBB", b"queued")
    rig.hooks[10] = t1.cancel
    assert t1.wait(10) and t2.wait(10)
    assert t1.state == TransferState.CANCELLED and t2.state == TransferState.SENT
    assert t2.milestones["started"] >= t1.milestones["aborted"]
    assert rig.ra.c.tx_refused == 0


def test_cancel_on_a_tnc_without_the_extension_is_reported_unconfirmed():
    r = Rig(control_ext=False)
    try:
        t = r.la.submit("N0BBB", DATA)
        r.hooks[8] = t.cancel
        assert t.wait(15) and t.state == TransferState.CANCELLED
        assert t.info["abort"].startswith("unconfirmed")
        assert t.info["telemetry"] == "none"
    finally:
        r.close()


def test_disconnect_during_a_transfer_fails_it_and_stops_the_worker():
    r = Rig()
    try:
        t = r.la.submit("N0BBB", DATA)
        r.hooks[10] = lambda: r.ra.unplug()
        assert t.wait(10) and t.state == TransferState.FAILED
        assert "link lost" in t.error and t.info["abort"].startswith("not possible")
        r.ra.unplug(False)
    finally:
        r.close()
    assert r.la._worker is None


# ---- CR-005: completion -----------------------------------------------------------------------------------------
def test_completion_estimated_with_todays_telemetry(rig):
    t = rig.la.submit("N0BBB", DATA)
    assert t.wait(10) and t.state == TransferState.SENT, t.error
    assert t.completion == "estimated" and t.info["telemetry"] == "basic"
    m = t.milestones
    assert m["queued"] <= m["started"] <= m["frames_handed"] <= m["radio_eos"] <= m["radio_finished"]
    assert "radio_accepted" in m and "remote_confirmed" not in m
    assert rig.ra.burst is None or rig.ra.burst.ends_at      # the radio is done (or in its last slot)
    assert rig.lb.receive(1.0).payload == DATA


def test_completion_confirmed_with_extended_telemetry():
    r = Rig(ext_status=True)
    try:
        t = r.la.submit("N0BBB", DATA)
        assert t.wait(10) and t.state == TransferState.SENT, t.error
        assert t.completion == "confirmed" and r.ra.burst is None
        assert t.info["radio_delta"]["tx_bursts"] == 1
    finally:
        r.close()


def test_completion_without_any_telemetry_is_estimated():
    r = Rig(control_ext=False)
    try:
        t = r.la.submit("N0BBB", b"legacy radio")
        assert t.wait(10) and t.state == TransferState.SENT
        assert t.completion == "estimated (no telemetry)"
    finally:
        r.close()


def test_refusal_fails_fast():
    r = Rig(arm=False)
    try:
        t0 = time.monotonic()
        t = r.la.submit("N0BBB", DATA)
        assert t.wait(10) and t.state == TransferState.FAILED
        assert "refused" in t.error
        assert time.monotonic() - t0 < 2.0           # the early probe stops the pacing, no 2.7 s of useless writes
    finally:
        r.close()


def test_tx_inhibit_and_busy_channel_are_refusals():
    r = Rig()
    try:
        r.ra.inhibit = True
        t = r.la.submit("N0BBB", b"x")
        assert t.wait(10) and t.state == TransferState.FAILED and "refused" in t.error
        r.ra.inhibit = False
        r.medium.occupy(3.0)
        t = r.la.submit("N0BBB", b"x")
        assert t.wait(10) and t.state == TransferState.FAILED and "refused" in t.error
    finally:
        r.close()


def test_busy_radio_is_not_written_to(rig):
    rig.ra.burst = S._Burst(lsf=bytes(30), last_host=float("inf"))   # another host stream, never timing out
    t = rig.la.submit("N0BBB", b"x")
    assert t.wait(5) and t.state == TransferState.FAILED and "busy" in t.error
    assert rig.stream_writes == 0


def test_stuck_transmitter_times_out_and_is_aborted():
    r = Rig(ext_status=True)
    try:
        r.ra.stuck_tx = True
        t = r.la.submit("N0BBB", b"stuck")
        assert t.wait(10) and t.state == TransferState.FAILED
        assert "still transmitting" in t.error and t.info["abort"].startswith("confirmed")
        assert r.ra.c.aborts == 1
    finally:
        r.close()


def test_slow_serial_line_still_completes():
    r = Rig(serial_latency_s=0.030)
    try:
        t = r.la.submit("N0BBB", DATA)
        assert t.wait(15) and t.state == TransferState.SENT, t.error
        assert r.lb.receive(2.0).payload == DATA
    finally:
        r.close()
