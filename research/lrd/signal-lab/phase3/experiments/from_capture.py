# SPDX-License-Identifier: MIT
"""LRD-CAPTURE-V1 (LRD-S1's format) through the C receiver, exactly as the radio would feed it: blocks of 256 samples, every gap announced. Offline, files only.
from_capture.py FOLDER... [--pair N ...]      what the receiver finds
from_capture.py --make FOLDER [cn0 dB-Hz]     a SYNTHETIC capture with one burst for test pair 1, message 5, and a gap of one block"""
import argparse
import sys

from sim import B, FORMATS, R, np, receive, spread, wave
from lrdlab import capture as CAP

NAMES = {1: "a burst begins", 2: "decoded", 3: "dropped"}


def listen(c, pairs=(1,), variant="k9"):
    """An open capture -> [(seconds or None behind a gap of unknown length, what, detail, information bits or None)]"""
    if c.rate != 8000:
        raise ValueError("the receiver takes 8000 samples a second, nothing is resampled")
    rx, out, lost = B.Rx(FORMATS, variant, counts=c.counts or 1 / CAP.NOMINAL["hz_per_count"]), [], 0
    for i, (a, b) in enumerate(c.segments()):
        if i:
            n = c.gaps[i - 1][1]
            if rx.gap(n or 0, n is None) == 3:
                out.append((c.time_of(a) and c.time_of(a) / 8000, "dropped", "at a gap", None))
            lost = None if n is None or lost is None else lost + n
        for e in rx.feed(c.x[a:b]):
            t = None if lost is None else e.at / 8000
            if e.what == 1:
                out.append((t, NAMES[1], f"{FORMATS[e.fmt][1]} bits, carrier {e.hz:+.0f} Hz", None))
            elif e.what == 2:
                got = [(p, i) for p in pairs if (i := rx.info(e, p)) is not None]
                out.append((t, NAMES[2], f"CRC fits pair {got[0][0]}" if got else "CRC fits none of the pairs", got[0][1] if got else None))
            elif e.what == 3:
                out.append((t, NAMES[3], "", None))
    return out


def make(folder, cn0=30., seed=1):
    r = np.random.default_rng([seed, 50])
    info = r.integers(0, 2, 72).astype(np.uint8)
    x = receive(R.Channel(cn0, **spread(r)).apply(wave(B.tones(FORMATS, 0, info, 1, 5)), r, 1.5, 1.), None, r)
    keep = np.ones(x.size, bool)
    keep[40000:40256] = False
    d = CAP.write(folder, x[keep], gaps=[(40000, 256, "overrun")], gain_calibration=dict(CAP.NOMINAL, status="exact", hz_per_count=1 / 5.8, uncertainty_percent=0), extensions=dict(scene="one 50-symbol/s burst of 96 bits, pair 1, message 5", cn0_dbhz=cn0))
    return d, info


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("folder", nargs="+")
    a.add_argument("--make", action="store_true")
    a.add_argument("--pair", type=int, nargs="*", default=[1])
    a = a.parse_args()
    if a.make:
        print(make(a.folder[0], *map(float, a.folder[1:2]))[0])
        sys.exit()
    for f in a.folder:
        c = CAP.read(f)
        print(f"{f}: {'OK' if c.ok else 'REJECTED'} ({c.label})", *(f"\n  {i.level} {i.code}: {i.text}" for i in c.issues))
        if c.ok and c.rate == 8000:
            for t, what, detail, _ in listen(c, a.pair):
                print(f"  {'   ?   ' if t is None else f'{t:6.2f} s'}  {what}  {detail}")
