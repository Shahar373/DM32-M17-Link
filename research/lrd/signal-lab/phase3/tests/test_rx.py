# SPDX-License-Identifier: MIT
"""The signal path: C against phase 1's Python on the same samples, and what each repaired fault looked like."""
import ctypes as C
import os

import numpy as np
import pytest

import x9_parity as Y
from sim import B, FORMATS, H, R, X, mode, receive, spread, wave

PAIR, MSG = 7654321, 77


def burst(seed, cn0, f=3, cut=None, tail=.5, **ch):
    r = np.random.default_rng([seed, int(cn0)])
    k = FORMATS[f][1]
    info = r.integers(0, 2, k - 24).astype(np.uint8)
    t = B.tones(FORMATS, f, info, PAIR, MSG)
    x = receive(R.Channel(cn0, **{**spread(r), **ch}).apply(wave(t[:cut]), r, 1., tail), None, r)
    return np.r_[x, np.zeros(3000, np.int16)], info, r


def result(rx, e):
    return [i for i in (rx.info(q, PAIR) for q in e if q.what == 2) if i is not None]


@pytest.mark.parametrize("cn0, floor", [(21., .84), (25., .93), (30., .99)])
def test_same_decisions(cn0, floor):
    v = [Y.job((cn0, 0., s)) for s in range(6)]
    v = [x for x in v if x["both"]]
    assert len(v) >= 4
    assert np.mean([x["agree"] for x in v]) > floor and np.mean([x["corr"] for x in v]) > .84
    assert np.mean([x["c_info"] for x in v]) > np.mean([x["py_info"] for x in v]) - .07
    assert all(abs(x["c_sync_ms"]) < 4 and abs(x["c_hz"]) < 25 for x in v)


def test_strong_bursts_are_placed():
    """A strong signal fills the evidence of the places beside its own too. The place must then follow the power: some bursts were half a tone off, and one message in thirty was lost"""
    n = 40
    for s in range(n):
        r = np.random.default_rng([s, 600, 12])
        info, sp = r.integers(0, 2, 72).astype(np.uint8), spread(r)
        x = receive(R.Channel(60., **sp).apply(wave(B.tones(FORMATS, 0, info, PAIR, MSG)), r, 1.02, .4), None, r)
        rx = B.Rx(FORMATS)
        e = rx.feed(x)
        at = [q for q in e if q.what == 1]
        assert len(at) == 1 and abs(at[0].start / 8000 - 1.02 - 1.92) < .002 and abs(at[0].hz - sp["cfo"]) < 10
        assert len(result(rx, e)) == 1


def test_tight():
    """Soft values brought down to four bits in place: no state is larger than the search, and the bits are the same"""
    s = lambda v, i: B.lib(v).lrd_sizes(i)                                                                          # noqa: E731
    assert s("k9-tight", 11) == s("k9-tight", 1) and s("k9-tight", 0) < s("k9-48", 0) - 600
    for f in (0, 1, 3):
        for cn0 in (24., 40., 100.):
            x, info, _ = burst(40 + f, cn0, f)
            rx = B.Rx(FORMATS, "k9-tight")
            got = result(rx, rx.feed(x))
            assert len(got) == 1 and (got[0] == info).all(), (f, cn0)


def test_viterbi():
    """Decoder alone: the same soft values, the same bits as Python's tail-biting decoder, but for a message or two at a level where one in five fails"""
    m, r = mode(1190, 448), np.random.default_rng(1)
    l, same, right = B.lib("k9"), 0, [0, 0]
    for i in range(60):
        u = r.integers(0, 2, 448).astype(np.uint8)
        L = np.clip(np.round((1 - 2. * m.fec.encode(u)) * 3 + r.normal(0, 3.2, 1344)), -127, 127).astype(np.int8)
        b = np.zeros(56, np.uint8)
        l.h_viterbi(L.ctypes.data_as(C.c_void_p), 448, b.ctypes.data_as(C.c_void_p))
        a, w = np.unpackbits(b), np.asarray(m.fec.decode(L / 4.)[0])
        same += (a == w).all()
        right[0] += (a == u).all()
        right[1] += (w == u).all()
    assert same >= 50 and abs(right[0] - right[1]) <= 3 and right[1] > 30


@pytest.mark.parametrize("f", [0, 1, 3])
@pytest.mark.parametrize("cn0", [26., 45., 100.])
def test_every_format(f, cn0):
    x, info, _ = burst(f, cn0, f)
    rx = B.Rx(FORMATS)
    i = result(rx, rx.feed(x))
    assert len(i) == 1 and (i[0] == info).all()


def test_fast_and_strong():
    """90 and 180 km/h on UHF at every level: rounding once killed the least likely carrier, and with it the reception, from 30 dB-Hz up"""
    for s, (c, d) in enumerate([(30., 36.), (40., 36.), (60., 36.), (40., 72.)] * 2):
        x, info, _ = burst(s, c, doppler=d)
        rx = B.Rx(FORMATS)
        i = result(rx, rx.feed(x))
        assert len(i) == 1 and (i[0] == info).all(), (c, d)


