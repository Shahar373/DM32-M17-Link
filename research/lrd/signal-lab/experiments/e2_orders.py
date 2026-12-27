#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Which tone count and which code rate: least Eb/N0 for ideal codes with bit-wise soft decisions (BICM), orthogonal M-FSK, non-coherent, steady and
Rayleigh (independent symbols, ideal interleaving). THEORETICAL. -> results/orders.csv"""
import time
import numpy as np
from common import run, save
from lrd import detect as D


def job(a):
    M, rate, ray, cm = a
    lo, hi = -14., 24.
    for i in range(12):
        c = (lo + hi) / 2
        lo, hi = (lo, c) if D.bicm_info(M, c, np.random.default_rng([M, i]), 12000, cm, ray) >= rate else (c, hi)
    m = np.log2(M)
    return dict(tones=M, code_rate=round(rate, 3), channel="rayleigh" if ray else "steady", decoding="symbol-wise" if cm else "bit-wise", esn0_db=round(c, 2), ebn0_db=round(c - 10 * np.log10(m * rate), 2),
                bits_per_symbol=round(m * rate, 3), bandwidth_per_bps=round(M / m / rate, 2))


if __name__ == "__main__":
    t = time.time()
    rows = run(job, [(M, r, ray, cm) for cm in (False, True) for ray in (False, True) for M in (2, 4, 8, 16, 32, 64, 128) for r in (1 / 6, 1 / 4, 1 / 3, 1 / 2, 2 / 3, 3 / 4) if not cm or r in (1 / 3, 1 / 2)], 2)
    save("orders", rows, t)
    for cm in ("bit-wise", "symbol-wise"):
        for ch in ("steady", "rayleigh"):
            print(cm, ch)
            for M in (2, 4, 8, 16, 32, 64, 128):
                print(M, [(r["code_rate"], r["ebn0_db"]) for r in rows if r["tones"] == M and r["channel"] == ch and r["decoding"] == cm])
