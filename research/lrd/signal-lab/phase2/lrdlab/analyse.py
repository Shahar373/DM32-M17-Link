# SPDX-License-Identifier: MIT
"""One recording -> one dictionary of numbers and curves (JSON-able). Observations only; what follows from them is decide.py's business.
Phase is never followed across a gap: every measure that needs it runs inside one contiguous stretch."""
from __future__ import annotations

import base64

import numpy as np
from scipy import signal
from scipy.optimize import minimize_scalar

from . import capture as C, iq as I, phase as H

COUNTS = 1 / C.NOMINAL["hz_per_count"]                       # 5.85; S1's contract: 5.7 to 6.0 counts per Hz, one radio, upstream bench
FS8 = 8000


def b64(a, dt):
    return base64.b64encode(np.ascontiguousarray(a, dt).tobytes()).decode()


def runs(m):
    """Lengths of the stretches where m is True."""
    d = np.diff(np.r_[0, m.astype(np.int8), 0])
    return np.flatnonzero(d == -1) - np.flatnonzero(d == 1)


def psd(parts, fs, res):
    """Welch over several stretches, weighted by length -> f, power per Hz."""
    n, acc, w = int(2 ** np.ceil(np.log2(fs / res))), 0, 0
    f = None
    for x in parts:
        if x.size >= n:
            f, p = signal.welch(x, fs, nperseg=n, return_onesided=not np.iscomplexobj(x), detrend="constant" if not np.iscomplexobj(x) else False)
            acc, w = acc + p * x.size, w + x.size
    if not w:
        x = max(parts, key=len)
        f, p = signal.periodogram(x, fs, return_onesided=not np.iscomplexobj(x))
        acc, w = p, 1
    p = acc / w
    if np.iscomplexobj(parts[0]):
        o = np.argsort(f)
        f, p = f[o], p[o]
    return f, p


