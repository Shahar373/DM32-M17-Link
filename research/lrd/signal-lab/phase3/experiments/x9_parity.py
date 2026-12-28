# SPDX-License-Identifier: MIT
"""The same samples through the C receiver and through phase 1's Python: where each puts the burst, the tones each decides, the soft values, the information left in them, the
result, the time until it is known. SIMULATION. x9_parity.py [runs] -> parity.csv"""
import sys
import time

from sim import B, FORMATS, MAIN, R, X, mode, np, receive, run, save, show, spread, wave
from lrd import detect as D, fec

M = mode(*MAIN)


def gmi(L, c):
    """Information a coded bit, bits, that soft values L (nats, plus: 0) carry about c"""
    return 1 - np.mean(np.logaddexp(0, -L * (1 - 2. * c))) / np.log(2)


def python(z):
    """phase 1's listen() up to the soft values -> start s, carrier, tones, soft"""
    c = [(s, *X.close(z, [M], t, f)) for s, t, f in X.lean(z, M, 1100., 2, X.OPEN)]
    if not c:
        return None
    _, m, t, f = max(c, key=lambda x: x[0])
    e, fs = X.track(z, m, t, f)
    front, tags, data, n = m.layout
    L = np.zeros(m.fec.n)
    np.add.at(L, m.places(0), D.soft_bits(e[data], 4, metric="i0"))
    return t + 96 * .02, float(np.median(fs)), e[data].argmax(1), np.clip(np.round(L * 4), -127, 127) / 4


def job(a):
    cn0, doppler, seed = a
    r = np.random.default_rng([seed, int(cn0 * 10), 12])
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
    info = r.integers(0, 2, 424).astype(np.uint8)
    t, sp = B.tones(FORMATS, 3, info, pair, msg), spread(r)
    lead = 1 + float(r.uniform(0, .05))
    x = receive(R.Channel(cn0, doppler=doppler, **sp).apply(wave(t), r, lead, .5), None, r)
    x = np.r_[x, np.zeros(3000, np.int16)]
    coded = M.fec.encode(X.seal(info, pair)).astype(int)
    true = lead + 1.92
    o = dict(both=0)
    rx, soft, got, clock = B.Rx(FORMATS), None, None, None
    for i in range(0, x.size - 255, 256):
        for e in rx.feed(x[i:i + 256]):
            if e.what == 1:
                o.update(c_sync_ms=1000 * (e.start / 8000 - true), c_hz=e.hz - sp["cfo"])
            if e.what == 2:
                q = rx.info(e, pair)
                got = q is not None and (q == info).all()
                clock = e.at / 8000 - (true + (1190 + 32) * .02)
        if soft is None and rx.l.h_state(rx.mem) == 3:
            soft = rx.soft() / 4.
    p = python(R.remod(x))
    o["c_right"], o["latency_s"] = int(bool(got)), clock
    if p is not None:
        o.update(py_sync_ms=1000 * (p[0] - true), py_hz=p[1] - sp["cfo"])
        u, _ = M.fec.decode(p[3])
        q = X.unseal(u, pair)
        o["py_right"] = int(q is not None and (q == info).all())
    good = p is not None and soft is not None and soft.size == coded.size and abs(o.get("c_sync_ms", 99)) < 10 and abs(o["py_sync_ms"]) < 10
    if good:
        d = np.r_[t[96:96 + 595], t[96 + 595 + 16:96 + 1190 + 16]]
        o.update(both=1, c_bit_errors=float(np.mean((soft < 0) != coded)), py_bit_errors=float(np.mean((p[3] < 0) != coded)), agree=float(np.mean((soft < 0) == (p[3] < 0))), corr=float(np.corrcoef(soft, p[3])[0, 1]),
                 c_info=gmi(soft, coded), py_info=gmi(p[3], coded), py_tone_errors=float(np.mean(p[2] != d)))
    return o


if __name__ == "__main__":
    n, t0 = int(sys.argv[1]) if len(sys.argv) > 1 else 60, time.time()
    pts = [(19.5, 0.), (21., 0.), (22.5, 0.), (25., 0.), (30., 0.), (60., 0.), (26., 1.), (26., 36.), (40., 36.)]
    jobs = [(c, d, s) for c, d in pts for s in range(n)]
    o, rows = run(job, jobs, 2), []
    for c, d in pts:
        v = [x for j, x in zip(jobs, o) if j[:2] == (c, d)]
        g = lambda k, f=np.median: float(f([x[k] for x in v if x.get(k) is not None])) if any(x.get(k) is not None for x in v) else np.nan          # noqa: B023,E731
        near = lambda k: float(np.std([x[k] for x in v if k in x and abs(x[k]) < (10 if "ms" in k else 40)]))                             # noqa: B023,E731
        rows.append(dict(cn0_dbhz=c, doppler_hz=d, runs=n, compared=sum(x["both"] for x in v), c_sync_rms_ms=near("c_sync_ms"), py_sync_rms_ms=near("py_sync_ms"), c_hz_rms=near("c_hz"), py_hz_rms=near("py_hz"),
                         c_bit_errors=g("c_bit_errors", np.mean), py_bit_errors=g("py_bit_errors", np.mean), same_bits=g("agree", np.mean), soft_correlation=g("corr", np.mean), c_information=g("c_info", np.mean), py_information=g("py_info", np.mean),
                         c_right=float(np.mean([x["c_right"] for x in v])), py_right=float(np.mean([x.get("py_right", 0) for x in v])), c_known_after_s=g("latency_s")))
    save("parity", rows, t0, seeds=f"0..{n - 1}")
    show(rows)
