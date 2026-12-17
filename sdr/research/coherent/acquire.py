# SPDX-License-Identifier: MIT
"""Data-aided acquisition from the real M17 preamble (192 alternating +3/-3 symbols) and the LSF sync word (8 symbols).

Why not a plain correlation with the whole preamble? The preamble is periodic (period 2 symbols), so a correlation
with it has aliases every 20 samples that differ only by the sync word and the burst edge. Timing is therefore taken
from the *last 16 known symbols* (8 preamble + sync word: the same 16-symbol pattern the C core uses), which is
unambiguous, and the full 200-symbol known head is then used coherently to refine frequency, phase and timing.

Stages (all offline, on a complex 48 kS/s baseband centred on the nominal channel):
 0. ``find_regions``   : block-power burst detection (floor from a low quantile of the block powers).
 1. ``coarse_cfo``     : angle of the lag-1 autocorrelation over the region (the mean of the 4FSK modulation is ~0).
 2. ``detect_sync``    : coherent correlation with the 16-symbol pattern on a +-300 Hz grid (50 Hz step) -> timing.
 3. ``refine``         : full-head FFT estimate of the residual CFO and the carrier phase, parabolic timing.
Noise variance comes from the residual after subtracting the fitted reference (it includes model mismatch).
"""
from __future__ import annotations

import dataclasses

import numpy as np

from . import frames as F

SPS, FS = F.SPS, F.FS
HEAD = F.known_head()                       # 200 known symbols
_REF = {}


def head_wave() -> tuple[np.ndarray, int]:
    if "z" not in _REF:
        z, c0 = F.tx_baseband(HEAD, tail=8)
        _REF["z"], _REF["c0"] = z, c0
    return _REF["z"], _REF["c0"]


def sync_ref() -> tuple[np.ndarray, int, int]:
    """(head waveform, first, end) of the samples used for the sync search: intervals 185..197."""
    z, c0 = head_wave()
    return z, c0 + 185 * SPS, c0 + 198 * SPS


def full_ref(n_use: int = 200) -> tuple[np.ndarray, int, int]:
    z, c0 = head_wave()
    k0 = max(1, 200 - n_use + 1)
    return z, c0 + k0 * SPS, c0 + 198 * SPS


# ---- front end ---------------------------------------------------------------------------------------------------
def to_48k(z: np.ndarray, rate: float, offset_hz: float, half_bw_hz: float = 22_000.0, edge_hz: float = 1_500.0) -> np.ndarray:
    """Whole-buffer FFT resampling: shift ``offset_hz`` to DC, keep |f| <= half_bw (raised-cosine edge), output 48 kS/s.
    ``rate`` must make rate*k/48000 integral for the chosen padding (250 kS/s and 1 MS/s do)."""
    z = np.asarray(z, np.complex128)
    n = len(z)
    ratio_num, ratio_den = int(round(FS)), int(round(rate))
    g = np.gcd(ratio_num, ratio_den)
    q = ratio_den // g                                  # input samples per block so the output length is integral
    pad = (-n) % q
    zz = np.concatenate([z, np.zeros(pad, np.complex128)])
    zz = zz * np.exp(-2j * np.pi * offset_hz * np.arange(len(zz)) / rate)
    Z = np.fft.fft(zz)
    f = np.fft.fftfreq(len(zz), 1 / rate)
    mask = _edge_mask(f, half_bw_hz, edge_hz)
    keep = np.abs(f) < FS / 2
    m_out = len(zz) * ratio_num // ratio_den
    out = np.zeros(m_out, np.complex128)
    fo = np.fft.fftfreq(m_out, 1 / FS)
    # map input bins to output bins (same frequency grid spacing: rate/len == FS/m_out)
    idx_in = np.nonzero(keep)[0]
    fi = f[idx_in]
    bins = np.round(fi / (FS / m_out)).astype(int) % m_out
    out[bins] = (Z * mask)[idx_in]
    y = np.fft.ifft(out) * (m_out / len(zz))
    return y[:int(n * ratio_num / ratio_den)]


def _edge_mask(f: np.ndarray, cut: float, edge: float) -> np.ndarray:
    a = np.abs(f)
    m = np.ones_like(a)
    t = (a - (cut - edge)) / (2 * edge)
    mid = (t > 0) & (t < 1)
    m[mid] = 0.5 * (1 + np.cos(np.pi * t[mid]))
    m[t >= 1] = 0.0
    return m


def narrow(x: np.ndarray, cut_hz: float, edge_hz: float = 1_000.0) -> np.ndarray:
    X = np.fft.fft(x)
    f = np.fft.fftfreq(len(x), 1 / FS)
    return np.fft.ifft(X * _edge_mask(f, cut_hz, edge_hz))


