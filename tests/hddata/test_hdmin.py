# SPDX-License-Identifier: MIT
"""HOST. The bounded C code for a handheld (hddata/c/m17l_hdmin.c) against the Python implementation, both directions, with losses."""
import ctypes as C
import random
import shutil
import subprocess

import numpy as np
import pytest
from conftest import ROOT
from m17link_hd import arq as A
from m17link_hd import objects as O
from m17link_hd import rawif
from m17link_hd import wire as W

SRC = ROOT / "hddata/c/m17l_hdmin.c"
CC = shutil.which("gcc") or shutil.which("cc")
pytestmark = pytest.mark.skipif(not CC, reason="no C compiler")
PC, HT = 0x1111, 0x2222
SHIM = r'''
#include "m17l_hdmin.h"
#include <stdlib.h>
static uint8_t got[64][HDM_MAX_OBJECT]; static unsigned got_n, got_len[64]; int take = 1;
static bool acc(void *c, const uint8_t *o, unsigned n) { (void)c; if (!take || got_n >= 64) return false;
  for (unsigned i = 0; i < n; i++) got[got_n][i] = o[i];
  got_len[got_n++] = n; return true; }
void *rx_new(const uint8_t *me, uint32_t now) { hdm_rx_t *r = malloc(sizeof *r); hdm_rx_init(r, me, now); r->accept = acc; got_n = 0; take = 1; return r; }
void *tx_new(void) { return calloc(1, sizeof(hdm_tx_t)); }
void *scratch(void) { return malloc(sizeof(hdm_scratch_t)); }
unsigned sizes(int i) { return i == 0 ? sizeof(hdm_rx_t) : i == 1 ? sizeof(hdm_tx_t) : sizeof(hdm_scratch_t); }
const uint8_t *info(hdm_scratch_t *s) { return s->info; }
unsigned n_got(void) { return got_n; } unsigned len_got(int i) { return got_len[i]; } const uint8_t *obj_got(int i) { return got[i]; }
void set_take(int v) { take = v; } int tx_state(hdm_tx_t *t) { return t->state; } int tx_reason(hdm_tx_t *t) { return t->reason; }
'''


class Hdr(C.Structure):
    _fields_ = [("dst", C.c_uint8 * 6), ("src", C.c_uint8 * 6), ("kind", C.c_uint8), ("codec", C.c_uint8), ("flags", C.c_uint8), ("meta", C.c_uint8 * 12), ("session", C.c_uint16)]


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    d = tmp_path_factory.mktemp("hdmin")
    (d / "shim.c").write_text(SHIM)
    subprocess.run([CC, "-shared", "-fPIC", "-O1", "-std=c99", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-static-libubsan",
                    "-I", str(SRC.parent), str(SRC), str(d / "shim.c"), "-o", str(d / "h.so")], check=True)
    L = C.CDLL(str(d / "h.so"))
    P = C.c_void_p
    for n in ("rx_new", "tx_new", "scratch"):
        getattr(L, n).restype = P
    for n in ("info", "obj_got"):
        getattr(L, n).restype = C.POINTER(C.c_uint8)
    L.rx_new.argtypes, L.info.argtypes = [C.c_char_p, C.c_uint32], [P]
    L.hdm_encode.argtypes, L.hdm_decode.argtypes = [C.c_char_p, C.c_uint, C.c_char_p], [P, C.c_uint, P]
    L.hdm_header_build.argtypes, L.hdm_header_parse.argtypes = [P, C.c_char_p], [P, P, P, P]
    L.hdm_rx_burst.argtypes, L.hdm_rx_frame.argtypes, L.hdm_rx_end.argtypes = [P, P, C.c_uint32], [P, P, P], [P, C.c_uint32, P]
    L.hdm_tx_start.argtypes = [P, C.c_char_p, C.c_char_p, C.c_char_p, C.c_uint, C.c_uint16, C.c_uint8]
    L.hdm_tx_next.argtypes, L.hdm_tx_frame.argtypes, L.hdm_tx_answer.argtypes = [P, C.c_uint32, P, P], [P, C.c_uint, C.c_char_p], [P, P]
    L.tx_state.argtypes = L.tx_reason.argtypes = [P]
    L.hdm_object_ok.argtypes = [C.c_char_p, C.c_uint]
    for n in ("hdm_header_parse", "hdm_rx_burst", "hdm_rx_end", "hdm_tx_start", "hdm_tx_next", "hdm_object_ok"):
        getattr(L, n).restype = C.c_bool
    L.s = L.scratch()
    return L


def soft(frame):
    return (7 * W.hard_llr(frame)).astype(np.int8)


def c_burst(L, h, frames):
    b = C.create_string_buffer(46)
    L.hdm_header_build(C.byref(h), b)
    return [W.AirFrame(1, b.raw)] * 2 + frames


