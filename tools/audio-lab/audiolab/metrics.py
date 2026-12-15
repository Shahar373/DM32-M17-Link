# SPDX-License-Identifier: MIT
"""Objective measurements (Phase 22A.5).

Signal descriptors (per track) and comparisons (processed vs original). None of these is a listening test and none is
a MOS. See docs/phase22a/QUALITY_METRICS.md for what each one can and cannot say about a low-bit-rate parametric
codec such as Codec 2. STOI is implemented here from the published algorithm (Taal et al., 2011) in NumPy; it was
checked against its defining properties (identity = 1, monotone in added noise), not against a reference
implementation, so treat small differences as indicative only.
"""
from __future__ import annotations

import base64

import numpy as np

from .resample import resample

EPS = 1e-12
CLIP_LEVEL = 0.999          # within 0.01 dB of full scale (int16 32735 and above)
BANDS = [(0, 300), (300, 1000), (1000, 2000), (2000, 3400), (3400, 4000)]


def db(x: float) -> float:
    return float(20 * np.log10(max(float(x), EPS)))


def frame_rms(x: np.ndarray, n: int = 160) -> np.ndarray:
    m = x.size // n
    if m == 0:
        return np.zeros(0)
    return np.sqrt(np.mean(x[: m * n].reshape(m, n) ** 2, axis=1))


