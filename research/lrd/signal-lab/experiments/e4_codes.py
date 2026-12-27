#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase D: codes for 96 and 448 information bits over non-coherent 4-FSK at the SAME time on air per message (672 tones for 448 bits, 144 or 288 for 96),
energies drawn from the ideal detector's distribution, receiver estimates level and noise itself. Steady, and Rayleigh independent per tone.
Hard-decision Reed-Solomon and BCH: exact bounded-distance formulas. -> results/codes.csv"""
import functools
import time
import numpy as np
from scipy.stats import binom
from common import run, save
from lrd import detect as D, fec as F, units as U

SETS = {448: {"1/3": 672, "1/2": 448, "2/3": 336}, 96: {"1/3": 144, "1/2": 96, "1/6": 288}}


@functools.cache
def code_of(k, rate, n, name):
    return codes(k, rate, n)[name]()


def codes(k, rate, n):
    c = lambda g, tb=True: lambda: F.Conv(k, n, g, tb, crc=0)      # noqa: E731
    out = {"conv K5 tb": c(F.K5), "conv K7 tb": c(F.K7 if rate in ("1/2", "2/3") else F.K7_3 if rate == "1/3" else F.K7_4), "conv K9 tb": c(F.K9 if rate in ("1/2", "2/3") else F.K9_3 if rate == "1/3" else F.K9_4),
           "conv K9 tail": c(F.K9 if rate in ("1/2", "2/3") else F.K9_3, False), "conv K11 1/2 tb": c(F.K11), "polar L4": lambda: F.Polar(k, n, 4, 0), "polar L8": lambda: F.Polar(k, n, 8, 0),
           "polar L8 + 11 bits of CRC": None, "repetition of K5 1/2": c(F.K5)}
    if rate in ("1/2", "1/3"):
        out["LDPC sum-product"] = lambda: F.Ldpc(k, n, 0)
        out["LDPC min-sum"] = lambda: F.Ldpc(k, n, 0, minsum=True)
    if rate == "1/2" or rate == "2/3":
        out.pop("repetition of K5 1/2")
    return out


def job(a):
    k, rate, name, ch, eb, seed, N = a
    nsym = SETS[k][rate]
    n = 2 * nsym
    es = U.lin(eb) * k / nsym
    r = np.random.default_rng([seed, k, int(eb * 10), nsym, len(ch)])
    crc = 11 if "CRC" in name else 0
    if crc:
        F.CRCS[11] = 0x621
        code = F.Polar(k + crc, n, 8, crc)                  # the list picks with 11 extra bits; their energy is paid (same nsym)
    else:
        code = code_of(k, rate, n, name)
    s = int(n * .618)
    while np.gcd(s, n) != 1:
        s += 1
    perm, bad = np.arange(n) * s % n, 0
    for _ in range(N):
        u = r.integers(0, 2, k).astype(np.uint8)
        v = np.concatenate([u, F.crc(u, crc)]) if crc else u
        t = D.map_tones(code.encode(v)[perm], 4)
        g = np.sqrt(es) * (np.ones(nsym) if ch == "steady" else (r.normal(size=nsym) + 1j * r.normal(size=nsym)) / np.sqrt(2))
        y = (r.normal(size=(nsym, 4)) + 1j * r.normal(size=(nsym, 4))) / np.sqrt(2)
        y[np.arange(nsym), t] += g
        L = np.empty(n)
        L[perm] = D.soft_bits(np.abs(y) ** 2, 4)
        bad += (code.decode(L)[0][:k] != u).any()
    return a[:5], bad, N


def hard(k, nsym, eb, what):
    es = eb + U.db(k / nsym)
    pe = max(0., U.ser_mfsk_nc(es, 4))                  # rounding leaves -1e-17 at high levels
    if what == "RS GF(256) hard":
        n = nsym * 2 // 8
        return float(binom.sf((n - k // 8) // 2, n, 1 - (1 - pe) ** 4))
    n = 2 * nsym
    m = int(np.ceil(np.log2(n + 1)))
    return float(binom.sf((n - k) // m, n, pe * 2 / 3))      # BCH: t >= (n - k) / m


if __name__ == "__main__":
    t, J = time.time(), []
    for k in SETS:
        for rate, nsym in SETS[k].items():
            for name in codes(k, rate, 2 * nsym):
                for ch in ("steady", "rayleigh"):
                    if ch == "rayleigh" and name in ("conv K5 tb", "LDPC min-sum", "conv K9 tail", "polar L4"):
                        continue
                    if rate == "2/3" and ch == "rayleigh":
                        continue
                    lo = (5.5 if ch == "steady" else 7.) + (.5 if k == 96 else 0)
                    J += [(k, rate, name, ch, lo + d, s, 100) for d in np.arange(-1, 4.6, .5) for s in range(3)]
    acc = {}
    for key, b, n in run(job, sorted(J, key=lambda j: j[:3]), 20):
        a = acc.setdefault(key, [0, 0])
        a[0] += b
        a[1] += n
    cur = {}
    for (k, rate, name, ch, eb), (b, n) in acc.items():
        cur.setdefault((k, rate, name, ch), []).append((eb, 1 - b / n))
    rows = []
    for (k, rate, name, ch), v in cur.items():
        x, y = zip(*sorted(v))
        rows.append(dict(info_bits=k, code_rate=rate, code=name, channel=ch, ebn0_at_10pct=U.threshold(x, y, .9), ebn0_at_1pct=U.threshold(x, y, .99), blocks_per_point=300, evidence="simulation"))
    x = np.arange(4, 20, .05)
    for k in SETS:
        for rate, nsym in SETS[k].items():
            for w in ("RS GF(256) hard", "BCH hard"):
                y = [1 - hard(k, nsym, e, w) for e in x]
                rows.append(dict(info_bits=k, code_rate=rate, code=w, channel="steady", ebn0_at_10pct=U.threshold(x, y, .9), ebn0_at_1pct=U.threshold(x, y, .99), blocks_per_point="", evidence="exact formula"))
        rows.append(dict(info_bits=k, code_rate="any", code="no scheme can do better", channel="steady", ebn0_at_10pct=U.finite_block_energy(k, .1) - U.db(k), ebn0_at_1pct=U.finite_block_energy(k, .01) - U.db(k), blocks_per_point="", evidence="theoretical bound"))
    save("codes", rows, t, seeds="0..2")
    for r in sorted(rows, key=lambda r: (r["info_bits"], r["channel"], r["ebn0_at_10pct"])):
        print(r["info_bits"], r["channel"], r["code_rate"], r["code"], round(float(r["ebn0_at_10pct"]), 2), round(float(r["ebn0_at_1pct"]), 2))