def c_header(L, frames):
    h, a, b = Hdr(), soft(frames[0].coded), soft(frames[1].coded)
    return h if L.hdm_header_parse(a.ctypes.data, b.ctypes.data, C.byref(h), L.s) else None


def b6(n):
    return n.to_bytes(6, "big")


def c_receive(L, rx, m, now, lost=()):
    f = W.encode(m)
    h = c_header(L, f)
    if not L.hdm_rx_burst(rx, C.byref(h), int(now)):
        return None
    for i, x in enumerate(f[2:]):
        s = soft(x.coded) if i not in lost else np.random.default_rng(i).integers(-7, 8, 368).astype(np.int8)
        L.hdm_rx_frame(rx, s.ctypes.data, L.s)
    a = Hdr()
    if not L.hdm_rx_end(rx, int(now), C.byref(a)):
        return None
    return W.decode_burst([(k.kind, W.hard_llr(k.coded)) for k in c_burst(L, a, [])], m.src)


def test_same_coding(lib):
    r = random.Random(1)
    for n in (240, 178, 240, 304):
        v = r.getrandbits(n)
        b = C.create_string_buffer(46)
        lib.hdm_encode((v << (-n % 8)).to_bytes((n + 7) // 8, "big"), n, b)
        assert b.raw == W.code(v, n)


def test_same_decisions_on_noise(lib):
    """Quantised noisy frames: the C decoder reads every frame the Python decoder reads."""
    rng, ok = np.random.default_rng(2), 0
    for n in (240, 178, 304):
        v = random.Random(n).getrandbits(n)
        x = W.hard_llr(W.code(v, n))
        L = np.clip(np.rint(3 * (x + rng.normal(0, .7, (60, 368)))), -7, 7)
        py = W.decode(L, n)
        for q, want in zip(L.astype(np.int8), py):
            lib.hdm_decode(q.ctypes.data, n, lib.s)
            got = int.from_bytes(bytes(lib.info(lib.s)[:41]), "big") >> (328 - n)
            assert (got == v) == (want == v)
            ok += got == v
    assert 30 < ok < 180


@pytest.mark.parametrize("seed", range(20))
def test_computer_to_handheld(lib, seed):
    r = random.Random(seed)
    o = O.text("שלום " * r.randrange(1, 90)) if seed % 3 else O.position(32.1, 34.8, fix_time=1700000000)
    tx, rx, now = A.Sender(PC, HT, o.pack(), 5, r.choice([1, 2, 3])), lib.rx_new(b6(HT), 0), 1000.
    p = r.choice([0, .2, .5])
    while (m := tx.next(now)) is not None:
        now += 5
        a = None
        if r.random() > p / 2:
            a = c_receive(lib, rx, m, now, {i for i in range(88) if r.random() < p})
        if a and r.random() > p / 2:
            tx.on_ack(a)
    n = lib.n_got()
    assert n <= 1 and (tx.state != A.DELIVERED or n == 1) and (tx.state != A.INTERRUPTED or n == 0)
    if n:
        assert bytes(lib.obj_got(0)[:lib.len_got(0)]) == o.pack()
    if not p:
        assert tx.state == A.DELIVERED


@pytest.mark.parametrize("seed", range(20))
def test_handheld_to_computer(lib, seed):
    r, got = random.Random(seed), []
    o = O.text("x" * r.randrange(1, 1014))
    tx, rx, now = lib.tx_new(), A.Receiver(PC, lambda k, b: got.append(b) or True, now=0.), 1000
    assert lib.hdm_tx_start(tx, b6(HT), b6(PC), o.pack(), len(o.pack()), 77, r.choice([1, 2, 3]))
    p, n, h, b = r.choice([0, .2, .5]), C.c_uint(), Hdr(), C.create_string_buffer(46)
    while lib.hdm_tx_next(tx, now, C.byref(h), C.byref(n)):
        f = []
        for k in range(n.value):
            lib.hdm_tx_frame(tx, k, b)
            f.append(W.AirFrame(2, b.raw))
        now += 5
        m = W.decode_burst([(x.kind, W.hard_llr(x.coded)) for x in c_burst(lib, h, f)], PC)
        assert m is not None and (not n.value or len(m.frames) == n.value)
        if r.random() < p / 2:
            continue
        if n.value:
            m = A.with_frames(m, {i for i in m.frames if r.random() > p})
        a = rx.on(m, now)
        if a and r.random() > p / 2:
            lib.hdm_tx_answer(tx, C.byref(c_header(lib, W.encode(a))))
    s = lib.tx_state(tx)
    assert s in (3, 4, 5) and len(got) <= 1 and (s != 3 or got == [o.pack()]) and (s != 5 or not got)
    if not p:
        assert s == 3


def test_handheld_receiver_rules(lib):
    rx = lib.rx_new(b6(HT), 0)
    o = O.text("hello").pack()
    s = A.Sender(PC, HT, o, 1)
    m = s.next(0)
    a = c_receive(lib, rx, m, 10)
    assert a.flags == W.COMPLETE and lib.n_got() == 1
    assert c_receive(lib, rx, m, 11) == a and lib.n_got() == 1                         # a repeat is confirmed, not shown
    q = W.Control(PC, HT, 1, W.QUERY, 0, s.crc)
    assert c_receive(lib, rx, q, 12).flags == W.COMPLETE
    assert c_receive(lib, rx, W.replace(q, session=2), 500).memory_s == 500
    assert c_receive(lib, rx, W.replace(m, dst=99), 12) is None
    for bad, why in ((O.file("a", b"x").pack(), W.R_NOT_ACCEPTED), (o[:-1] + b"\xff", W.R_NOT_ACCEPTED), (O.text("y" * 1100).pack(), W.R_TOO_LARGE)):
        assert c_receive(lib, rx, A.Sender(PC, HT, bad, 3).next(0), 20).reason == why
    m = A.Sender(PC, HT, O.text("z" * 300).pack(), 9).next(0)
    part = c_receive(lib, rx, m, 30, lost={0})
    assert part.got == frozenset(range(1, 10))
    assert c_receive(lib, rx, A.Sender(PC + 1, HT, o, 9).next(0), 31).reason == W.R_BUSY
    assert c_receive(lib, rx, A.Sender(PC + 1, HT, o, 9).next(0), 200).flags == W.COMPLETE  # the partial has expired
    lib.set_take(0)
    assert c_receive(lib, rx, A.Sender(PC, HT, o, 50).next(0), 201).reason == W.R_NOT_ACCEPTED
    lib.set_take(1)
    for i in range(20):
        c_receive(lib, rx, A.Sender(PC, HT, o, 100 + i).next(0), 300 + i)
    assert c_receive(lib, rx, W.Control(PC, HT, 1, W.QUERY, 0, 5), 400).memory_s == 400 - 303  # honest after forgetting


def test_object_check_agrees_with_python(lib):
    r = random.Random(3)
    cases = [bytes(x) for x in (b"\xc0\x80", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xe0\x80\x80", b"ok\0", b"\xf0\x9f\x91\x8d", b"\xc3", "é€".encode())]
    cases += [r.randbytes(r.randrange(1, 5)) for _ in range(3000)] + ["".join(chr(r.choice([65, 0x5d0, 0x20ac, 0x1f600])) for _ in range(9)).encode() for _ in range(50)]
    for b in cases:
        for kind in (1, 2)[:1 if len(b) == 12 else 2]:                     # twelve bytes: D1, below
            o = b"\xd1" + bytes([kind]) + bytes(8) + b
            try:
                O.unpack(o)
                want = True
            except O.ObjectError:
                want = False
            assert lib.hdm_object_ok(o, len(o)) == want, b


def test_telemetry_and_d1_are_taken_by_their_length(lib):
    """The radio's messenger checks the twelve bytes themselves (m17l_dt1.c, m17l_d1.c)."""
    assert lib.hdm_object_ok(b"\xd1\2" + bytes(20), 22)
    for n in range(40):
        o = b"\xd1\3" + bytes(8 + n)
        assert lib.hdm_object_ok(o, len(o)) == (n == 12)


def test_fuzz(lib):
    """Random headers and frames, under the undefined-behaviour sanitizer."""
    r, rng = random.Random(5), np.random.default_rng(5)
    rx, tx = lib.rx_new(b6(HT), 0), lib.tx_new()
    lib.hdm_tx_start(tx, b6(HT), b6(PC), O.text("x" * 500).pack(), 510, 7, 1)
    n, out = C.c_uint(), Hdr()
    for t in range(3000):
        h = Hdr.from_buffer_copy(r.randbytes(C.sizeof(Hdr)))
        h.dst[:], h.src[:] = b6(HT), b6(PC)
        h.kind, h.codec = r.randrange(4), r.randrange(5)
        if r.random() < .5:
            h.meta[:] = [0, r.randrange(90), 0, 0, r.randrange(5), r.randrange(256), 0, 0, 0, 1, 0, 0]
            h.session = 7
        if lib.hdm_rx_burst(rx, C.byref(h), t):
            lib.hdm_rx_frame(rx, rng.integers(-7, 8, 368).astype(np.int8).ctypes.data, lib.s)
            lib.hdm_rx_end(rx, t, C.byref(out))
        lib.hdm_tx_answer(tx, C.byref(h))
        lib.hdm_tx_next(tx, t, C.byref(out), C.byref(n))
    assert lib.n_got() == 0


def test_memory(lib):
    assert lib.sizes(0) < 1600 and lib.sizes(1) < 1100 and lib.sizes(2) < 2950
    assert rawif.SOFT_MAX == 7
