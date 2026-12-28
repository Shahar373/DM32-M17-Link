"""The analysis for the decisive measurement: raw 8 kHz discriminator samples of a steady unmodulated carrier -> width of the rebuilt line, Hz.
Works in 1 s blocks, so an oscillator that drifts slowly does no harm. usage: linetest.py capture.raw [counts_per_hz] | linetest.py --simulate -> results/linetest.json
A sound detector: under about 0.3 Hz at 35-40 dB-Hz. The sending carrier's own phase noise is inside the number: measure it with an SDR beside it."""
import json, pathlib, sys
import numpy as np
import pathsim as P
def width(y, block=1., lags=(.01, .08)):
    """y: 8 kHz samples in Hz -> (line at 10 ms, at 80 ms, width in Hz, wander of the block frequencies in Hz)."""
    y = P.flatten(np.asarray(y, float)-np.median(y)); n = int(block*P.FT); a = []; f = []
    for i in range(y.size//n):
        w = P.rebuild(y[i*n:(i+1)*n]); c = [np.vdot(w[:-int(l*P.FT)], w[int(l*P.FT):])/w.size/(1-l/block) for l in lags]
        a.append(c); f.append(np.angle(c[0])/P.TWO/lags[0])
    a = np.sqrt(np.maximum(np.mean(np.abs(a)**2, 0)-1/n, 1e-9)); return [float(a[0]), float(a[1]), float(np.log(a[0]/a[1])/np.pi/(lags[1]-lags[0])), float(np.ptp(f))]
if __name__ == "__main__":
    if sys.argv[1] != "--simulate":
        k = float(sys.argv[2]) if len(sys.argv) > 2 else 5.8; print(dict(zip(("line_10ms", "line_80ms", "width_hz", "wander_hz"), width(np.fromfile(sys.argv[1], "<i2")/k)))); raise SystemExit
    rows = []
    for c in (30., 35., 40.):
        for drift in (0., 3.):
            r = np.random.default_rng([7_700_000, int(c), int(drift)]); FB = P.FB; n = 12*FB; t = np.arange(n)/FB
            x = np.exp(1j*P.TWO*(150*t+drift*t*t/2)); s = np.sqrt(FB/10**(c/10)/2); x = x+s*(r.standard_normal(n)+1j*r.standard_normal(n))
            z = P.signal.oaconvolve(x, P.signal.firwin(161, 4150, window=("kaiser", 7), fs=FB), "same")
            for name, (k, m, p) in {"sound": ("wrap", 1, 0), "saturates +-100 kHz": ("sat", 16, 1e5), "sine S-curve, 384 kHz": ("sin", 16, 0), "XOR, 96 kHz": ("tri", 4, 0)}.items():
                w = width(np.round(np.clip(P.audio(P.det(z, k, m, p), m)*5.8, -32768, 32767))/5.8); rows.append(dict(detector=name, cn0_dbhz=c, drift_hz_per_s=drift, line_10ms=round(w[0], 3), line_80ms=round(w[1], 3), width_hz=round(w[2], 2))); print(*rows[-1].values(), sep=" | ")
    pathlib.Path(__file__).resolve().parent.parent.joinpath("results/linetest.json").write_text(json.dumps(dict(label="SYNTHETIC, 12 s captures, 16-bit samples", rows=rows), indent=1))
