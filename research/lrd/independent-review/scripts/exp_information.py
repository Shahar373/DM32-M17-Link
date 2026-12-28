"""Is the reported coded threshold possible? Information per coded bit of 4-FSK tones on this review's own path, then the normal
approximation for the reported number of symbols and information bits. Genie timing and carrier: a floor for any receiver of this waveform
with bit-wise soft values. -> results/information.json"""
import json, pathlib, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy.special import ive
from scipy.stats import norm
import pathsim as P
OUT = pathlib.Path(__file__).resolve().parent.parent/"results"/"information.json"
# waveform as reported by S2 (results/final_*.csv, exchange.radio_plans): tone s, data tones, information bits, front+tag tones
CASES = {"text 60 ms": (.06, 350, 448, 72), "text 30 ms": (.03, 782, 448, 96), "position 60 ms": (.06, 278, 96, 128), "position 30 ms": (.03, 718, 96, 128)}
def density(e, k, es):
    """Bit-wise information density (bits) of every coded bit, exact metric for a steady tone with known level."""
    x = 2*np.sqrt(es*e); l = np.log(ive(0, x))+x
    g = np.array([[0, 0], [0, 1], [1, 1], [1, 0]]); out = []
    for j in (0, 1):
        z = np.logaddexp.reduce(l[:, g[:, j] == 0], 1); o = np.logaddexp.reduce(l[:, g[:, j] == 1], 1)
        s = np.where(g[k, j] == 0, z-o, o-z); out.append(1-np.logaddexp(0, -s)/np.log(2))
    return np.array(out).T
def job(a):
    T, c, seed = a; r = np.random.default_rng([31, int(T*1000), int(c*10), seed]); n = int(round(T*P.FT)); N = int(20/T)
    z, k = P.make_if(c, T, N, r); y = P.flatten(P.audio(P.det(z, "wrap", 1), 1)); w = P.rebuild(y); o = []
    for v in (z[::3], w):
        s = v[800:800+n*N].reshape(N, n); e = np.abs(s@np.exp(-2j*np.pi*np.outer(np.arange(n)/P.FT, P.TONES)))**2
        m = np.mean(np.delete(e.ravel(), np.arange(N)*4+k)); o.append(density(e/m, k, max(np.mean(e[np.arange(N), k])/m-1, .05)))
    return T, c, o
if __name__ == "__main__":
    t = time.time(); acc = {}; L = np.arange(14, 23.1, 1.)
    with ProcessPoolExecutor(4) as ex:
        for T, c, o in ex.map(job, [(T, c, s) for T in (.03, .06) for c in L for s in range(12)]): acc.setdefault((T, c), []).append(o)
    rows = []
    for name, (T, n, k, over) in CASES.items():
        for i, rx in enumerate(("IQ", "DM32 path, sound detector")):
            f = []
            for c in L:
                d = np.concatenate([x[i] for x in acc[T, c]]); s = d.sum(1)           # per symbol, both bits
                f.append(n*s.mean()-np.sqrt(n*s.var())*norm.isf(.1)+.5*np.log2(n)-k)
            f = np.array(f); j = np.flatnonzero(f < 0); j = j[-1] if j.size else 0
            need = L[j]-f[j]/(f[j+1]-f[j]) if j+1 < L.size else None
            rows.append(dict(case=name, receiver=rx, data_symbols=n, info_bits=k, cn0_at_10_percent_loss=round(float(need), 2)))
            print(*rows[-1].values(), sep=" | ")
    OUT.write_text(json.dumps(dict(label="SYNTHETIC plus normal approximation", rows=rows), indent=1)); print(round(time.time()-t), "s")
