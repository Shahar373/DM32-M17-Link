# SPDX-License-Identifier: MIT
"""Whole transactions between two stations that run integration/lrd_svc.c: (ordinary try) - burst - blind reception - decoding a block at a time - answer - recognition.
One fading path for everything, each receiver with its own noise. SIMULATION; the ordinary try is phase 1's model of FP3.1's HD DATA (fp31.py), two frames' worth of tries in 2.9 s.
x5_transactions.py text | short | pauses | fading | fading_more | strong [runs] -> transactions_<part>.csv"""
import sys
import time

from sim import B, E, R, curve, np, nsym, run, save, show
from lrd import fp31 as P, units as U
import station as ST

PAIR = 7654321
T = lambda k, s: {96: ((nsym(s), 96), (690, 176), (0, 0), (1040, 448)), 176: ((440, 96), (nsym(s), 176), (0, 0), (1040, 448)), 448: ((440, 96), (690, 176), (0, 0), (nsym(s), 448))}[k]    # noqa: E731
PLANS = {                                                                               # name: (bits, seconds of the burst's plan, ordinary try first, pause ms, every s)
    "text 20 s": (448, 20, 0, 0, 0), "text 25 s": (448, 25, 0, 0, 0), "text 27 s": (448, 27, 0, 0, 0), "text 30 s": (448, 30, 0, 0, 0), "text 30 s, ordinary first": (448, 27, 1, 0, 0),
    "position 10 s": (96, 10, 0, 0, 0), "position 15 s": (96, 15, 0, 0, 0), "position 20 s": (96, 20, 0, 0, 0), "position 27 s": (96, 27, 0, 0, 0),
    "telemetry 15 s": (176, 15, 0, 0, 0), "telemetry 20 s": (176, 20, 0, 0, 0),
    "text 27 s, 100 ms every 5 s": (448, 27, 0, 100, 5.), "text 27 s, 100 ms every 2.5 s": (448, 27, 0, 100, 2.5), "text 27 s, 100 ms every 1.5 s": (448, 27, 0, 100, 1.5), "text 27 s, 60 ms every 2.5 s": (448, 27, 0, 60, 2.5)}
GUESS = {"text 20 s": 23.4, "text 25 s": 22.2, "text 27 s": 22., "text 30 s": 21.6, "text 30 s, ordinary first": 22., "position 10 s": 23., "position 15 s": 21., "position 20 s": 20.6, "position 27 s": 20.4, "telemetry 15 s": 21.8, "telemetry 20 s": 20.8}


