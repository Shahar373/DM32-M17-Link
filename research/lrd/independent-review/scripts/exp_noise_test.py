"""Can recordings without a calibrated source tell a good discriminator from a bad one? -> results/noise_test.json
Per detector: (a) noise only: density of the frequency samples at 0.2-20 Hz against 500-1500 Hz, share of samples at the rail;
(b) an unmodulated carrier 6 dB over the noise in the channel filter (41-45 dB-Hz): area of isolated clicks in turns. Three channel filters, because the true one is unknown."""
import json, pathlib, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy import signal
import pathsim as P
OUT = pathlib.Path(__file__).resolve().parent.parent/"results"/"noise_test.json"
D = {"phase step mod 2pi": ("wrap", 1, 0), "PLL, 10 kHz loop": ("pll", 16, 1e4), "saturates +-100 kHz": ("sat", 16, 1e5), "saturates +-50 kHz": ("sat", 16, 5e4),
     "saturates +-20 kHz": ("sat", 16, 2e4), "sine S-curve, 384 kHz": ("sin", 16, 0), "sine S-curve, 96 kHz": ("sin", 4, 0), "XOR, 96 kHz": ("tri", 4, 0), "sine S-curve, 24 kHz": ("sin", 1, 0)}
def clicks(y):
    """Areas (turns) of pulses over 3 kHz that stand alone for 2 ms; local mean removed."""
    a = np.abs(y); i = np.flatnonzero((a > 3000) & (a >= np.roll(a, 1)) & (a > np.roll(a, -1)))
    i = i[(i > 40) & (i < y.size-40)]; out = []
    for q in i:
        if np.sum(np.abs(i-q) < 24) > 1: continue
        base = np.r_[y[q-24:q-8], y[q+9:q+25]].mean()
        out.append((y[q-6:q+7]-base).sum()/P.FT)
    return out
def job(a):
    half, seed = a; r = np.random.default_rng([5, int(half), seed]); T = 12.; o = {}
    n, _ = P.make_if(-60., T, 1, r, half, tones=np.array([0.])); s, _ = P.make_if(6 + 10*np.log10(2*half), T, 1, r, half, tones=np.array([0.]))
    for name, (k, m, p) in D.items():
        y = P.audio(P.det(n, k, m, p), m); rail = np.mean(np.abs(y) > P.FULL); y = P.flatten(y)
        f, q = signal.periodogram(y, P.FT); lo = q[(f > .2) & (f < 20)].mean(); mid = q[(f > 500) & (f < 1500)].mean()
        o[name] = (lo, mid, rail, y.std(), clicks(P.flatten(P.audio(P.det(s, k, m, p), m))))
    return half, o
if __name__ == "__main__":
    t = time.time(); acc = {}; N = 5
    with ProcessPoolExecutor(3) as ex:
        for h, o in ex.map(job, [(h, s) for s in range(N) for h in (1700., 3000., 3750.)]):
            for k, v in o.items(): acc.setdefault((h, k), []).append(v)
    rows = []
    for (h, k), v in sorted(acc.items()):
        c = np.abs(np.concatenate([x[4] for x in v])); lo, mid = (np.mean([x[i] for x in v]) for i in (0, 1))
        if not len(c): c = np.array([np.nan])
        rows.append(dict(half_hz=h, detector=k, low_over_mid_db=round(10*np.log10(lo/mid), 2), rail_share=float(np.mean([x[2] for x in v])), noise_rms_hz=round(np.mean([x[3] for x in v])),
                         isolated_clicks=len(c), click_area_median_turns=round(float(np.median(c)), 3), within_5_percent_of_one_turn=round(float(np.mean(np.abs(c-1) < .05)), 2), iqr=[round(float(z), 3) for z in np.quantile(c, [.25, .75])]))
        print(*rows[-1].values(), sep=" | ")
    OUT.write_text(json.dumps(dict(label="SYNTHETIC", seconds_noise=12*N, rows=rows), indent=1)); print(round(time.time()-t), "s")
