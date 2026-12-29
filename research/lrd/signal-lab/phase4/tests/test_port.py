"""The receive-only interface (integration/lrd_port.c) beside candidate 4's own receive chain. HOST, SYNTHETIC"""
import ctypes as C
import os
import re
import subprocess

import numpy as np
import pytest
from conftest import P4

pytestmark = pytest.mark.usefixtures("tree")
if not os.environ.get("HD_NATIVE_OUT"):
    pytest.skip("HD_NATIVE_OUT: candidate 4's native library (README.md)", allow_module_level=True)


@pytest.fixture(scope="module")
def S(tree):
    import sig4
    return sig4


@pytest.fixture(scope="module")
def heard(S):
    """An LRD message of 11.4 s and what stands in it"""
    r = np.random.default_rng(11)
    z, info, msg = S.lrd(r, 0)
    return S.mix([(z, 1., 60., None)], z.size / S.R.FS + 2.5, 40., r), np.packbits(info).tobytes(), msg


def test_heard_once_with_number_and_pair(S, heard):
    x, want, msg = heard
    h = S.J.Host("A").feed(x)
    assert [(m[1], m[2], m[3]) for m in h.heard] == [(msg, True, want)]
    s = h.stats()
    assert s["blocks"] == len(x) // 256 and (s["opened"], s["done"], s["dropped"], s["missed"], s["gaps"]) == (1, 1, 0, 0, 0)
    h.feed(x)                                           # a repetition: read again, shown once
    assert len(h.heard) == 1 and h.stats()["done"] == 2


def test_another_pair_hears_nothing(S, heard):
    h = S.J.Host("A")
    h.l.lrd_port_peers((C.c_uint32 * 1)(S.J.PAIR + 1), 1)
    h.feed(heard[0])
    assert h.stats()["done"] == 1 and not h.heard       # the radio cannot tell before the decoding is over whose it is


def test_off_is_off_and_on_again_works(S, heard):
    x = heard[0]
    h = S.J.Host("A", lrd=False).feed(x)
    assert not any(h.stats().values()) and not h.heard
    h.l.lrd_port_on(True)
    h.feed(x[:60 * 256])
    h.l.lrd_port_on(False)                              # in the middle of a message
    h.feed(x[60 * 256:80 * 256])
    n = h.stats()["blocks"]
    assert n == 60
    h.l.lrd_port_on(True)
    h.feed(x)
    assert len(h.heard) == 1


@pytest.mark.parametrize("told", [True, False])
def test_gap(S, heard, told):
    """0.8 s missing, reported by the provider or seen only by the time stamps"""
    x, want, _ = heard
    h = S.J.Host("A").feed(x[:200 * 256])
    h.l.door_tick(25)
    h.block(x[225 * 256:226 * 256], gap=told)
    h.feed(x[226 * 256:])
    s = h.stats()
    assert [m[3] for m in h.heard] == [want] and (s["gaps"], s["blind"]) == (1, not told)


def test_rests_only_while_hd_data_comes_in(S):
    r = np.random.default_rng(12)
    x = S.mix([(S.hd(r, 40, 1), 1., 60., None)], 4., 60., r)
    a, c = S.J.Host("A"), S.J.Host("C")
    rested, opened = [], []
    for i in range(0, len(x) - 255, 256):
        for h in (a, c):
            h.block(x[i:i + 256])
        opened.append(bool(c.get(1)))
        rested.append(c.stats()["rested"])
    assert a.stats()["rested"] == 0 and rested[-1] == sum(opened) > 30
    assert a.get(0) == c.get(0)                         # the ordinary receiver's output, bit for bit
    s = c.stats()
    assert s["gaps"] == s["blind"] == 1


@pytest.mark.parametrize("q", ["A", "B", "C", "B+C"])
def test_ordinary_receiver_unchanged(S, q):
    """Everything the ordinary receiver reported, folded into one number: the same with LRD, and without"""
    for seed in range(3):
        r = np.random.default_rng([seed, 13])
        z, *_ = S.lrd(r, 0)
        p = [(z, .5, 45., None)]
        t = .8
        while t < 11:
            y = [S.text(r), S.m17(r), S.m17(r, 1.), S.hd(r, 20)][int(r.integers(4))]
            p.append((y, t, 60., None))
            t += y.size / S.R.FS + float(r.uniform(.05, .8))
        x = S.mix(p, 13., 60., r)
        off, on = S.J.Host("A", lrd=False).feed(x), S.J.Host(q).feed(x)
        assert [on.get(i) for i in range(11)] == [off.get(i) for i in range(11)]
        assert off.get(2) + off.get(3) + off.get(10) > 3        # and it had heard something


def test_time_counters(S, heard):
    """A clock that goes on by 100 us at every look: LRD's span is one look (100), the ordinary modem's is told (4000 or 40000)"""
    class T(C.Structure):
        _fields_ = [("n", C.c_uint32), ("sum", C.c_uint32), ("max", C.c_uint32)]

    class St(C.Structure):
        _fields_ = [("head", C.c_uint32 * 4), ("more", C.c_uint16 * 4), ("t", T * 5), ("both_max", C.c_uint32), ("both", C.c_uint32), ("hist", C.c_uint16 * 32)]

    x = heard[0]
    h = S.J.Host("timed")                               # 295 blocks of data: the 11.36 s without the 1.92 s of the front
    h.l.lrd_port_stats.restype = C.POINTER(St)
    h.l.door_clock(100)
    n = len(x) // 256
    for i in range(n):
        h.l.lrd_port_modem_us(40000 if i == 7 else 4000)
        h.block(x[i * 256:i * 256 + 256])
    s = h.l.lrd_port_stats().contents
    assert h.heard and sum(t.n for t in s.t) == n and all(t.sum == 100 * t.n and t.max == 100 * (t.n > 0) for t in s.t)
    assert s.t[0].n == 1 and s.t[1].n > 0 and s.t[2].n == 295 and s.t[3].n > 0 and s.t[4].n == 0
    assert s.both_max == 40100 and s.both == 4100 * (n - 1) + 40100
    assert s.hist[4] == n - 1 and s.hist[31] == 1 and sum(s.hist) == n
    S.J.Host("timed").feed(x)
    assert C.sizeof(St) - 24 == 132                     # with the last modem time 136 B: what the firmware grew by (results/receive.json)


@pytest.mark.skipif(not os.environ.get("CSKY_BIN"), reason="CSKY_BIN: the radio's compiler")
def test_the_radios_code_does_the_same(S, heard):
    x = heard[0]
    h, t = S.J.Host("A").feed(x), S.J.Target("A")
    for i in range(0, len(x) - 255, 256):
        t.block(x[i:i + 256])
    assert [t.get(i) for i in range(11)] == [h.get(i) for i in range(11)] and t.stats() == h.stats() and h.stats()["done"] == 1


def test_no_sender():
    """Neither the interface nor its caller names anything of phase 3's sending side"""
    t = "".join((P4 / "integration" / f).read_text() for f in ("lrd_port.h", "lrd_port.c", "lrd_run.c"))
    t = re.sub(r"//.*", "", t)
    assert not re.search(r"lrd_(tx|send|answer|ack|key|mod)\w*\s*\(|radio_(tx|key)|ptt|rf_on", t, re.I)