# ---- stage 0/1 ---------------------------------------------------------------------------------------------------
def find_regions(x: np.ndarray, block: int = 512, margin: float = 1.15, min_blocks: int = 8) -> list[tuple[int, int]]:
    nb = len(x) // block
    if nb < min_blocks:
        return []
    p = (np.abs(x[:nb * block]) ** 2).reshape(nb, block).mean(axis=1)
    floor = np.quantile(p, 0.2) / 0.97
    on = p > floor * margin
    regs, i = [], 0
    while i < nb:
        if on[i]:
            j = i
            gap = 0
            while j < nb and (on[j] or gap < 6):
                gap = 0 if on[j] else gap + 1
                j += 1
            j -= gap
            if j - i >= min_blocks:
                regs.append((i * block, j * block))
            i = j + 1
        else:
            i += 1
    return regs


def coarse_cfo(x: np.ndarray, i0: int, i1: int) -> float:
    """Mean instantaneous frequency over the part of the region that is the alternating +3/-3 preamble (its mean
    modulation is exactly zero; the whole burst's is only approximately zero)."""
    a, b = i0 + 700, min(i1, i0 + 1700)
    seg = x[a:b] if b - a > 400 else x[i0:i1]
    s = np.sum(seg[1:] * np.conj(seg[:-1]))
    return float(np.angle(s) * FS / (2 * np.pi))


# ---- stage 2/3 ---------------------------------------------------------------------------------------------------
@dataclasses.dataclass
class Detection:
    tau: int                    # sample aligned with head-waveform sample 0
    dtau: float                 # fractional timing, samples
    df_hz: float                # carrier offset left in the region passed in
    phase: float                # carrier phase at head sample 0, rad
    amp: float
    noise_var: float
    sync_ratio: float           # sync-correlation peak over the median of the search
    c0: int                     # centre sample of symbol 0


