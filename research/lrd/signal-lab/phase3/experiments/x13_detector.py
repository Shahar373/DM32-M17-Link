# SPDX-License-Identifier: MIT
"""Listening for LRD without holding HD DATA's memory. "k9-tight" brings the soft values down to four bits before it decodes and keeps 48 rows, so that no state needs more room than the
search itself; the narrow spans show what a smaller search would save. SIMULATION, but for the counted instructions.
x13_detector.py sense [runs]  -> detector_sense.csv: the same bursts, the same noise, a carrier anywhere within 0.9 of the span
x13_detector.py false [hours] -> detector_false.csv: noise alone
x13_detector.py cost          -> detector_cost.csv: instructions, stack and identity of the code compiled for the radio; HD DATA's decoder beside it"""
import subprocess
import sys
import time

from sim import B, FORMATS, H, MAIN, R, X, point, mode, np, receive, run, save, show, wave

SPAN = {"k9": 1100, "k9-48": 1100, "k9-tight": 1100, "k7": 1100, "k9-tight-700": 700, "k9-tight-450": 450}


def sense_job(a):
    cn0, seed = a
    r = np.random.default_rng([seed, int(round(10 * cn0)), 13])
    m, m7 = mode(*MAIN), mode(*MAIN, B.code_of("k7"))
    pair, msg, at = int(r.integers(1, 1 << 24)), int(r.integers(256)), float(r.uniform(-1, 1))
    info, drift, ppm, s2 = r.integers(0, 2, m.k - 24).astype(np.uint8), float(r.uniform(-1, 1)), float(r.uniform(-10, 10)), int(r.integers(1 << 30))
    out = {}
    for v, span in SPAN.items():
        q = np.random.default_rng(s2)
        t = X.tones_of(m7 if v == "k7" else m, X.seal(info, pair), X.tag_of(pair, msg))
        x = receive(R.Channel(cn0, cfo=.9 * span * at, drift=drift, ppm=ppm).apply(wave(t), q, 1., .4), None, q)
        rx = B.Rx(FORMATS, v)
        e = rx.feed(np.r_[x, np.zeros(3000, np.int16)])
        got = [rx.info(z, pair) for z in e if z.what == 2]
        out[v] = any(z.what == 1 and abs(z.start - 23360) < 200 for z in e), any(g is not None and (g == info).all() for g in got)
    return out


def sense(n, t0):
    lv = (20.1, 20.7, 21.3, 21.9, 22.5)
    jobs = [(c, s) for s in range(n) for c in lv]
    acc = {}
    for (c, _), o in zip(jobs, run(sense_job, jobs, 4)):
        for v, q in o.items():
            acc.setdefault(v, {}).setdefault(c, []).append(q)
    rows, r = [], np.random.default_rng(2)
    a = {v: {c: np.array(q)[:, 1].astype(float) for c, q in h.items()} for v, h in acc.items()}
    draws = [{c: r.integers(0, n, n) for c in lv} for _ in range(400)]
    at = lambda v, pick=None: point(lv, [a[v][c][pick[c] if pick else slice(None)].mean() for c in lv], n)        # noqa: E731
    boot = {v: np.array([at(v, d) for d in draws]) for v in SPAN}
    for v in SPAN:
        s = [B.lib(v).lrd_sizes(i) for i in range(12)]
        d = boot[v] - boot["k9"]
        rows.append(dict(variant=v, span_hz=SPAN[v], decoded90_dbhz=at(v), against_k9_db=at(v) - at("k9"), lo=np.nanpercentile(d, 2.5), hi=np.nanpercentile(d, 97.5), found90_dbhz=point(lv, [np.array(acc[v][c])[:, 0].mean() for c in lv], n), runs=n,
                         finder=s[1], working=s[11], receiver=s[0] - 4, shares=" ".join(f"{c:g}:{a[v][c].mean():.3f}" for c in lv)))          # a pointer is four bytes shorter in the radio
    save("detector_sense", rows, t0, seeds=f"0..{n - 1}, the same for all")
    show(rows)


