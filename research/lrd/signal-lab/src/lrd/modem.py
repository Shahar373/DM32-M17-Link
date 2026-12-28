# SPDX-License-Identifier: MIT
"""The LRD burst and its blind receiver.

  burst   [front: 32 known tones, which of a few sequences = the format] [data ... tag ... data ... tag]
  data    information + CRC-24 (masked with the pair's number) -> tail-biting code -> golden-ratio interleaver -> Gray -> tones
  tag     16 tones, twice: one of 1024 sequences = 256 message tags x 4 versions. The tag moves by one with every message of a pair, so neighbours never
          share one. Soft values are added only when format, message tag and carrier (+-100 Hz) agree, in the mother code's places; each version sends other coded bits
  answer  a tone sequence only the sender of that message expects; no decoder, no CRC. Its test is a likelihood ratio, so for noise, for random
          tones and for other people's answers  P(false) <= (positions searched) * exp(-threshold)

The receiver is given nothing: not time, frequency, format, level or message number. A tone lasts reps/4800 s; all tones are +-D or +-D/3, what the
DM32 sends by repeating a dibit (contract). M > 4 needs dithered dibits (not in the contract)."""
from __future__ import annotations

import dataclasses
import functools
import hashlib

import numpy as np
from scipy.special import logsumexp

from . import detect as D, fec, radio as R

FS8 = 8000
FRONT, TAG, TAGS, VERSIONS = 32, 16, 1024, 4
SAME_HZ = 100.                                          # two bursts of one message come from one oscillator
DESIGN_ES = 10 ** .4                                    # level the likelihood ratios assume, linear Es/N0


def seq(what, n, M=4):
    """Balanced pseudo-random tones from a label (fixed for ever by the hash)."""
    r = np.random.default_rng(int.from_bytes(hashlib.sha256(what.encode()).digest()[:8], "big"))
    return r.permutation(np.resize(np.arange(M), n))


