# SPDX-License-Identifier: MIT
"""Application layer over simulated bearers. SIMULATION only: no radio, no RF."""
import pathlib
import random
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))

import pytest  # noqa: E402

from m17link import apl as A  # noqa: E402
from m17link import bearer as B  # noqa: E402


def pair(channel=None, mtu=822, a_kw=None, b_kw=None, **bkw):
    x, y = B.SimBearer.pair("N0CALL", "AB1CD", channel or B.SimChannel(), mtu=mtu, **bkw)
    x.open(), y.open()
    ea = A.Endpoint(x, "N0CALL", seed=1, **{"ack_timeout": 0.3, **(a_kw or {})})
    eb = A.Endpoint(y, "AB1CD", seed=2, **{"ack_timeout": 0.3, **(b_kw or {})})
    return x, y, ea, eb


def close(*objs):
    for o in objs:
        o.close()


def test_text_binary_file_delivered_and_confirmed(tmp_path):
    x, y, ea, eb = pair()
    try:
        m = ea.send_text("AB1CD", "shalom 73 de N0CALL")
        assert m.wait(5) and m.state == A.MsgState.DELIVERED and m.progress == 1.0
        got = eb.receive(1)
        assert got.text == "shalom 73 de N0CALL" and got.kind == A.KIND_TEXT and got.src == "N0CALL"
        blob = random.Random(3).randbytes(5000)          # 7 fragments
        m = ea.send("AB1CD", blob)
        assert m.wait(5) and m.state == A.MsgState.DELIVERED and m.count == 7
        assert eb.receive(1).data == blob
        f = tmp_path / "log.txt"
        f.write_bytes(b"line\n" * 400)
        m = ea.send_file("AB1CD", str(f))
        assert m.wait(5) and m.state == A.MsgState.DELIVERED
        got = eb.receive(1)
        assert got.name == "log.txt" and got.data == f.read_bytes() and got.kind == A.KIND_FILE
        assert ea.stats.messages_delivered == 3 and eb.stats.messages_received == 3
        assert 0 < ea.stats.overhead() < 0.05
    finally:
        close(ea, eb, x, y)


def test_empty_message_and_exact_fragment_boundaries():
    x, y, ea, eb = pair(mtu=100)
    try:
        for n in [0, 1, 92 - 10, 92 - 9, 92, 93, 500]:
            data = bytes(range(256)) * 2
            m = ea.send("AB1CD", data[:n])
            assert m.wait(5) and m.state == A.MsgState.DELIVERED, (n, m)
            assert eb.receive(1).data == data[:n]
    finally:
        close(ea, eb, x, y)


def test_loss_is_repaired_by_selective_retransmission():
    x, y, ea, eb = pair(B.SimChannel(loss=0.25, seed=11), mtu=200, a_kw={"max_retries": 20})
    try:
        blob = random.Random(5).randbytes(4000)
        m = ea.send("AB1CD", blob)
        assert m.wait(30) and m.state == A.MsgState.DELIVERED, m
        assert eb.receive(1).data == blob
        assert ea.stats.fragments_resent > 0 and ea.stats.queries_sent >= 0
        assert ea.stats.fragments_resent < 3 * m.count      # selective: not the whole message every round
    finally:
        close(ea, eb, x, y)


def test_duplicates_and_corruption_never_deliver_twice_or_wrong():
    x, y, ea, eb = pair(B.SimChannel(duplicate=0.5, corrupt=0.1, seed=4), mtu=120, a_kw={"max_retries": 20})
    try:
        payloads = [random.Random(i).randbytes(300 + i) for i in range(8)]
        ms = [ea.send("AB1CD", p) for p in payloads]
        for m in ms:
            assert m.wait(30) and m.state == A.MsgState.DELIVERED, m
        got = []
        while (g := eb.receive(0.3)) is not None:
            got.append(g.data)
        assert sorted(got) == sorted(payloads)
        assert eb.stats.duplicates_dropped > 0
    finally:
        close(ea, eb, x, y)


def test_lost_confirmation_fails_then_resume_sends_nothing_again():
    x, y, ea, eb = pair(mtu=120, a_kw={"max_retries": 2})
    try:
        blob = random.Random(9).randbytes(2000)            # 19 fragments
        y.ch.loss = 1.0                                    # every reply from the receiver is lost
        m = ea.send("AB1CD", blob)
        assert m.wait(10) and m.state == A.MsgState.FAILED and "no acknowledgement" in m.error
        assert eb.receive(1).data == blob                  # it did arrive; the sender cannot know
        sent = ea.stats.fragments_sent
        y.ch.loss = 0.0
        ea.resume(m)
        assert m.wait(10) and m.state == A.MsgState.DELIVERED
        assert ea.stats.fragments_sent == sent              # a query was enough
        assert eb.receive(0.3) is None                     # and nothing was delivered twice
    finally:
        close(ea, eb, x, y)


