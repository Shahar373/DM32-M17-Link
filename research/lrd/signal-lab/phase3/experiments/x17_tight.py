# SPDX-License-Identifier: MIT
"""The proposed small receiver (k9-tight: 48 rows, four-bit soft values, 3,188 bytes) against the one that all other pages measured (k9: 64 rows, 4,364 bytes), on the same samples. SIMULATION
x17_tight.py bursts [200]     -> tight_bursts.csv: standing still, fading, strong, lost samples, a detector that stops
x17_tight.py exchanges [150]  -> transactions_tight.csv: whole transactions with the small receiver at both ends"""
import sys
import time

import x5_transactions as T5
from sim import B, FORMATS, H, R, np, receive, run, save, show, spread, wave

V = ("k9", "k9-tight")
CASES = {"steady": (dict(), None, (20.7, 21.3, 21.9)), "fading 1 Hz": (dict(doppler=1.), None, (24., 27.)), "fading 10 Hz": (dict(doppler=10.), None, (22.5, 23.5)), "fading 36 Hz": (dict(doppler=36.), None, (23.5, 25.)),
         "strong": (dict(), None, (40., 60., 80.)), "strong, fading 36 Hz": (dict(doppler=36.), None, (60.,)), "position format": (dict(), "short", (20.7, 21.3)), "ten blocks lost": (dict(), "gaps", (21.3, 40.)), "detector clips at 5.6 kHz": (dict(), "clip", (21.6, 60.))}


def job(a):
    name, cn0, seed = a
    more, how, _ = CASES[name]
    r = np.random.default_rng([seed, int(round(10 * cn0)), len(name), 17])
    row = 0 if how == "short" else 3
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
    info = r.integers(0, 2, FORMATS[row][1] - 24).astype(np.uint8)
    x = receive(R.Channel(cn0, **spread(r), **more).apply(wave(B.tones(FORMATS, row, info, pair, msg)), r, 1., .4), H.Hw(up=8, clip=int(5600 * 5.8)) if how == "clip" else None, r)
    x = np.r_[x, np.zeros(3000, np.int16)]
    lost = set(map(int, r.choice(np.arange(100, 800), 10, replace=False))) if how == "gaps" else ()
    out = []
    for v in V:
        rx, got, gap = B.Rx(FORMATS, v), [], 0
        for i in range(0, x.size // 256):
            if i in lost:
                gap += 256
                continue
            if gap:
                rx.gap(gap)
                gap = 0
            got += [rx.info(q, pair) for q in rx.feed(x[256 * i:256 * i + 256]) if q.what == 2]
        out.append(any(g is not None and (g == info).all() for g in got))
    return out


def bursts(n, t0):
    jobs = [(k, c, s) for k, (_, _, lv) in CASES.items() for c in lv for s in range(n)]
    o = np.array(run(job, jobs, 4)).reshape(-1, n, 2)
    rows = [dict(case=k, cn0_dbhz=c, runs=n, k9=float(q[:, 0].mean()), k9_tight=float(q[:, 1].mean()), only_k9=int((q[:, 0] & ~q[:, 1]).sum()), only_tight=int((~q[:, 0] & q[:, 1]).sum())) for (k, c), q in zip([(k, c) for k, (_, _, lv) in CASES.items() for c in lv], o)]
    save("tight_bursts", rows, t0, seeds=f"0..{n - 1}, the same samples for both")
    show(rows)


def exchanges(n, t0):
    Station = T5.ST.Station
    T5.ST.Station = lambda *a, **k: Station(*a, **{"variant": "k9-tight", **k})                 # the workers are forked behind this line
    T5.part(["text 30 s, ordinary first", "position 15 s", "telemetry 20 s"], [(0., 0.), (36., 4.)], (-1.2, -.4, .4, 1.4, 20.), n, "tight", t0)


if __name__ == "__main__":
    what, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0
    for v in V:
        B.lib(v)
    (bursts if what == "bursts" else exchanges)(n or (200 if what == "bursts" else 150), time.time())
