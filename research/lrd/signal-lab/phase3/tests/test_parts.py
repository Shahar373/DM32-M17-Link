# SPDX-License-Identifier: MIT
"""Everything but the signal path, C against Python, bit for bit."""
import ctypes as C
import json

import numpy as np
import pytest

import build as B
from lrd import fec, modem as X, packet as K, text as T

F = [(1190, 448), (600, 288), (300, 176), (200, 96)]


def seq(what, a, b, c, n):
    o = np.zeros(n, np.uint8)
    B.lib().lrd_sequence(what.encode(), C.c_uint32(a), b, c, o.ctypes.data_as(C.c_void_p), n)
    return o


def test_sequences():
    for t in range(0, 1024, 7):
        assert (seq("tag ", t, -1, -1, 16) == X.seq(f"tag {t}", 16)).all()
    r = np.random.default_rng(1)
    for _ in range(300):
        p, m = int(r.integers(1, 1 << 24)), int(r.integers(256))
        assert (B.answer(p, m) == X.answer_tones(p, m, 1, 144)).all()
        assert B.lib().lrd_tag_of(C.c_uint32(p), m, 2) == X.tag_of(p, m, 2)


@pytest.mark.parametrize("variant", ["k9", "k9-half", "k7", "k7-half"])
def test_burst(variant):
    """The sender makes exactly the tones of phase 2's candidate"""
    r = np.random.default_rng(2)
    for f, (n, k) in enumerate(F):
        m = X.Mode("x", k, n, reps=96, dev=300., front=96, word=8, gens=B.code_of(variant))
        i, p, g = r.integers(0, 2, k - 24).astype(np.uint8), int(r.integers(1, 1 << 24)), int(r.integers(256))
        last = {96: 0, 176: 1, 288: 2, 448: 3}[k]                                    # phase 1 names the class, phase 3 the row of the table
        t = B.tones(F, f, i, p, g, variant)
        w = X.tones_of(m, X.seal(i, p), X.tag_of(p, g))
        w[88:96] = X.last_words(96)[f]
        assert X.Mode("x", k, n, reps=96, front=96, word=8).format == last
        assert (t == w).all()


def test_order():
    for n in (3 * 448, 3 * 96, 2 * 448, 2 * 576, 3 * 576, 2 * 176):
        o, at = np.argsort(np.arange(n) * .6180339887498949 % 1., kind="stable"), 0
        for x in o:
            assert at == x
            at = B.lib().lrd_next_place(at, n)


def test_crc():
    r = np.random.default_rng(3)
    for k in (96, 176, 288, 448):
        for _ in range(50):
            u, p = X.seal(r.integers(0, 2, k - 24).astype(np.uint8), 7654321), np.packbits
            assert B.lib().lrd_unseal(p(u).tobytes(), k, 7654321) and not B.lib().lrd_unseal(p(u).tobytes(), k, 7654320)
            assert B.lib().lrd_crc(p(u[:-24]).tobytes(), k - 24) == int("".join(map(str, fec.crc(u[:-24], 24))), 2)


class Pos(C.Structure):
    _fields_ = [("kind", C.c_uint8), ("urgent", C.c_uint8), ("number", C.c_uint8), ("lat", C.c_int32), ("lon", C.c_int32), ("alt", C.c_int16), ("battery", C.c_uint8), ("age", C.c_uint8)]


def test_position():
    r, l = np.random.default_rng(4), B.lib()
    for i in range(3000):
        la, lo = int(r.integers(-900000000, 900000001)), int(r.integers(-1800000000, 1800000000))
        if i < 4:
            la, lo = [(900000000, 1799999999), (-900000000, -1800000000), (0, 0), (1, -1)][i]
        kind, alt, bat = int(r.integers(3)), [None, int(r.integers(-700, 6000))][int(r.integers(4) > 0)], [None, int(r.integers(101))][int(r.integers(4) > 0)]
        age = int(r.integers(8))
        p = K.Position(la / 1e7, lo / 1e7, alt, bat, (3, 10, 20, 50, 200, 1000, 5000, None)[age], int(r.integers(32)), kind, bool(r.integers(2)))
        q, b = Pos(kind, p.urgent, p.number, la, lo, -32768 if alt is None else alt, 255 if bat is None else bat, age), np.zeros(9, np.uint8)
        l.lrd_pos_put(C.byref(q), b.ctypes.data_as(C.c_void_p))
        w = K.pack_position(p)
        assert (np.unpackbits(b) == w).all(), p
        o = Pos()
        assert l.lrd_pos_get(b.ctypes.data_as(C.c_void_p), C.byref(o))
        u = K.unpack_position(w)
        assert (o.kind, o.number, o.age) == (kind, p.number, age)
        assert (o.alt == -32768) if u["alt_m"] is None else o.alt == u["alt_m"]
        assert (o.battery == 255) if u["battery"] is None else o.battery == u["battery"]
        if kind != K.NOFIX:
            assert abs(o.lat / 1e7 - u["lat"]) < 1.1e-7 and abs(o.lon / 1e7 - u["lon"]) < 1.1e-7


