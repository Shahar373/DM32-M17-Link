# SPDX-License-Identifier: MIT
"""What the C receiver does when nobody calls it: noise, M17 and HD DATA like traffic, voice, carriers, other people's LRD. An opening costs only the time until it is given up;
an accepted message or answer would be an error. SIMULATION. x6_false.py [minutes of each, times 4 for noise] -> false.csv"""
import sys
import time

from sim import B, FORMATS, H, R, np, run, save, show, spread, wave
from scipy import signal

SEC = 120


def frames(r, n, hd):
    """4FSK at 4800/s in calls: alternating preamble, sync words every 192 symbols, random payload, silence between (M17's outline; HD: other syncs, shorter frames)"""
    sync = [[3, 3, 3, 3, -3, -3, 3, -3], [-3, -3, -3, -3, 3, 3, -3, 3], [3, -3, 3, 3, -3, -3, -3, -3]] if not hd else [[3, -3, -3, 3, 3, 3, -3, -3], [-3, 3, 3, -3, -3, 3, -3, 3]]
    out = []
    while sum(map(len, out)) < n:
        out.append(np.tile([3., -3.], 96))
        for i in range(int(r.integers(3, 120))):
            out.append(np.r_[sync[int(r.integers(len(sync)))], r.choice([-3., -1., 1., 3.], 184)])
        out.append(np.tile([3., 3., 3., -3.], 48))
        out.append(np.full(int(r.integers(500, 9600)), np.nan))
    return np.concatenate(out)[:n]


def other(kind, r):
    n = SEC * R.FS
    if kind in ("M17-like", "HD-like"):
        s = frames(r, SEC * R.SYM, kind[0] == "H")
        z = R.chip_tx(np.nan_to_num(s), 2400.)
        return (z * np.repeat(~np.isnan(s), R.FS // R.SYM))[:n]
    if kind == "voice-like FM":
        b, a = signal.butter(2, [300, 3000], "band", fs=R.FS)
        s = signal.lfilter(b, a, r.normal(size=n)) * (np.repeat(r.uniform(size=SEC * 5), R.FS // 5) ** 2)
        return np.exp(2j * np.pi * np.cumsum(np.clip(s / s.std() * 900, -2500, 2500)) / R.FS)
    if kind == "drifting carrier":
        t = np.arange(n) / R.FS
        return np.exp(2j * np.pi * (r.uniform(-900, 900) * t + r.uniform(-2, 2) * t * t / 2)) * (np.sin(2 * np.pi * t / 7) > -.5)
    if kind == "tone FM":                                                   # CTCSS or a test tone: regular lines in the band
        t = np.arange(n) / R.FS
        return np.exp(1j * r.uniform(1, 10) * np.sin(2 * np.pi * float(r.choice([67., 100., 200., 1000.])) * t))
    if kind == "other people's LRD":
        z = []
        while sum(map(len, z)) < n:
            q, m, f = int(r.integers(1000, 1 << 24)), int(r.integers(256)), int(r.choice([0, 1, 3]))
            z += [wave(np.r_[B.tones(FORMATS, f, r.integers(0, 2, FORMATS[f][1] - 24).astype(np.uint8), q, m)]), np.zeros(12000, complex), wave(B.answer(q, m)), np.zeros(24000, complex)]
        return np.concatenate(z)[:n]
    return np.zeros(n, complex)


def job(a):
    kind, cn0, seed = a
    r = np.random.default_rng([seed, len(kind), 9])
    x = R.dm32(R.Channel(cn0, cfo=float(r.uniform(-500, 500))).apply(other(kind, r), r, 0., 0.), phase=float(r.uniform()))
    rx = B.Rx(FORMATS)
    e = rx.feed(x)
    busy, since = 0., None
    for q in e:
        if q.what == 1:
            since = q.at
        elif since is not None:
            busy, since = busy + (q.at - since) / 8000, None
    busy += (x.size - since) / 8000 if since is not None else 0
    ok = sum(rx.info(q, p) is not None for q in e if q.what == 2 for p in range(1, 17))
    h = 0
    for i in range(0, x.size - 26000, 26000):
        y = B.Rx(FORMATS)
        y.listen(3, 4, 0)
        h += any(q.what == 4 for q in y.feed(x[i:i + 26000]))
    return sum(q.what == 1 for q in e), busy, sum(q.what == 2 for q in e), ok, h, (x.size - 1) // 26000


if __name__ == "__main__":
    n, t0 = int(sys.argv[1]) if len(sys.argv) > 1 else 60, time.time()
    kinds = (("noise", 0., 4 * n), ("M17-like", 60., n), ("HD-like", 60., n), ("M17-like", 40., n), ("voice-like FM", 60., n), ("drifting carrier", 40., n), ("tone FM", 50., n), ("other people's LRD", 30., n))
    jobs = [(k, c, s) for k, c, m in kinds for s in range(m * 60 // SEC)]
    o, rows = run(job, jobs, 1), []
    for k, c, m in kinds:
        q = np.sum([v for j, v in zip(jobs, o) if j[:2] == (k, c)], 0)
        rows.append(dict(on_the_air=k, cn0_dbhz=c, hours=m / 60, openings_per_hour=q[0] / m * 60, busy_percent=q[1] / m / .6, decoded=int(q[2]), accepted_of_16_pairs=int(q[3]), false_answers=int(q[4]), answer_windows=int(q[5])))
    save("false", rows, t0)
    show(rows)
