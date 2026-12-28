"""The decisive measurement, simulated: an unmodulated weak carrier of roughly known level, phase rebuilt from the 8 kHz samples.
A sound detector leaves a line of zero width whatever the level; a bad one makes the phase walk. -> results/linewidth.json
R(lag) = |mean z(t+lag) z*(t)| beyond the noise's correlation time; the fall between 10 and 80 ms gives a Lorentz width in Hz."""
import json, pathlib, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy import signal
import pathsim as P
OUT = pathlib.Path(__file__).resolve().parent.parent/"results"/"linewidth.json"
D = {"sound (phase step mod 2pi)": ("wrap", 1, 0, 0, 0), "PLL, 10 kHz loop": ("pll", 16, 1e4, 0, 0), "saturates +-100 kHz": ("sat", 16, 1e5, 0, 0), "saturates +-20 kHz": ("sat", 16, 2e4, 0, 0),
     "sine S-curve, 384 kHz": ("sin", 16, 0, 0, 0), "XOR, 96 kHz": ("tri", 4, 0, 0, 0), "sound, unknown high-pass 0.3 Hz": ("wrap", 1, 0, .3, 0), "sound, unknown high-pass 0.05 Hz": ("wrap", 1, 0, .05, 0),
     "sound, scale 2 % wrong": ("wrap", 1, 0, 0, .02), "sound, scale 5 % wrong": ("wrap", 1, 0, 0, .05)}
LAGS = [.005, .01, .02, .04, .08, .16]
def job(a):
    c, seed = a; r = np.random.default_rng([8, int(c), seed]); o = {}
    z, _ = P.make_if(c, 16., 1, r, tones=np.array([0.]), offset=150.)
    for n, (k, m, p, hp, ge) in D.items():
        y = P.flatten(P.audio(P.det(z, k, m, p), m))*(1+ge)
        if hp: b, q = signal.butter(1, hp, "high", fs=P.FT); y = signal.lfilter(b, q, y)
        w = P.rebuild(y); s = [w[int((l+d)*P.FT):]@np.conj(w[:-int((l+d)*P.FT)])/w.size*np.exp(-2j*np.pi*150*(l+d)) for l in LAGS for d in (0,)]
        o[n] = np.array(s)
    return c, o
if __name__ == "__main__":
    t = time.time(); acc = {}
    with ProcessPoolExecutor(3) as ex:
        for c, o in ex.map(job, [(c, s) for c in (25., 30., 35., 40.) for s in range(3)]):
            for n, v in o.items(): acc.setdefault((n, c), []).append(v)
    rows = []
    for (n, c), v in acc.items():
        a = np.abs(np.mean(v, 0)); width = float(np.log(max(a[1], 1e-9)/max(a[4], 1e-9))/np.pi/.07)
        rows.append(dict(detector=n, cn0_dbhz=c, line_10ms=round(float(a[1]), 4), line_80ms=round(float(a[4]), 4), width_hz=round(width, 2)))
    OUT.write_text(json.dumps(dict(label="SYNTHETIC", seconds_each=48, rows=rows), indent=1))
    for n in D: print(f"{n:36}", *[f"{r['cn0_dbhz']:.0f}: {r['line_10ms']:.3f}>{r['line_80ms']:.3f} {r['width_hz']:6.2f} Hz" for r in rows if r["detector"] == n], sep=" | ")
    print(round(time.time()-t), "s")