def text_both(s, order=2):
    l, model = B.lib("k9", order), "2s" if order == 2 else "1"
    w, b = K.pack_text(s, 5, True, model), np.zeros(56, np.uint8)
    n = l.lrd_text_put(s.encode(), 5, True, b.ctypes.data_as(C.c_void_p), 424)
    if w is None or w.size > 424:
        assert n < 0
        return None
    assert n > 0 and (np.unpackbits(b)[:w.size] == w).all(), s
    o = np.zeros(1000, np.int32)
    k = l.h_text(b.ctypes.data_as(C.c_void_p), 424, o.ctypes.data_as(C.c_void_p), 1000)
    got = bytes(o[:k - 10000].astype(np.uint8)).decode() if k >= 10000 else "".join(map(chr, o[:k]))
    assert got == s
    return n


@pytest.mark.parametrize("order", [2, 1])
def test_text(order):
    m = json.loads((T.DATA / "field_messages.json").read_text())
    h = json.loads((T.DATA / "text_heldout.json").read_text())
    every = [s for v in m.values() if isinstance(v, list) for s in v] + [s for v in h.values() if isinstance(v, list) for _, s in v[:150]]
    every += ["", "א", "a", "שלום 123", "😀😀 ok", "日本語のメッセージ", "\n\t", "x" * 60, "é" * 30]
    n = sum(text_both(s, order) is not None for s in every)
    assert len(every) > 200 and n > 200


def test_text_garbage():
    """Bits that are no text end, and never run away"""
    r, l, o = np.random.default_rng(5), B.lib(), np.zeros(4000, np.int32)
    for _ in range(3000):
        b = r.integers(0, 256, 56).astype(np.uint8)
        b[0] |= 0xC0
        assert l.h_text(b.ctypes.data_as(C.c_void_p), 424, o.ctypes.data_as(C.c_void_p), 4000) < 11000


def test_duplicates():
    """The last eight messages are remembered by pair, number and content. A number known only by its lowest 5 bits never shows a message twice nor hides a new one"""
    l, m = B.lib("k9"), C.create_string_buffer(256)
    l.lrd_link_init(m)
    l.lrd_link_received.restype = C.c_bool

    def new(pair, msg, sure=True, crc=None):
        return l.lrd_link_received(m, C.c_uint32(pair), C.c_uint8(msg), C.c_uint32(1000 * pair + msg % 32 if crc is None else crc), C.c_bool(sure))
    assert new(1, 5) and not new(1, 5) and new(2, 5) and new(1, 37)
    assert not new(1, 69, False) and new(1, 69, False, 77) and not new(1, 5, True, 77)     # the same content; another; that again, now sure of the number
    assert new(1, 37, True, 77)
    assert new(1, 38, False) and not new(1, 6) and not new(1, 6)                             # the first guess of the number was wrong
    assert new(1, 6, True, 0) and not new(1, 6, True, 0)
    for i in range(8):
        assert new(3, 100 + i)
    assert new(1, 5) and not new(3, 107) and new(3, 100)



def test_filling_tables_keeps_the_text_between_them():
    import tables
    s = "a\n<!-- table x -->\n<!-- end -->\nkeep me\n<!-- table y -->\nold\n<!-- end -->\nb\n"
    n = tables.fill(s, "\n", str.upper)
    assert "keep me" in n and "old" not in n and n.count("<!-- end -->") == 2 and tables.fill(n, "\n", str.upper) == n
    with pytest.raises(AssertionError):
        tables.fill("<!-- table x -->\n<!-- table y -->\n<!-- end -->\n<!-- end -->\n", "\n", str.upper)
