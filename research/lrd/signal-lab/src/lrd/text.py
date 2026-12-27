# SPDX-License-Identifier: MIT
"""Lossless short text. A static model of Hebrew and English letters drives an integer range coder: every Unicode string goes in and the same string
comes out; what the model does not know costs an escape and 21 bits. No state is shared between messages.

Model: contexts of 0..ORDER earlier symbols, each a short list of (next symbol, weight 1..255) and an escape weight; a missing symbol escapes to the
shorter context. All arithmetic is 32-bit integer, so a radio and a computer agree bit for bit. Files: configs/text_o*.tbl."""
from __future__ import annotations

import functools
import struct
import unicodedata
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "configs"
HEB = "אבגדהוזחטיךכלםמןנסעףפץצקרשת"
SYMS = ["<end>", "<esc>"] + list(HEB + " .,?!:;-'\"()/\n+*#@%&=_" + "0123456789" + "abcdefghijklmnopqrstuvwxyz" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ" + "–…₪°׳״")
ID = {s: i for i, s in enumerate(SYMS)}
END, ESC, NS = 0, 1, len(SYMS)
RAW = 21


def visible(s):
    """User-visible characters: code points that are not combining marks or joiners (a close stand-in for grapheme clusters)."""
    n, join = 0, False
    for c in s:
        if unicodedata.combining(c) or c in "\u200d\ufe0f\u200e\u200f" or 0x1F3FB <= ord(c) <= 0x1F3FF:
            join = c == "\u200d"
            continue
        n += not join
        join = False
    return n


class Model:
    """ctx: tuple of symbol ids -> (total, escape weight, [(symbol, weight)...])."""
    def __init__(self, order, table):
        self.order, self.t = order, table

    @classmethod
    def load(cls, name="2s"):
        return _load(str(name))

    def pack(self):
        out = bytearray(struct.pack("<BI", self.order, len(self.t)))
        for c in sorted(self.t, key=lambda c: (len(c), c)):
            esc, items = self.t[c]
            out += bytes([len(c), *c, len(items), esc]) + b"".join(bytes(i) for i in items)
        return bytes(out)

    @classmethod
    def unpack(cls, b):
        order, n = struct.unpack_from("<BI", b)
        at, t = 5, {}
        for _ in range(n):
            l = b[at]
            c = tuple(b[at + 1:at + 1 + l])
            k, esc = b[at + 1 + l], b[at + 2 + l]
            at += 3 + l
            t[c] = (esc, [(b[at + 2 * i], b[at + 2 * i + 1]) for i in range(k)])
            at += 2 * k
        return cls(order, t)

    def flash_bytes(self):
        """Lists plus 4 bytes to find each context (sorted keys, 16-bit offsets)."""
        return sum(4 + 1 + 2 * len(i) for _, i in self.t.values())

    def steps(self, hist, sym):
        """The coding steps (low, high, total) for a symbol after a history; the last one codes it."""
        out = []
        for k in range(min(self.order, len(hist)), -1, -1):
            e = self.t.get(tuple(hist[len(hist) - k:]))
            if e is None:
                continue
            esc, items = e
            lo = 0
            tot = esc + sum(w for _, w in items)
            for s, w in items:
                if s == sym:
                    return out + [(lo, lo + w, tot)]
                lo += w
            out.append((lo, tot, tot))
        raise KeyError(sym)


@functools.cache
def _load(name):
    return Model.unpack((DATA / f"text_o{name}.tbl").read_bytes())


class _Enc:
    """Carry-free 32-bit arithmetic coder, bit output."""
    def __init__(self):
        self.lo, self.hi, self.pend, self.out = 0, 0xFFFFFFFF, 0, []

    def _bit(self, b):
        self.out += [b] + [1 - b] * self.pend
        self.pend = 0

    def put(self, a, b, tot):
        r = self.hi - self.lo + 1
        self.hi = self.lo + r * b // tot - 1
        self.lo = self.lo + r * a // tot
        while True:
            if self.hi < 1 << 31:
                self._bit(0)
            elif self.lo >= 1 << 31:
                self._bit(1)
                self.lo -= 1 << 31
                self.hi -= 1 << 31
            elif self.lo >= 1 << 30 and self.hi < 3 << 30:
                self.pend += 1
                self.lo -= 1 << 30
                self.hi -= 1 << 30
            else:
                return
            self.lo, self.hi = 2 * self.lo, 2 * self.hi + 1

    def finish(self):
        """Shortest tail that stays inside the interval whatever bits FOLLOW are zeros (the frame is zero-padded)."""
        for n in range(0, 34):
            v = -(-self.lo >> (32 - n)) << (32 - n) if n else 0
            if v >= self.lo and v <= self.hi and v < 1 << 32:
                b = [v >> (31 - i) & 1 for i in range(n)]
                if self.pend and not b:
                    b = [0]
                if b:
                    first, rest = b[0], b[1:]
                    self._bit(first)
                    self.out += rest
                return self.out
        raise AssertionError


class _Dec:
    def __init__(self, bits):
        bits = [int(b) for b in bits]                   # numpy's small integers would overflow below
        self.b, self.at = bits, 32
        self.lo, self.hi = 0, 0xFFFFFFFF
        self.v = 0
        for i in range(32):
            self.v = 2 * self.v + (bits[i] if i < len(bits) else 0)

    def target(self, tot):
        return ((self.v - self.lo + 1) * tot - 1) // (self.hi - self.lo + 1)

    def take(self, a, b, tot):
        r = self.hi - self.lo + 1
        self.hi = self.lo + r * b // tot - 1
        self.lo = self.lo + r * a // tot
        while True:
            if self.hi < 1 << 31:
                d = 0
            elif self.lo >= 1 << 31:
                d = 1 << 31
            elif self.lo >= 1 << 30 and self.hi < 3 << 30:
                d = 1 << 30
            else:
                return
            self.lo, self.hi = 2 * (self.lo - d), 2 * (self.hi - d) + 1
            self.v = 2 * (self.v - d) + (self.b[self.at] if self.at < len(self.b) else 0)
            self.at += 1


def encode(s, model=None):
    """str -> list of bits."""
    m, c, h = model or Model.load(), _Enc(), []
    for ch in s:
        y = ID.get(ch, ESC)
        for st in m.steps(h, y):
            c.put(*st)
        if y == ESC:
            for i in range(0, RAW, 7):
                q = ord(ch) >> (RAW - 7 - i) & 127
                c.put(q, q + 1, 128)
        h = (h + [y])[-m.order:] if m.order else []
    for st in m.steps(h, END):
        c.put(*st)
    return c.finish()


def decode(bits, model=None, limit=4000):
    """list of bits (zero padding allowed) -> str."""
    m, c, h, out = model or Model.load(), _Dec(bits), [], []
    while len(out) < limit:
        y = None
        for k in range(min(m.order, len(h)), -1, -1):
            e = m.t.get(tuple(h[len(h) - k:]))
            if e is None:
                continue
            esc, items = e
            tot, lo = esc + sum(w for _, w in items), 0
            t = c.target(tot)
            for q, w in items:
                if t < lo + w:
                    y = q
                    c.take(lo, lo + w, tot)
                    break
                lo += w
            if y is not None:
                break
            c.take(lo, tot, tot)
        if y == END:
            return "".join(out)
        if y is None:
            raise ValueError("no such symbol")
        if y == ESC:
            v = 0
            for _ in range(0, RAW, 7):
                q = c.target(128)
                c.take(q, q + 1, 128)
                v = v << 7 | q
            out.append(chr(v) if v < 0x110000 else "\ufffd")
        else:
            out.append(SYMS[y])
        h = (h + [y])[-m.order:] if m.order else []
    raise ValueError("no end")


# ---------------------------------------------------------------- simple references
def fixed_pages(s):
    """Bits of a 5-bit teleprinter-like code: pages Hebrew / Latin small / capitals / figures, a page shift costs 5 bits and stays, unknown characters
    5 + 21 bits. Size only."""
    pages = [set(HEB) | set(" ."), set("abcdefghijklmnopqrstuvwxyz .,"), set("ABCDEFGHIJKLMNOPQRSTUVWXYZ .,"), set("0123456789 .,?!:;-'\"()/\n+*#@%")]
    p, n = 0, 5
    for c in s:
        if c not in pages[p]:
            q = [i for i, x in enumerate(pages) if c in x]
            if not q:
                n += 5 + 21
                continue
            p = q[0]
            n += 5 + 2
        n += 5
    return n
