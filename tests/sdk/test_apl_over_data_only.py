# SPDX-License-Identifier: MIT
"""The existing application layer (m17link.apl: fragments, bitmap ACK, CRC-32, resume) over the DATA ONLY stream
bearer, through two virtual radios that follow the firmware's stream rules. SIMULATION only, real time."""
import dataclasses
import pathlib
import random
import sys
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import apl as A, pacing as P, peer_sim as S  # noqa: E402
from m17link.client import KissClient  # noqa: E402
from m17link.data_only import DataOnly  # noqa: E402
from m17link.bearer import TransferState  # noqa: E402


def station(radio, call, mtu, **kw):
    c = KissClient(S.PeerTransport(radio)).start()
    link = DataOnly(c, call, **kw).open()
    # Smaller datagrams than the 3836 B maximum: fewer frames per burst, less exposure to CR-001 pacing drift
    link.capabilities = dataclasses.replace(link.capabilities, mtu=mtu)
    c.request_tx_arm()
    assert radio.operator_confirm()            # each simulated operator arms their own radio
    return c, link


def test_fragmented_file_with_selective_retransmission():
    medium, ra, rb = S.pair("N0AAA", "N0BBB")
    ca, la = station(ra, "N0AAA", 600)
    cb, lb = station(rb, "N0BBB", 600)
    ea = A.Endpoint(la, "N0AAA", ack_timeout=3.0, max_retries=4, seed=1, tx_gap=0.4)
    eb = A.Endpoint(lb, "N0BBB", seed=2, tx_gap=0.4)
    data = bytes(random.Random(3).randrange(256) for _ in range(2000))   # 4 fragments
    # lose every frame of the second datagram on its first transmission only
    orig, hit = medium._to, {"n": 0}

    def lossy(r, kind, now, kw):
        if r is rb and kind == "lsf":
            hit["n"] += 1
        if r is rb and hit["n"] == 2 and kind in ("lsf", "frame"):
            return
        orig(r, kind, now, kw)
    medium._to = lossy
    try:
        t0 = time.monotonic()
        m = ea.send("N0BBB", data, kind=A.KIND_FILE, name="log.bin")
        assert m.wait(30), m
        assert m.state == A.MsgState.DELIVERED, (m.state, m.error)
        got = eb.receive(2)
        assert got and got.data == data and got.name == "log.bin"
        assert ea.stats.fragments_resent >= 1
        assert ra.c.zero_fill == 0 and rb.c.zero_fill == 0
        assert time.monotonic() - t0 < 30
    finally:
        for x in (ea, eb, la, lb, ca, cb):
            x.close()


def test_without_the_guard_back_to_back_datagrams_collide():
    """Regression evidence for CR-005, kept on purpose: the bearer as it was before CR-005 (no completion wait,
    relative pacing) starts the next datagram while the radio still airs the previous one; the radio refuses the new
    LSF (as the firmware does) and the fragment is lost."""
    medium, ra, rb = S.pair("N0AAA", "N0BBB")
    ca, la = station(ra, "N0AAA", 600, completion=False, pacer=P.LegacyRelativePacer)
    cb, lb = station(rb, "N0BBB", 600)
    try:
        t1 = la.submit("N0BBB", bytes(500))
        t2 = la.submit("N0BBB", bytes(500))
        assert t1.wait(10) and t2.wait(10)
        time.sleep(0.5)
        got = [lb.receive(0.2) for _ in range(2)]
        assert got[0] is not None and got[1] is None
        assert ra.c.tx_refused >= 1
    finally:
        for x in (la, lb, ca, cb):
            x.close()


def test_cr005_back_to_back_datagrams_wait_for_the_radio():
    """CR-005: the bearer finishes a transfer only when the radio has finished airing it, so a second datagram
    submitted at once is not refused. Today's firmware telemetry (no on_air flag): the end is estimated."""
    medium, ra, rb = S.pair("N0AAA", "N0BBB")
    ca, la = station(ra, "N0AAA", 600)
    cb, lb = station(rb, "N0BBB", 600)
    try:
        t1 = la.submit("N0BBB", bytes(500))
        t2 = la.submit("N0BBB", b"\x01" * 500)
        assert t1.wait(10) and t2.wait(10)
        assert (t1.state, t2.state) == (TransferState.SENT, TransferState.SENT), (t1.error, t2.error)
        got = [lb.receive(1.0) for _ in range(2)]
        assert [g.payload for g in got] == [bytes(500), b"\x01" * 500]
        assert ra.c.tx_refused == 0
        assert t1.completion == "estimated" and t2.milestones["started"] >= t1.milestones["radio_finished"]
        for k in ("queued", "started", "radio_accepted", "frames_handed", "radio_eos", "radio_finished"):
            assert k in t1.milestones, k
        assert "remote_confirmed" not in t1.milestones
    finally:
        for x in (la, lb, ca, cb):
            x.close()


@pytest.mark.parametrize("version,label", [(1, "extended"), (2, "firmware v2 (result_seq)")])
def test_cr005_extended_telemetry_confirms_the_end(version, label):
    medium, ra, rb = S.pair("N0AAA", "N0BBB", ext_status=True, status_ext_version=version)
    ca, la = station(ra, "N0AAA", 600)
    cb, lb = station(rb, "N0BBB", 600)
    try:
        t = la.submit("N0BBB", bytes(300))
        assert t.wait(10) and t.state == TransferState.SENT, t.error
        assert t.completion == "confirmed" and t.info["telemetry"] == label
        assert t.info["radio_delta"]["zero_fill"] == 0
        assert lb.receive(1.0).payload == bytes(300)
    finally:
        for x in (la, lb, ca, cb):
            x.close()
