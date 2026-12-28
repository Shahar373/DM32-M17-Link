# SPDX-License-Identifier: MIT
"""Where the C receiver loses more than half a dB against Python: slow fading. What becomes of each burst, and what two of its limits have to do with it. SIMULATION
x15_fades.py [runs] -> fades.csv (1 Hz: the fate of every burst, the same samples for all), fades_cut.csv (how long a burst that was cut off holds the receiver)"""
import sys
import time

from sim import B, FORMATS, MAIN, R, X, point, mode, np, receive, run, save, show, spread, wave

M = mode(*MAIN)
TRY = {"k9": {}, "evidence of absence x 2": dict(DROP="(64*16)"), "closing word surer, 12 nats": dict(CLOSE="(12*16)"), "both": dict(DROP="(64*16)", CLOSE="(12*16)")}
for _k, _v in TRY.items():
    B.VARIANTS.setdefault(_k, _v)
FATE = ("decoded", "not found", "wrong place", "given up", "not decoded")


def job(a):
    cn0, doppler, seed = a
    r = np.random.default_rng([seed, int(round(10 * cn0)), 15])
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
    info = r.integers(0, 2, M.k - 24).astype(np.uint8)
    t = X.tones_of(M, X.seal(info, pair), X.tag_of(pair, msg))
    x = np.r_[receive(R.Channel(cn0, doppler=doppler, **spread(r)).apply(wave(t), r, 1., .4), None, r), np.zeros(3000, np.int16)]
    out = {}
    for v in TRY:
        rx = B.Rx(FORMATS, v)
        e = rx.feed(x)
        place = [q for q in e if q.what == 1 and abs(q.start - 23360) < 200]
        if any((i := rx.info(q, pair)) is not None and (i == info).all() for q in e if q.what == 2):
            out[v] = 0
        elif place:
            out[v] = 3 if any(q.what == 3 and q.at > place[0].at for q in e) else 4
        else:
            out[v] = 2 if any(q.what == 1 for q in e) else 1
    ev = X.listen(R.remod(x), [M], [pair], bits8=True)
    out["python"] = 0 if any(q["info"] is not None and (q["info"] == info).all() for q in ev) else 4 if any(abs(q["t0"] - 1.) < .03 for q in ev) else 2 if ev else 1
    return out


def cut(a):
    """The carrier goes away in the middle: seconds until the receiver searches again"""
    v, cn0, seed = a
    r = np.random.default_rng([seed, int(cn0), 16])
    t = B.tones(FORMATS, 3, r.integers(0, 2, 424).astype(np.uint8), 5, 6)[:int(r.integers(150, 900))]
    x = receive(R.Channel(cn0, **spread(r)).apply(wave(t), r, 1., 20.), None, r)
    e = B.Rx(FORMATS, v).feed(x)
    end = 8000 + len(t) * 160
    done = [q.at for q in e if q.what in (2, 3) and q.at > end]
    return (done[0] - end) / 8000 if done else np.nan


if __name__ == "__main__":
    n, t0 = int(sys.argv[1]) if len(sys.argv) > 1 else 200, time.time()
    for v in TRY:
        B.lib(v)
    lv = {1.: (22., 24., 26., 28., 30.), 0.: (20.7, 21.3, 21.9)}
    jobs = [(c, d, s) for s in range(n) for d, q in lv.items() for c in q]
    acc = {}
    for (c, d, _), o in zip(jobs, run(job, jobs, 4)):
        for v, k in o.items():
            acc.setdefault((d, v), {}).setdefault(c, []).append(k)
    rows, r = [], np.random.default_rng(3)
    for d, q in lv.items():
        a = {v: {c: np.array(acc[d, v][c]) == 0 for c in q} for v in (*TRY, "python")}
        draws = [{c: r.integers(0, n, n) for c in q} for _ in range(400)]
        at = lambda v, k=None: point(q, [a[v][c][k[c] if k else slice(None)].mean() for c in q], n)                    # noqa: B023,E731
        base = np.array([at("python", k) for k in draws])
        for v in a:
            z = np.array([at(v, k) for k in draws]) - base
            rows += [dict(doppler_hz=d, receiver=v, cn0_dbhz=c, runs=n, **{f.replace(" ", "_"): float(np.mean(np.array(acc[d, v][c]) == i)) for i, f in enumerate(FATE)}, decoded90_dbhz=at(v), against_python_db=at(v) - at("python"), lo=np.nanpercentile(z, 2.5), hi=np.nanpercentile(z, 97.5)) for c in q]
    save("fades", rows, t0, seeds=f"0..{n - 1}, the same samples for all")
    show(rows)
    jobs = [(v, c, s) for v in ("k9", "both") for c in (22., 30., 50.) for s in range(40)]
    o, rows = run(cut, jobs, 1), []
    for v in ("k9", "both"):
        for c in (22., 30., 50.):
            z = np.array([y for j, y in zip(jobs, o) if j[:2] == (v, c)])
            rows.append(dict(receiver=v, cn0_dbhz=c, bursts=int(np.isfinite(z).sum()), median_s=np.nanmedian(z), longest_s=np.nanmax(z)))
    save("fades_cut", rows, t0)
    show(rows)
