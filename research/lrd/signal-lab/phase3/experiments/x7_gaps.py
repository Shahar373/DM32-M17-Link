# SPDX-License-Identifier: MIT
"""Lost samples. Blocks of 256 disappear on their way to the receiver; it is told how many (the radio stamps every block with the time) or only that some did. SIMULATION
x7_gaps.py [runs] -> gaps.csv"""
import sys
import time

from sim import B, FORMATS, R, curve, np, receive, run, save, show, spread, wave

# name: (gaps in the data part, blocks each, told how long, a gap in the front instead)
CASES = {"none": (0, 0, 1, 0), "1 of 32 ms": (1, 1, 1, 0), "10 of 32 ms": (10, 1, 1, 0), "40 of 32 ms": (40, 1, 1, 0), "3 of 0.5 s": (3, 16, 1, 0), "1 of 1.9 s": (1, 60, 1, 0), "1 of 32 ms in the front": (1, 1, 1, 1),
         "1 of 0.5 s in the front": (1, 16, 1, 1), "1 of 2.5 s": (1, 79, 1, 0), "1 of 32 ms, length unknown": (1, 1, 0, 0), "1 of 32 ms, not told at all": (1, 1, -1, 0)}


def job(a):
    name, cn0, seed = a
    many, blocks, told, front = CASES[name]
    r = np.random.default_rng([seed, int(cn0 * 10), 8])
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
    info = r.integers(0, 2, 424).astype(np.uint8)
    x = receive(R.Channel(cn0, **spread(r)).apply(wave(B.tones(FORMATS, 3, info, pair, msg)), r, 1., .4), None, r)
    x = np.r_[x, np.zeros(3000, np.int16)]
    x = x[:x.size // 256 * 256].reshape(-1, 256)
    lo, hi = (36, 90 - blocks) if front else (95, 830 - blocks)
    lost, tries = np.zeros(len(x), bool), 0
    while many and lost.sum() < many * blocks and tries < 999:
        i, tries = int(r.integers(lo, hi)), tries + 1
        if not lost[max(0, i - 1):i + blocks + 1].any():
            lost[i:i + blocks] = True
    rx, e, away = B.Rx(FORMATS), [], 0
    for b, gone in zip(x, lost):
        if gone:
            away += 256
            continue
        if away:
            if told >= 0:
                rx.gap(away, unknown=not told)
            away = 0
        e += rx.feed(b)
    return any(q.what == 2 and (i := rx.info(q, pair)) is not None and (i == info).all() for q in e)


if __name__ == "__main__":
    n, t0, rows = int(sys.argv[1]) if len(sys.argv) > 1 else 100, time.time(), []
    lv = (20.4, 21.2, 22., 22.8, 24., 40.)
    jobs = [(k, c, s) for k in CASES for c in lv for s in range(n)]
    o = run(job, jobs, 4)
    for k in CASES:
        p = {c: float(np.mean([x for j, x in zip(jobs, o) if j[:2] == (k, c)])) for c in lv}
        th = curve(list(p), list(p.values()), n)
        rows.append(dict(case=k, decoded90_dbhz=th[0], lo=th[1], hi=th[2], strong=p[40.], shares=" ".join(f"{c:g}:{v:.2f}" for c, v in p.items()), runs=n))
    save("gaps", rows, t0, seeds=f"0..{n - 1}")
    show([{k: r[k] for k in ("case", "decoded90_dbhz", "lo", "hi", "strong")} for r in rows])
