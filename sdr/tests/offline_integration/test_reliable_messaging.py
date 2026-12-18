# SPDX-License-Identifier: MIT
"""OFFLINE integration: addressed delivery acknowledgement, bounded retries and duplicate suppression running over the
REAL SDR air path (testsig M17 packets -> impaired SYNTHETIC channel -> ModemReceiver). The reliability policy itself is
the reference double in ``refmodel`` (the real policy owners are the reliable-messaging and Gateway sessions; their
modules are not part of the SDR tree). What this proves is the SDR-side contract those policies rely on: a decoded
packet carries exact text and source/destination, an undecodable packet yields NO message (never a wrong one), and the
ACK/retry loop converges, is bounded and is idempotent against duplicates. SYNTHETIC; no hardware, no RF."""
import pytest

pytest.importorskip("m17link.core")

from m17link_sdr import channel, testsig  # noqa: E402
from m17link_sdr.modem_rx import ModemReceiver  # noqa: E402

from .refmodel import DuplicateWindow  # noqa: E402

RATE, OFF = 250_000.0, 50_000.0
GOOD, LOST = 25.0, -12.0          # CNR dB: decodes / does not


def hop(text, src, dst, cnr, seed):
    """One transmission over the air; returns the list of decoded (src, dst, text) tuples at the other end."""
    tr = testsig.build([text], rate=RATE, offset_hz=OFF, src=src, dst=dst, seed=seed)
    z = channel.apply(tr.z, RATE, channel.Impairments(cnr_db=cnr), seed=seed, signal_power=tr.signal_power)
    got = []
    rx = ModemReceiver(RATE, OFF, label="SYNTHETIC", on_message=got.append)
    for c in channel.chunks(z, "variable", seed=seed):
        rx.feed(c)
    rx.flush()
    rx.close()
    return [(m.src, m.dst, m.text) for m in got]


class Link:
    """A <-> B half-duplex pair. ``plan`` lists the CNR of each successive transmission (either direction)."""

    def __init__(self, plan, *, max_attempts=3, busy=()):
        self.plan, self.n, self.air, self.max_attempts = list(plan), 0, [], max_attempts
        self.busy = list(busy)                    # (t0, t1) windows when the channel is occupied
        self.t = 0.0
        self.delivered, self.win = [], DuplicateWindow(8)

    def tx(self, text, src, dst):
        while any(a <= self.t < b for a, b in self.busy):           # listen before talk: wait until the channel is free
            self.t = min(b for a, b in self.busy if a <= self.t < b) + 0.3
        t_start = self.t
        cnr = self.plan[self.n] if self.n < len(self.plan) else GOOD
        self.n += 1
        self.air.append((t_start, text, cnr))
        self.t += 0.6                                                # airtime + turnaround, SIMULATION clock
        return hop(text, src, dst, cnr, seed=self.n)

    def send_reliable(self, mid, body):
        for attempt in range(1, self.max_attempts + 1):
            for s, d, text in self.tx(f"DATA {mid} {body}", "4Z5AAA", "4Z5BBB"):
                if (s, d) == ("4Z5AAA", "4Z5BBB") and text.startswith("DATA "):
                    _, i, b = text.split(" ", 2)
                    if not self.win.is_duplicate((s, i)):
                        self.delivered.append((i, b))
                    for s2, d2, t2 in self.tx(f"ACK {i}", "4Z5BBB", "4Z5AAA"):      # the receiver ACKs, also a duplicate
                        if (s2, d2, t2) == ("4Z5BBB", "4Z5AAA", f"ACK {mid}"):
                            return attempt
        return None


def test_clean_link_delivers_once_with_one_attempt():
    link = Link([])
    assert link.send_reliable(7, "שלום") == 1
    assert link.delivered == [("7", "שלום")]


def test_lost_data_is_retried_and_delivered_once():
    link = Link([LOST])
    assert link.send_reliable(8, "HELLO") == 2
    assert link.delivered == [("8", "HELLO")]


def test_lost_ack_gives_a_duplicate_that_is_suppressed_and_re_acked():
    link = Link([GOOD, LOST])                 # DATA ok, ACK lost, retry DATA ok (duplicate), ACK ok
    assert link.send_reliable(9, "TEST 009") == 2
    assert link.delivered == [("9", "TEST 009")]                      # exactly once at the application
    assert sum(1 for _, t, _ in link.air if t.startswith("ACK")) == 2   # but acknowledged twice


def test_retries_are_bounded_and_failure_is_reported_not_hidden():
    link = Link([LOST] * 10, max_attempts=3)
    assert link.send_reliable(10, "X") is None
    assert len(link.air) == 3 and link.delivered == []


def test_undecodable_air_never_produces_a_wrong_message():
    for seed in range(6):
        assert hop("DATA 1 payload", "4Z5AAA", "4Z5BBB", LOST, seed) == []


def test_every_transmission_waits_for_a_free_channel():
    link = Link([], busy=[(0.0, 2.0), (3.0, 5.0)])
    assert link.send_reliable(11, "late") == 1
    starts = [t for t, _, _ in link.air]
    assert all(not any(a <= t < b for a, b in link.busy) for t in starts), starts
    assert starts[0] >= 2.0


def test_real_data_only_reliability_port_when_importable():
    pytest.importorskip("m17link_dv.dataonly.reliability")      # PR #39 (not on develop yet): skipped until it merges