def waterfall(x, fs, cuts, cols=512, rows=400):
    """-> levels 0..255 (row = time), with times and frequencies. Rows that would mix both sides of a gap are left empty."""
    cx = np.iscomplexobj(x)
    n = cols if cx else 2 * cols
    hop = max(n // 2, x.size // rows)
    k = max(1, (x.size - n) // hop + 1)
    win, out = np.hanning(n), []
    for i in range(k):
        a = i * hop
        b = min(a + max(hop, n), x.size)
        if any(a < c < b for c in cuts) or b - a < n:
            out.append(np.full(cols, np.nan))
            continue
        s = x[a:b][:(b - a) // n * n].reshape(-1, n)[:32]
        F = np.abs(np.fft.fft(s * win, axis=1)) ** 2
        F = F.mean(0)
        out.append(np.fft.fftshift(F) if cx else F[:cols])
    d = 10 * np.log10(np.array(out) + 1e-20)
    v = d[np.isfinite(d)]
    lo, hi = (np.percentile(v, 5), np.percentile(v, 99.8)) if v.size else (0, 1)
    hi = max(hi, lo + 6)
    z = np.where(np.isfinite(d), 1 + np.clip((d - lo) / (hi - lo), 0, 1) * 254, 0).astype(np.uint8)
    return dict(rows=k, cols=cols, dt=hop / fs, f0=-fs / 2 if cx else 0., df=fs / cols if cx else fs / 2 / cols, lo_db=float(lo), hi_db=float(hi), data=b64(z, np.uint8))


def slow(parts, fs=FS8, least=4.):
    """The part of each stretch that lies under 20 Hz, 40 samples a second: all that highpass() needs, small enough to keep and pool"""
    q = int(fs // 40)
    return [signal.resample_poly(x - x.mean(), 1, q, window=("kaiser", 8.)) for x in parts if x.size >= least * fs]


def highpass(parts, fs=FS8, top=6.):
    """slow() and slowpass() in one"""
    return slowpass(slow(parts, fs), fs / int(fs // 40), top)


def slowpass(parts, r=40., top=6.):
    """Noise that has passed the receiver is flat near zero frequency (clicks see to that), so a high-pass or an active AFC shows as a dip there.
    Whittle likelihood of a first-order corner against none. -> corner Hz, 95 % range, twice the log likelihood ratio, lowest frequency seen"""
    F, P = [], []
    for y in parts:
        y = y - y.mean()
        p = np.abs(np.fft.rfft(y)) ** 2                      # no window: the lowest bin, 1 / length, tells most, and flat noise does not leak
        f = np.fft.rfftfreq(y.size, 1 / r)
        ok = (f > .5 * r / y.size) & (f <= top)
        F.append(f[ok])
        P.append(p[ok] / y.size)
    if not F:
        return None
    f, p = np.concatenate(F), np.concatenate(P)

    def cost(lc):
        g = f ** 2 / (f ** 2 + np.exp(2 * lc)) if lc is not None else np.ones_like(f)
        s = np.mean(p / g)
        return float(np.sum(np.log(s * g) + p / (s * g)))
    lo, hi = np.log(f.min() / 5), np.log(top / 1.5)
    grid = np.linspace(lo, hi, 80)
    c = np.array([cost(v) for v in grid])
    i = int(c.argmin())
    m = minimize_scalar(cost, bounds=(grid[max(0, i - 1)], grid[min(79, i + 1)]), method="bounded")
    best, none = min(float(m.fun), c.min()), cost(None)
    inside = np.exp(grid[c < best + 1.92])
    k = np.geomspace(f.min(), top, 40)
    j = np.digitize(f, k)
    cur = [(float(np.exp(np.log(f[j == a]).mean())), float(10 * np.log10(p[j == a].mean() / np.median(p[f > 2]) * np.log(2)))) for a in range(1, 40) if (j == a).any()]
    return dict(corner_hz=float(np.exp(m.x)), low_hz=float(inside.min()) if inside.size else float(np.exp(m.x)), high_hz=float(inside.max()) if inside.size else float(np.exp(m.x)),
                evidence=float(2 * (none - best)), lowest_seen_hz=float(f.min()), curve=cur)


def settle(f, fs=FS8):
    """Does the mean frequency move like an exponential? (AFC, coupling capacitor, or warm-up: the samples cannot tell which.)"""
    n = int(fs * .5)
    m = np.array([np.median(b) for b in H.blocks(f, n)]) if f.size >= 8 * n else np.zeros(0)
    if m.size < 8:
        return None
    t = (np.arange(m.size) + .5) * .5
    best = None
    for tau in np.geomspace(.5, 4 * t[-1], 60):
        A = np.c_[np.ones_like(t), np.exp(-t / tau)]
        c, *_ = np.linalg.lstsq(A, m, rcond=None)
        e = float(((m - A @ c) ** 2).mean())
        if best is None or e < best[0]:
            best = (e, tau, c)
    e, tau, c = best
    return dict(times=t.tolist(), mean_hz=m.tolist(), change_hz=float(c[1]), time_constant_s=float(tau), corner_hz=float(1 / (2 * np.pi * tau)), left_over_hz=float(np.sqrt(e)), spread_hz=float(m.std()))


def clicks(f, fs=FS8, over=3000.):
    """Peaks beyond any wanted frequency: length at half height, and area in turns (the sum of the samples over 1.1 ms about the peak). In noise neighbours overlap."""
    p, q = signal.find_peaks(np.abs(f), height=over, distance=4)
    if not p.size:
        return dict(per_second=0., count=0)
    w = signal.peak_widths(np.abs(f), p, .5)[0] / fs * 1e3
    c = np.r_[0, np.cumsum(f - np.median(f))]
    a = p[(p > 5) & (p < f.size - 6)]
    area = (c[a + 5] - c[a - 4]) / fs
    h = np.histogram(area, 60, (-1.8, 1.8))
    d = np.histogram(w, 40, (0, 1.2))
    return dict(per_second=float(p.size / f.size * fs), count=int(p.size), width_ms_median=float(np.median(w)), area_median_turns=float(np.median(np.abs(area))) if area.size else None,
                positive_share=float((f[p] > 0).mean()), area_hist=[h[1][:-1].tolist(), h[0].tolist()], width_hist=[d[1][:-1].tolist(), d[0].tolist()])


def codes(x):
    """The samples as numbers: range, unused codes, codes that pile up at the ends."""
    v, n = np.unique(x, return_counts=True)
    lo, hi = int(v[0]), int(v[-1])
    step = int(np.gcd.reduce(np.diff(v))) if v.size > 1 else 0
    rail = []
    for side, c, k in (("low", lo, n[0]), ("high", hi, n[-1])):
        near = n[(np.abs(v - c) > 0) & (np.abs(v - c) <= 200 * max(step, 1))]
        ex = float(near.sum()) / 200 if near.size else 0.
        r = runs(x == c)
        rail.append(dict(side=side, code=c, count=int(k), expected_like_neighbours=ex, longest_run=int(r.max()), piles_up=bool(k >= 8 and k > 20 * max(ex, .05))))
    return dict(min=lo, max=hi, step=step, distinct=int(v.size), rails=rail, at_int16_limit=int(np.sum((x == 32767) | (x == -32768))), zero_run=int(max(runs(x == 0), default=0)), same_run=int(max(runs(np.r_[False, np.diff(x.astype(int)) == 0]), default=0) + 1))


def dm32(c: C.Capture, counts=None):
    """A discriminator capture -> results. Wrong captures are described as far as they can be read, and marked."""
    g = c.meta.get("gain_calibration") if isinstance(c.meta.get("gain_calibration"), dict) else {}
    given = c.counts
    counts = counts or given or COUNTS
    out = dict(kind="dm32", path=c.path, label=c.label, meta=c.meta, issues=[vars(i) for i in c.issues], valid=c.ok, counts_per_hz=counts, counts_from=f"file ({g.get('status')})" if given else "nominal, assumed", counts_uncertainty_percent=g.get("uncertainty_percent") if given else 10, polarity=g.get("polarity"), id=c.meta.get("capture_id"))
    x, fs = c.x, c.rate or FS8
    if x.size < 100:
        out["valid"] = False
        return out
    seg = c.segments(64)
    out.update(samples=int(x.size), seconds=x.size / fs, rate=fs, stretches=[(a / fs, b / fs) for a, b in seg], gaps=[(a / fs, k, why) for a, k, why in c.gaps], wave=b64(x[:int(240 * fs)], "<i2"), codes=codes(x))
    v = x.astype(float)
    s = np.array([v[a:b][i:i + int(fs)].std() for a, b in seg for i in range(0, b - a - int(fs) + 1, int(fs))])
    k, lo = np.histogram(x, 201)
    m, sd = float(v.mean()), float(v.std())
    out["stats"] = dict(mean=m, mean_hz=m / counts, rms=sd, rms_hz=sd / abs(counts), median=float(np.median(v)), kurtosis=float(((v - m) ** 4).mean() / (sd ** 4 + 1e-30)), skew=float(((v - m) ** 3).mean() / (sd ** 3 + 1e-30)),
                        rms_by_second_db=(20 * np.log10(s / abs(counts) + 1e-9)).tolist(), rms_sd_db=float((20 * np.log10(s + 1e-9)).std()) if s.size else None,
                        rms_trend_db=float(np.polyfit(np.arange(s.size), 20 * np.log10(s + 1e-9), 1)[0] * (s.size - 1)) if s.size > 3 else None)
    d = 1 if counts > 0 else -1
    out["hist"] = [((lo[:-1] + lo[1:]) / 2 / counts)[::d].tolist(), k[::d].tolist()]
    parts = [v[a:b] / counts for a, b in seg]
    f, p = psd(parts, fs, 4.)
    out["psd"] = [f.tolist(), (10 * np.log10(p + 1e-12)).tolist()]
    if fs == FS8:
        sm = np.convolve(np.pad(10 * np.log10(p + 1e-12), 12, "edge"), np.ones(25) / 25, "valid")
        ref = float(np.median(sm[(f > 800) & (f < 1200)]))
        fall = np.flatnonzero((f > 1200) & (sm < ref - 3))
        out["band"] = dict(level_1k_db=ref, falls_3db_hz=float(f[fall[0]]) if fall.size else None, tilt_100_1000_db=float(np.median(sm[(f > 60) & (f < 140)]) - ref), at_3k_db=float(np.interp(3000, f, sm) - ref))
    out["waterfall"] = waterfall(v / counts, fs, [g[0] for g in c.gaps])
    s = slow(parts, fs) if fs == FS8 else []                                    # another rate is no DM32 as we know it: response and notch are not read
    out["slow"] = [b64(v, "<f4") for v in s]
    out["highpass"] = slowpass(s)
    a, b = c.longest()
    out["longest"] = (a / fs, b / fs)
    if fs == FS8 and b - a >= 2 * fs:
        fz = H.hertz(x[a:b], counts)
        out["clicks"] = clicks(fz)
        out["settle"] = settle(fz)
        r = H.carrier(fz[:int(120 * fs)])
        if r["found"]:
            z, at = H.steps(fz * r["scale"])
            r["steps"] = dict(count=int(z.size), median=float(np.median(np.abs(z))) if z.size else None, hist=[np.linspace(-1.8, 1.8, 61)[:-1].tolist(), np.histogram(z, 60, (-1.8, 1.8))[0].tolist()])
            r["linear_vs_rebuilt"] = _estimates(fz * r["scale"])
        out["carrier"] = r
        ph = H.turn(fz[:int(30 * fs)])
        d = max(1, ph.size // 6000)
        out["phase"] = dict(t0=a / fs, dt=d / fs, turns=[round(float(q), 3) for q in ph[::d]])
        out["burst"] = _burst(x[a:b][:int(90 * fs)], counts, g.get("polarity") is None)
    return out


def strong(r):
    """A carrier over the FM threshold quiets the slow part of the noise: neither notch nor audio response can be read off it then"""
    c = [q["cn0_dbhz"] for q in (r.get("carrier"), (r.get("pair") or {}).get("phase")) if q and q.get("found")]
    return bool(c) and max(c) > 41.


def pool(rs):
    """The notch fit over several recordings of one set-up together: many short captures see a corner that none of them sees alone. -> [(ids, highpass dict)]"""
    sets = {}
    for r in rs:
        if r.get("valid") and r.get("slow") and r["rate"] == FS8 and not strong(r):
            m = r["meta"]
            k = (r["label"], m.get("device_type"), m.get("device_revision"), m.get("firmware_commit"), str(m.get("afc_state")), str(m.get("channel_filter")))
            sets.setdefault(k, []).append(r)
    out = []
    for v in sets.values():
        if len(v) > 1:
            h = slowpass([np.frombuffer(base64.b64decode(s), "<f4").astype(float) for r in v for s in r["slow"]])
            out.append(dict(of=[r["id"] for r in v], label=v[0]["label"], seconds=float(sum(r["seconds"] for r in v)), highpass=h))
    return out


def _estimates(f, times=(.015, .03, .06, .12)):
    """Spread of a tone's frequency measured over blocks: mean of the samples against the strongest line of the rebuilt signal. Outliers are part of it."""
    u, o = np.exp(2j * np.pi * H.turn(f)), []
    g = f - f.mean()
    f0 = H.follow(u)[0]
    for T in times:
        n = int(T * FS8)
        c = H.blocks(f0, n).mean(1)
        a = H.blocks(g, n).mean(1) - c
        _, b, _ = H.line(u, T, FS8, 400., 8)
        o.append((T, float(np.sqrt(np.mean(a ** 2))), float(np.sqrt(np.mean((b - c) ** 2)))))
    return o


def _burst(x, counts, both=False):
    """Is there an LRD-M burst of the laboratory's test pair (number 1) in it? Phase 1's blind receiver, unchanged. both: the sign of the samples is not known, try both"""
    from lrd import exchange as E, modem as X, radio as R
    if x.size < 20 * FS8:
        return None
    best = dict(found=False)
    for ms, s in ((ms, s) for s in ((1, -1) if both else (1,)) for ms in (30, 60)):
        m = [p.mode for p in E.radio_plans(ms).values()]
        for e in X.listen(R.remod(x.astype(float), R.Dm32(counts=s * counts)), m, [1], bits8=True):
            if e["info"] is not None or (e["margin"] > 12 and not best.get("found", True)):
                r = dict(found=True, inverted=s < 0, tone_ms=ms, bits=e["mode"].k, start_s=float(e["t0"]), carrier_hz=float(e["f0"]), front_score=float(e["score"]), tag_margin=float(e["margin"]), decoded=e["info"] is not None)
                if r["decoded"]:
                    return r
                best = r
    return best


def sdr(q: I.Iq, offset_hz=0., half_hz=6000.):
    """An IQ recording and one channel in it -> results."""
    out = dict(kind="iq", path=q.path, label=q.label, format=q.kind, meta={k: v for k, v in q.meta.items() if isinstance(v, (str, int, float, bool, list, dict))}, settings=q.settings, issues=[vars(i) for i in q.issues], valid=q.ok,
               samples=int(q.z.size), seconds=q.z.size / q.rate, rate=q.rate, center_hz=q.center, offset_hz=offset_hz, clipped=q.clipped, gaps=[(a / q.rate, k) for a, k in q.gaps], file_seconds=q.total / q.rate)
    if q.z.size < 1000:
        out["valid"] = False
        return out
    v = q.z
    out["stats"] = dict(rms_dbfs=float(10 * np.log10(np.mean(np.abs(v) ** 2) + 1e-30)), peak_dbfs=float(20 * np.log10(np.abs(v).max() + 1e-30)), dc_dbfs=float(20 * np.log10(abs(v.mean()) + 1e-30)),
                        i_rms=float(v.real.std()), q_rms=float(v.imag.std()), iq_correlation=float(np.corrcoef(v.real[:1000000], v.imag[:1000000])[0, 1]))
    f, p = psd([v[a:b][:8_000_000] for a, b in q.segments(64)], q.rate, max(4., q.rate / 4096))
    out["psd"] = [f.tolist(), (10 * np.log10(p + 1e-20)).tolist()]
    out["waterfall"] = waterfall(v, q.rate, [a for a, _ in q.gaps])
    s = q.segments(int(8 * q.rate))
    if s:
        a, b = max(s, key=lambda w: w[1] - w[0])
        try:
            z = I.channel(q, offset_hz, a=a, b=min(b, a + int(120 * q.rate)))
        except ValueError as e:
            out["issues"].append(dict(level="error", code="offset", text=str(e)))
            out["valid"] = False
            return out
        out["carrier"] = source(z)
    return out


def source(z24):
    """A channel at 24 kHz: is there a steady tone, how strong, how steady? This judges the test signal and the SDR, not the DM32."""
    z = signal.resample_poly(z24, 1, 3)
    f0, spread, agree = H.follow(z)
    r = H.line(z, .25)[0]
    if agree < .5 or r < 14 or not np.isfinite(spread):
        return dict(found=False, why="no steady tone", agree=agree)
    g, d = H.growth(z, f0=f0)
    t = np.arange(f0.size) / FS8
    return dict(found=True, growth=g, deficit_db=d, cn0_dbhz=float(g[0][1] - 10 * np.log10(g[0][0])), offset_hz=float(f0.mean()), drift_hz_s=float(np.polyfit(t[::800], f0[::800], 1)[0]), wander_hz=spread, agree=agree)
