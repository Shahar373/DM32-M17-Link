# SPDX-License-Identifier: MIT
"""What it means that the receiver follows other people's bursts. The receiver is the one of phase 3, unchanged. SIMULATION
x16_occupancy.py share        -> occupancy.csv: the traffic of x6_false.py once more: how much of the time that the receiver is busy a burst is on the air anyway
x16_occupancy.py collide [40] -> occupancy_collide.csv: an own message begins while a burst for somebody else is on the air, or right behind it. The receiver as it is, and one that lets go
                                 of the other burst the moment the own one begins: more than any early rejection could reach"""
import sys
import time

from sim import B, FORMATS, R, np, receive, run, save, show, spread, wave
from x6_false import other

SEC, OTHER = 120, 30.                                   # dB-Hz of the other station
GAPS, LEADS = (0., .1, .3, 1.), (-10., -3., 0., 3., 6., 10., 20.)


def share_job(seed):
    r = np.random.default_rng([seed, len("other people's LRD"), 9])
    cfo = float(r.uniform(-500, 500))
    z = other("other people's LRD", r)
    x = R.dm32(R.Channel(30., cfo=cfo).apply(z, r, 0., 0.), phase=float(r.uniform()))
    ms = np.abs(z[:z.size // R.FS * R.FS]).reshape(-1, R.FS // 100).max(1) > .5                    # on the air, by 10 ms
    edge = np.flatnonzero(np.diff(np.r_[0, ms.astype(int), 0]))
    burst = [(a / 100, b / 100) for a, b in zip(edge[::2], edge[1::2]) if (b - a) / 100 > 4 or b == ms.size]      # answers last 2.9 s
    busy, since = [], None
    for q in B.Rx(FORMATS).feed(x):
        if q.what == 1:
            since = q.at / 8000
        elif since is not None:
            busy.append((since, q.at / 8000))
            since = None
    if since is not None:
        busy.append((since, SEC))
    over = sum(max(0., min(b, d) - max(a, c)) for a, b in busy for c, d in burst)
    return sum(b - a for a, b in burst), sum(b - a for a, b in busy), over, len(burst), len(busy)


def collide_job(a):
    how, v, seed = a
    r = np.random.default_rng([seed, int(100 * v) + 5000, 16, how == "behind"])
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
    info = r.integers(0, 2, FORMATS[0][1] - 24).astype(np.uint8)
    mine = wave(B.tones(FORMATS, 0, info, pair, msg))
    his = wave(B.tones(FORMATS, 0, r.integers(0, 2, FORMATS[0][1] - 24).astype(np.uint8), int(r.integers(1, 1 << 24)), 7))
    lead = v if how == "during" else 0.
    at = float(r.uniform(3, 8)) if how == "during" else his.size / R.FS + v
    n = int(at * R.FS)
    z = np.zeros(n + mine.size, complex)
    t = np.arange(z.size) / R.FS
    z[:his.size] += 10 ** (-lead / 20) * his * np.exp(2j * np.pi * (float(r.uniform(-900, 900)) * t[:his.size] + r.uniform()))
    z[n:] += mine * np.exp(2j * np.pi * (float(r.uniform(-900, 900)) * t[n:] + r.uniform()))
    x = receive(R.Channel(OTHER + lead, **{k: q for k, q in spread(r).items() if k != "cfo"}).apply(z, r, .5, .6), None, r)
    x = np.r_[x, np.zeros(3000, np.int16)]
    ok = lambda rx, y: any((i := rx.info(q, pair)) is not None and (i == info).all() for q in rx.feed(y) if q.what == 2)          # noqa: E731
    return ok(B.Rx(FORMATS), x), ok(B.Rx(FORMATS), x[int(8000 * (at + .5)) // 256 * 256:])


if __name__ == "__main__":
    what, t0 = sys.argv[1], time.time()
    B.lib()
    if what == "share":
        q = np.sum(run(share_job, range(150), 1), 0)
        rows = [dict(hours=150 * SEC / 3600, burst_on_the_air_percent=q[0] / 150 / SEC * 100, busy_percent=q[1] / 150 / SEC * 100, busy_during_a_burst_percent=q[2] / 150 / SEC * 100, busy_without_a_burst_percent=(q[1] - q[2]) / 150 / SEC * 100, bursts=int(q[3]), openings=int(q[4]))]
        save("occupancy", rows, t0, seeds="0..149, as x6_false.py")
    else:
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 40
        kinds = [("during", v) for v in LEADS] + [("behind", v) for v in GAPS]
        jobs = [(*k, s) for k in kinds for s in range(n)]
        o = np.array(run(collide_job, jobs, 2), float).reshape(len(kinds), n, 2).mean(1)
        rows = [dict(own_burst=h, own_stronger_db=v if h == "during" else 0., gap_s=v if h == "behind" else "", runs=n, as_it_is=float(a), had_it_let_go=float(b)) for (h, v), (a, b) in zip(kinds, o)]
        save("occupancy_collide", rows, t0, seeds=f"0..{n - 1}")
    show(rows)
