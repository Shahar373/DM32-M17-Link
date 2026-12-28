#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""What does a steady carrier of unknown level show about a radio? Faults are planted, the analysis (phase.carrier) knows nothing of them.
The carrier stands 300 Hz off center. REALISTIC SIMULATION. usage: x2_carrier.py [faults | level | length | short] -> results/carrier_<part>.csv"""
import sys
import time

import numpy as np
from scipy import signal

from base import run, save, show
from lrd import radio as R
from lrdlab import path as P, phase as H

F = {"intact": {}, "stops at 300 kHz": dict(limit_hz=300e3, up=128), "stops at 100 kHz": dict(limit_hz=100e3, up=64), "stops at 50 kHz": dict(limit_hz=50e3), "stops at 20 kHz": dict(limit_hz=20e3),
     "gain -5 %": dict(counts=5.51), "gain +2 %": dict(counts=5.916), "high-pass 0.03 Hz": dict(hp_hz=.03), "high-pass 0.1 Hz": dict(hp_hz=.1), "high-pass 0.3 Hz": dict(hp_hz=.3), "high-pass 1 Hz": dict(hp_hz=1.),
     "AFC 0.1 Hz": dict(afc_hz=.1), "filter 1.7 kHz": dict(half_hz=1700.), "soft filter": dict(shape="butter"), "60 Hz rms after the detector": dict(noise_hz=60.),
     "drift 1 Hz/s": dict(_drift=1.), "drift 3 Hz/s": dict(_drift=3.), "phase noise, 0.3 Hz line": dict(_pn=.3), "phase noise, 1 Hz line": dict(_pn=1.)}
PARTS = {"faults": [(f, c, 40.) for f in F for c in (30., 40.)], "level": [(f, c, 40.) for f in ("intact", "stops at 100 kHz") for c in (18., 20., 22., 24., 26., 34., 42., 44., 50., 60.)],
         "length": [(f, 30., s) for f in ("intact", "stops at 100 kHz", "gain -5 %") for s in (10., 20., 80.)],
         "short": [(f, c, 5.) for f in ("intact", "stops at 300 kHz", "stops at 100 kHz") for c in (22., 24., 26., 30., 38.)]}         # what S1's proven cable speed records without a gap
SEEDS = 12 if sys.argv[1:] == ["short"] else 6


def scene(cn0, seconds, r, drift=0., pn=0., offset=300.):
    t = np.arange(int(seconds * R.FS)) / R.FS
    ph = 2 * np.pi * (offset * t + drift * t * t / 2)
    if pn:                                                              # a free-running oscillator's walk: Lorentzian line of this width
        ph = ph + np.cumsum(r.normal(0, np.sqrt(2 * np.pi * pn / R.FS), t.size))
    return P.noise(seconds, r, cn0) + np.exp(1j * ph)


def job(a):
    (f, c, s), seed = a
    k = dict(F[f])
    r = np.random.default_rng([seed, int(c * 10), int(s)])
    z = scene(c, s, r, k.pop("_drift", 0.), k.pop("_pn", 0.))
    return (f, c, s), H.carrier(H.hertz(P.receive(z, P.Hw(**k), r)))


if __name__ == "__main__":
    for part in sys.argv[1:] or list(PARTS):
        t, acc = time.time(), {}
        for k, v in run(job, [(p, s) for s in range(SEEDS) for p in PARTS[part]]):
            acc.setdefault(k, []).append(v)
        rows = []
        for (f, c, s), v in acc.items():
            g = [x for x in v if x["found"]]
            m = lambda key, q=np.mean: float(q([x[key] for x in g])) if g else float("nan")      # noqa: E731
            rows.append(dict(fault=f, cn0_dbhz=c, seconds=s, runs=len(v), tone_found=len(g), deficit_db=m("deficit_db"), deficit_sd=m("deficit_db", np.std), deficit_without_scaling_db=m("deficit_unscaled_db"), scale=m("scale"), scale_sd=m("scale", np.std),
                             scale_known=m("scale_known"), cn0_estimate=m("cn0_dbhz"), drift_hz_s=m("drift_hz_s"), wander_hz=m("wander_hz"), offset_hz=m("offset_hz")))
        save(f"carrier_{part}", rows, t, seeds=f"0..{SEEDS - 1}")
        show(rows)
