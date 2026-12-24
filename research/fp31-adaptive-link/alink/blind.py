# SPDX-License-Identifier: MIT
"""Robust data with nothing told to the receiver. SIMULATION on the DM32's 8 kHz discriminator samples.

A burst is COPIES blocks; a block is one known 40 ms frame (an acquisition word) and then the message's frames. The word is a two-level sequence of
192 symbols; which word it is says how many frames follow and carries one toggle bit, so that the copies of two messages are never added.
The receiver correlates all words with every sample, takes the timing from the peak, predicts the later blocks by the clock, and adds the copies.
It knows only the pair's session number, set when the radios were paired (it is in the CRC-16). A block whose word came before the first
detection is lost: nothing is stored that a radio would not have stored."""
from __future__ import annotations

import dataclasses
import functools

import numpy as np

from hdlab import hdproto as H
from hdlab.wave import modulate

from . import phy as P
from .frames import DataFrame, bits_to_levels, levels_to_llr

D, SESSION = DataFrame(), 0x5A3C
FS, SPS, BLOCK = 8000, 8000 / 4800, 320         # samples a second, per symbol, per frame
WORDS = {"text0": 12, "text1": 12, "pos0": 4, "pos1": 4, "ack": 1}
COPIES = 4
THRESH, FOLLOW = .40, .22                       # normalised correlation: to open on, and to go on adding a predicted block (results/blind_noise.csv)


@functools.cache
def word(name):
    """Balanced +-3 symbols; found by a fixed seed, no code family claimed."""
    r = np.random.default_rng([7, sorted(WORDS).index(name)])
    return r.permutation(np.repeat([3., -3.], 96))


@functools.cache
def _template(name):
    """The word as the tap delivers it, mean of many sampling phases taken out: zero mean, unit norm, and its place in time."""
    s = np.concatenate([np.tile([3., -3.], 40), word(name), np.tile([3., -3.], 40)])
    x = P.tap(np.concatenate([modulate(s, P.W), np.zeros(4800)]).astype(np.complex64), phase=0.).astype(float)
    a = round(80 * SPS) + _shift()
    t = x[a:a + BLOCK] - x[a:a + BLOCK].mean()
    return t / np.linalg.norm(t)


@functools.cache
def _shift():
    """Fixed delay of the modulator and tap in samples, by the best agreement with the ideal levels."""
    s = np.random.default_rng(1).choice([-3., 3.], 400)
    x = P.tap(np.concatenate([modulate(s, P.W), np.zeros(4800)]).astype(np.complex64), phase=0.).astype(float)
    at = lambda d: np.interp(np.arange(50, 350) * SPS + d, np.arange(x.size), x)      # noqa: E731
    return round(float(max(np.arange(0, 40, .25), key=lambda d: np.corrcoef(at(d), s[50:350])[0, 1])) - SPS / 2)


@functools.cache
def _mid():
    """Sample offset of a word's first symbol centre from the start of its template."""
    x, best = _template("text0"), []
    for d in np.arange(-1, 4, .05):
        y = np.interp(np.arange(192) * SPS + d, np.arange(BLOCK), x)
        best.append((np.corrcoef(y[1:-1], word("text0")[1:-1])[0, 1], d))
    return max(best)[1]


@functools.cache
def _mf():
    """Receive filter at 8 kHz: a short low-pass at half the symbol rate, unity at DC."""
    n = np.arange(-12, 13)
    h = np.sinc(n * 4800 * 1.0 / FS) * np.hamming(n.size)
    return h / h.sum()


def correlate(x, names=tuple(WORDS)):
    """-> (words, positions) normalised correlation in -1..1 of every word at every sample; level and frequency offset drop out."""
    from scipy.signal import fftconvolve
    x = np.asarray(x, float)
    one = np.ones(BLOCK)
    m, q = fftconvolve(x, one, "valid"), fftconvolve(x * x, one, "valid")
    s = np.sqrt(np.maximum(q - m * m / BLOCK, 1.))
    return np.stack([fftconvolve(x, _template(n)[::-1], "valid") / s for n in names])


def soft(y, at, gain, offset):
    """The 192 symbol values of the frame that starts at sample `at`, as levels, and how clean they are."""
    v = np.interp(at + _mid() + np.arange(192) * SPS, np.arange(y.size), y)
    v = (v - offset) / gain
    e = np.mean((np.abs(v) - 3) ** 2)
    return v / (1 + e)


