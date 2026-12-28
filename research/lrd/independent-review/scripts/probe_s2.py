"""Drives S2's own unmodified code (exported tree given by LRD_S2) with fresh seeds and with conditions it was not run under.
usage: LRD_S2=<tree>/research/lrd/signal-lab python scripts/probe_s2.py PART [runs] -> results/s2_<part>.json
parts: repro (its final points) | causal (one burst buffer, first opening wins) | notch | detector | linear | deviation (what the modulation byte gives) | shorter | collision | strong"""
import dataclasses, functools, json, os, pathlib, sys, time
from concurrent.futures import ProcessPoolExecutor
S2 = pathlib.Path(os.environ["LRD_S2"]); sys.path[:0] = [str(S2/"src"), str(S2/"experiments")]
import numpy as np
from scipy import signal
from lrd import exchange as E, modem as X, radio as R, units as U
import pathsim as P
OUT = pathlib.Path(__file__).resolve().parent.parent/"results"
SEED0 = 7_300_000                                       # S2 used 0..299 and 100000..100199
P60, P30 = E.radio_plans(60), E.radio_plans(30)
_disc, _dm32, _lean, _tx = R.disc, R.dm32, X.lean, R.chip_tx

def det(kind, m, par=0.):
    def f(z): return P.det(np.pad(z, (0, z.size % 2)), kind, m, par)[::1] if m == 1 else signal.resample_poly(P.det(np.pad(z, (0, z.size % 2)), kind, m, par), 1, m)[:z.size]
    return f
def notched(hz):
    def f(z, rx=R.Dm32(), phase=0.):
        b, a = signal.butter(1, hz, "high", fs=R.FS); return _dm32(signal.lfilter(b, a, z), rx, phase)
    return f
def causal(z, m, span=1100., count=2, open_at=16.):
    """A radio with one burst buffer: the first opening in time is followed; a better one replaces it only within the next 32 tones."""
    c = sorted(_lean(z, m, span, 50, open_at), key=lambda v: v[1])
    if not c: return []
    w = [v for v in c if v[1] <= c[0][1]+32*m.sym_s]
    return [max(w)]

def shorter(p, s):
    """The same plan with s seconds less data in every burst: time for channel access, or for a normal attempt first."""
    cut = lambda m: dataclasses.replace(m, nsym=m.nsym-int(round(s/m.sym_s/2))*2)
    return dataclasses.replace(p, mode=cut(p.mode), formats=(cut(p.mode),))
def told(p, hz):
    return dataclasses.replace(p, mode=dataclasses.replace(p.mode, dev=hz), formats=tuple(dataclasses.replace(m, dev=hz) for m in p.formats))

_way = E._way
def crossed(rel_db, df, dt):
    """Another pair's burst of the same format on the air at the same time, rel_db stronger, df Hz off, starting dt s later (within +-)."""
    def f(z, at, g, fs, lead, tail, cn0, cfo, drift, ppm, w, r):
        if z.size > 10*R.FS:
            m = P30[448].mode; q = int(r.integers(1 << 24)); o = X.send(X.tones_of(m, X.seal(r.integers(0, 2, m.k-m.crc).astype(np.uint8), q), X.tag_of(q, int(r.integers(256)))), m)
            s = int(r.uniform(-dt, dt)*R.FS); y = np.zeros(z.size, complex)
            if s >= 0: y[s:] = o[:z.size-s]
            else: y[:s] = o[-s:z.size]
            z = z + 10**(rel_db/20)*y*np.exp(2j*np.pi*df*np.arange(z.size)/R.FS)
        return _way(z, at, g, fs, lead, tail, cn0, cfo, drift, ppm, w, r)
    return f

