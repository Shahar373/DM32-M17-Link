# SPDX-License-Identifier: MIT
"""Optional pre-codec processing candidates (Phase 22A.6). Lab only: nothing here is in any firmware.

Each stage is causal unless marked otherwise, works at 8 kHz on float samples, and declares what a C port on the
radio would cost: state bytes, algorithmic latency, and a rough operation count per sample. Measured Python time is
reported by the lab and only ranks the stages; it is not a radio figure.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

FS = 8000


def _biquad(x: np.ndarray, b, a) -> np.ndarray:
    b0, b1, b2 = (v / a[0] for v in b)
    a1, a2 = a[1] / a[0], a[2] / a[0]
    y = np.empty_like(x)
    x1 = x2 = y1 = y2 = 0.0
    for i, v in enumerate(x.tolist()):
        o = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        y[i] = o
        x2, x1, y2, y1 = x1, v, y1, o
    return y


def _rbj(kind: str, f0: float, q: float = 0.7071):
    w = 2 * np.pi * f0 / FS
    al = np.sin(w) / (2 * q)
    c = np.cos(w)
    if kind == "hp":
        b = ((1 + c) / 2, -(1 + c), (1 + c) / 2)
    else:
        b = ((1 - c) / 2, 1 - c, (1 - c) / 2)
    return b, (1 + al, -2 * c, 1 - al)


def dc_remove(x, r: float = 0.995):
    y = np.empty_like(x)
    x1 = y1 = 0.0
    for i, v in enumerate(x.tolist()):
        o = v - x1 + r * y1
        y[i] = o
        x1, y1 = v, o
    return y


def highpass(x, fc: float = 120.0):
    return _biquad(x, *_rbj("hp", fc))


def lowpass(x, fc: float = 3400.0):
    return _biquad(_biquad(x, *_rbj("lp", fc, 0.5412)), *_rbj("lp", fc, 1.3066))   # 4th-order Butterworth


def normalize(x, target_dbfs: float = -20.0, ceiling_dbfs: float = -1.0):
    """NON-CAUSAL (needs the whole recording): active-speech RMS to target, peak kept under the ceiling."""
    fr = x[: x.size // 160 * 160].reshape(-1, 160) if x.size >= 160 else x.reshape(1, -1)
    e = np.sqrt(np.mean(fr ** 2, axis=1))
    act = e[e > max(np.median(e), 10 ** (-60 / 20))]
    if act.size == 0:
        return x.copy()
    g = 10 ** (target_dbfs / 20) / np.sqrt(np.mean(act ** 2))
    pk = np.max(np.abs(x)) * g
    if pk > 10 ** (ceiling_dbfs / 20):
        g *= 10 ** (ceiling_dbfs / 20) / pk
    return x * g


def agc(x, target_dbfs: float = -20.0, max_gain_db: float = 18.0, min_gain_db: float = -12.0,
        attack_ms: float = 10.0, release_ms: float = 400.0, gate_dbfs: float = -50.0):
    """Causal AGC on a 5 ms RMS detector. Below the gate the gain is held, so noise between words is not pumped up."""
    blk = 40
    n = x.size // blk * blk
    y = x.copy()
    ga = np.exp(-blk / (attack_ms * 1e-3 * FS))
    gr = np.exp(-blk / (release_ms * 1e-3 * FS))
    g = 1.0
    env = 10 ** (target_dbfs / 20)
    tgt = 10 ** (target_dbfs / 20)
    gmax, gmin, gate = 10 ** (max_gain_db / 20), 10 ** (min_gain_db / 20), 10 ** (gate_dbfs / 20)
    prev = g
    for s in range(0, n, blk):
        r = float(np.sqrt(np.mean(x[s:s + blk] ** 2)))
        env = (ga if r > env else gr) * env + (1 - (ga if r > env else gr)) * r
        if env > gate:
            want = min(gmax, max(gmin, tgt / max(env, 1e-9)))
            k = ga if want < g else gr
            g = k * g + (1 - k) * want
        y[s:s + blk] = x[s:s + blk] * np.linspace(prev, g, blk, endpoint=False)
        prev = g
    y[n:] = x[n:] * g
    return y


def soft_limit(x, threshold_dbfs: float = -3.0):
    """Memoryless soft knee: linear below the threshold, tanh-compressed towards full scale above it."""
    t = 10 ** (threshold_dbfs / 20)
    a = np.abs(x)
    over = a > t
    y = x.copy()
    y[over] = np.sign(x[over]) * (t + (1 - t) * np.tanh((a[over] - t) / (1 - t)))
    return y


def peak_limit(x, ceiling_dbfs: float = -1.0, lookahead_ms: float = 2.0, release_ms: float = 60.0):
    """Look-ahead peak limiter (clipping prevention): no sample above the ceiling, delay = look-ahead."""
    c = 10 ** (ceiling_dbfs / 20)
    L = max(1, int(lookahead_ms * 1e-3 * FS))
    a = np.abs(np.concatenate([x, np.zeros(L)]))
    need = np.minimum(1.0, c / np.maximum(a, 1e-12))
    # minimum over the look-ahead window
    from numpy.lib.stride_tricks import sliding_window_view
    req = np.min(sliding_window_view(np.concatenate([need, np.ones(L)]), L + 1), axis=1)[: a.size]
    rel = np.exp(-1 / (release_ms * 1e-3 * FS))
    g = np.empty_like(req)
    cur = 1.0
    for i, r in enumerate(req.tolist()):
        cur = r if r < cur else rel * cur + (1 - rel) * r
        g[i] = cur
    delayed = np.concatenate([np.zeros(L), x])[: a.size]
    y = delayed * g
    y = np.clip(y, -c, c)
    return y[L:L + x.size]  # compensate the look-ahead so the output stays aligned in the lab


def noise_reduce(x, max_atten_db: float = 10.0, over: float = 1.5, smooth: float = 0.85, window_s: float = 1.5):
    """Conservative spectral subtraction (Wiener-like gain) with a minimum-statistics noise estimate.
    STFT 256/128 with sqrt-Hann windows; algorithmic delay 256 samples (32 ms), compensated in the lab."""
    N, H = 256, 128
    if x.size < N:
        return x.copy()
    w = np.sqrt(np.hanning(N + 1)[:N])
    pad = np.concatenate([np.zeros(N), x, np.zeros(N)])
    idx = np.arange(0, pad.size - N + 1, H)
    X = np.fft.rfft(np.stack([pad[i:i + N] * w for i in idx]), axis=1)
    P = np.abs(X) ** 2
    S = np.empty_like(P)
    acc = P[0]
    for t in range(P.shape[0]):
        acc = 0.8 * acc + 0.2 * P[t]
        S[t] = acc
    win = max(1, int(window_s * FS / H))
    noise = np.empty_like(S)
    for t in range(S.shape[0]):
        noise[t] = S[max(0, t - win):t + 1].min(axis=0)
    noise *= 1.5  # bias of the minimum
    gmin = 10 ** (-max_atten_db / 20)
    G = np.maximum(gmin, 1 - over * noise / np.maximum(P, 1e-20))
    for t in range(1, G.shape[0]):
        G[t] = smooth * G[t - 1] + (1 - smooth) * G[t] if G[t].mean() < G[t - 1].mean() else G[t]
    Y = np.fft.irfft(X * G, n=N, axis=1) * w
    out = np.zeros(pad.size)
    for k, i in enumerate(idx):
        out[i:i + N] += Y[k]
    return out[N:N + x.size]


def noise_gate(x, threshold_dbfs: float = -50.0, atten_db: float = 20.0, hold_ms: float = 200.0):
    """Silence handling: attenuate stretches below the threshold after a hold time; 5 ms gain ramps."""
    blk = 40
    n = x.size // blk * blk
    th = 10 ** (threshold_dbfs / 20)
    low = 10 ** (-atten_db / 20)
    hold = int(hold_ms * 1e-3 * FS / blk)
    y = x.copy()
    g, cnt = 1.0, 0
    for s in range(0, n, blk):
        r = float(np.sqrt(np.mean(x[s:s + blk] ** 2)))
        cnt = 0 if r > th else cnt + 1
        want = 1.0 if cnt <= hold else low
        y[s:s + blk] = x[s:s + blk] * np.linspace(g, want, blk, endpoint=False)
        g = want
    y[n:] = x[n:] * g
    return y


@dataclass(frozen=True)
class Stage:
    id: str
    fn: object
    title: str
    title_he: str
    causal: bool
    latency_samples: int     # algorithmic delay in a streaming implementation
    state_bytes: int         # estimate for a C port (int16/int32 state, no FFT tables unless stated)
    ops_per_sample: int      # rough multiply-adds per sample
    note: str


STAGES = {s.id: s for s in [
    Stage("dc", dc_remove, "DC offset removal", "הסרת היסט DC", True, 0, 8, 3, "1-pole DC blocker"),
    Stage("hpf", highpass, "High-pass 120 Hz", "מסנן מעביר גבוהים 120 Hz", True, 0, 16, 5,
          "2nd-order Butterworth biquad; removes hum and handling noise below the codec's pitch range"),
    Stage("lpf", lowpass, "Low-pass 3.4 kHz", "מסנן מעביר נמוכים 3.4 kHz", True, 2, 32, 10,
          "4th-order Butterworth; the codec models up to 4 kHz anyway"),
    Stage("normalize", normalize, "Level normalisation (whole file)", "נרמול עוצמה (קובץ שלם)", False, 0, 0, 1,
          "Needs the whole recording: suitable for stored voice messages, not live TX"),
    Stage("agc", agc, "Automatic gain control", "בקרת הגבר אוטומטית", True, 0, 24, 3,
          "5 ms RMS detector, 10 ms attack, 400 ms release, +18/-12 dB, gate -50 dBFS"),
    Stage("nr", noise_reduce, "Conservative noise reduction", "הפחתת רעש שמרנית", True, 256, 4200, 60,
          "STFT 256 / hop 128, min-statistics noise, at most 10 dB attenuation; needs an FFT (the radio has one)"),
    Stage("gate", noise_gate, "Silence gate", "שער שקט", True, 0, 8, 2,
          "Attenuates 20 dB after 200 ms below -50 dBFS"),
    Stage("softlimit", soft_limit, "Soft limiter", "מגביל רך", True, 0, 0, 4, "tanh knee above -3 dBFS"),
    Stage("peaklimit", peak_limit, "Look-ahead peak limiter (clip prevention)", "מגביל שיא (מניעת קטיעה)", True,
          16, 80, 20, "2 ms look-ahead, ceiling -1 dBFS"),
]}

ORDER = ["dc", "hpf", "lpf", "nr", "gate", "normalize", "agc", "softlimit", "peaklimit"]

PRESETS = {
    "none": [],
    "conservative": ["dc", "hpf", "peaklimit"],
    "voice": ["dc", "hpf", "agc", "softlimit"],
    "noisy": ["dc", "hpf", "nr", "agc", "peaklimit"],
}


def apply(x: np.ndarray, stages: list[str]) -> tuple[np.ndarray, list[dict]]:
    """Run the selected stages in the canonical order. Returns the output and a per-stage cost record."""
    unknown = [s for s in stages if s not in STAGES]
    if unknown:
        raise ValueError(f"unknown processing stage(s): {', '.join(unknown)}")
    y = np.asarray(x, dtype=np.float64).copy()
    log = []
    for sid in [s for s in ORDER if s in stages]:
        st = STAGES[sid]
        t0 = time.perf_counter()
        y = st.fn(y)
        dt = time.perf_counter() - t0
        log.append({"id": sid, "title": st.title, "python_ms": round(dt * 1e3, 2),
                    "python_ms_per_audio_s": round(dt * 1e3 / max(x.size / FS, 1e-9), 3),
                    "latency_ms": st.latency_samples / FS * 1e3, "state_bytes": st.state_bytes,
                    "ops_per_sample": st.ops_per_sample, "causal": st.causal})
    return y, log
