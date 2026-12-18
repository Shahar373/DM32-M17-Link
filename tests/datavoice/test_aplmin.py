"""The bounded C application layer against the project's Python APL (the reference). HOST / SIMULATION."""
import random
import threading
import time
import zlib

import pytest

from m17link import apl as A
from m17link import bearer as B
from m17link_dv import cnode


@pytest.fixture(scope="module", autouse=True)
def need_cc():
    try:
        cnode.build()
    except cnode.BuildError as e:
        pytest.skip(str(e))


def test_crc32_matches_zlib():
    L = cnode.build()
    for n in (0, 1, 7, 100, 1024):
        d = random.Random(n).randbytes(n)
        assert L.aplm_crc32(d, len(d)) == zlib.crc32(d)


def frags(data, mid=7, kind=2, payload=200, name=b"", flags=cnode.ACK_MODE):
    t = cnode.CTx()
    n = t.begin(mid, kind, data, payload, name)
    return t, [t.fragment(i, flags | (cnode.ACK_REQ if i == n - 1 else 0)) for i in range(n)]


@pytest.mark.parametrize("size", [1, 50, 190, 191, 192, 400, 1000, 1024])
def test_c_tx_to_c_rx_roundtrip_and_ack(size):
    data = random.Random(size).randbytes(size)
    t, fr = frags(data)
    rx = cnode.CRx()
    res = [rx.packet(1, 0, f) for f in fr]
    assert res[-1][0] == "complete" and res[-1][2] == data
    ack = res[-1][1]
    assert t.on_ack(ack) == 1 and t.done


def test_python_apl_sender_to_c_receiver_over_sim_channel():
    x, y = B.SimBearer.pair("N0CALL", "AB1CD", B.SimChannel(loss=0.2, duplicate=0.1, seed=3), mtu=150)
    x.open(), y.open()
    ea = A.Endpoint(x, "N0CALL", seed=1, ack_timeout=0.2, max_retries=30)
    rx, got, stop = cnode.CRx(), [], threading.Event()

    def pump():
        while not stop.is_set():
            d = y.receive(0.05)
            if not d:
                continue
            r, ack, msg = rx.packet(1, int(time.monotonic() * 1000) & 0xFFFFFFFF, d.payload)
            if msg is not None:
                got.append(msg)
            if ack:
                y.submit("N0CALL", ack)

    th = threading.Thread(target=pump, daemon=True)
    th.start()
    try:
        blob = random.Random(9).randbytes(900)
        m = ea.send("AB1CD", blob)
        assert m.wait(30) and m.state == A.MsgState.DELIVERED, m
        assert got == [blob]                                  # exactly once, despite duplicates and loss
        assert rx.stats["completed"] == 1
    finally:
        stop.set(), th.join(1), ea.close(), x.close(), y.close()


def test_c_sender_to_python_apl_receiver_over_sim_channel():
    x, y = B.SimBearer.pair("AB1CD", "N0CALL", B.SimChannel(loss=0.2, seed=5), mtu=150)
    x.open(), y.open()
    eb = A.Endpoint(y, "N0CALL", seed=2, ack_timeout=0.2)
    blob = random.Random(4).randbytes(700)
    t = cnode.CTx()
    n = t.begin(11, 2, blob, 150 - 8)
    try:
        deadline = time.time() + 30
        while not t.done and time.time() < deadline:
            miss = t.missing()
            for i, idx in enumerate(miss):
                x.submit("N0CALL", t.fragment(idx, cnode.ACK_MODE | (cnode.ACK_REQ if i == len(miss) - 1 else 0)))
            end = time.time() + 0.6
            while time.time() < end and not t.done:
                d = x.receive(0.05)
                if d:
                    t.on_ack(d.payload)
        assert t.done
        assert eb.receive(2).data == blob
    finally:
        eb.close(), x.close(), y.close()


def test_selective_ack_bitmap_and_stray_before_first_fragment():
    data = random.Random(1).randbytes(500)
    t, fr = frags(data, payload=100)
    rx = cnode.CRx()
    r = rx.packet(1, 0, fr[2])                                # fragment 2 before fragment 0: not storable
    assert r[0] == "partial" and rx.stats["stray"] == 1
    for i in (0, 1, 3, 4):
        rx.packet(1, 0, fr[i])
    r = rx.packet(1, 0, fr[-1])                               # ACK_REQ on the last: bitmap lacks 2 only
    assert r[0] == "partial" and r[1] is not None
    t.on_ack(r[1])
    assert t.missing() == [2]
    assert rx.packet(1, 0, fr[2])[0] == "complete"


