# SPDX-License-Identifier: MIT
"""The alternative of two constants (DROP 64, CLOSE 12 nats) against the accepted receiver, k9-tight both, on the same samples. The accepted receiver stays the reference; nothing here changes it. SIMULATION
y8_fading.py fades [300]  -> two_fades.csv: decoded at 0, 1, 10 and 36 Hz, paired; the price of an interruption is not in it
y8_fading.py cut [150]    -> two_cut.csv: a burst that is cut off: how long the receiver stays busy afterwards
y8_fading.py behind [60]  -> two_behind.csv: ... and what that does to an own message which begins g seconds after the interruption
y8_fading.py traffic      -> two_traffic.csv: busy with other people's bursts, M17 and HD-like traffic, noise; openings, wrongly accepted messages"""
import sys
import time

from sim4 import B, FORMATS, MAIN, R, TIGHT, TWO, np, point, receive, run, save, show, spread, wave
from x6_false import SEC, other

V = (TIGHT, TWO)
LEVELS = {0.: (20.7, 21.3, 21.9), 1.: (22., 24., 26., 28., 30.), 10.: (21.5, 22.5, 23.5, 24.5), 36.: (22., 23.5, 25., 26.5)}
name = {TIGHT: "accepted", TWO: "two constants"}


def fade_job(a):
    cn0, doppler, seed = a
    r = np.random.default_rng([seed, int(round(10 * cn0)), int(doppler), 48])
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
    info = r.integers(0, 2, MAIN[1] - 24).astype(np.uint8)
    x = np.r_[receive(R.Channel(cn0, doppler=doppler, **spread(r)).apply(wave(B.tones(FORMATS, 3, info, pair, msg)), r, 1., .4), None, r), np.zeros(3000, np.int16)]
    out = []
    for v in V:
        rx = B.Rx(FORMATS, v)
        out.append(any((i := rx.info(q, pair)) is not None and (i == info).all() for q in rx.feed(x) if q.what == 2))
    return out


def fades(n, t0):
    jobs = [(c, d, s) for d, q in LEVELS.items() for c in q for s in range(n)]
    o = np.array(run(fade_job, jobs, 4), float).reshape(-1, n, 2)
    at = {k: i for i, k in enumerate((d, c) for d, q in LEVELS.items() for c in q)}
    rows, r = [], np.random.default_rng(4)
    for d, q in LEVELS.items():
        p = lambda v, k: point(q, [o[at[d, c], k[c], v].mean() for c in q], n)                                 # noqa: B023,E731
        whole = {c: slice(None) for c in q}
        draws = [{c: r.integers(0, n, n) for c in q} for _ in range(400)]
        z = np.array([p(1, k) - p(0, k) for k in draws])
        a, b = p(0, whole), p(1, whole)
        rows.append(dict(doppler_hz=d, runs=n, accepted90_dbhz=a, two90_dbhz=b, two_against_accepted_db=b - a, lo=np.nanpercentile(z, 2.5), hi=np.nanpercentile(z, 97.5), only_accepted=int(sum((o[at[d, c], :, 0] > o[at[d, c], :, 1]).sum() for c in q)),
                         only_two=int(sum((o[at[d, c], :, 1] > o[at[d, c], :, 0]).sum() for c in q)), shares=" ".join(f"{c:g}:{o[at[d, c], :, 0].mean():.3f}/{o[at[d, c], :, 1].mean():.3f}" for c in q)))
    save("two_fades", rows, t0, seeds=f"0..{n - 1}, the same samples for both")
    show(rows)


def cut_job(a):
    cn0, seed = a
    r = np.random.default_rng([seed, int(cn0), 49])
    t = B.tones(FORMATS, 3, r.integers(0, 2, 424).astype(np.uint8), 5, 6)[:int(r.integers(150, 900))]
    x = receive(R.Channel(cn0, **spread(r)).apply(wave(t), r, 1., 20.), None, r)
    end, out = 8000 + len(t) * 160, []
    for v in V:
        e, busy = B.Rx(FORMATS, v).feed(x), 0
        for q in e:
            if q.at > end:
                break
            busy = q.what == 1
        out.append((next(q.at for q in e if q.at > end and q.what in (2, 3)) - end) / 8000 if busy else 0.)
    return out


