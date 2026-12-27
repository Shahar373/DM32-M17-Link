#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""How much of a weak signal survives the DM32's discriminator path after re-modulation: loss against IQ as seen by a matched filter of one tone, for
every property of the path that the contract leaves open. A steady carrier; the figure is (power in the filter - noise) / noise, noise measured one to
eight tone spacings away on both sides. -> results/dm32_path.csv"""
import time
import numpy as np
from common import run, save
from lrd import radio as R


def eff(z, T):
    """Effective C/N0 behind matched filters of length T."""
    seg = int(round(R.FS8 * T))
    n = z.size // seg * seg
    P = (np.abs(np.fft.fft(z[:n].reshape(-1, seg), 8 * seg, axis=1)) ** 2).mean(0) / seg / R.FS8
    k, j = int(np.argmax(P)), np.arange(1, 9) * 8
    fl = (P[(k + j) % P.size].mean() + P[(k - j) % P.size].mean()) / 2
    return 10 * np.log10(max(P[k] - fl, 1e-9) / T / fl)


def job(a):
    what, val, c, f0, T, rx, ex, ch = a
    r, sec = np.random.default_rng([3, int(c * 10)]), 80
    z = R.Channel(c, cfo=f0, **ch).apply(np.ones(sec * R.FS, complex), r, 0, 0)
    q = R.Dm32(**rx)
    x = R.dm32(z, q, .3)
    y = R.remod(x, q, **ex)
    return dict(varied=what, value=val, cn0_dbhz=c, tone_ms=T * 1e3, loss_db=c - eff(y, T), loss_iq_db=c - eff(R.front(z, "iq"), T), clipped=float(np.mean(np.abs(x.astype(int)) >= 32767)))


if __name__ == "__main__":
    t, J = time.time(), []
    add = lambda what, val, rx=(), ex=(), ch=(), c=(22, 27), f0=100., T=(.015, .03, .06): J.extend((what, val, k, f0, u, dict(rx), dict(ex), dict(ch)) for k in c for u in T)      # noqa: E731
    add("level", "", c=(20, 22, 25, 28, 31, 34, 37, 40, 43), T=(.03,))
    for f in (0., 500., 1000., 1500., 2500.):
        add("carrier offset Hz", f, f0=f, T=(.03,))
    for h in (1700., 2500., 3000., 3750., 5000.):
        add("channel filter, half Hz", h, dict(half_hz=h), T=(.03,))
    add("channel filter shape", "soft 4th order", dict(shape="butter"), T=(.03,))
    for g in (-.05, -.03, -.02, -.01, .01, .02, .03, .05):
        add("gain error", g, dict(gain_err=g))
    for k in (12., 8., 5.8, 2.9):
        add("audio scale counts/Hz", k, dict(counts=k), T=(.03,))
    for k in (.03, .1, .3, 1., 5.):
        add("high-pass Hz, not corrected", k, dict(hp=k))
        for e in (.8, .95, 1., 1.05, 1.2):
            add(f"high-pass Hz, corrected as {e:g} x", k, dict(hp=k), dict(undo_hp=k * e), T=(.03,))
    for d in (1., 3., 10., 20.):
        add("Doppler Hz (Rayleigh)", d, ch=dict(doppler=d))
    rows = run(job, J, 2)
    save("dm32_path", rows, t, seed=3)
    acc = {}
    for x in rows:
        acc.setdefault((x["varied"], x["value"]), []).append(f"{x['cn0_dbhz']:g}/{x['tone_ms']:g}ms:{x['loss_db']:.1f}")
    for k, v in acc.items():
        print(*k, " ".join(v), "" if k[0] != "audio scale counts/Hz" else [round(x["clipped"], 4) for x in rows if x["value"] == k[1] and x["varied"] == k[0]])