def test_partial_transfer_fails_then_resumes_from_the_bitmap():
    x, y, ea, eb = pair(B.SimChannel(seed=21), mtu=120, a_kw={"max_retries": 1})
    try:
        blob = random.Random(10).randbytes(3000)           # 28 fragments
        x.ch.loss, y.ch.loss = 0.5, 1.0
        m = ea.send("AB1CD", blob)
        assert m.wait(10) and m.state == A.MsgState.FAILED
        held = eb.storage()["partials"]
        assert held == 1                                   # the receiver kept what it had
        x.ch.loss = y.ch.loss = 0.0
        before = ea.stats.fragments_sent
        ea.resume(m)
        assert m.wait(10) and m.state == A.MsgState.DELIVERED
        resent = ea.stats.fragments_sent - before
        assert 0 < resent < m.count                        # only the missing ones
        assert eb.receive(1).data == blob
    finally:
        close(ea, eb, x, y)


def test_cancel_tells_the_receiver_and_frees_storage():
    x, y, ea, eb = pair(B.SimChannel(bps=200000, overhead_s=0.02), mtu=120)
    try:
        m = ea.send("AB1CD", bytes(5000))
        time.sleep(0.2)
        m.cancel()
        assert m.state == A.MsgState.CANCELLED
        time.sleep(0.3)
        assert eb.storage()["partials"] == 0 and eb.receive(0.1) is None
    finally:
        close(ea, eb, x, y)


def test_unconfirmed_mode_to_receive_only_listener():
    # The far end is a receive-only SDR: it can never answer.
    x, y, ea, eb = pair(B.SimChannel(loss=0.1, seed=2), mtu=120, can_transmit=True)
    eb.close()
    sdr = A.Endpoint(y, "AB1CD", rx_only=True)
    try:
        with pytest.raises(B.BearerError):
            sdr.send("N0CALL", b"x")
        with pytest.raises(ValueError):
            ea.send("@ALL", b"x")                              # broadcasts cannot be confirmed
        m = ea.send("AB1CD", bytes(range(256)) * 4, confirmed=False, repeats=3)
        assert m.wait(10) and m.state == A.MsgState.SENT_UNCONFIRMED
        got = sdr.receive(2)
        assert got is not None and got.data == bytes(range(256)) * 4
        assert sdr.stats.acks_sent == 0 and x.stats.rx_delivered == 0   # nothing ever came back
        assert sdr.stats.duplicates_dropped > 0
    finally:
        close(ea, sdr, x, y)


def test_bounded_storage_and_rejections():
    x, y, ea, eb = pair(mtu=120, b_kw={"max_message": 1000, "max_partials": 2, "max_partial_bytes": 600})
    try:
        m = ea.send("AB1CD", bytes(1500))
        assert m.wait(5) and m.state == A.MsgState.REJECTED
        m = ea.send("AB1CD", bytes(900))                     # under max_message, over the partial store
        assert m.wait(5) and m.state == A.MsgState.REJECTED
        assert eb.stats.rejected_storage == 2
        m = ea.send("AB1CD", bytes(500))
        assert m.wait(5) and m.state == A.MsgState.DELIVERED
        assert eb.storage()["partial_bytes"] == 0
    finally:
        close(ea, eb, x, y)


def test_malformed_input_is_counted_not_fatal():
    x, y, ea, eb = pair()
    try:
        rng = random.Random(1)
        for _ in range(2000):
            n = rng.randrange(0, 40)
            p = bytes(rng.randrange(256) for _ in range(n))
            if p and rng.random() < 0.5:
                p = bytes([0x10 | rng.randrange(1, 6)]) + p[1:]
            y._deliver(B.Datagram("N0CALL", "AB1CD", p, B.Protocol.SIMULATION, 0))
        assert eb.stats.malformed > 500
        m = ea.send_text("AB1CD", "still alive")
        assert m.wait(5) and m.state == A.MsgState.DELIVERED
        assert eb.storage()["partials"] <= 16
    finally:
        close(ea, eb, x, y)


def test_goodput_model():
    g = A.m17_packet_goodput(10_000)
    assert g["fragments"] == 13 and g["header_overhead"] < 0.02
    assert 3500 < g["app_bps"] < 5000          # packet mode: 25 B per 40 ms frame, at most 5000 bit/s
    small = A.m17_packet_goodput(20)
    assert small["app_bps"] < 1000             # a short message is dominated by preamble/LSF/EOT and the ACK


def test_all_fragments_lost_then_unknown_triggers_resend():
    """Regression (soak): every fragment lost -> the QUERY gets UNKNOWN (count 0) -> the sender must resend."""
    x, y, ea, eb = pair()
    try:
        orig = x._transmit
        dropped = []

        def drop_first_data(t):
            if not dropped and t.payload[0] & 15 == A.T_DATA:
                dropped.append(t.payload)
                t.bytes_sent = t.size
                return
            orig(t)
        x._transmit = drop_first_data
        m = ea.send("AB1CD", b"lost once")
        assert m.wait(5) and m.state == A.MsgState.DELIVERED, m.error
        assert dropped and eb.receive(1).data == b"lost once"
    finally:
        close(ea, eb, x, y)