def test_cut_burst_lets_go():
    """A burst cut by the operator must not keep the receiver until its planned end"""
    x, _, _ = burst(3, 45., cut=400, tail=6.)
    e = B.Rx(FORMATS).feed(x)
    assert [q.what for q in e] == [1, 3] and e[1].at / 8000 - (1 + 400 * .02) < 5


@pytest.mark.parametrize("block", [256, 128, 37, 1])
def test_block_size(block):
    """The pieces in which samples come change nothing"""
    x, info, _ = burst(4, 24., 0)
    a, b = B.Rx(FORMATS), B.Rx(FORMATS)
    i, j = result(a, a.feed(x)), result(b, b.feed(x, block))
    assert (i[0] == info).all() and (j[0] == info).all()


def test_gaps():
    x, info, r = burst(5, 30.)
    for lost, unknown, fine in ((256, False, True), (4000, False, True), (15000, False, True), (17000, False, False), (256, True, False)):
        rx, at = B.Rx(FORMATS), 80000
        e = rx.feed(x[:at])
        g = rx.gap(lost, unknown)
        e += rx.feed(x[at + lost:])
        i = result(rx, e)
        assert (len(i) == 1) == fine and (g == 3) == (not fine)


@pytest.mark.parametrize("blocks", [1, 5, 10, 31])
def test_gap_over_the_opening(blocks):
    """The front is recognised from what came before the gap, while the gap is being counted: the rest of the gap counts, too"""
    x, info, _ = burst(3, 40.)
    n = x.size // 256
    x = x[:n * 256].reshape(n, 256)
    rx = B.Rx(FORMATS)
    opened = next(i for i in range(n) if any(q.what == 1 for q in rx.feed(x[i])))
    good = 0
    for back in range(5):
        rx, e = B.Rx(FORMATS), []
        for i in range(n):
            if i == opened - back:
                rx.gap(256 * blocks)
            if not opened - back <= i < opened - back + blocks:
                e += rx.feed(x[i])
        good += any((i == info).all() for i in result(rx, e))
    assert good >= 4                                                                 # a gap in the closing word itself may cost the burst


def test_cancel_and_restart():
    x, info, _ = burst(6, 30., 0)
    rx = B.Rx(FORMATS)
    rx.feed(x[:60000])
    rx.l.lrd_cancel(rx.mem)
    assert rx.feed(x[60000:]) == [] and rx.l.h_state(rx.mem) == 0
    assert not any(bytes(rx.mem)[8 + 24:])                                               # wiped, but for the pointer
    rx.l.lrd_restart(rx.mem)
    assert (result(rx, rx.feed(x))[0] == info).all()


def test_answer():
    r = np.random.default_rng(7)
    for cn0, msg, heard in ((24., 5, True), (100., 5, True), (100., 6, False)):
        y = R.dm32(R.Channel(cn0, **spread(r)).apply(wave(B.answer(PAIR, 5)), r, .3, .6))
        rx = B.Rx(FORMATS)
        rx.listen(PAIR, msg, int(.22 * 8000))
        assert [q.what for q in rx.feed(y)][:1] == ([4] if heard else [5])


def test_message_number():
    """Behind the tag stands the message's number; five bits of it are in the message"""
    for s in range(20):
        r = np.random.default_rng(s)
        msg, info = int(r.integers(256)), r.integers(0, 2, 72).astype(np.uint8)
        x = receive(R.Channel(22.5, **spread(r)).apply(wave(B.tones(FORMATS, 0, info, PAIR, msg)), r, 1., .5), None, r)
        rx = B.Rx(FORMATS)
        for i in range(0, x.size - 255, 256):
            if any(e.what == 2 and rx.info(e, PAIR) is not None for e in rx.feed(x[i:i + 256])):
                m = C.c_uint8()
                margin = rx.l.lrd_tag_find(rx.mem, C.c_uint32(PAIR), msg & 31, C.byref(m))
                assert margin < 12 or m.value == msg
                assert msg % 32 == m.value % 32
                break


@pytest.mark.skipif(not os.environ.get("CSKY_BIN"), reason="CSKY_BIN: the radio's compiler (firmware/scripts/fetch_toolchain.sh)")
@pytest.mark.parametrize("variant, opt", [("k9", "-Os"), ("k9", "-O2"), ("k7", "-Os"), ("k9-tight", "-Os")])
def test_compiled_for_the_radio(variant, opt):
    """The code that the radio's compiler made gives the same events, bits and tags as the host's"""
    import x8_cost as Z
    for s in range(2, 5):
        same, events, blocks = Z.job((variant, opt, s))
        assert same and events
        assert blocks[:, 4].max() <= 240 and blocks[:, 3].max() < .2 * Z.BUDGET
