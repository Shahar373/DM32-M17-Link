#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""What src/lrd/fp31.py needs about today's link: FP3.1's data frame and its doubled header behind the contract's filter, steady, and the channel bit
error rate; and the same two frames under Rayleigh fading, on which the fast model is checked and not fitted.
HARDWARE-CONSTRAINED SIMULATION with ideal timing. -> results/fp31_curves.csv, results/fp31_check.csv"""
import time
from common import run, save
from e0_reference import frames
from lrd import fp31, units as U


def job(a):
    return (*(q := frames(a[:4], a[4]))[:3], a[4], *q[3:])


def collect(J):
    acc = {}
    for kind, _, c, d, b, n, ber in run(job, J, 4):
        a = acc.setdefault((kind, c, d), [0, 0, 0.])
        a[0] += b
        a[1] += n
        a[2] += ber * n
    return acc


if __name__ == "__main__":
    t = time.time()
    J = [(k, 3750., float(c), s, 0.) for k in ("mcs1", "header_x2") for c in (30, 34, 38, 40, 41, 42, 43, 44, 45, 46, 47, 48, 50) for s in range(100, 104 if c < 40 or c > 47 else 120)]
    save("fp31_curves", [dict(frame=k, cn0_dbhz=c, frames=n, fer=b / n, channel_ber=e / n) for (k, c, _), (b, n, e) in collect(J).items()], t, seeds="100..119")
    t, rows = time.time(), []
    for (k, c, d), (b, n, _) in collect([(k, 3750., float(c), s, d) for k in ("mcs1", "header_x2") for d in (1., 10., 40.) for c in (44, 48, 52, 56) for s in range(200, 210)]).items():
        m = fp31.mean_success(k, c, d)
        lo, hi = U.wilson(n - b, n)
        rows.append(dict(frame=k, cn0_dbhz=c, rayleigh_doppler_hz=d, frames=n, right_waveform=1 - b / n, lo95=lo, hi95=hi, right_model=m))
        print(*rows[-1].values())
    save("fp31_check", rows, t, seeds="200..209")