@dataclasses.dataclass(frozen=True)
class Mode:
    name: str
    k: int                                              # information bits, CRC included
    nsym: int                                           # data symbols
    reps: int = 144                                     # dibits per tone: 144 = 30 ms
    dev: float = 100.                                   # outer deviation, Hz
    gens: tuple = fec.K9_3
    M: int = 4
    crc: int = 24
    front: int = FRONT
    tags: int = 2
    code: str = "conv"
    word: int = 0                                       # 0: one long front per format. 8: a word of 8 tones, the same for every format of this tone
                                                        # length, repeated; the last word names the format. This is what fits a DM32's memory (lean())

    @property
    def sym_s(self):
        return self.reps / R.SYM

    @property
    def tones(self):
        return np.linspace(-self.dev, self.dev, self.M)

    @property
    def ncoded(self):
        return self.nsym * int(np.log2(self.M))

    @functools.cached_property
    def fec(self):
        """The mother code: everything it can send, or for a polar code exactly what is sent."""
        if self.code == "polar":
            return fec.Polar(self.k, self.ncoded, crc=self.crc)
        return fec.Conv(self.k, self.k * len(self.gens), self.gens, crc=self.crc)

    @functools.cached_property
    def order(self):
        """Golden-ratio order over the coded bits: any stretch of it is spread evenly over the message and over the generators."""
        return np.argsort(np.arange(self.fec.n) * .6180339887498949 % 1., kind="stable")

    def places(self, version=0):
        """Which coded bit each sent bit is."""
        n = self.fec.n
        return self.order[(version * self.ncoded + np.arange(self.ncoded)) % n]

    @functools.cached_property
    def layout(self):
        """-> positions of front, tags (list), data; total symbols."""
        n = self.front + self.nsym + self.tags * TAG
        at = [self.front + round((i + 1) * self.nsym / self.tags) + i * TAG for i in range(self.tags)]
        tag = [np.arange(a, a + TAG) for a in at]
        used = np.concatenate([np.arange(self.front), *tag]).astype(int)
        return np.arange(self.front), tag, np.setdiff1d(np.arange(n), used), n

    @property
    def format(self):
        """Which of the eight formats of a tone length."""
        return FORMATS.index(self.k) if self.k in FORMATS else len(FORMATS)

    @property
    def airtime(self):
        return self.layout[3] * self.sym_s

    @property
    def fronts(self):
        if self.word:
            return np.concatenate([np.tile(word(self.reps), self.front // 8 - 1), last_words(self.reps)[self.format]])
        return seq("front " + self.name.split("/")[0], self.front, self.M)


FORMATS = (96, 176, 288, 448, 576)


@functools.cache
def word(reps):
    """Eight tones, each twice, whose cyclic shifts agree with it in few places."""
    r, best = np.random.default_rng(reps), None
    for _ in range(400):
        w = r.permutation(np.repeat(np.arange(4), 2))
        hit = max((np.roll(w, i) == w).sum() for i in range(1, 8))
        if best is None or hit < best[0]:
            best = (hit, w)
    return best[1]


@functools.cache
def last_words(reps):
    """Six closing words: none ever has the tone the repeated word has there; as different from each other as a random search finds."""
    a, r, best = word(reps), np.random.default_rng(reps + 1), None
    for _ in range(4000):
        w = (a + r.integers(1, 4, (6, 8))) % 4
        d = min((w[i] != w[j]).sum() for i in range(6) for j in range(i))
        if best is None or d > best[0]:
            best = (d, w)
    return best[1]


@functools.cache
def tag_table(M=4):
    return np.stack([seq(f"tag {i}", TAG, M) for i in range(TAGS)])


def tag_of(pair, msg, version=0):
    return VERSIONS * ((hashlib.sha256(f"tag {pair}".encode()).digest()[0] + msg) % (TAGS // VERSIONS)) + version % VERSIONS


def seal(info, pair, n=24):
    """Append the CRC, masked with the pair's number."""
    c = fec.crc(info, n)
    return np.concatenate([info, c ^ fec.bits(pair & ((1 << n) - 1), n)])


def unseal(u, pair, n=24):
    v = u.copy()
    v[-n:] ^= fec.bits(pair & ((1 << n) - 1), n)
    return v[:-n] if fec.crc_ok(v, n) else None


def tones_of(m: Mode, u, tag):
    """k sealed bits -> tone numbers of the whole burst; the tag carries the version."""
    c = m.fec.encode(u)
    f, tg, d, n = m.layout
    t = np.empty(n, int)
    t[f] = m.fronts
    for a in tg:
        t[a] = tag_table(m.M)[tag]
    t[d] = D.map_tones(c[m.places(tag % VERSIONS)], m.M)
    return t


def answer_tones(pair, msg, verdict, n):
    return seq(f"answer {pair} {msg} {verdict}", n)


def send(t, m: Mode, ideal=False):
    """Tone numbers -> 48 kHz baseband, by the DM32's own dibits (four tones) or by dithered ones."""
    if ideal:
        return R.ideal_tx(m.tones[t], m.sym_s)
    if m.M == 4:
        return R.chip_tx(np.repeat(t * 2. - 3, m.reps), m.dev)
    return R.chip_tx(R.dither(np.repeat(m.tones[t], m.reps), max(100., m.dev * 1.2)), max(100., m.dev * 1.2))


# ---------------------------------------------------------------- finding
HOPS, PAD = 4, 2                                        # time steps per tone, frequency steps per 1/T


@dataclasses.dataclass
class Grid:
    """Log-likelihoods on a time-frequency grid: G (hop, bin) of a tone there, base = first bin's frequency."""
    G: np.ndarray
    f: np.ndarray
    hop: float
    m: Mode


def grid(z, m: Mode, span=1100.):
    n = int(round(m.sym_s * FS8))
    hop, nf = n // HOPS, n * PAD
    k = (z.size - n) // hop + 1
    w = np.lib.stride_tricks.sliding_window_view(z, n)[::hop][:k]
    top = int(np.ceil((span + m.dev) * nf / FS8)) + 1
    b = np.arange(-top, top + 1)
    out = np.empty((k, b.size), np.float32)
    for i in range(0, k, 2048):
        out[i:i + 2048] = (np.abs(np.fft.fft(w[i:i + 2048], nf, axis=1)[:, b % nf]) ** 2 / n)
    q = np.median(out, 1) / np.log(2)                   # noise per tone: median of an exponential, smoothed over a second
    s = max(1, int(1. / (hop / FS8)))
    q = np.convolve(np.pad(q, s // 2, "edge"), np.ones(s | 1) / (s | 1), "same")[s // 2:s // 2 + k]
    x = 2 * np.sqrt(DESIGN_ES * out / np.maximum(q, 1e-12)[:, None])
    G = D._lni0(np.minimum(x, 40.)).astype(np.float32)
    return Grid(G, b * FS8 / nf, hop / FS8, m)


def score(g: Grid, tones, span=1100.):
    """Likelihood ratio (nats) of a known sequence against 'some tone each time', at every start hop and carrier bin. -> (hops, bins), bin offset"""
    m = g.m
    off = np.round(m.tones / (g.f[1] - g.f[0])).astype(int)
    c0, c1 = np.searchsorted(g.f, [-span, span])
    c0, c1 = max(c0, -off.min()), min(c1, g.f.size - off.max() - 1)
    nb, nh = c1 - c0, g.G.shape[0] - (len(tones) - 1) * HOPS
    if nh <= 0:
        return np.zeros((0, nb)), c0
    T = np.stack([g.G[:, c0 + o:c1 + o] for o in off])
    mean = np.logaddexp.reduce(T, 0) - np.log(m.M)
    S = np.zeros((nh, nb), np.float32)
    for i, k in enumerate(tones):
        S += T[k, i * HOPS:i * HOPS + nh] - mean[i * HOPS:i * HOPS + nh]
    return S, c0


def peaks(S, count, guard=(6, 4)):
    S, out = S.copy(), []
    while len(out) < count and S.size:
        i, j = np.unravel_index(int(np.argmax(S)), S.shape)
        out.append((float(S[i, j]), i, j))
        S[max(0, i - guard[0]):i + guard[0] + 1, max(0, j - guard[1]):j + guard[1] + 1] = -1e9
    return out


LEAN_HOPS, LEAN_PAD, STEP = 3, 1.5, .25                       # STEP: nats per count of the 8-bit accumulators


def lean(z, m: Mode, span=1100., count=2, open_at=16.):
    """Acquisition with 8 x LEAN_HOPS x bins bytes of memory and no stored samples: for every start phase and carrier an 8-bit running sum of the
    log-likelihood ratios of the repeated word that never falls below zero (Page's CUSUM). Anything that does not know the word drives it down; by
    Lorden's bound each sum reaches the threshold by chance no more often than once in exp(threshold) steps.
    -> [(score, time of the end of the last repeated word seen, carrier)]"""
    n = int(round(m.sym_s * FS8))
    hop, nf = n / LEAN_HOPS, int(n * LEAN_PAD)
    k = int((z.size - n) // hop) + 1
    at = np.round(np.arange(k) * hop).astype(int)
    b = np.arange(-int((span + m.dev) * nf / FS8) - 1, int((span + m.dev) * nf / FS8) + 2)
    P = np.abs(np.fft.fft(np.lib.stride_tricks.sliding_window_view(z, n)[at], nf, axis=1)[:, b % nf]) ** 2 / n
    off = np.round(m.tones * nf / FS8).astype(int)
    c = np.arange(-off.min(), b.size - off.max())
    a = word(m.reps)
    S, q, out = np.zeros((8 * LEAN_HOPS, c.size)), None, []
    for i in range(k):
        med = np.median(P[i]) / np.log(2)
        q = med if q is None else q + (med - q) * hop / FS8                          # noise level with a time constant of a second
        l = D._lni0(np.minimum(2 * np.sqrt(DESIGN_ES * P[i] / max(q, 1e-12)), 40.))
        T = np.stack([l[c + o] for o in off])
        T = T - np.logaddexp.reduce(T, 0) + np.log(4)
        for j in range(8):                                                          # the eight start phases this hop belongs to
            s = (i % LEAN_HOPS) + LEAN_HOPS * ((i // LEAN_HOPS - j) % 8)
            S[s] = np.clip(np.round((S[s] + T[a[j]]) / STEP), 0, 255) * STEP
            if j == 7:
                x = int(S[s].argmax())
                if S[s, x] >= open_at:
                    y0, y1, y2 = S[s, max(x - 1, 0)], S[s, x], S[s, min(x + 1, c.size - 1)]
                    d = .5 * (y0 - y2) / min(y0 - 2 * y1 + y2, -1e-6)
                    out.append((float(y1), (at[i] + n) / FS8, (b[c[x]] + float(np.clip(d, -.5, .5))) * FS8 / nf))
    best = []
    for v in sorted(out, reverse=True):                                             # one entry per burst: the best moment
        if all(abs(v[1] - w[1]) > m.front * m.sym_s or abs(v[2] - w[2]) > 2 * FS8 / nf for w in best):
            best.append(v)
    return best[:count]


def close(z, modes, end, f):
    """Where does the front end, and which format is it? The last repeated word and the closing word, up to four words later (or one earlier)."""
    best, m = None, modes[0]
    t, f = refine(z, m, np.tile(word(m.reps), 3), end - 24 * m.sym_s, f)
    end = t + 24 * m.sym_s
    for m in modes:
        w = np.concatenate([word(m.reps), m.fronts[-8:]])
        for s in (-8, 0, 8, 16, 24, 32):
            t = end + (s - 8) * m.sym_s
            a = max(0, int((t - .1) * FS8))                         # only this stretch of samples matters
            e = D.energies(z[a:a + int((16 * m.sym_s + .2) * FS8)], t - a / FS8, f, m.tones, m.sym_s, 16)
            x = ratio(e, w)
            if best is None or x > best[0]:
                best = (x, m, t, w)
    x, m, t, w = best
    t, f = refine(z, m, w, t, f)
    return m, t - (m.front - 16) * m.sym_s, f


def ratio(e, tones, es=None):
    """The same likelihood ratio from an energy table (symbols x M), level estimated or assumed."""
    n = max((e.sum(1) - e[np.arange(len(tones)), tones]).mean() / (e.shape[1] - 1), 1e-12)     # noise from the tones NOT expected: only ever too high
    l = D._lni0(2 * np.sqrt((DESIGN_ES if es is None else es) * e / n))
    return float((l[np.arange(len(tones)), tones] - logsumexp(l, 1) + np.log(e.shape[1])).sum())


def refine(z, m, tones, t0, f0, at=None):
    """Finer time and frequency around a grid peak, by the energy of the known tones. at: their places in the burst (default 0..)."""
    at = np.arange(len(tones)) if at is None else at
    idx = np.arange(len(tones))
    best = (-1., t0, f0)
    T, F = m.sym_s, 1 / m.sym_s
    for dt, df in ((T / 8, F / 4), (T / 16, F / 8)):
        _, tc, fc = best
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                t, f = tc + a * dt, fc + b * df
                e = _known(z, m, tones, at, t, f)
                if e > best[0]:
                    best = (e, t, f)
    return best[1], best[2]


def _known(z, m, tones, at, t0, f0):
    n = int(round(m.sym_s * FS8))
    s = np.round((t0 + at * m.sym_s) * FS8).astype(int)
    ok = (s >= 0) & (s + n <= z.size)
    if not ok.any():
        return -1.
    i = s[ok, None] + np.arange(n)
    w = np.exp(-2j * np.pi * (f0 + m.tones[tones[ok]])[:, None] * np.arange(n) / FS8)
    return float((np.abs((z[i] * w).sum(1)) ** 2).sum() / n)


# ---------------------------------------------------------------- following
FINE, REACH, MOVE = 6, 120., .05                        # tracker: steps per 1/T, +- Hz around the front's carrier, chance per tone to move one step


def track(z, m, t0, f0, whole=False):
    """Tone energies along a carrier that drifts: a hidden Markov model over the carrier, fed by each tone's likelihood with the tone unknown.
    Causal (what a radio keeps: one number per step), or smoothed over the whole burst for a computer. -> energies (symbols x M), carrier per symbol"""
    n = m.layout[3]
    N = int(round(m.sym_s * FS8))
    j = int(np.ceil(REACH * m.sym_s * FINE))
    off = np.arange(-j, j + 1) / (m.sym_s * FINE)
    s = np.round((t0 + np.arange(n) * m.sym_s) * FS8).astype(int)
    y = z[np.clip(s[:, None] + np.arange(N), 0, z.size - 1)] * ((s >= 0) & (s + N <= z.size))[:, None]
    f = (f0 + m.tones[:, None] + off).ravel()
    e = (np.abs(y @ np.exp(-2j * np.pi * np.arange(N)[:, None] * f / FS8)) ** 2 / N).reshape(n, m.M, off.size)
    q = np.median(e.reshape(n, -1), 1) / np.log(2)
    q = np.convolve(np.pad(q, 16, "edge"), np.ones(33) / 33, "same")[16:-16]
    l = logsumexp(D._lni0(np.minimum(2 * np.sqrt(DESIGN_ES * e / np.maximum(q, 1e-12)[:, None, None]), 40.)), axis=1)
    l[:m.front] = 0
    l -= l.max(1, keepdims=True)

    def filt(l, p):
        out = np.empty_like(l)
        for i, w in enumerate(np.exp(l)):
            p = (1 - MOVE) * p + MOVE / 2 * (np.append(p[1:], 0) + np.append(0, p[:-1]))
            out[i] = p
            p = p * w
            p = p / p.sum() + 1e-9
        return out, p
    p = np.exp(-.5 * (off * m.sym_s / .15) ** 2)
    a, last = filt(l, p / p.sum())
    b = np.log(a + 1e-300) + l
    if whole:
        b = b + np.log(filt(l[::-1], np.ones(off.size) / off.size)[0][::-1])
    k = b.argmax(1)
    return e[np.arange(n), :, k], f0 + off[k]


# ---------------------------------------------------------------- receiving
@dataclasses.dataclass
class Store:
    """What a radio keeps between bursts: one soft buffer with its key, and when it was last used."""
    key: tuple | None = None
    L: np.ndarray | None = None
    at: float = -1e9
    f0: float = 0.
    done: set = dataclasses.field(default_factory=set)                 # (pair, msg) already delivered: answer again, show once


OPEN = 16.                                                              # nats; see threshold table in RESULTS.md
TAG_MARGIN = 5.


def listen(z, modes, pairs, store=None, now=0., keep_s=40., whole=False, tries=2, open_at=OPEN, metric="i0", span=1100., given=None, bits8=False):
    """One stretch of samples -> events. modes: formats looked for. pairs: numbers of the known peers. whole: follow the
    carrier forwards and backwards (a computer that has stored the stretch) instead of only forwards (a radio that must decide as it goes).
    given: (mode, t0, f0) skips the search (oracle bound only). An event: mode, t0, f0, score, tag, info (or None), pair, combined."""
    store, out = store if store is not None else Store(), []
    if given is None and modes[0].word:
        c = []
        for reps in sorted({m.reps for m in modes}):
            g = [m for m in modes if m.reps == reps]
            c += [(s, *close(z, g, t, f)) for s, t, f in lean(z, g[0], span, tries, open_at)]
        c.sort(key=lambda x: -x[0])
    elif given is None:
        c = []
        by = {}
        for m in modes:
            key = (m.reps, m.dev, m.M)
            by[key] = g = by.get(key) or grid(z, m, span)
            S, c0 = score(Grid(g.G, g.f, g.hop, m), m.fronts, span)
            c += [(s, m, i * g.hop, g.f[c0 + j]) for s, i, j in peaks(S, tries) if s >= open_at]
        c.sort(key=lambda x: -x[0])
    else:
        c = [(1e9, *given)]
    for s, m, t, f in c[:tries]:
        if any(e["info"] is not None and abs(f - e["f0"]) < 150. and t < e["t0"] + e["mode"].airtime and t + m.airtime > e["t0"] for e in out):
            continue
        front, tags, data, n = m.layout
        if given is None and not m.word:
            t, f = refine(z, m, m.fronts, t, f)
        e, fs = track(z, m, t, f, whole)
        q = [np.array([ratio(np.concatenate([e[a] for a in tags]), np.tile(w, len(tags))) for w in tag_table(m.M)])][0] if tags else np.zeros(TAGS)
        tag = int(np.argmax(q))
        margin = q[tag] - np.max(np.delete(q, np.arange(tag // VERSIONS * VERSIONS, (tag // VERSIONS + 1) * VERSIONS))) if tags else 0.
        L = np.zeros(m.fec.n)
        np.add.at(L, m.places(tag % VERSIONS), D.soft_bits(e[data], m.M, metric=metric))
        if bits8:                                       # what a radio stores: 8-bit soft values, quarter steps
            L = np.clip(np.round(L * 4), -127, 127) / 4
        ev = dict(mode=m, t0=t, f0=f, score=s, tag=tag, info=None, pair=None, combined=False, margin=float(margin))
        key = (m.name.split("/")[0], tag // VERSIONS)
        tests = [(L, False)]
        old = store.key == key and abs(f - store.f0) <= SAME_HZ and margin >= TAG_MARGIN and now + t - store.at <= keep_s
        if old:
            tests.append((L + store.L, True))
        for x, comb in tests:
            u, _ = m.fec.decode(x)
            for p in pairs:
                i = unseal(u, p, m.crc)
                if i is not None:
                    ev.update(info=i, pair=p, combined=comb)
                    break
            if ev["info"] is not None:
                break
        if ev["info"] is None and s >= open_at and margin >= TAG_MARGIN:                       # keep for the next try; a different message replaces it
            store.L, store.key, store.at, store.f0 = (L + store.L if old else L), key, now + t + m.airtime, float(fs[-1])
        elif ev["info"] is not None and store.key == key:
            store.key, store.L = None, None
        out.append(ev)
    return out


def hear_answer(z, m, tones, window, span=1100., p_false=1e-7, around=None):
    """Is the expected answer in this stretch? window: (first, last) start time, s. around: (Hz, +- Hz) when the peer's carrier is known.
    -> (heard, score, threshold)."""
    lo, hi = window
    a = max(0, int(lo * FS8))
    y = z[a:int((hi + len(tones) * m.sym_s + m.sym_s) * FS8)]
    if around:
        y = y * np.exp(-2j * np.pi * around[0] * np.arange(y.size) / FS8)
        span = around[1]
    g = grid(y, m, max(span, 60.))
    if around:                                         # too few bins for a median: noise from the wide grid
        g = grid(y, m, 1000.)
    S, _ = score(g, tones, span)
    S = S[:max(1, int((hi - lo) / g.hop) + 1)]
    th = float(np.log(max(S.size, 1) / p_false))
    s = float(S.max()) if S.size else -1e9
    return s >= th, s, th
