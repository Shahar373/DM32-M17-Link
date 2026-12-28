# SPDX-License-Identifier: MIT
"""SIMULATION. How well do the known tones that open an LRD burst tell the receiver's own gain and high-pass corner, with nothing measured in a laboratory?

The receiver tries many values of the unknown, rebuilds the phase with each, and keeps the one with which the known tones add up best. The carrier offset is searched too; the
place in time is taken as known (the finder gives it to about a millisecond). The sender's deviation is either known, or free within +-10 %, because it is another radio's.

  LRD_S2=<checkout of research/lrd-signal-lab> python blind_cal.py [runs]     -> ../results/phase3_blind_cal.json"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np
from scipy import signal

HERE = Path(__file__).resolve().parent
LAB = Path(os.environ.get("LRD_S2", ".")) / "research/lrd/signal-lab"
sys.path[:0] = [str(LAB / "src"), str(LAB / "phase2")]

TONE, FS8, DEV = 160, 8000, 300.
GAINS = np.round(np.arange(.84, 1.1601, .01), 4)
DEVS = np.round(np.arange(.90, 1.1001, .02), 4)
CORNERS = np.array([0., .02, .05, .1, .2, .3, .5, .7, 1., 1.5, 2., 3., 5.])
OFFS = np.arange(-24., 24.1, 2.)                        # Hz around the finder's carrier, which is good to about 10


def tones(r, n):
    """The front's word over and over; for n > 96 the rest stands for a decoded message, whose tones are all known afterwards"""
    from lrd import modem as X
    t = np.tile(X.word(96), 12)[:96]
    return np.r_[t, r.integers(0, 4, max(0, n - 96))][:n]


def received(t, cn0, r, hp, limit):
    from lrd import radio as R
    from lrdlab import path as H
    z = R.chip_tx(np.repeat(t * 2. - 3, 96), DEV)
    cfo = float(r.uniform(-800, 800))
    lead = 1.0                                          # a high-pass has seen noise before the burst comes
    z = R.Channel(cn0, cfo=cfo, drift=float(r.uniform(-1, 1))).apply(z, r, lead, .1)
    x = H.receive(z, H.Hw(up=8 if limit else 1, limit_hz=limit, hp_hz=hp), r)
    return x, cfo, int(lead * FS8)


def score(x, at, t, cfo, gain, hp, devs):
    """Sum of the known tones' energies, best over the carrier, for each deviation. gain: what the samples are multiplied with"""
    from lrd import radio as R
    u = R.remod(x, scale=gain, undo_hp=hp)[at:at + t.size * TONE]
    n = np.arange(TONE) / FS8
    seg = u.reshape(t.size, TONE)
    out = []
    for d in devs:
        f = (2. * t - 3) * DEV / 3 * d
        m = seg * np.exp(-2j * np.pi * (cfo + f)[:, None] * n)
        e = np.abs(m @ np.exp(-2j * np.pi * np.outer(n, OFFS))) ** 2 / TONE
        out.append(np.log(np.i0(np.minimum(2 * np.sqrt(e * 3.), 600))).sum(0).max())           # near the threshold's best weighing of a tone of unknown phase
    return np.array(out)


def peak(v, y):
    i = int(np.argmax(y))
    if 0 < i < len(v) - 1:
        a, b, c = y[i - 1], y[i], y[i + 1]
        q = a - 2 * b + c
        return float(v[i] + (.5 * (a - c) / q if q < 0 else 0) * (v[1] - v[0]))
    return float(v[i])


def one(a):
    what, cn0, n, true, limit, seed = a
    r = np.random.default_rng([seed, int(cn0 * 10), n, int(true * 1000) + 7])
    t = tones(r, n)
    if what == "gain":                                  # the samples are `true` too large
        x, cfo, at = received(t, cn0, r, 0., limit)
        s = np.stack([score(x * true, at, t, cfo, g, 0., DEVS) for g in GAINS])
        mid = int(np.argmin(np.abs(DEVS - 1)))
        return peak(GAINS, s[:, mid]) * true - 1, peak(GAINS, s.max(1)) * true - 1
    x, cfo, at = received(t, cn0, r, true, limit)
    s = np.array([score(x, at, t, cfo, 1., h, [1.])[0] for h in CORNERS])
    return float(CORNERS[int(np.argmax(s))]), float(s.max() - s[0])


def both(a):
    """Gain and corner unknown together, and the true corner lies between two that are tried"""
    cn0, gain, hp, seed = a
    r = np.random.default_rng([seed, int(cn0 * 10), 99])
    t = tones(r, 96)
    x, cfo, at = received(t, cn0, r, hp, 0.)
    g = np.arange(.94, 1.061, .01)
    s = np.array([[score(x * gain, at, t, cfo, v, h, [1.])[0] for h in CORNERS] for v in g])
    i, j = np.unravel_index(int(np.argmax(s)), s.shape)
    return float(g[i] * gain - 1), float(CORNERS[j])


