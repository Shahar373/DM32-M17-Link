#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""What a recording of plain noise (one radio, no signal, no antenna) can tell about the path. SYNTHETIC.

Without a signal the FM discriminator clicks all the time, and clicks have a flat spectrum down to 0 Hz. So
  H: whatever removes DC (a capacitor, an AFC that also runs on noise) shows as a notch at 0 Hz, and its corner can be fitted;
  C: a discriminator that cuts the clicks short loses noise near 0 Hz against noise at 1 to 2 kHz.

    python3 tools/exp_noise_only.py        (1 min; writes results/noise_only.json)"""
import json
import os
import sys

import numpy as np
import scipy.signal as ss

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
import path_model as pm  # noqa: E402

CORNERS = np.concatenate([[0], np.geomspace(.01, 12, 90)])
UP = 32


def noise_iq(seconds, edge, rng):
    n = int(seconds * pm.FS)
    return pm.if_filter((rng.standard_normal(n) + 1j * rng.standard_normal(n)), edge)


def corner(blocks, fs=pm.FT, top=30.0):
    """The first-order corner that fits these recordings best (Whittle likelihood on their raw spectra, below `top` Hz)."""
    n = len(blocks[0])
    f = np.fft.rfftfreq(n, 1 / fs)
    k = (f > 0) & (f <= top)
    p = np.mean([np.abs(np.fft.rfft(b - np.mean(b))[k]) ** 2 for b in blocks], 0)
    m = f[k] ** 2 / (f[k] ** 2 + CORNERS[:, None] ** 2)
    return float(CORNERS[np.argmin(np.log(np.mean(p / m, 1)) + np.mean(np.log(m), 1))])


def low_to_high(x, fs=pm.FT):
    f, p = ss.welch(x, fs, nperseg=1024)
    undo = 10 ** (-np.interp(f, pm.AUDIO_HZ, pm.AUDIO_DB) / 10)
    return 10 * np.log10(np.mean((p * undo)[(f > 10) & (f < 100)]) / np.mean((p * undo)[(f > 1000) & (f < 2000)]))


def saturated(edge, limit_hz, rng, seconds):
    """The discriminator at 1.5 MHz, stopped at the limit; what follows it is the model's."""
    out = []
    for _ in range(int(seconds / 2)):
        x = ss.resample(noise_iq(2, edge, rng), 2 * pm.FS * UP)
        d = np.angle(x[1:] * np.conj(x[:-1])) * pm.FS * UP / (2 * np.pi)
        d = np.append(d, 0)
        if limit_hz:
            d = np.clip(d, -limit_hz, limit_hz)
        out.append(pm.firmware_samples(d.reshape(-1, UP).mean(1)))
    return np.concatenate(out)


def main(quick=False):
    rng = np.random.default_rng(5)
    total = 120 if quick else 960
    x = np.concatenate([pm.firmware_samples(pm.discriminator(noise_iq(60, 3750, rng))) for _ in range(total // 60)])
    out = {"class": "SYNTHETIC", "corner_fit_hz": {}, "low_to_high_db": {}}
    for hp in (0, .1, .3, 1, 3):
        y = x
        if hp:
            b, a = ss.butter(1, hp, "high", fs=pm.FT)
            y = ss.lfilter(b, a, x)
        for name, t, many in (("1 of 5 s", 5.088, 1), ("20 of 5 s", 5.088, 20), ("1 of 12 s", 12.2, 1), ("1 of 60 s", 60, 1), ("1 of 240 s", 240, 1)):
            n = int(t * pm.FT)
            b = [y[i:i + n] for i in range(0, len(y) - n + 1, n)]
            e = [corner(b[i:i + many]) for i in range(0, len(b) - many + 1, many)]
            if e:
                out["corner_fit_hz"].setdefault(name, {})[str(hp)] = {"median": round(float(np.median(e)), 3), "lowest": round(min(e), 3), "highest": round(max(e), 3), "tries": len(e)}
    for k, v in out["corner_fit_hz"].items():
        print(k, {c: (r["lowest"], r["median"], r["highest"], r["tries"]) for c, r in v.items()})
    for edge in (1700, 3000, 3750):
        out["low_to_high_db"][str(edge)] = {str(lim or "none"): round(float(low_to_high(saturated(edge, lim * 1000, rng, 4 if quick else 16))), 2) for lim in (0, 300, 100, 50, 20)}
        print(edge, out["low_to_high_db"][str(edge)])
    if not quick:
        with open(os.path.join(HERE, "results", "noise_only.json"), "w") as f:
            json.dump(out, f, indent=1)
            f.write("\n")
    return out


if __name__ == "__main__":
    main("quick" in sys.argv)
