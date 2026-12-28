"""S2 phase 2's fixed-point, strictly forward receiver (native/lrdm.c) against phase 1's receiver on the SAME samples, fresh seeds. One text burst, no answer.
usage: LRD_S2P2=<tree of db4fbde>/research/lrd/signal-lab python scripts/probe_s2_phase2.py [runs] -> results/s2_phase2.json"""
import json, os, pathlib, sys, time
from concurrent.futures import ProcessPoolExecutor
S2 = pathlib.Path(os.environ["LRD_S2P2"]); sys.path[:0] = [str(S2/"src"), str(S2/"phase2"), str(S2/"phase2"/"native")]
import numpy as np
import build
from lrd import exchange as E, modem as X, radio as R, units as U
CASES = [(60, 20.), (60, 20.5), (60, 21.5), (30, 20.5), (30, 21.), (30, 22.)]
def job(a):
    i, s = a; ms, c = CASES[i]; p = E.radio_plans(ms)[448]; m = p.mode; r = np.random.default_rng([7_900_000, ms, int(c*10), s])
    pair, msg = int(r.integers(1, 1 << 24)), 4*int(r.integers(0, 64)); info = r.integers(0, 2, m.k-m.crc).astype(np.uint8); u = X.seal(info, pair); tag = X.tag_of(pair, msg, 0)
    z = X.send(X.tones_of(m, u, tag), m); y = R.Channel(c, cfo=float(r.uniform(-1000, 1000)), drift=float(r.uniform(-1, 1)), ppm=float(r.uniform(-10, 10))).apply(z, r, 1.5, 1.)
    x = np.round(np.clip(R.dm32(y, R.Dm32(), r.uniform()), -32768, 32767)).astype(np.int16)
    a = any(e["info"] is not None and (e["info"] == info).all() for e in X.listen(R.remod(x.astype(float)), list(p.formats), [pair], X.Store(), bits8=True))
    ev = build.Rx(str(ms), [q for q in p.formats if q.k <= (576 if ms == 30 else 448)]).feed(np.concatenate([x, r.integers(-9000, 9000, 4000).astype(np.int16)]))
    return i, a, any(e[0] == "open" for e in ev), any(e[0] == "done" and e[1].k == m.k and (e[2] == u).all() for e in ev)
if __name__ == "__main__":
    t = time.time(); n = int(sys.argv[1]) if len(sys.argv) > 1 else 60; build.lib("30"); build.lib("60"); acc = {}
    with ProcessPoolExecutor(4) as ex:
        for i, *v in ex.map(job, [(i, s) for s in range(n) for i in range(len(CASES))], chunksize=2): acc.setdefault(i, []).append(v)
    rows = []
    for i, (ms, c) in enumerate(CASES):
        v = np.array(acc[i], int); rows.append(dict(tone_ms=ms, cn0_dbhz=c, runs=n, phase1_decoded=v[:, 0].mean(), c_opened=v[:, 1].mean(), c_decoded=v[:, 2].mean(), c_wilson95=[round(q, 3) for q in U.wilson(int(v[:, 2].sum()), n)])); print(*rows[-1].values(), sep=" | ")
    pathlib.Path(__file__).resolve().parent.parent.joinpath("results/s2_phase2.json").write_text(json.dumps(dict(label="SYNTHETIC, S2 phase 2 code at db4fbde", bytes={k: build.lib(k).lrd_bytes(0) for k in ("30", "60")}, rows=rows), indent=1, default=float)); print(round(time.time()-t), "s")