def _xcorr(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    n = len(a) + len(b)
    nf = 1 << (n - 1).bit_length()
    c = np.fft.ifft(np.fft.fft(a, nf) * np.conj(np.fft.fft(b, nf)))
    return c[:len(a) - len(b) + 1]


def detect_sync(x: np.ndarray, lo: int, hi: int, grid_hz: float = 400.0, step_hz: float = 50.0) -> tuple[int, float, float] | None:
    """Search x[lo:hi] for the 16-symbol pattern. Returns (tau of head sample 0 in x, grid CFO, peak/median)."""
    z, s0, s1 = sync_ref()
    ref = z[s0:s1]
    lo = max(0, lo)
    hi = min(len(x), hi)
    if hi - lo < len(ref) + 8:
        return None
    seg = x[lo:hi]
    n = np.arange(len(seg))
    best = (0.0, 0, 0.0)
    allm = []
    for f in np.arange(-grid_hz, grid_hz + 1, step_hz):
        c = _xcorr(seg * np.exp(-2j * np.pi * f * n / FS), ref)
        m = np.abs(c)
        allm.append(np.median(m))
        i = int(np.argmax(m))
        if m[i] > best[0]:
            best = (float(m[i]), i, float(f))
    med = float(np.median(allm)) + 1e-30
    if best[0] <= 0:
        return None
    return lo + best[1] - s0, best[2], best[0] / med


def refine(x: np.ndarray, tau: int, df0_hz: float, ratio: float, *, n_use: int = 200, span_hz: float = 120.0) -> Detection | None:
    z, s0, s1 = full_ref(n_use)
    w = s1 - s0
    w0 = tau + s0
    if w0 < 4 or w0 + w + 4 > len(x):
        return None
    n = np.arange(w)
    om0 = 2 * np.pi * df0_hz / FS
    nfft = 1 << 15
    f = np.fft.fftfreq(nfft, 1 / FS)
    sel = np.abs(f) <= span_hz
    best = None
    tab = {}
    for dt in (-2, -1, 0, 1, 2):
        seg = x[w0 + dt:w0 + dt + w]
        xx = seg * np.exp(-1j * om0 * n) * np.conj(z[s0:s1])
        X = np.fft.fft(xx, nfft)
        k = int(np.argmax(np.abs(X) * sel))
        tab[dt] = (abs(X[k]), k, X)
        if best is None or tab[dt][0] > best[0]:
            best = (tab[dt][0], dt)
    dt = best[1]
    k = tab[dt][1]
    X = tab[dt][2]
    ym = abs(np.fft.fft(x[w0 + dt - 1:w0 + dt - 1 + w] * np.exp(-1j * om0 * n) * np.conj(z[s0:s1]), nfft)[k])
    yp = abs(np.fft.fft(x[w0 + dt + 1:w0 + dt + 1 + w] * np.exp(-1j * om0 * n) * np.conj(z[s0:s1]), nfft)[k])
    y0 = tab[dt][0]
    den = ym - 2 * y0 + yp
    dfrac = float(np.clip(0.0 if abs(den) < 1e-12 else 0.5 * (ym - yp) / den, -0.5, 0.5))
    a, b, c = abs(X[k - 1]), abs(X[k]), abs(X[(k + 1) % nfft])
    d = a - 2 * b + c
    kf = float(np.clip(0.0 if abs(d) < 1e-12 else 0.5 * (a - c) / d, -0.5, 0.5))
    kk = k if k < nfft // 2 else k - nfft
    df = df0_hz + (kk + kf) * FS / nfft
    tau_i = tau + dt
    seg = x[tau_i + s0:tau_i + s0 + w]
    wt = 2 * np.pi * df / FS
    xx = seg * np.exp(-1j * wt * n) * np.conj(z[s0:s1])
    amp_c = np.sum(xx) / w
    phase0 = float(np.angle(amp_c)) - wt * s0
    resid = seg - amp_c * z[s0:s1] * np.exp(1j * wt * n)
    return Detection(tau=tau_i, dtau=dfrac, df_hz=float(df), phase=float(phase0), amp=float(abs(amp_c)),
                     noise_var=float(np.mean(np.abs(resid) ** 2)), sync_ratio=ratio, c0=tau_i + 4 * SPS)


def correct(x: np.ndarray, det: Detection, start: int, stop: int, *, frac: bool = True) -> tuple[np.ndarray, int]:
    """Samples [start, stop) with the fitted carrier offset/phase removed and (``frac``) the fractional timing applied."""
    start = max(0, start)
    stop = min(len(x), stop)
    n = np.arange(start, stop)
    seg = x[start:stop] * np.exp(-1j * (2 * np.pi * det.df_hz / FS * n + det.phase))
    if frac and abs(det.dtau) > 1e-3:
        X = np.fft.fft(seg)
        f = np.fft.fftfreq(len(seg), 1 / FS)
        seg = np.fft.ifft(X * np.exp(2j * np.pi * f * det.dtau / FS))
    return seg, start


def acquire(x: np.ndarray, *, n_use: int = 200, narrow_hz: float = 6000.0, min_ratio: float = 1.8) -> list[tuple[Detection, np.ndarray, float]]:
    """x: 48 kS/s baseband (wide, centred on the channel). Returns [(detection, narrow-filtered derotated-by-coarse x,
    coarse CFO)], one per burst region. Detection coordinates refer to the returned array."""
    out = []
    for i0, i1 in find_regions(x):
        cfo0 = coarse_cfo(x, i0, i1)
        _z, _s0, _s1 = sync_ref()
        lo, hi = max(0, i0 - 700 + _s0), min(len(x), i0 + 700 + _s1)   # head start is within ~1 block of the region start
        seg0 = max(0, i0 - 8000)
        seg1 = min(len(x), i1 + 8000)
        y = x[seg0:seg1] * np.exp(-2j * np.pi * cfo0 * np.arange(seg0, seg1) / FS)
        y = narrow(y, narrow_hz)
        s = detect_sync(y, lo - seg0, hi - seg0)
        if s is None or s[2] < min_ratio:
            continue
        tau, fgrid, ratio = s
        # The preamble has period 2 symbols (20 samples): the 16-symbol sync correlation can lock on an alias of the
        # true position. Re-evaluate the aliases with the full 200-symbol coherent metric and keep the best.
        zs, s0, s1 = sync_ref()
        d0 = refine(y, tau, fgrid, ratio, n_use=n_use)
        df_est = d0.df_hz if d0 is not None else fgrid
        nn = np.arange(s1 - s0)
        rot = np.exp(-1j * 2 * np.pi * df_est / FS * (nn + s0)) * np.conj(zs[s0:s1])
        sc = []
        for k in range(-60, 61):
            w0 = tau + 20 * k + s0
            if w0 < 0 or w0 + (s1 - s0) > len(y):
                continue
            sc.append((abs(np.dot(y[w0:w0 + s1 - s0], rot)), k))
        sc.sort(reverse=True)
        cands = []
        for v, k in sc[:4]:
            d = refine(y, tau + 20 * k, df_est, ratio, n_use=n_use)
            if d is not None:
                cands.append((v, d))
        det = cands[0][1] if cands else None
        if det is None:
            continue
        det.df_hz += cfo0
        det.seg0 = seg0
        det.region = (i0, i1)
        det.alts = [d for _, d in sorted(cands, key=lambda q: -q[0]) if d is not det][:3]
        for d in det.alts:
            d.df_hz += cfo0
            d.seg0 = seg0
            d.region = (i0, i1)
        out.append((det, y, cfo0))
    return out
