# SPDX-License-Identifier: MIT
"""Why a long echo defeats the discriminator, and what fast fading does to a 40 ms frame. SYNTHETIC; no hardware.

    PYTHONPATH=sdr python sdr/benchmarks/multipath_study.py [--symbols 20000] [--out sdr/results/multipath_study]

Part 1, two-ray static channel h(t) = d(t) + a*e^{j phi} d(t - tau) at a high Es/N0 (default 30 dB, so the result is
the channel's own error floor): uncoded SER of the FM discriminator (D1 of demod_study) and of the coherent MLSE
(D3, per-survivor phase tracking, *no* channel model: the echo is not in its trellis; the
composite carrier phase of 1 + a*e^{j phi} is what it tracks), per delay and echo amplitude, phase averaged
over uniform phi. One M17 symbol is 208.3 us.

Part 2, Rayleigh fading (Clarke): average fade duration and level-crossing rate at the threshold that the M17
receivers need, compared with the 40 ms frame and the interleaver (one frame); analytic, from Jakes' formulas.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib

import numpy as np

import demod_study as D


def two_ray(z: np.ndarray, tau_s: float, a: complex) -> np.ndarray:
    d = int(round(tau_s * D.FS))
    out = z.astype(complex).copy()
    if d == 0:
        return out * (1 + a)
    out[d:] += a * z[:-d]
    return out


def fading_stats(fd_hz: float, rho_db: float) -> dict:
    """Clarke/Jakes: level-crossing rate N_R and average fade duration below rho (relative to the mean power)."""
    rho = 10 ** (rho_db / 20)
    lcr = math.sqrt(2 * math.pi) * fd_hz * rho * math.exp(-rho * rho)
    afd = (math.exp(rho * rho) - 1) / (rho * fd_hz * math.sqrt(2 * math.pi))
    p_below = 1 - math.exp(-rho * rho)
    return {"fd_hz": fd_hz, "threshold_rel_db": rho_db, "p_below": round(p_below, 4),
            "fades_per_s": round(lcr, 3), "avg_fade_ms": round(afd * 1e3, 2),
            "avg_fade_symbols": round(afd * 4800, 1), "frames_per_fade": round(afd / 0.040, 3)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--symbols", type=int, default=20000)
    ap.add_argument("--block", type=int, default=2000)
    ap.add_argument("--esn0", type=float, default=30.0)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default="sdr/results/multipath_study")
    a = ap.parse_args(argv)
    rng = np.random.default_rng(a.seed)
    tr = D.Trellis()
    rows = []
    for amp in (0.3, 0.5, 0.7):
        for tau_us in (0, 10, 25, 50, 100, 150, 200, 250):
            tot = {"discriminator": [0, 0], "mlse_psp_no_channel_model": [0, 0]}
            for b in range(max(1, a.symbols // a.block)):
                sym = rng.choice(D.LEVELS, a.block)
                z, c0 = D.modulate(sym)
                r = D.awgn(two_ray(z, tau_us * 1e-6, amp * np.exp(1j * rng.uniform(0, 2 * np.pi))), a.esn0, rng)
                for k, est in (("discriminator", D.det_discriminator(r, c0, a.block)),
                               ("mlse_psp_no_channel_model", tr.run(r, c0, a.block, sym[:3], psp=True))):
                    se, _be, ns = D.errors(sym, est)
                    tot[k][0] += se
                    tot[k][1] += ns
            row = {"echo_amplitude": amp, "echo_rel_db": round(20 * math.log10(amp), 1), "delay_us": tau_us,
                   "delay_symbols": round(tau_us * 1e-6 * 4800, 3), **{k: round(v[0] / v[1], 5) for k, v in tot.items()}}
            rows.append(row)
            print(json.dumps(row), flush=True)
    fades = [fading_stats(fd, rho) for fd in (1, 5, 10, 20, 50) for rho in (-5.0, -10.0)]
    res = {"label": "SYNTHETIC", "esn0_db": a.esn0, "symbols_per_point": a.symbols, "seed": a.seed,
           "two_ray": rows, "rayleigh_fades": fades,
           "note": "threshold_rel_db: the receiver's threshold relative to the mean SNR (mean CNR 15 dB and a 5 dB "
                   "threshold -> -10 dB)"}
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "multipath_study.json").write_text(json.dumps(res, indent=1))
    for f in fades:
        print(json.dumps(f))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