@functools.cache
def _gain(name):
    """Filtered template -> size of a +-3 symbol."""
    y = np.convolve(_template(name), _mf(), "same")
    v = np.interp(_mid() + np.arange(192) * SPS, np.arange(BLOCK), y)
    return float(np.polyfit(word(name)[2:-2], v[2:-2], 1)[0])


@dataclasses.dataclass
class Rx:
    """What a radio would keep between bursts: the soft sum of the frames still missing, for one toggle bit."""
    name: str = ""
    llr: np.ndarray | None = None
    have: dict = dataclasses.field(default_factory=dict)
    at: float = -1e9


def receive(x, rx, now=0., copies=COPIES, keep_s=20., thresh=None, names=tuple(WORDS)):
    """One stretch of samples. -> events: dict(word, at (s), first (s of the first detection), frames {index: payload}, new, blocks).
    rx is changed. The scan is causal: a word opens a call when it is heard, and only blocks after it are added."""
    r = correlate(x, names)
    y = np.convolve(np.asarray(x, float), _mf(), "same")
    top, which = r.max(0), r.argmax(0)
    out, i = [], 0
    hits = np.flatnonzero(top > (THRESH if thresh is None else thresh))
    while True:
        j = hits[np.searchsorted(hits, i):]
        if not j.size:
            return out
        a = int(j[0])
        a = a + int(np.argmax(top[a:a + 4]))               # the peak is within a sample or two of the first crossing
        name = names[which[a]]
        n, w = WORDS[name], list(names).index(name)
        if name != rx.name or now + a / FS - rx.at > keep_s:
            rx.name, rx.llr, rx.have = name, np.zeros((n, 184)), {}
        rx.at, blocks, k, before, last = now + a / FS, 0, 0, len(rx.have), a
        done_at = None
        while k < copies:
            b = a + k * (n + 1) * BLOCK
            if b + (n + 1) * BLOCK > len(x):
                break
            lo = max(0, b - 3)
            p = lo + int(np.argmax(r[w, lo:b + 4])) if k else b
            c = r[w, p]
            if k and c < FOLLOW:
                k += 1
                continue
            f, last = 0., p
            if 0 < p < r.shape[1] - 1:                     # peak between samples
                l, m, h = r[w, p - 1:p + 2]
                f = float(np.clip(.5 * (l - h) / (l - 2 * m + h + 1e-12), -.5, .5))
            seg = np.asarray(x[p:p + BLOCK], float)
            gain = max(float(seg @ _template(name)), 1.) * _gain(name)
            offset = float(seg.mean())
            for q in range(n):
                rx.llr[q] += levels_to_llr(soft(y, p + f + (q + 1) * BLOCK, gain, offset)[8:], True)
            blocks += 1
            for q in range(n):
                if q not in rx.have:
                    g = D.decode_llr(rx.llr[q][None], SESSION)
                    if g and g[0] == q:
                        rx.have[q] = g[1]
            if len(rx.have) == n and done_at is None:
                done_at = now + (p + (n + 1) * BLOCK) / FS
            k += 1
        if blocks:
            out.append(dict(word=name, at=now + a / FS, frames=dict(rx.have), new=len(rx.have) - before, blocks=blocks, whole=len(rx.have) == n, done=done_at, corr=float(top[a])))
        i = last + (n + 1) * BLOCK - 8 if blocks else a + 8        # listen again right after the last block that was really there


def burst(name, payloads, copies=COPIES, sync="data"):
    """-> symbols, with a short run-in for the transmitter. sync: the eight symbols in front of each frame. This receiver ignores them; other
    receivers must not take the frame for voice, so it is FP3's data sync (results/recognition_hard.csv shows what the voice sync does)."""
    f = [np.concatenate([H.sync_symbols(sync), bits_to_levels(D.bits(i, p, SESSION), True)]) for i, p in enumerate(payloads)]
    return np.concatenate([np.tile([3., -3.], 48), np.tile(np.concatenate([word(name), *f]), copies), np.tile([3., -3.], 12)])


def airtime(name, copies=COPIES):
    return (96 + copies * 192 * (WORDS[name] + 1) + 24) / 4800
