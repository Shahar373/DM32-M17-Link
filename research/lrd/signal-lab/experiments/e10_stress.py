#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""One blind burst, 3 dB above where it works in 90 % of cases, and one thing at a time that the contract leaves open or the air brings.
usage: e10_stress.py [radio|air|fallback|contract ...] (contract: what LRD-S1's contract 1.0 asks to be tried, with faster tones too; fallback: LRD-L through the radio's unknowns, and all three with a
discriminator that cuts clicks) -> results/stress_<part>.csv"""
import sys
import time
import numpy as np
from common import run, save
from lrd import exchange as E, linear as N, modem as X, radio as R, units as U

M15 = X.Mode("text15", 448, 1600, reps=72, front=64, tags=4)
M30, M60 = X.Mode("text30", 448, 784, front=48), X.Mode("text60", 448, 384, reps=288, front=32)
L = E.linear_plan(448).mode
AT = {"text15": 25., "text30": 23.5, "text60": 22.5, L.name: 33.}
CASES = {"radio": [("nothing", {}, {})]
         + [(f"channel filter +-{h:.0f} Hz", {}, dict(half_hz=h)) for h in (1700., 3000., 5000.)] + [("soft filter 3.75 kHz", {}, dict(shape="butter"))]
         + [(f"receiver believes a gain {g:+.0%} off", {}, dict(gain_err=g)) for g in (-.05, -.02, .02, .05)]
         + [(f"high-pass {f} Hz nobody knows of", {}, dict(hp=f)) for f in (.02, .1, .5, 5.)] + [(f"AFC, first order, {f} Hz", {}, dict(afc_hz=f)) for f in (.02, .1, .5)]
         + [("audio level x 1.4", {}, dict(counts=8.)), ("audio level x 2", {}, dict(counts=11.6)), ("drift 3 Hz/s", dict(drift=3.), {}), ("drift 6 Hz/s", dict(drift=6.), {}), ("drift 10 Hz/s", dict(drift=10.), {}), ("offset 1000 Hz", dict(cfo=1000.), {}), ("clock 30 ppm", dict(ppm=30.), {})],
         "air": [(f"4FSK next channel (12.5 kHz) {u:+.0f} dB", dict(fm=(12500., u)), {}) for u in (35., 50., 65.)] + [(f"4FSK same channel {u:+.0f} dB", dict(fm=(0., u)), {}) for u in (10., 15., 20., 25.)]
         + [(f"carrier 700 Hz away {u:+.0f} dB", dict(tone=(700., u)), {}) for u in (10., 15., 20., 25.)] + [(f"carrier 2500 Hz away {u:+.0f} dB", dict(tone=(2500., u)), {}) for u in (15., 25.)]
         + [("ignition: 50 pulses/s of 0.2 ms, +20 dB", dict(impulses=(50., .0002, 20.)), {}), ("clicks: 5/s of 5 ms, +20 dB", dict(impulses=(5., .005, 20.)), {}), ("bursts: 0.1/s of 2 s, +20 dB", dict(impulses=(.1, 2., 20.)), {}), ("bursts: 0.3/s of 1 s, +20 dB", dict(impulses=(.3, 1., 20.)), {})]
         + [(f"Rayleigh {d:.0f} Hz, two paths 50 us apart", dict(doppler=d, delay_s=50e-6, cn0_up=6.), {}) for d in (1., 10.)]}
CUT = [(f"discriminator cuts at +-{h / 1000:g} kHz", {}, dict(limit_hz=h)) for h in (50000., 20000., 12000., 5000., 3000.)]
CASES["fallback"] = CASES["radio"] + [(f"clock {p} ppm", dict(ppm=float(p)), {}) for p in (15, 20)] + CUT
HP = [(f"high-pass {f:g} Hz nobody knows of", {}, dict(hp=f)) for f in (.1, .3, 1.)] + [(f"high-pass {f:g} Hz, undone{w}", dict(undo=f * g), dict(hp=f)) for f in (.3, 1., 5.) for g, w in ((1., ""), (1.1, " with a corner 10 % off"))]
CASES["contract"] = [("nothing", {}, {})] + HP + [("AFC, first order, 0.3 Hz", {}, dict(afc_hz=.3)), ("45 ms of bare carrier first", dict(bare=.045), {}), ("clock 20 ppm", dict(ppm=20.), {}), ("gain 5 % off", {}, dict(gain_err=.05)), ("drift 6 Hz/s", dict(drift=6.), {})]
MODES = {"fallback": (M30, M60, L), "contract": (M15, M30, M60)}


def job(a):
    i, m, seed = a
    name, ch, rx = C[i]
    ch = dict(ch)
    undo, bare = ch.pop("undo", 0.), ch.pop("bare", 0.)
    r = np.random.default_rng([seed, i, 0 if isinstance(m, N.Mode) else m.reps])
    p, q = r.integers(0, 2, m.k - m.crc).astype(np.uint8), int(r.integers(1, 1 << 24))
    c = R.Channel(AT[m.name] + ch.pop("cn0_up", 0.), **{"cfo": r.uniform(-500, 500), "drift": r.uniform(-1, 1), "ppm": r.uniform(-10, 10), **ch})
    u, rx = X.seal(p, q), R.Dm32(**rx)
    if isinstance(m, N.Mode):
        e = N.listen(R.dm32(c.apply(N.send(m, u, X.tag_of(q, 1)), r, .5, .3), rx, r.uniform()), [m], [q], rx=rx)
    else:
        z = np.r_[np.ones(int(bare * R.FS)), X.send(X.tones_of(m, u, X.tag_of(q, 1)), m)]
        e = X.listen(R.remod(R.dm32(c.apply(z, r, .5, .3), rx, r.uniform()), rx, undo_hp=undo), [m], [q], span=1100.)
    return i, m.name, any(x["info"] is not None and (x["info"] == p).all() for x in e), any(x["info"] is not None and (x["info"] != p).any() for x in e)


if __name__ == "__main__":
    for part in sys.argv[1:] or list(CASES):
        t, C, acc, n = time.time(), CASES[part], {}, 40
        for i, m, ok, bad in run(job, [(i, m, s) for s in range(n) for m in MODES.get(part, (M30, M60)) for i in range(len(C)) if part != "fallback" or m is L or "discriminator" in C[i][0]], 4):
            a = acc.setdefault((i, m), [0, 0])
            a[0] += ok
            a[1] += bad
        rows = [dict(case=C[i][0], mode=m, cn0_dbhz=AT[m] + C[i][1].get("cn0_up", 0.), trials=n, decoded=b / n, lo95=U.wilson(b, n)[0], hi95=U.wilson(b, n)[1], wrong=w) for (i, m), (b, w) in sorted(acc.items())]
        save(f"stress_{part}", rows, t, seeds=f"0..{n - 1}")
        for r in rows:
            print(f"{r['case']:48} {r['mode']} {r['decoded']:.2f} wrong {r['wrong']}", flush=True)
