# SPDX-License-Identifier: MIT
"""From C/N0 over time to received 40 ms frames, fast enough for hours of conversation. SIMULATION, calibrated on results/phy_static.csv
(the radio's own modem and framer in noise): C/N0 in 5 ms steps -> channel bit errors, averaged over the interleaved frame -> chance that the
frame is right. bench/validate_model.py checks it on fading, which it was not fitted to."""
from __future__ import annotations

import csv
import dataclasses
import functools

import numpy as np

from . import HERE

STEP_S, SUB, FRAME_S, FPS = .005, 8, .040, 25


@dataclasses.dataclass(frozen=True)
class Mode:
    key: str
    rule: str                                   # lock rule: FP3's own, or following on decodes
    drop: int                                   # bad frames in a row after which the receiver starts again
    family: str = "four"
    label: str = ""


MODES = {
    "HD": Mode("hd", "fp3", 6, label="HD LIVE (IMBE 4400)"),
    "STD": Mode("std", "fp3", 6, label="Standard (Codec2 3200)"),
    "C32": Mode("c32k7", "follow", 12, label="Codec2 3200, strong code"),
    "LR": Mode("mbe24r3", "follow", 12, label="Long range (MBE 2400)"),
    "LR16": Mode("c16x2", "follow", 12, "two", "Long range (Codec2 1600)")}


def _iso(x):
    """Nondecreasing fit (pool adjacent violators)."""
    b = []
    for v in x:
        b.append([v, 1])
        while len(b) > 1 and b[-2][0] > b[-1][0]:
            v2, n2 = b.pop()
            v1, n1 = b.pop()
            b.append([(v1 * n1 + v2 * n2) / (n1 + n2), n1 + n2])
    return np.concatenate([np.full(n, v) for v, n in b])


@functools.cache
def _static():
    out = {}
    with open(HERE / "results" / "phy_static.csv") as f:
        for r in csv.DictReader(f):
            out.setdefault((r["format"], r["rule"]), []).append((float(r["cn0_dbhz"]), float(r["right"]), float(r["channel_ber"]), float(r["sync_seen"])))
    return {k: np.array(sorted(v)) for k, v in out.items()}


@functools.cache
def _ber(family):
    """C/N0 -> log10 of the channel bit error rate, on a grid from 20 to 80 dB-Hz."""
    t = _static()[("c16x2" if family == "two" else "c16r4", "follow")]
    c = np.concatenate([[20, 34], t[:-1, 0], [54, 60, 80]])
    b = np.concatenate([[.5, .45], np.maximum(t[:-1, 2], 1e-3), [1e-4, 1e-6, 1e-9]])
    return c, -_iso(-np.log10(b))


def ber(c, family="four"):
    x, y = _ber(family)
    return 10 ** np.interp(c, x, y)


def equivalent(b, family="four"):
    """Mean channel bit error rate -> the steady C/N0 with the same."""
    x, y = _ber(family)
    return np.interp(-np.log10(np.maximum(b, 1e-9)), -y + 1e-9 * np.arange(y.size), x)


@functools.cache
def _right(name):
    m = MODES[name]
    t = _static()[(m.key, m.rule)]
    p = _iso(t[:, 1])
    c = np.concatenate([[30, 40], t[:, 0], [58, 80]])
    return c, np.concatenate([[0, 0], p, [1, 1]])


def p_right(name, c_eq):
    """Chance that a frame is right, in logit steps between the calibrated points."""
    c, p = _right(name)
    q = np.clip(p, 1e-4, 1 - 1e-4)
    return 1 / (1 + np.exp(-np.interp(c_eq, c, np.log(q / (1 - q)))))


def p_sync(c_eq):
    t = _static()[("mbe24r3", "follow")]
    return np.interp(c_eq, np.concatenate([[30], t[:, 0]]), np.concatenate([[0], np.maximum.accumulate(t[:, 3])]))


def p_header(c_eq, at90=45.6):
    """The HD header, sent twice: 90 % at 45.6 dB-Hz (earlier study, HD_LIVE_PROTOCOL.md), with the slope of the HD voice frame."""
    return p_right("HD", c_eq + 46.3 - at90)


@functools.cache
def impair_db(name, offset_hz=0., ppm=0.):
    """dB that a mistuned radio costs: results/phy_impair.csv near each format's threshold, both signs together, read back on the static curve."""
    m, ref = MODES[name], {}
    with open(HERE / "results" / "phy_impair.csv") as f:
        for r in csv.DictReader(f):
            if r["format"] == m.key and float(r["cn0_dbhz"]) < 50:
                ref.setdefault((abs(float(r["offset_hz"])), abs(float(r["clock_ppm"]))), []).append(float(r["right"]))
    c = np.linspace(41, 50, 901)
    inv = lambda p: float(np.interp(p, p_right(name, c) + 1e-9 * c, c))  # noqa: E731
    return max(0., inv(np.mean(ref[0., 0.])) - inv(np.mean(ref[abs(offset_hz), abs(ppm)])))


def frame_levels(c_sub, family="four"):
    """C/N0 per 5 ms step -> (mean channel BER, equivalent C/N0) per frame."""
    n = c_sub.size // SUB
    b = ber(c_sub[:n * SUB], family).reshape(n, SUB).mean(1)
    return b, equivalent(b, family)


def receive(name, c_eq, ch, u, us, header_u, need=2, header=True):
    """One transmission of len(c_eq) frames through a receiver. u, us: one uniform number per frame, the same for every mode.
    -> bool per frame: right and heard. need: right frames that open a call whose header was missed
    (results/recognition.csv: two that agree on the format and on their place in the record)."""
    m = MODES[name]
    ok, syn = u < p_right(name, c_eq), us < p_sync(c_eq)
    out = np.zeros(len(ok), bool)
    known = header and header_u < p_header(ch)
    locked, votes, bad, last = known, 0, 0, -99
    for i in range(len(ok)):
        if locked:
            bad = 0 if ok[i] else bad + 1
            out[i] = ok[i] and known
            if bad >= m.drop:
                locked = False
        elif ok[i] and syn[i]:
            locked, bad = True, 0
            out[i] = known
        if not known and ok[i] and locked:
            votes = votes + 1 if i - last <= 12 else 1
            last = i
            if votes >= need:
                known = out[i] = True
    return out, known, header and header_u < p_header(ch)