def test_duplicate_message_not_delivered_twice():
    data = b"hello"
    t, fr = frags(data)
    rx = cnode.CRx()
    assert rx.packet(5, 0, fr[0])[0] == "complete"
    r = rx.packet(5, 0, fr[0])
    assert r[0] == "duplicate" and r[2] is None and r[1][1] & 4        # confirmed again, COMPLETE
    assert rx.stats["completed"] == 1


def test_rejects_oversize_kind_and_too_many_fragments():
    rx = cnode.CRx()
    big = cnode.CTx(max_msg=1024)
    n = big.begin(1, 2, bytes(1024), 1000)
    res = [rx.packet(1, 0, big.fragment(i, cnode.ACK_MODE)) for i in range(n)]
    assert res[-1][0] == "complete"
    L = cnode.build(max_msg=4096)
    t = cnode.CTx(max_msg=4096)
    t.begin(2, 2, bytes(2000), 2000)                          # total 2000 > APLM_MAX_MSG of the receiver build
    r, ack, _ = rx.packet(1, 0, t.fragment(0, cnode.ACK_MODE))
    assert r == "rejected" and ack[1] & 8
    t3 = cnode.CTx()
    t3.begin(3, 3, b"x" * 10, 200, b"f")                      # kind FILE not in the default whitelist
    r, ack, _ = rx.packet(1, 0, t3.fragment(0, cnode.ACK_MODE))
    assert r == "rejected" and ack[1] & 8
    with pytest.raises(ValueError):
        cnode.CTx().begin(4, 2, bytes(1024), 12)              # > 64 fragments


def test_cancel_query_expire_and_single_slot_eviction():
    data = random.Random(2).randbytes(400)
    t, fr = frags(data, mid=20, payload=100)
    rx = cnode.CRx(ttl_ms=1000)
    rx.packet(1, 0, fr[0])
    q = rx.packet(1, 5, t.query_packet())
    assert q[1][1] == 0 and q[1][6] & 1                       # bitmap shows fragment 0 held
    assert rx.packet(1, 5, cnode.CTx.cancel_packet(t))[0] == "cancelled"
    rx.packet(1, 0, fr[0])
    assert rx.expire(500) is False and rx.expire(5000) is True
    rx.packet(1, 6000, fr[0])
    t2, fr2 = frags(b"z" * 300, mid=21, payload=100)
    rx.packet(1, 6001, fr2[0])                                # a new message takes the single slot
    assert rx.stats["evicted"] >= 1
    assert rx.packet(1, 6002, t.query_packet())[1][1] & 16    # UNKNOWN: the first message was displaced


def test_garbage_never_crashes():
    rx = cnode.CRx()
    rnd = random.Random(0)
    for i in range(3000):
        p = bytes(rnd.getrandbits(8) for _ in range(rnd.randrange(0, 60)))
        if p and rnd.random() < .7:
            p = bytes([0x10 | rnd.randrange(1, 5)]) + p[1:]
        rx.packet(rnd.randrange(3), i, p)
    assert rx.stats["malformed"] + rx.stats["rejected"] + rx.stats["stray"] > 0


# ---- DATA ONLY datagram framing -------------------------------------------------------------------------------------
@pytest.mark.parametrize("n", [0, 1, 11, 12, 13, 100, 500, 1020])
def test_do_framing_equals_python_bearer(n):
    d = random.Random(n).randbytes(n)
    assert cnode.do_frames(d) == B.stream_frame_payloads(d)


@pytest.mark.parametrize("n", [0, 1, 12, 13, 700, 1020])
def test_do_rx_round_trip_and_python_unframe(n):
    d = random.Random(n + 1).randbytes(n)
    fr = B.stream_frame_payloads(d)
    rx = cnode.CDoRx()
    out = None
    for i, f in enumerate(fr):
        out = rx.frame(i, f, eos=i == len(fr) - 1)
    assert out == d and B.stream_unframe(b"".join(fr)) == d


def test_do_rx_rejects_gap_corruption_overflow_and_recovers():
    d = random.Random(3).randbytes(100)
    fr = B.stream_frame_payloads(d)
    rx = cnode.CDoRx()
    assert rx.frame(0, fr[0]) is None
    assert rx.frame(2, fr[2]) is False                         # gap: whole datagram dropped, nothing delivered
    rx.start()
    bad = [bytearray(f) for f in fr]
    bad[3][5] ^= 1
    res = [rx.frame(i, bytes(f), i == len(bad) - 1) for i, f in enumerate(bad)]
    assert res[-1] is False
    rx.start()
    for i in range(70):                                        # more frames than the fixed buffer holds
        r = rx.frame(i, bytes(16), False)
        if r is False:
            break
    assert r is False
    rx.start()
    out = [rx.frame(i, f, i == len(fr) - 1) for i, f in enumerate(fr)][-1]
    assert out == d                                            # and the next good datagram still arrives
