# SPDX-License-Identifier: MIT
"""The fallback that asks nothing new of the radio: wide two-level FSK, spread with balanced code words, detected on the frequency samples as
they are (no re-modulation, no zero-frequency response, no exact gain, no carrier search: an offset is a constant and drops out).

  chips   +-3 dibits, `chip` dibits long, outer deviation dev; every coded bit is a balanced word of `spread` chips, sent as it is or inverted
  front   one known chip sequence; its correlation, normalised by the local signal power, opens a burst; one sequence per format
  tag     one of 1024 words (two covered Walsh sets), twice: 256 message tags x 4 versions
Below the FM threshold this loses about 2 dB for each dB of level, as LRD-S1's contract says."""
from __future__ import annotations

import dataclasses
import functools
import hashlib

import numpy as np
from scipy import signal
from scipy.linalg import hadamard

from . import fec, modem as X, radio as R

FS8, TAGC = 8000, 512


def _rng(what):
    return np.random.default_rng(int.from_bytes(hashlib.sha256(what.encode()).digest()[:8], "big"))


@functools.cache
def words(n, count, what):
    """Balanced +-1 words with few long runs."""
    r, out = _rng(f"word {what}"), []
    while len(out) < count:
        w = r.permutation(np.repeat([1., -1.], n // 2))
        if n < 8 or np.max(np.abs(np.cumsum(w))) <= max(2, n // 6):
            out.append(w)
    return np.stack(out)


@dataclasses.dataclass(frozen=True)
class Mode:
    name: str
    k: int
    spread: int                                     # chips per coded bit
    gens: tuple = fec.K9_3
    chip: int = 4                                   # dibits per chip: 4 = 1200 chips/s
    dev: float = 2000.
    front: int = 1536                               # chips
    crc: int = 24

    sent: int = 0                                   # coded bits per burst (0: all of the mother code)

    @property
    def n(self):
        return self.sent or self.fec.n

    @functools.cached_property
    def fec(self):
        return fec.Conv(self.k, self.k * len(self.gens), self.gens, crc=self.crc)

    order = X.Mode.order
    ncoded = property(lambda self: self.n)
    places = X.Mode.places

    @property
    def rate(self):
        return R.SYM / self.chip

    @functools.cached_property
    def cover(self):
        return words(self.spread, self.n, self.name.split("/")[0] + " cover")

    @functools.cached_property
    def fronts(self):
        return words(self.front // 16, 16, self.name.split("/")[0] + " front").ravel()

    @functools.cached_property
    def tags(self):
        c = _rng("tag cover").choice([-1., 1.], (2, TAGC))
        return np.concatenate([hadamard(TAGC) * c[0], hadamard(TAGC) * c[1]])

    @property
    def nchips(self):
        return self.front + self.n * self.spread + 2 * TAGC

    @property
    def airtime(self):
        return self.nchips / self.rate


def send(m: Mode, u, tag):
    b = 1 - 2. * m.fec.encode(u)[m.places(tag % X.VERSIONS)]
    h = m.n // 2
    d = m.cover * b[:, None]
    c = np.concatenate([m.fronts, d[:h].ravel(), m.tags[tag], d[h:].ravel(), m.tags[tag]])
    return R.chip_tx(np.repeat(3 * c, m.chip), m.dev)


@functools.cache
def _pulse(m_chip, dev):
    """A chip as the receiver's samples show it, at 8 kHz: used only through the running mean below."""
    return int(round(m_chip / R.SYM * FS8 * 6))


def _chips(y, m, t0, ppm, count, first=0):
    """Mean frequency over each chip, on a grid 6 times finer than 8 kHz."""
    c = np.concatenate([[0], np.cumsum(y)])
    at = (t0 + (first + np.arange(count + 1)) / m.rate * (1 + ppm * 1e-6)) * FS8 + .5
    v = np.interp(at, np.arange(c.size), c)
    return np.diff(v) * m.rate / FS8


@functools.cache
def _template(m):
    w = np.repeat(m.fronts, 1)
    n = int(m.front / m.rate * FS8)
    x = np.arange(n + 1)
    c = np.concatenate([[0], np.cumsum(w)])
    v = np.diff(np.interp(x / FS8 * m.rate, np.arange(c.size), c))
    return (v - v.mean()) / np.linalg.norm(v - v.mean())


def limiter(y, clip):
    """Clicks are far larger than any wanted frequency: hold them at +-clip Hz around the running mean."""
    if not clip:
        return y
    n = FS8 // 2
    mean = signal.oaconvolve(y, np.ones(n) / n, "same")
    return np.clip(y - mean, -clip, clip)


def listen(x, modes, pairs, store=None, now=0., keep_s=40., rx=R.Dm32(), clip=3500., open_at=6.2, tries=2, given=None):
    """8 kHz integer samples -> events, as modem.listen. open_at: standard deviations of the normalised correlation."""
    store, out = store if store is not None else X.Store(), []
    y = limiter(R.linear(x, rx), clip)
    c = []
    for m in modes:
        if given:
            c = [(99., *given)]
            break
        t = _template(m)
        if y.size <= t.size:
            continue
        r = signal.oaconvolve(y, t[::-1], "valid")
        p = np.convolve(np.concatenate([[0], np.cumsum((y - y.mean()) ** 2)]), [1.], "same")
        s = r / np.sqrt((p[t.size:] - p[:-t.size]) / t.size + 1e-9)
        s = s.copy()
        for _ in range(tries):
            i = int(np.argmax(s))
            if s[i] < open_at:
                break
            f = 0.
            if 0 < i < s.size - 1:
                a, b, d = s[i - 1:i + 2]
                f = float(np.clip(.5 * (a - d) / (a - 2 * b + d + 1e-12), -.5, .5))
            c.append((float(s[i]), m, (i + f) / FS8, 0.))
            s[max(0, i - 400):i + 400] = -99
    c.sort(key=lambda q: -q[0])
    for s, m, t0, _ in c[:tries]:
        if any(e["info"] is not None and t0 < e["t0"] + e["mode"].airtime and t0 + m.airtime > e["t0"] for e in out):
            continue
        h, sp = m.n // 2, m.spread
        at = m.front + h * sp
        v = _chips(y, m, t0, 0., m.nchips)
        q = m.tags @ (v[at:at + TAGC] - v[at:at + TAGC].mean()) + m.tags @ (v[-TAGC:] - v[-TAGC:].mean())
        tag = int(np.argmax(q))
        z = np.sort(q)
        sd = np.sqrt(np.mean(z[:-1] ** 2)) + 1e-9
        margin = float((z[-1] - np.max(np.delete(q, np.arange(tag // 4 * 4, tag // 4 * 4 + 4)))) / sd)
        w = np.concatenate([v[m.front:at], v[at + TAGC:-TAGC]]).reshape(-1, sp)
        amp = max(float(v[:m.front] @ m.fronts) / m.front, 1e-3)
        g = ((w - w.mean(1)[:, None]) * m.cover).mean(1)
        var = max(np.mean(g ** 2) - amp ** 2, .02 * amp ** 2, 1e-6)
        L = np.zeros(m.fec.n)
        np.add.at(L, m.places(tag % X.VERSIONS), 2 * amp * g / var)
        ev = dict(mode=m, t0=t0, f0=0., score=s, tag=tag, info=None, pair=None, combined=False, margin=margin)
        key = (m.name.split("/")[0], tag // X.VERSIONS)
        old = store.key == key and margin > .6 and now + t0 - store.at <= keep_s
        for l, comb in [(L, False)] + ([(L + store.L, True)] if old else []):
            u, _ = m.fec.decode(l)
            for p in pairs:
                i = X.unseal(u, p, m.crc)
                if i is not None:
                    ev.update(info=i, pair=p, combined=comb)
                    break
            if ev["info"] is not None:
                break
        if ev["info"] is None and margin > .6:
            store.L, store.key, store.at = (L + store.L if old else L), key, now + t0 + m.airtime
        elif ev["info"] is not None and store.key == key:
            store.key, store.L = None, None
        out.append(ev)
    return out


def answer(what, chips, m: Mode):
    """A balanced chip sequence only the sender of a message expects."""
    c = _rng(f"answer {what}")
    return np.concatenate([c.permutation(np.repeat([1., -1.], 8)) for _ in range(chips // 16)])


def send_chips(c, m: Mode):
    return R.chip_tx(np.repeat(3 * c, m.chip), m.dev)


def hear_answer(x, m: Mode, chips, window, rx=R.Dm32(), clip=3500., p_false=1e-7):
    """-> (heard, deviations, threshold). The correlation of a sequence of over a thousand chips with noise is normal; the threshold is that of the
    normal law for p_false over all positions."""
    from scipy.stats import norm
    y = limiter(R.linear(x, rx), clip)
    a = max(0, int(window[0] * FS8))
    n = int(chips.size / m.rate * FS8)
    y = y[a:int(window[1] * FS8) + n + 1]
    c = np.concatenate([[0], np.cumsum(chips)])
    t = np.diff(np.interp(np.arange(n + 1) / FS8 * m.rate, np.arange(c.size), c))
    t = (t - t.mean()) / np.linalg.norm(t - t.mean())
    r = signal.oaconvolve(y, t[::-1], "valid")
    p = np.concatenate([[0], np.cumsum((y - y.mean()) ** 2)])
    s = float((r / np.sqrt((p[n:] - p[:-n]) / n + 1e-9)).max())
    th = float(norm.isf(p_false / max(r.size, 1)))
    return s >= th, s, th