def cases(part):
    T6, T3, G6, G3 = (P60[448], "text 60"), (P30[448], "text 30"), (P60[96], "position 60"), (P30[96], "position 30")
    if part == "repro": return [(*T6, 20., {}), (*T6, 20.5, {}), (*T3, 20.5, {}), (*T3, 21., {}), (*G6, 17., {})]
    if part == "causal": return [(*T6, 20.5, {}), (*T6, 20.5, {"causal": 1}), (*T3, 21., {}), (*T3, 21., {"causal": 1})]
    if part == "notch": return [(p, n, c, {"notch": h, "cfo": f}) for p, n, c in ((*T6, 23.5), (*T3, 24.)) for h in (15., 60.) for f in (40., 1000.)]
    if part == "detector": return [(*T3, 24., {"disc": d}) for d in (["wrap", 1], ["pll", 4, 1e4], ["sin", 8], ["sin", 1], ["sat", 8, 5e4])] + [(*T3, 34., {"disc": ["sin", 8]})]
    if part == "linear": return [(E.linear_plan(448), "LRD-L text", c, {"disc": d}) for c, d in ((30., ["wrap", 1]), (31., ["wrap", 1]), (31., ["sin", 8]), (31., ["sin", 1]), (31., ["pll", 4, 1e4]))]
    if part == "deviation": return [(p, n, c, o) for p, n, c in ((*T6, 20.5), (*T6, 22.), (*T3, 21.), (*T3, 22.)) for o in ({"sent_hz": 104.}, {"sent_hz": 108.}, {"sent_hz": 108., "told": 1})]
    if part == "collision": return [(*T3, 26., {"other": [d, f, 3.]}) for d, f in ((-6., 0.), (0., 0.), (0., 400.), (10., 400.))]
    if part == "strong": return [(p, n, c, {}) for c in (35., 50., 70., 95.) for p, n in (T6, T3, G3, (E.linear_plan(448), "LRD-L text"))]
    if part == "shorter": return [(shorter(p, s), n, c, {"less_s": s}) for p, n, c, s in ((*T6, 20.5, .72), (*T3, 21., .72), (*T3, 21., 6.), (*T3, 22., 6.), (*T3, 23., 6.))]
    raise SystemExit(__doc__)

def job(a):
    part, i, s = a; p, name, c, o = cases(part)[i]
    R.dm32 = notched(o["notch"]) if "notch" in o else _dm32
    X.lean = causal if "causal" in o else _lean
    R.disc = det(*o["disc"]) if "disc" in o else _disc
    R.chip_tx = (lambda lv, dev, fs=R.FS: _tx(lv, o["sent_hz"], fs)) if "sent_hz" in o else _tx
    E._way = crossed(*o["other"]) if "other" in o else _way
    if "told" in o: p = told(p, o["sent_hz"])
    x = E.exchange(p, E.World(c, cfo=o.get("cfo", 1000.)), [SEED0+s, i if part != "causal" else i//2], "linear" if p.linear else "remod")
    return i, bool(np.isfinite(x["confirmed_at"])), bool(np.isfinite(x["delivered_at"])), x["found"], x["wrong"], x["false_confirm"]

if __name__ == "__main__":
    t = time.time(); part = sys.argv[1]; n = int(sys.argv[2]) if len(sys.argv) > 2 else 60; C = cases(part); acc = {}
    with ProcessPoolExecutor(int(os.environ.get("W", "4"))) as ex:
        for i, *v in ex.map(job, [(part, i, s) for s in range(n) for i in range(len(C))], chunksize=2): acc.setdefault(i, []).append(v)
    rows = []
    for i, (p, name, c, o) in enumerate(C):
        v = np.array(acc[i], int); k = int(v[:, 0].sum()); lo, hi = U.wilson(k, n)
        rows.append(dict(case=name, cn0_dbhz=c, changed=o, runs=n, confirmed=k/n, lo95=round(lo, 3), hi95=round(hi, 3), delivered=v[:, 1].mean(), found=v[:, 2].mean(), wrong=int(v[:, 3].sum()), false_confirm=int(v[:, 4].sum())))
        print(*rows[-1].values(), sep=" | ", flush=True)
    (OUT/f"s2_{part}.json").write_text(json.dumps(dict(label="SYNTHETIC, S2's code at 493fc9f", seeds=f"{SEED0}..{SEED0+n-1}", rows=rows), indent=1)); print(round(time.time()-t), "s")