def noise_corner(a):
    """The corner from plain channel noise: least squares of the spectrum against f^2 / (f^2 + c^2), Whittle's likelihood"""
    seconds, true, seed = a
    from lrdlab import path as H
    r = np.random.default_rng([seed, int(seconds), int(true * 1000)])
    x = np.concatenate([H.receive(H.noise(min(60, seconds) + 2, r), H.Hw(up=1), r).astype(float) for _ in range(max(1, int(seconds // 60)))])
    b, q = signal.butter(1, true, "high", fs=FS8)
    x = signal.lfilter(b, q, x)[2 * FS8:]
    p = np.abs(np.fft.rfft((x - x.mean()) * np.hanning(x.size))) ** 2                       # without the taper the ends fill the notch and the corner comes out low
    f = np.arange(p.size) * FS8 / x.size
    k = (f > 1.5 / seconds) & (f < 50)
    p, f = p[k], f[k]
    c = np.geomspace(.005, 15, 400)
    like = []
    for v in c:
        m = f * f / (f * f + v * v)
        level = (p / m).mean()
        like.append(-(np.log(m * level) + p / (m * level)).sum())
    return float(c[int(np.argmax(like))])


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 48
    parts = sys.argv[2:] or ["gain", "corner", "noise"]
    p = HERE.parent / "results/phase3_blind_cal.json"
    out = json.loads(p.read_text()) if len(parts) < 3 else {"label": "SIMULATION", "runs": n, "source": "lrd-signal-lab a5f44880 (channel, discriminator, tones)", "gain": [], "corner": [], "noise_corner": []}
    with ProcessPoolExecutor(4) as ex:
        for limit in (0., 100e3) if "gain" in parts else ():
            for cn0 in (22., 25., 30., 40.):
                for nt in (96, 1000):
                    if nt == 1000 and cn0 > 25:
                        continue
                    m = n if nt == 96 else n // 3
                    v = np.array(list(ex.map(one, [("gain", cn0, nt, 1 + .03 * (s % 5 - 2), limit, s) for s in range(m)])))
                    row = dict(cn0_dbhz=cn0, tones=nt, limit_hz=limit, runs=m)
                    for j, k in enumerate(("deviation_known", "deviation_free")):
                        e = v[:, j]
                        row[k] = dict(bias_pct=round(100 * float(np.median(e)), 2), p90_abs_pct=round(100 * float(np.quantile(np.abs(e), .9)), 2), within_2pct=round(float((np.abs(e) < .02).mean()), 2), within_5pct=round(float((np.abs(e) < .05).mean()), 2))
                    out["gain"].append(row)
                    print(row, flush=True)
        for cn0 in (25., 30., 40.) if "corner" in parts else ():
            for hp in (0., .1, .3, 1., 3.):
                v = list(ex.map(one, [("hp", cn0, 96, hp, 0., s) for s in range(n)]))
                got = np.array([a for a, _ in v])
                row = dict(cn0_dbhz=cn0, corner_hz=hp, chosen={f"{c:g}": int((got == c).sum()) for c in CORNERS if (got == c).any()}, within_factor_1_5=round(float(((got >= hp / 1.5) & (got <= hp * 1.5)).mean()), 2))
                out["corner"].append(row)
                print(row, flush=True)
        if "both" in parts or len(parts) == 3:
            out["both"] = []
            for cn0 in (22., 30.):
                for hp in (0., .14, .85):
                    v = list(ex.map(both, [(cn0, 1 + .03 * (s % 3 - 1), hp, s) for s in range(24)]))
                    e, got = np.array([q[0] for q in v]), [q[1] for q in v]
                    row = dict(cn0_dbhz=cn0, corner_hz=hp, gain_p90_abs_pct=round(100 * float(np.quantile(np.abs(e), .9)), 2), corner_chosen={f"{c:g}": got.count(c) for c in sorted(set(got))})
                    out["both"].append(row)
                    print(row, flush=True)
        if "noise" in parts:
            out["noise_corner"] = []
        for sec in (5, 60, 300) if "noise" in parts else ():
            for hp in (.03, .1, .3, 1.):
                e = np.array(list(ex.map(noise_corner, [(sec, hp, s) for s in range(12 if sec == 300 else 24)]))) / hp - 1
                row = dict(seconds=sec, corner_hz=hp, median_error_pct=round(100 * float(np.median(e)), 1), p90_abs_error_pct=round(100 * float(np.quantile(np.abs(e), .9)), 1))
                out["noise_corner"].append(row)
                print(row, flush=True)
    p.write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