def job(a):
    name, cn0, doppler, seed = a
    bits, seconds, normal, pause, every = PLANS[name]
    r = np.random.default_rng([seed, int(round(cn0 * 10)), 6])
    w = E.World(cn0, doppler=doppler)
    g, fs = E.shadow(w, 45, r)
    cfo, drift, ppm = r.uniform(-1000, 1000), r.uniform(-1, 1), r.uniform(-10, 10)
    f = T(bits, seconds)
    A, C = ST.Station([PAIR], f), ST.Station([99, PAIR], f)
    info = r.integers(0, 2, bits - 24).astype(np.uint8)
    msg = 32 * int(r.integers(8)) + int("".join(map(str, info[3:8])), 2)
    assert A.send(PAIR, msg, info, 30., bool(normal))
    out = dict(delivered=np.nan, confirmed=np.nan, normal=0, wrong=0, shown=0)
    t = 0.
    if normal:
        k = int(P.STEP_S * fs)
        lv = cn0 + U.db(np.abs(g[:g.size // k * k].reshape(-1, k)) ** 2 + 1e-9).mean(1)
        got, conf, _, _ = P.exchange(lv, lv, bits // 8, r, 2, 2.9)
        t = conf if conf == conf else 2.9
        A.ms = 1000 * t
        if got == got:
            C.heard(PAIR, msg, info)
            out.update(delivered=got, shown=1)
        A.normal_over(msg, conf == conf)
        if conf == conf:
            A.poll()
            out.update(confirmed=conf, normal=1)
            return out
    s = A.symbols()
    z = R.chip_tx(s, 300.)
    if pause:
        n = np.arange(z.size) / R.FS
        z = z * ((n % every < every - pause / 1000) | (n < 3))
    burst = z.size / R.FS
    late = float(r.uniform(0, .032))                                                    # where the receiver's blocks lie
    x = R.dm32(E._way(z, t, g, fs, late, .7, cn0, cfo, drift, ppm, w, r), phase=float(r.uniform()))
    C.ms = 0
    for i in range(0, x.size - 255, 256):
        C.hear(x[i:i + 256])
        if C.notes and out["delivered"] != out["delivered"]:
            out["delivered"] = t + C.ms / 1000 - late
        if C.busy == 2:
            break
    out["shown"] += len(C.notes)
    out["wrong"] = int(any((np.unpackbits(np.frombuffer(q[4], np.uint8))[:info.size] != info).any() for q in C.notes))
    begin = C.ms / 1000 - late + float(r.uniform(0, .06))                                # keying takes up to 60 ms
    y = R.chip_tx(C.symbols(), 300.) if C.busy == 2 else np.zeros(int(2.88 * R.FS), complex)
    back = begin - burst if y.any() else .55
    x = R.dm32(E._way(y, t + burst, g, fs, back, .9, cn0, -cfo, -drift, -ppm, w, r), phase=float(r.uniform()))
    n0, start, back = len(A.notes), A.ms, float(r.uniform(.03, .06))
    x = x[int(8000 * back):]                                                            # and going back to reception, too: it knows the time
    A.ms += 1000 * back
    for i in range(0, x.size - 255, 256):
        A.hear(x[i:i + 256])
        if len(A.notes) > n0:
            break
    A.ms = max(A.ms, 1000 * 30.1)
    A.poll()
    if A.notes[-1][3] == ST.CONFIRMED:
        out["confirmed"] = t + burst + (A.notes[-1][0] - start) / 1000
        out["false"] = int(not y.any())
    return out


def part(names, dopplers, levels, n, save_as, t0):
    jobs = [(k, round(c + GUESS.get(k, 22.) + up, 2), d, s) for k in names for d, up in dopplers for c in levels for s in range(n)]
    acc, rows = {}, []
    for j, o in zip(jobs, run(job, jobs, 2)):
        acc.setdefault((j[0], j[2]), {}).setdefault(j[1], []).append(o)
    for (k, d), h in acc.items():
        c = {q: np.mean([x["confirmed"] == x["confirmed"] and x["confirmed"] <= 30. for x in v]) for q, v in h.items()}
        g = {q: np.mean([x["delivered"] == x["delivered"] for x in v]) for q, v in h.items()}
        th, td = curve(list(c), list(c.values()), n), curve(list(g), list(g.values()), n)
        every = [x for v in h.values() for x in v]
        fine = [x["confirmed"] for x in every if x["confirmed"] == x["confirmed"]]
        rows.append(dict(plan=k, doppler_hz=d, confirmed90_dbhz=th[0], lo=th[1], hi=th[2], delivered90_dbhz=td[0], best=max(c.values()), latest_s=max(fine, default=np.nan), median_s=float(np.median(fine)) if fine else np.nan,
                         delivered_not_confirmed=sum(x["delivered"] == x["delivered"] and x["confirmed"] != x["confirmed"] for x in every), wrong=sum(x["wrong"] for x in every), false_confirmed=sum(x.get("false", 0) for x in every),
                         shown_twice=sum(x["shown"] > 1 for x in every), exchanges=len(every), runs=n, shares=" ".join(f"{q:g}:{v:.2f}" for q, v in sorted(c.items()))))
    save("transactions_" + save_as, rows, t0, seeds=f"0..{n - 1}")
    show([{q: r[q] for q in ("plan", "doppler_hz", "confirmed90_dbhz", "lo", "hi", "delivered90_dbhz", "best", "latest_s", "delivered_not_confirmed", "wrong", "shown_twice")} for r in rows])


if __name__ == "__main__":
    what, n, t0 = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 100, time.time()
    near = (-1.6, -.8, 0., .8, 1.8)
    if what == "text":
        part([k for k in PLANS if k.startswith("text 2") and "every" not in k] + ["text 30 s", "text 30 s, ordinary first"], [(0., 0.)], near, n, what, t0)
    elif what == "short":
        part([k for k in PLANS if k[:4] in ("posi", "tele")], [(0., 0.)], near, n, what, t0)
    elif what == "pauses":
        part([k for k in PLANS if "every" in k], [(0., 0.)], near, n, what, t0)
    elif what == "fading":
        part(["text 30 s", "text 30 s, ordinary first", "position 15 s"], [(1., 5.), (10., 2.5), (36., 4.5)], (-4., -2., 0., 2.5, 6.), n, what, t0)
    elif what == "fading_more":
        part(["text 27 s", "position 20 s", "telemetry 15 s", "telemetry 20 s"], [(1., 5.), (36., 4.5)], (-4., -2., 0., 2.5, 6.), n, what, t0)
    else:
        part(["text 30 s, ordinary first", "position 15 s"], [(0., 0.), (36., 0.)], (6., 14., 24., 34., 50.), n, what, t0)