def false_job(a):
    v, seed = a
    r = np.random.default_rng([seed, 131])
    x = receive(H.noise(600, r), None, r)
    rx = B.Rx(FORMATS, v)
    e = rx.feed(x)
    busy, since = 0., None
    for q in e:
        if q.what == 1:
            since = q.at
        elif since is not None:
            busy, since = busy + (q.at - since) / 8000, None
    return sum(q.what == 1 for q in e), busy + ((x.size - since) / 8000 if since is not None else 0), sum(q.what == 2 for q in e)


def false(hours, t0):
    vs = ("k9-tight", "k9-tight-700", "k9-tight-450")
    jobs = [(v, s) for v in vs for s in range(6 * hours)]
    o, rows = run(false_job, jobs, 1), []
    for v in vs:
        q = np.sum([y for (w, _), y in zip(jobs, o) if w == v], 0)
        rows.append(dict(variant=v, hours=hours, openings=int(q[0]), busy_seconds_an_hour=q[1] / hours, taken_as_bursts=int(q[2])))
    save("detector_false", rows, t0, seeds=f"0..{6 * hours - 1}")
    show(rows)


def cost(t0):
    import emulate as M
    import x8_cost as x8
    v = "k9-tight"
    M.machine(v, 1, "-Os")
    o = run(x8.job, [(v, "-Os", s) for s in range(40)], 2)
    b, rows = np.concatenate([q[2] for q in o]), []
    for s, name in x8.STATE.items():
        c = b[b[:, 0] == s]
        rows.append(dict(what=f"{v}, {name}", identical=f"{sum(q[0] for q in o)} of {len(o)}", instructions_max=int(c[:, 1].max()), load_max_low_pct=c[:, 2].max() / x8.BUDGET * 100, load_max_high_pct=c[:, 3].max() / x8.BUDGET * 100, stack=int(c[:, 4].max())))
    # HD DATA's own decoder, FP3.1's source, one frame of 368 values (40 ms), on the same counter: what the modem's task has to do beside a search
    from x10_codes import SHA, TREE
    d = B.WORK / f"csky-hd-{SHA[:8]}"
    d.mkdir(parents=True, exist_ok=True)
    for f in ("m17hd_code.c", "m17hd.h"):
        (d / f).write_bytes(subprocess.run(["git", "show", f"{SHA}:{TREE}{f}"], cwd=B.HERE, capture_output=True, check=True).stdout)
    (d / "config.h").write_text("#define CONFIG_M17LINK_HD_RX 1\n#define CONFIG_M17LINK_HD_DATA 1\n")
    (d / "door.c").write_text('#include "config.h"\n#include "m17hd.h"\nstatic m17hd_data_work_t w;\nuint8_t hd_bits[64];\nint hd_door(const int8_t *L) { return m17hd_data_viterbi(&w, L, M17HD_DATA_INFO_MAX, hd_bits); }\n')
    q = M.Radio(FORMATS, v, 1, "-Os", extra=(d, ("m17hd_code.c", "door.c")))
    L, worst = np.random.default_rng(1), None
    for _ in range(20):
        y = L.integers(-7, 8, 368).astype(np.int8)
        q.m[q.x:q.x + 368] = y.view(np.uint8)
        q.call("hd_door", q.x)
        if worst is None or M.instructions(q.used) > M.instructions(worst[0]):
            worst = dict(q.used), q.stack
    u, st = worst
    rows.append(dict(what="HD DATA, one frame through its decoder (FP3.1's source)", identical="–", instructions_max=M.instructions(u), load_max_low_pct=M.cycles(u) / x8.BUDGET * 100, load_max_high_pct=M.cycles(u, False) / x8.BUDGET * 100, stack=st))
    save("detector_cost", rows, t0)
    show(rows)
    z = x8.sizes(v, "-Os")
    save("detector_sizes", [z], t0)
    show([z])


if __name__ == "__main__":
    what, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0
    cost(time.time()) if what == "cost" else (sense if what == "sense" else false)(n or (200 if what == "sense" else 10), time.time())
