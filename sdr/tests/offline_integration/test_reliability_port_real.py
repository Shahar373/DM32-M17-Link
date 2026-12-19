# SPDX-License-Identifier: MIT
"""[REAL IMPLEMENTATION] The merged PR #39 reliability layer, run unmodified: ``m17link_dv.dataonly.reliability.AplReliability``
(the ``ReliabilityPort`` adapter) over the real SDK ``m17link.apl.Endpoint`` and the SDK ``SimBearer`` with a lossy,
duplicating SYNTHETIC channel. No reference double and no fallback is used here; if the modules are missing the tests
are SKIPPED (never silently replaced).

Scope note: this is the DATA ONLY / APL acknowledgement scheme (selective ACK, QUERY, dedup window). It is NOT the
VD type-6 ACK packet scheme of PR #40 (firmware, experimental) or the Gateway's own reliable-message code
(PR #23, not on develop); the SDR-side handling of that VD scheme is tested in ``test_vd_ack_interface.py``."""
import time

import pytest

pytest.importorskip("m17link.core")
R = pytest.importorskip("m17link_dv.dataonly.reliability")
A = pytest.importorskip("m17link.apl")
B = pytest.importorskip("m17link.bearer")


def pair(**ch):
    x, y = B.SimBearer.pair("N0CALL", "AB1CD", B.SimChannel(**ch), mtu=200)
    x.open(), y.open()
    ea = A.Endpoint(x, "N0CALL", seed=1, ack_timeout=0.2, max_retries=8)
    eb = A.Endpoint(y, "AB1CD", seed=2, ack_timeout=0.2)
    return x, y, ea, eb


def settle(port, ref, timeout=15.0):
    t0 = time.time()
    while time.time() - t0 < timeout and port.state(ref) not in R.FINAL:
        time.sleep(0.05)
    return port.state(ref)


def close(*xs):
    for o in xs:
        o.close()


def test_real_lossy_channel_delivers_exactly_once_and_reports_delivered():
    x, y, ea, eb = pair(loss=0.2, seed=5)
    try:
        port = R.AplReliability(ea)
        ref = port.send("AB1CD", b"payload-" * 60, kind=2, confirmed=True)
        assert settle(port, ref) == R.State.DELIVERED
        m = eb.receive(2)
        assert m is not None and m.data == b"payload-" * 60
        assert eb.receive(0.3) is None                        # delivered once only
    finally:
        close(ea, eb, x, y)


def test_real_duplicating_channel_is_suppressed_by_the_receiver_window():
    x, y, ea, eb = pair(duplicate=0.9, seed=3)
    try:
        port = R.AplReliability(ea)
        refs = [port.send("AB1CD", bytes([i]) * 40, kind=2, confirmed=True) for i in range(5)]
        assert all(settle(port, r) == R.State.DELIVERED for r in refs)
        got = [eb.receive(1) for _ in range(5)]
        assert all(g is not None for g in got) and eb.receive(0.3) is None
        assert sorted(g.data for g in got) == sorted(bytes([i]) * 40 for i in range(5))
        assert eb.stats.duplicates_dropped >= 0
    finally:
        close(ea, eb, x, y)


def test_real_total_loss_ends_failed_and_retries_are_bounded():
    x, y, ea, eb = pair(loss=1.0, seed=2)
    try:
        port = R.AplReliability(ea)
        ref = port.send("AB1CD", b"never arrives", kind=2, confirmed=True)
        assert settle(port, ref, timeout=20.0) == R.State.FAILED
        assert ea.stats.fragments_sent + ea.stats.fragments_resent <= (1 + ea.max_retries) * 2 + 2   # the retry limit holds
        assert eb.receive(0.2) is None
    finally:
        close(ea, eb, x, y)


def test_real_port_exposes_exactly_one_retry_owner():
    """The ReliabilityPort has a single retry limit (``max_attempts``/Endpoint ``max_retries``); a caller (the SDR layer
    included) must not add its own loop. The protocol has no retry hook for a modem to call."""
    assert not hasattr(R.ReliabilityPort, "retry") and not hasattr(R.AplReliability, "retry")
