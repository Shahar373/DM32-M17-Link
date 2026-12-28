# SPDX-License-Identifier: MIT
"""The answer: how weak may it be, how early is it known, how often is it heard when it was not sent. C against Python.
x2_answer.py          -> answer.csv
x2_answer.py false    -> answer_false.csv: noise, answers to somebody else, answers to another message of the same pair, a burst of random tones"""
import sys
import time

from sim import B, H, R, X, curve, mode, np, receive, run, save, show, spread, wave

M = mode(100, 448)


def heard(x, pair, msg, skip=0):
    """-> seconds after the window's beginning, or None"""
    rx = B.Rx([(7, 96)])
    rx.listen(pair, msg, skip)
    for e in rx.feed(x):
        if e.what in (4, 5):
            return e.at / 8000 if e.what == 4 else None


def job(a):
    cn0, doppler, seed = a
    r = np.random.default_rng([seed, int(10 * cn0), 5])
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
    lead = float(r.uniform(0, .15))
    z = R.Channel(cn0, doppler=doppler, **spread(r)).apply(wave(B.answer(pair, msg)), r, lead, .4)
    x = receive(z, None, r)
    p = X.hear_answer(R.remod(x), M, X.answer_tones(pair, msg, 1, 144), (0., .16))[0]
    return heard(x, pair, msg), p


def false_job(a):
    what, seed = a
    r = np.random.default_rng([seed, 77])
    n, hit = 0, 0
    for _ in range(12):
        pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
        z = R.Channel(60. if what != "noise" else 0., **spread(r))
        if what == "noise":
            x = receive(H.noise(40, r), None, r)
        else:
            t = np.concatenate([B.answer(int(r.integers(1, 1 << 24)), msg) if what == "other pair" else B.answer(pair, (msg + 1 + int(r.integers(255))) % 256) if what == "other message" else r.integers(0, 4, 144) for _ in range(12)])
            x = receive(z.apply(wave(t), r, .05, .1), None, r)
        for i in range(0, x.size - 25000, 8000 if what == "noise" else 23040):
            n += 1
            hit += heard(x[i:i + 26000], pair, msg) is not None
    return n, hit


if __name__ == "__main__":
    t0 = time.time()
    if sys.argv[1:] == ["false"]:
        kinds, rows = ("noise", "other pair", "other message", "random tones"), []
        jobs = [(k, s) for k in kinds for s in range(40)]
        o = run(false_job, jobs, 1)
        for k in kinds:
            q = np.sum([y for (w, _), y in zip(jobs, o) if w == k], 0)
            rows.append(dict(what=k, windows=int(q[0]), heard=int(q[1]), upper95=3 / q[0] if not q[1] else float("nan"), promised=1e-7))
        save("answer_false", rows, t0, seeds="0..39")
        show(rows)
        sys.exit()
    n, rows = 200, []
    points = [(c, d) for d, l in ((0., (16, 17, 18, 19, 20, 22, 30, 60)), (1., (18, 21, 24, 27)), (36., (18, 20, 22, 24))) for c in l]
    jobs = [(c, d, s) for s in range(n) for c, d in points]
    acc = {}
    for (c, d, _), o in zip(jobs, run(job, jobs, 8)):
        acc.setdefault((d, c), []).append(o)
    for (d, c), o in sorted(acc.items()):
        t = [x[0] for x in o if x[0] is not None]
        rows.append(dict(doppler_hz=d, cn0_dbhz=c, c_heard=len(t) / n, python_heard=np.mean([x[1] for x in o]), known_after_median_s=float(np.median(t)) if t else float("nan"), runs=n))
    for d in (0., 1., 36.):
        q = [r for r in rows if r["doppler_hz"] == d]
        for k in ("c", "python"):
            th = curve([r["cn0_dbhz"] for r in q], [r[f"{k}_heard"] for r in q], n)
            for r in q:
                r[f"{k}90_dbhz"] = th[0]
    save("answer", rows, t0, seeds=f"0..{n - 1}")
    show(rows)
