"""Which discriminators let the phase be rebuilt? -> results/detectors.json. usage: exp_detectors.py [chunks]"""
import json, pathlib, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pathsim as P
OUT = pathlib.Path(__file__).resolve().parent.parent/"results"/"detectors.json"
GAINS = [.8, .9, .95, .98, 1, 1.02, 1.05, 1.1, 1.2, 1.4, 1.7]
POINTS = [(.030, 25.), (.060, 22.)]
C = {"iq": None}                                    # name: (kind, multiple of 24 kHz, parameter, sampling, after-filter fault)
C["phase step mod 2pi, 24 kHz"] = ("wrap", 1, 0, "filter", None)
C["phase step mod 2pi, 384 kHz"] = ("wrap", 16, 0, "filter", None)
for lim in (150, 100, 50, 20): C[f"saturates +-{lim} kHz, 384 kHz"] = ("sat", 16, lim*1e3, "filter", None)
for m in (1, 2, 4, 16): C[f"sine S-curve (limiter-delay-product), {24*m} kHz"] = ("sin", m, 0, "filter", None)
C["triangular S-curve (XOR), 96 kHz"] = ("tri", 4, 0, "filter", None)
C["cross product, no limiter, 96 kHz"] = ("cross", 4, 0, "filter", None)
for e in (.01, .1): C[f"cross product / (power + {e:g} mean), 96 kHz"] = ("floor", 4, e, "filter", None)
for b in (5, 10, 20): C[f"PLL, {b} kHz loop"] = ("pll", 16, b*1e3, "filter", None)
C["exact, 8 kHz by window average"] = ("wrap", 1, 0, "window", None)
C["exact, 8 kHz by picking samples"] = ("wrap", 1, 0, "point", None)
C["exact, rail +-5.65 kHz after audio filter"] = ("wrap", 1, 0, "filter", ("clip", 5650))
C["exact, rail +-4 kHz after audio filter"] = ("wrap", 1, 0, "filter", ("clip", 4000))
C["exact, tanh 12 kHz after audio filter"] = ("wrap", 1, 0, "filter", ("tanh", 12000))
for s in (30, 60, 150): C[f"exact, {s} Hz rms noise added after"] = ("wrap", 1, 0, "filter", ("noise", s))

def job(a):
    j, seed = a; T, c = POINTS[j]; r = np.random.default_rng([77, j, seed])
    z, k = P.make_if(c, T, int(12/T), r); out = {}
    for name, v in C.items():
        if v is None: out[name] = [P.tone_errors(z[::3], k, T)]*len(GAINS); continue
        kind, m, par, how, fault = v
        y = P.audio(P.det(z, kind, m, par), m, sample=how)
        if fault: y = {"clip": lambda: np.clip(y, -fault[1], fault[1]), "tanh": lambda: fault[1]*np.tanh(y/fault[1]),
                       "noise": lambda: y+fault[1]*r.standard_normal(y.size)}[fault[0]]()
        if how == "filter": y = P.flatten(y)
        out[name] = [P.tone_errors(P.rebuild(y, g), k, T) for g in GAINS]
    return j, k.size, out

if __name__ == "__main__":
    t = time.time(); N = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    acc, n = {}, [0, 0]
    with ProcessPoolExecutor(3) as ex:
        for j, s, o in ex.map(job, [(j, s) for s in range(N) for j in (0, 1)]):
            n[j] += s
            for a, e in o.items(): acc[a, j] = acc.get((a, j), 0)+np.array(e)
    rows = []
    for name in C:
        row = dict(detector=name)
        for j, (T, c) in enumerate(POINTS):
            e = acc[name, j]; es = c+10*np.log10(T); b = int(e.argmin())
            row[f"{T*1000:.0f}ms"] = dict(symbols=n[j], ser_gain1=e[4]/n[j], loss_gain1_db=round(P.loss_db(e[4], n[j], es), 2), best_gain=GAINS[b], loss_best_db=round(P.loss_db(e[b], n[j], es), 2))
        rows.append(row)
        print(f"{name:52}", *[f"{v['loss_gain1_db']:6} | best {v['loss_best_db']:6} @ {v['best_gain']}" for k, v in row.items() if k != "detector"], sep="  ")
    OUT.write_text(json.dumps(dict(label="SYNTHETIC", seconds=round(time.time()-t), points=POINTS, rows=rows), indent=1)); print(round(time.time()-t), "s", n)