def cut(n, t0):
    lv = (22., 30., 50.)
    jobs, rows = [(c, s) for c in lv for s in range(n)], []
    o = np.array(run(cut_job, jobs, 4)).reshape(len(lv), n, 2)
    for c, q in zip(lv, o):
        held = (q > 0).all(1)
        rows += [dict(receiver=name[v], cn0_dbhz=c, bursts=n, followed=int((q[:, i] > 0).sum()), median_s=float(np.median(q[held, i])), p90_s=float(np.quantile(q[held, i], .9)), longest_s=float(q[:, i].max()), extra_mean_s=float((q[held, i] - q[held, 0]).mean())) for i, v in enumerate(V)]
    save("two_cut", rows, t0, seeds=f"0..{n - 1}, the same samples for both")
    show(rows)


def behind_job(a):
    cn0, gap, seed = a
    r = np.random.default_rng([seed, int(cn0), int(10 * gap), 50])
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
    info = r.integers(0, 2, FORMATS[0][1] - 24).astype(np.uint8)
    his = wave(B.tones(FORMATS, 3, r.integers(0, 2, 424).astype(np.uint8), 5, 6)[:int(r.integers(150, 900))])
    mine = wave(B.tones(FORMATS, 0, info, pair, msg))
    z = np.r_[his, np.zeros(int(gap * R.FS), complex), mine * np.exp(2j * np.pi * (float(r.uniform(-900, 900)) * np.arange(mine.size) / R.FS + r.uniform()))]
    x = np.r_[receive(R.Channel(cn0, **spread(r)).apply(z, r, .5, .6), None, r), np.zeros(3000, np.int16)]
    return [any((i := rx.info(q, pair)) is not None and (i == info).all() for q in rx.feed(x) if q.what == 2) for rx in (B.Rx(FORMATS, v) for v in V)]


def behind(n, t0):
    keys = [(c, g) for c in (24., 30., 50.) for g in (.5, 1., 2., 3., 4., 6., 8.)]
    o = np.array(run(behind_job, [(*k, s) for k in keys for s in range(n)], 4), float).reshape(len(keys), n, 2)
    rows = [dict(cn0_dbhz=c, begins_after_s=g, runs=n, accepted=float(q[:, 0].mean()), two_constants=float(q[:, 1].mean()), only_accepted=int((q[:, 0] > q[:, 1]).sum()), only_two=int((q[:, 1] > q[:, 0]).sum())) for (c, g), q in zip(keys, o)]
    save("two_behind", rows, t0, seeds=f"0..{n - 1}, the same samples for both")
    show(rows)


def traffic_job(a):
    kind, cn0, seed = a
    r = np.random.default_rng([seed, len(kind), 9])                                      # x6_false.py's own samples
    x = R.dm32(R.Channel(cn0, cfo=float(r.uniform(-500, 500))).apply(other(kind, r), r, 0., 0.), phase=float(r.uniform()))
    out = []
    for v in V:
        rx = B.Rx(FORMATS, v)
        e, busy, since = rx.feed(x), 0., None
        for q in e:
            if q.what == 1:
                since = q.at
            elif since is not None:
                busy, since = busy + (q.at - since) / 8000, None
        busy += (x.size - since) / 8000 if since is not None else 0
        out.append((sum(q.what == 1 for q in e), busy, sum(q.what == 2 for q in e), sum(rx.info(q, p) is not None for q in e if q.what == 2 for p in range(1, 17))))
    return out


def traffic(t0):
    kinds = (("noise", 0., 480), ("M17-like", 60., 120), ("HD-like", 60., 120), ("voice-like FM", 60., 120), ("other people's LRD", 30., 240))                   # minutes
    jobs = [(k, c, s) for k, c, m in kinds for s in range(m * 60 // SEC)]
    o, rows = run(traffic_job, jobs, 1), []
    for k, c, m in kinds:
        q = np.sum([v for j, v in zip(jobs, o) if j[:2] == (k, c)], 0)
        rows += [dict(on_the_air=k, cn0_dbhz=c, hours=m / 60, receiver=name[v], openings_per_hour=q[i][0] / m * 60, busy_percent=q[i][1] / m / .6, decoded=int(q[i][2]), accepted_of_16_pairs=int(q[i][3])) for i, v in enumerate(V)]
    save("two_traffic", rows, t0, seeds="x6_false.py's, the same samples for both")
    show(rows)


if __name__ == "__main__":
    what, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0
    for v in V:
        B.lib(v)
    dict(fades=lambda t: fades(n or 300, t), cut=lambda t: cut(n or 150, t), behind=lambda t: behind(n or 60, t), traffic=traffic)[what](time.time())