def describe(x: np.ndarray, fs: int) -> dict:
    """Level, clipping, noise and spectrum of one signal."""
    x = np.asarray(x, dtype=np.float64)
    n = x.size
    out: dict = {"duration_s": n / fs if fs else 0.0, "samples": int(n), "rate": int(fs)}
    if n == 0:
        out.update({"empty": True, "rms_dbfs": None, "peak_dbfs": None, "clipping_pct": 0.0, "silent": True})
        return out
    peak = float(np.max(np.abs(x)))
    clip = np.abs(x) >= CLIP_LEVEL
    runs = 0
    if clip.any():
        d = np.diff(np.concatenate([[0], clip.astype(np.int8), [0]]))
        starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
        runs = int(np.sum((ends - starts) >= 3))
    fr = frame_rms(x, max(1, fs // 50))                      # 20 ms frames
    fdb = 20 * np.log10(fr + EPS)
    audible = fdb[fdb > -90]
    speech = float(np.percentile(audible, 95)) if audible.size else -240.0
    floor = float(np.percentile(audible, 10)) if audible.size else -240.0
    spec = np.abs(np.fft.rfft(x * np.hanning(n))) ** 2 if n <= 1 << 20 else None
    bands = {}
    if spec is not None:
        f = np.fft.rfftfreq(n, 1 / fs)
        tot = float(np.sum(spec)) + EPS
        for lo, hi in BANDS:
            bands[f"{lo}-{hi}"] = round(100 * float(np.sum(spec[(f >= lo) & (f < hi)])) / tot, 2)
        centroid = float(np.sum(f * spec) / tot)
    else:
        centroid = None
    out.update({
        "empty": False,
        "rms_dbfs": round(db(np.sqrt(np.mean(x ** 2))), 2),
        "active_rms_dbfs": round(db(np.sqrt(np.mean(fr[fdb > floor + 6] ** 2))) if np.any(fdb > floor + 6)
                                 else db(np.sqrt(np.mean(x ** 2))), 2),
        "peak_dbfs": round(db(peak), 2),
        "crest_db": round(db(peak) - db(np.sqrt(np.mean(x ** 2))), 2) if peak > 0 else 0.0,
        "dc_offset": round(float(np.mean(x)), 6),
        "clipping_pct": round(100 * float(np.mean(clip)), 4),
        "clipped_samples": int(np.sum(clip)),
        "clip_runs": runs,
        "speech_level_dbfs": round(speech, 2),
        "noise_floor_dbfs": round(floor, 2),
        "snr_estimate_db": round(speech - floor, 2) if audible.size else 0.0,
        "dynamic_range_db": round(float(np.percentile(audible, 99) - np.percentile(audible, 5)), 2)
        if audible.size else 0.0,
        "silence_pct": round(100 * float(np.mean(fdb < -60)), 2) if fdb.size else 100.0,
        "silent": bool(peak < 10 ** (-80 / 20)),
        "band_energy_pct": bands,
        "spectral_centroid_hz": round(centroid, 1) if centroid is not None else None,
    })
    return out


# ------------------------------------------------------------------------------------------------ comparisons
def si_sdr(ref: np.ndarray, est: np.ndarray) -> float | None:
    n = min(ref.size, est.size)
    r, e = ref[:n] - np.mean(ref[:n]), est[:n] - np.mean(est[:n])
    if np.dot(r, r) < EPS:
        return None
    a = np.dot(e, r) / np.dot(r, r)
    s = a * r
    noise = e - s
    return float(10 * np.log10((np.dot(s, s) + EPS) / (np.dot(noise, noise) + EPS)))


def log_spectral_distance(ref: np.ndarray, est: np.ndarray, fs: int = 8000, lo: float = 300, hi: float = 3400) -> float | None:
    """Mean RMS difference of 256-point log power spectra over active frames (dB)."""
    n = min(ref.size, est.size)
    N, H = 256, 128
    if n < N:
        return None
    w = np.hanning(N)
    idx = np.arange(0, n - N + 1, H)
    fr = np.stack([ref[i:i + N] * w for i in idx])
    fe = np.stack([est[i:i + N] * w for i in idx])
    f = np.fft.rfftfreq(N, 1 / fs)
    band = (f >= lo) & (f <= hi)
    pr = np.abs(np.fft.rfft(fr, axis=1))[:, band] ** 2
    pe = np.abs(np.fft.rfft(fe, axis=1))[:, band] ** 2
    er = 10 * np.log10(np.sum(pr, axis=1) + EPS)
    act = er > er.max() - 40
    if er.max() < -100 or not act.any():
        return None
    d = 10 * np.log10(pr[act] + 1e-10) - 10 * np.log10(pe[act] + 1e-10)
    return float(np.mean(np.sqrt(np.mean(d ** 2, axis=1))))


def envelope_correlation(ref: np.ndarray, est: np.ndarray, fs: int = 8000) -> float | None:
    n = min(ref.size, est.size)
    a, b = frame_rms(ref[:n], fs // 100), frame_rms(est[:n], fs // 100)
    if a.size < 3 or np.std(a) < EPS or np.std(b) < EPS:
        return None
    return float(np.corrcoef(a, b)[0, 1])


# ---- STOI (Taal, Hendriks, Heusdens, Jensen 2011), implemented from the paper's definition ----
_FS_STOI, _N_FRAME, _NFFT, _NUMBAND, _MINFREQ, _N, _BETA, _DYN = 10000, 256, 512, 15, 150, 30, -15.0, 40.0


def _thirdoct():
    f = np.linspace(0, _FS_STOI, _NFFT + 1)[: _NFFT // 2 + 1]
    k = np.arange(_NUMBAND)
    cf = 2 ** (k / 3) * _MINFREQ
    fl = np.sqrt(2 ** (k / 3) * _MINFREQ * 2 ** ((k - 1) / 3) * _MINFREQ)
    fr = np.sqrt(2 ** (k / 3) * _MINFREQ * 2 ** ((k + 1) / 3) * _MINFREQ)
    obm = np.zeros((_NUMBAND, f.size))
    for i in range(_NUMBAND):
        lo = int(np.argmin((f - fl[i]) ** 2))
        hi = int(np.argmin((f - fr[i]) ** 2))
        obm[i, lo:hi] = 1
    return obm, cf


def _frames(x, w, hop):
    idx = range(0, x.size - _N_FRAME + 1, hop)
    return np.array([w * x[i:i + _N_FRAME] for i in idx]) if x.size >= _N_FRAME else np.zeros((0, _N_FRAME))


def _remove_silent(x, y):
    w = np.hanning(_N_FRAME + 2)[1:-1]
    hop = _N_FRAME // 2
    xf, yf = _frames(x, w, hop), _frames(y, w, hop)
    if xf.shape[0] == 0:
        return x[:0], y[:0]
    e = 20 * np.log10(np.linalg.norm(xf, axis=1) + EPS)
    keep = (np.max(e) - _DYN - e) < 0
    xf, yf = xf[keep], yf[keep]
    n = (xf.shape[0] - 1) * hop + _N_FRAME
    xs, ys = np.zeros(max(n, 0)), np.zeros(max(n, 0))
    for i in range(xf.shape[0]):
        xs[i * hop:i * hop + _N_FRAME] += xf[i]
        ys[i * hop:i * hop + _N_FRAME] += yf[i]
    return xs, ys


def stoi(ref: np.ndarray, est: np.ndarray, fs: int = 8000) -> float | None:
    """Short-Time Objective Intelligibility, 0..1 (higher is better). None if the reference has too little speech."""
    n = min(ref.size, est.size)
    if n == 0:
        return None
    x = resample(ref[:n], fs, _FS_STOI) if fs != _FS_STOI else ref[:n].astype(np.float64)
    y = resample(est[:n], fs, _FS_STOI) if fs != _FS_STOI else est[:n].astype(np.float64)
    if np.max(np.abs(x)) < 1e-6:
        return None
    x, y = _remove_silent(x, y)
    w = np.hanning(_N_FRAME + 2)[1:-1]
    X = np.fft.rfft(_frames(x, w, _N_FRAME // 2), n=_NFFT, axis=1).T
    Y = np.fft.rfft(_frames(y, w, _N_FRAME // 2), n=_NFFT, axis=1).T
    if X.shape[1] < _N:
        return None
    obm, _ = _thirdoct()
    xt = np.sqrt(obm @ (np.abs(X) ** 2))
    yt = np.sqrt(obm @ (np.abs(Y) ** 2))
    c = 10 ** (-_BETA / 20)
    ds = []
    for m in range(_N, xt.shape[1] + 1):
        xs, ys = xt[:, m - _N:m], yt[:, m - _N:m]
        alpha = np.linalg.norm(xs, axis=1, keepdims=True) / (np.linalg.norm(ys, axis=1, keepdims=True) + EPS)
        yp = np.minimum(alpha * ys, xs * (1 + c))
        xs = xs - xs.mean(axis=1, keepdims=True)
        yp = yp - yp.mean(axis=1, keepdims=True)
        num = np.sum(xs * yp, axis=1)
        den = np.linalg.norm(xs, axis=1) * np.linalg.norm(yp, axis=1) + EPS
        ds.append(num / den)
    return float(np.mean(ds))


def compare(ref: np.ndarray, est: np.ndarray, fs: int) -> dict:
    """Comparison of an (aligned) processed signal against the original. All are objective proxies."""
    return {
        "stoi": _r(stoi(ref, est, fs), 4),
        "si_sdr_db": _r(si_sdr(ref, est), 2),
        "lsd_db": _r(log_spectral_distance(ref, est, fs), 2),
        "envelope_corr": _r(envelope_correlation(ref, est, fs), 4),
        "level_change_db": round(db(np.sqrt(np.mean(est ** 2))) - db(np.sqrt(np.mean(ref ** 2))), 2)
        if ref.size and np.any(ref) else None,
    }


def _r(v, k):
    return None if v is None else round(v, k)


# ------------------------------------------------------------------------------------------------ UI data
def waveform_summary(x: np.ndarray, buckets: int = 1200) -> dict:
    n = x.size
    if n == 0:
        return {"min": [], "max": [], "rms": []}
    b = max(1, min(buckets, n))
    edges = np.linspace(0, n, b + 1).astype(int)
    mn, mx, rm = [], [], []
    for a, e in zip(edges[:-1], edges[1:]):
        seg = x[a:max(e, a + 1)]
        mn.append(round(float(seg.min()), 4))
        mx.append(round(float(seg.max()), 4))
        rm.append(round(float(np.sqrt(np.mean(seg ** 2))), 4))
    return {"min": mn, "max": mx, "rms": rm}


def spectrogram(x: np.ndarray, fs: int, max_frames: int = 1400, nfft: int = 256, floor_db: float = -100) -> dict:
    """Magnitude spectrogram, dBFS quantised to uint8 (0 = floor_db, 255 = 0 dBFS), base64 for the browser."""
    hop = max(32, int(np.ceil(max(1, x.size - nfft) / max_frames)))
    if x.size < nfft:
        x = np.concatenate([x, np.zeros(nfft - x.size)])
    w = np.hanning(nfft)
    idx = np.arange(0, x.size - nfft + 1, hop)
    fr = np.stack([x[i:i + nfft] * w for i in idx])
    mag = np.abs(np.fft.rfft(fr, axis=1)) / (np.sum(w) / 2)
    d = 20 * np.log10(mag + EPS)
    q = np.clip((d - floor_db) / -floor_db * 255, 0, 255).astype(np.uint8)
    return {"frames": int(q.shape[0]), "bins": int(q.shape[1]), "hop": hop, "rate": fs, "floor_db": floor_db,
            "data": base64.b64encode(q.tobytes()).decode()}
