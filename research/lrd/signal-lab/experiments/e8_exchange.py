#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The question of the study: a message confirmed within 30 s. Whole waveforms both ways, blind, with drift, offset and clock error.
usage: e8_exchange.py [part ...] [--seeds first count] -> results/exchange_<part>.csv
parts: text (100 characters, steady) | gps | fading | sdr | linear | uneven | extremes (vehicle on UHF; fades of many seconds)"""
import sys
import time
from common import run, save
from lrd import exchange as E, radio as R

T1, T2, T60 = E.plan(448, 1, 30, 48, 96), E.plan(448, 2, 30, 48, 80), E.plan(448, 1, 60, 32, 64)
G1, G2, H1, H2 = E.plan(96, 1, 60, 64, 80), E.plan(96, 2, 60, 48, 56), E.plan(96, 1, 30, 96, 128, tags=4), E.plan(96, 2, 30, 64, 96)
L1, L2, LG = E.linear_plan(448, 1), E.linear_plan(448, 2), E.linear_plan(96, 1)
PARTS = {}


def part(f):
    PARTS[f.__name__] = f
    return f


@part
def text():
    return [(p, E.World(c), "remod") for p in (T1, T2, T60) for c in (18., 19., 20., 21., 22., 23.)]


@part
def gps():
    return [(p, E.World(c), "remod") for p in (G1, G2) for c in (13., 14., 15., 16., 17., 18.)] + [(p, E.World(c), "remod") for p in (H1, H2) for c in (16., 17., 18., 19.)]


@part
def fading():
    J = [(p, E.World(c, doppler=d), "remod") for p, d in ((T1, 1.), (T2, 1.), (T60, 1.), (T1, 10.), (T2, 10.), (T60, 10.), (T1, 36.)) for c in (22., 25., 28., 31.)]
    J += [(p, E.World(c, doppler=2., k_db=6.), "remod") for p in (T1, T60) for c in (20., 22., 24.)]
    return J + [(p, E.World(c, doppler=d), "remod") for p, d in ((G1, 1.), (G2, 1.), (H1, 10.), (H2, 10.), (H1, 36.)) for c in (18., 21., 24., 27.)]


@part
def sdr():
    return [(p, E.World(c), "iq") for p in (T1, T60) for c in (17., 18., 19., 20., 21.)] + [(p, E.World(c), "iq") for p in (G1, G2) for c in (12., 13., 14., 15., 16.)]


@part
def linear():
    return [(p, E.World(c), "remod") for p in (L1, L2) for c in (29., 30., 31., 32., 33.)] + [(LG, E.World(c), "remod") for c in (26., 27., 28., 29., 30.)] + [(L1, E.World(c, doppler=d), "remod") for d in (1., 10.) for c in (32., 35., 38.)]


@part
def uneven():
    return [(p, E.World(c, back_db=b), "remod") for p in (T1, T60) for b in (-3., 3.) for c in (19., 20., 21., 22.)]


@part
def extremes():
    t15 = E.plan(448, 1, 15, 96, 192, tags=4)
    return [(p, E.World(c, doppler=36.), "remod") for p, cs in ((t15, (25., 28., 31., 34.)), (L1, (32., 34., 36., 38.))) for c in cs] + [(T60, E.World(c, doppler=.1), "remod") for c in (22., 26., 30., 34., 38.)]


def job(a):
    i, seed, combine = a
    p, w, f = POINTS[i]
    return i, E.exchange(p, w, [seed, i], f, combine=combine)


if __name__ == "__main__":
    a = sys.argv[1:]
    first, count = 0, 48
    if "--seeds" in a:
        k = a.index("--seeds")
        first, count = int(a[k + 1]), int(a[k + 2])
        del a[k:k + 3]
    for name in a or list(PARTS):
        t, POINTS = time.time(), PARTS[name]()
        acc = {}
        for i, x in run(job, [(i, s, True) for s in range(first, first + count) for i in range(len(POINTS))], 2):
            acc.setdefault(i, []).append(x)
        rows = []
        for i, (p, w, f) in enumerate(POINTS):
            m = p.mode
            rows.append(dict(plan=p.name, information_bits=m.k, receiver="linear" if p.linear else f, cn0_dbhz=w.cn0, snr_12k5_db=w.cn0 - 40.97, back_db=w.back_db, rayleigh_doppler_hz=w.doppler, rician_k_db="" if w.k_db is None else w.k_db,
                             burst_s=m.airtime, answer_s=p.answer_s, **E.summary(acc[i])))
        save(f"exchange_{name}" + (f"_from{first}" if first else ""), rows, t, seeds=f"{first}..{first + count - 1}")
        for r in rows:
            print(f"{r['plan']:22} k{r['information_bits']} {r['receiver']:6} {r['cn0_dbhz']:.0f} dB-Hz fd {r['rayleigh_doppler_hz']:.0f} back {r['back_db']:+.0f}: confirmed {r['confirmed']:.2f} [{r['confirmed_lo95']:.2f} {r['confirmed_hi95']:.2f}] delivered {r['delivered']:.2f} found {r['first_try_found']:.2f} wrong {r['wrong_accepted']} false {r['false_confirms']} median {r['latency_median_s']:.1f}", flush=True)
