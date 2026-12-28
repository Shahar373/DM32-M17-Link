# SPDX-License-Identifier: MIT
"""The C receiver against phase 2's Python one on the same samples, and the codes against each other. One burst of 448 bits, blind.
x1_sense.py           -> sense.csv
x1_sense.py fading    -> sense_fading.csv"""
import sys
import time

from sim import B, FORMATS, MAIN, R, X, bracket, curve, mode, np, receive, run, save, show, spread, wave

C_VARIANTS = ("k9", "k9-deep", "k9-48", "k9-half", "k9-half-48", "k7", "k7-48", "k7-half")
CODE_OF = {}
for _v in C_VARIANTS:
    CODE_OF.setdefault(B.code_of(_v), []).append(_v)


def job(a):
    """One burst for each code -> {receiver: (found, decoded)}"""
    cn0, doppler, seed, python, only = a
    out = {}
    for gens, variants in CODE_OF.items():
        variants = [v for v in variants if not only or v in only]
        if not variants:
            continue
        r = np.random.default_rng([seed, int(round(10 * cn0))])
        m, pair, msg = mode(*MAIN, gens), int(r.integers(1, 1 << 24)), int(r.integers(256))
        info = r.integers(0, 2, m.k - 24).astype(np.uint8)
        t = X.tones_of(m, X.seal(info, pair), X.tag_of(pair, msg))
        x = receive(R.Channel(cn0, doppler=doppler, **spread(r)).apply(wave(t), r, 1., .4), None, r)
        x = np.r_[x, np.zeros(3000, np.int16)]
        for v in variants:
            rx = B.Rx(FORMATS, v)
            e = rx.feed(x)
            done = [rx.info(q, pair) for q in e if q.what == 2]
            out[v] = any(q.what == 1 and abs(q.start - 23360) < 200 for q in e), any(i is not None and (i == info).all() for i in done)
        if python and gens == B.code_of("k9"):
            ev = X.listen(R.remod(x), [m], [pair], bits8=True)
            out["python"] = any(abs(q["t0"] - 1.) < .03 for q in ev), any(q["info"] is not None and (q["info"] == info).all() for q in ev)
    return out


def main(what):
    t0, n = time.time(), int(sys.argv[2]) if len(sys.argv) > 2 else 200
    if what == "steady":
        points = [(c, 0.) for c in (19.5, 20.1, 20.7, 21.3, 21.9, 22.5, 24.)]
    else:
        points = [(c, d) for d, l in ((1., (22, 24, 26, 28, 30)), (10., (21, 22.5, 24, 25.5, 27)), (36., (23, 24.5, 26, 27.5, 30)), (72., (26, 28, 30, 33))) for c in l]
    only = None if what == "steady" else ("k9", "k9-48", "k7", "k7-half")
    acc = {}
    jobs = [(c, d, s, True, only) for s in range(n) for c, d in points]
    for a, o in zip(jobs, run(job, jobs, 4)):
        for v, q in o.items():
            acc.setdefault((a[1], v), {}).setdefault(a[0], []).append(q)
    rows = []
    for (d, v), h in sorted(acc.items()):
        p = {c: np.mean(q, 0) for c, q in sorted(h.items())}
        th = curve(list(p), [x[1] for x in p.values()], n)
        tf = curve(list(p), [x[0] for x in p.values()], n)
        rows += [dict(doppler_hz=d, receiver=v, cn0_dbhz=c, found=x[0], decoded=x[1], runs=n, decoded90_dbhz=th[0], lo=th[1], hi=th[2], found90_dbhz=tf[0]) for c, x in p.items()]
    save("sense" if what == "steady" else "sense_fading", rows, t0, seeds=f"0..{n - 1}, the same samples for every receiver of one code")
    for r in rows:
        if r["cn0_dbhz"] == max(q["cn0_dbhz"] for q in rows if q["doppler_hz"] == r["doppler_hz"]):
            show([{k: r[k] for k in ("doppler_hz", "receiver", "decoded90_dbhz", "lo", "hi", "found90_dbhz")}])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "steady")
