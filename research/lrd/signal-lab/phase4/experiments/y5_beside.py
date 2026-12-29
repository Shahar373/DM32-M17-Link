# SPDX-License-Identifier: MIT
"""What the three schedules hear: candidate 4's receive chain and LRD behind phase 4's interface on the same samples (native/joint.py, built for this computer). SIMULATION
y5_beside.py tune          -> staged_tuning.csv: strategy B's two numbers: how often the search still runs on noise, what is lost near the threshold
y5_beside.py sense [200]   -> staged_sense.csv: B against A, paired
y5_beside.py beside [60]   -> beside.csv: LRD messages while HD DATA comes in, A, B, C; and the ordinary receiver's own output with LRD on and off"""
import sys
import time

from sim4 import point
from sig4 import FORMATS4, J, R, hd, lrd, m17, mix, np, run, save, show, text

TUNE = [(s, h) for s, h in ((32, 75), (40, 75), (40, 150), (44, 150), (48, 150), (56, 150))]
for s, h in TUNE:
    J.STRATEGY[f"{s}/{h}"] = dict(STAGE=s, HOLD=h)
LV = (20.7, 21.3, 21.9, 22.5, 23.1)


def noise_job(a):
    q, s = a
    r = np.random.default_rng([s, 78])
    h = J.Host(q).feed(R.dm32(R.Channel(0.).apply(np.zeros(120 * R.FS, complex), r, 0., 0.)))
    return h.l.t_look(0), h.l.t_look(1)


def sense_job(a):
    c, s, names = a
    r = np.random.default_rng([s, int(10 * c), 77])
    z, info, _ = lrd(r, 3)
    x = R.dm32(R.Channel(c, cfo=float(r.uniform(-1000, 1000)), drift=float(r.uniform(-1, 1)), ppm=float(r.uniform(-10, 10))).apply(z, r, float(r.uniform(1.2, 1.5)), .4), phase=float(r.uniform()))
    x = np.r_[x, np.zeros(3000, np.int16)]
    want = np.packbits(info).tobytes()
    return [any(m[3] == want for m in J.Host(q).feed(x).heard) for q in names]


def tune(t0):
    names = [f"{s}/{h}" for s, h in TUNE]
    for q in ("A", *names):
        J.host(q)
    o = np.array(run(noise_job, [(q, s) for q in names for s in range(5)], 1), float).reshape(len(names), 5, 2).sum(1)
    n, lv = 60, (21.3, 21.9, 22.5)
    v = np.array(run(sense_job, [(c, s, ("A", *names)) for c in lv for s in range(n)], 2), float).reshape(3, n, -1).mean(1)
    rows = [dict(stage_nats="none: A", hold_s="", search_runs_on_noise=1., **{f"read_{c:g}": v[i, 0] for i, c in enumerate(lv)}, runs=n)]
    rows += [dict(stage_nats=s / 4, hold_s=h / 150, search_runs_on_noise=o[j, 0] / o[j, 1], **{f"read_{c:g}": v[i, j + 1] for i, c in enumerate(lv)}, runs=n) for j, (s, h) in enumerate(TUNE)]
    save("staged_tuning", rows, t0)
    show(rows)


def sense(n, t0):
    for q in "AB":
        J.host(q)
    o = np.array(run(sense_job, [(c, s, "AB") for c in LV for s in range(n)], 2), float).reshape(len(LV), n, 2)
    r = np.random.default_rng(1)
    at = lambda v, k: point(LV, [o[i, k[i], v].mean() for i in range(len(LV))], n)                              # noqa: E731
    d = []
    for _ in range(400):
        k = r.integers(0, n, (len(LV), n))
        d.append(at(1, k) - at(0, k))
    whole = [slice(None)] * len(LV)
    rows = [dict(strategy=q, runs=n, read90_dbhz=at(i, whole), against_A_db=at(i, whole) - at(0, whole), lo=np.nanpercentile(d, 2.5) if i else 0., hi=np.nanpercentile(d, 97.5) if i else 0., shares=" ".join(f"{c:g}:{o[j, :, i].mean():.3f}" for j, c in enumerate(LV))) for i, q in enumerate("AB")]
    save("staged_sense", rows, t0, seeds=f"0..{n - 1}, the same samples for both")
    show(rows)


CASES = {                                               # what comes beside the 23.4 s of a text: bursts, what and where
    "nothing": (0, "none"), "one message, anywhere": (1, "text"), "four messages, anywhere": (4, "text"), "one message, during the front": (1, "front"), "one message, during the decoding": (1, "end"),
    "one burst of 1 to 1.7 s": (1, "middle"), "one burst of 2.5 to 3.5 s": (1, "long"), "M17 packets, four": (4, "m17")}
HD_DBHZ = 55.                                           # the other bursts: well received alone. LRD at 24 and 35 lies far below them, at 65 above: then the ordinary receiver hears nothing of them


def beside_job(a):
    name, level, seed = a
    n, how = CASES[name]
    r = np.random.default_rng([seed, int(level), sum(name.encode()), 52])
    z, info, _ = lrd(r, 3)
    lead, end = 1.3, 1.3 + z.size / R.FS
    p = [(z, lead, level, None)]
    for _ in range(n):
        y = m17(r, 0, int(r.integers(20, 200))) if how == "m17" else hd(r, int(r.integers(22, 40)), 1) if how == "middle" else hd(r, int(r.integers(60, 85)), 1) if how == "long" else text(r, int(r.integers(5, 150)))
        at = end - float(r.uniform(.1, .4)) if how == "end" else lead + float(r.uniform(0, 2.)) if how == "front" else float(r.uniform(lead + 2.6, end - 4.))
        p.append((y, at, HD_DBHZ, None))
    x = mix(p, end + 3.5, level, r)
    want = np.packbits(info).tobytes()
    out = []
    for q in "ABC":
        h = J.Host(q).feed(x)
        ok = [m for m in h.heard if m[3] == want]
        out.append((bool(ok), ok[0][0] * .032 - end if ok else np.nan, len(h.heard) - len(ok), h.get(2), h.get(3), h.get(0), h.stats()["rested"]))
    h = J.Host("A", lrd=False).feed(x)
    return out, (h.get(2), h.get(3), h.get(0))


def beside(n, t0):
    for q in "ABC":
        J.host(q)
    keys = [(k, c) for k in CASES for c in (24., 35., 65.)]
    jobs, rows = [(*k, s) for k in keys for s in range(n)], []
    o = run(beside_job, jobs, 2)
    for i, (k, c) in enumerate(keys):
        v = o[i * n:i * n + n]
        for j, q in enumerate("ABC"):
            w = [y[0][j] for y in v]
            late = [y[1] for y in w if y[0]]
            rows.append(dict(beside=k, lrd_dbhz=c, strategy=q, runs=n, lrd_read=float(np.mean([y[0] for y in w])), median_s_after_the_burst=float(np.median(late)) if late else np.nan, latest_s=max(late, default=np.nan), others=sum(y[2] for y in w), rested_blocks=sum(y[6] for y in w),
                             hd_delivered=sum(y[3] for y in w), hd_delivered_without_lrd=sum(y[1][0] for y in v), m17_packets=sum(y[4] for y in w), m17_packets_without_lrd=sum(y[1][1] for y in v), ordinary_output_identical=sum(y[0][j][5] == y[1][2] for y in v)))
    save("beside", rows, t0, seeds=f"0..{n - 1}, the same samples for all")
    show(rows)


if __name__ == "__main__":
    what, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0
    dict(tune=tune, sense=lambda t: sense(n or 200, t), beside=lambda t: beside(n or 60, t))[what](time.time())
