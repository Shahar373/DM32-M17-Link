# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Offline M17 transmit-waveform analysis of complex IQ (and of the 48 kHz FM deviation baseband).

Every number in a report has a unit and a ``method`` note. A report on generated IQ is labelled SYNTHETIC. None of
this is a regulatory compliance measurement: it analyses samples in a computer, not the emission of a transmitter
(no RF power, no transmitter non-linearity, no calibrated spectrum analyser, no measurement uncertainty budget).

Nothing here transmits.
"""
from __future__ import annotations

import ctypes as C
import datetime
import json
import math
import pathlib
import subprocess

import numpy as np

NOMINAL_DEV_HZ = {3: 2400.0, 1: 800.0, -1: -800.0, -3: -2400.0}       # M17 spec: 4FSK, 800 Hz per symbol unit
BB_RATE = 48000.0
SPS48 = 10
FRAME_S = 0.040                                                       # 192 symbols at 4800 Bd
CHANNEL_HZ = 12_500.0
NOT_COMPLIANCE = ("Offline analysis of computed samples. NOT a regulatory compliance measurement: no RF power, "
                  "transmitter non-linearity or calibrated instrument is involved.")


# ---- helpers ---------------------------------------------------------------------------------------------------------
def packet_symbols(lsf30: bytes, data: bytes) -> np.ndarray:
    """On-air symbols of one packet transmission from the C core (preamble, LSF, frames, EOT)."""
    from m17link import core
    n = ((len(data) + 2 + 24) // 25 + 3) * 192
    syms = (C.c_int8 * n)()
    k = core.lib.m17_tx_packet_symbols(core.buf(lsf30), core.buf(data), len(data), syms, n)
    return np.array(syms[:k], np.int8)


def sms_symbols(text: str, src: str = "4Z5ABC", dst: str = "@ALL", can: int = 0) -> np.ndarray:
    from . import synth
    return packet_symbols(synth.lsf(src, dst, can), synth.sms_payload(text))


def discriminate(z: np.ndarray, rate: float, offset_hz: float = 0.0) -> np.ndarray:
    """Instantaneous frequency (Hz) relative to ``offset_hz``; length len(z) - 1."""
    z = np.asarray(z, np.complex128)
    if offset_hz:
        z = z * np.exp(-2j * np.pi * offset_hz * np.arange(len(z)) / rate)
    return np.angle(z[1:] * np.conj(z[:-1])) * rate / (2 * np.pi)


def _lowpass(x: np.ndarray, rate: float, fc: float) -> np.ndarray:
    n = int(4 * rate / fc) | 1
    n = max(31, min(n, 4001))
    m = np.arange(n) - (n - 1) / 2
    h = 2 * fc / rate * np.sinc(2 * fc / rate * m) * np.blackman(n)
    h /= h.sum()
    return np.convolve(x, h, "same")


def _to48k(f: np.ndarray, rate: float) -> np.ndarray:
    if rate == BB_RATE:
        return f.astype(np.float64)
    if rate > BB_RATE:
        f = _lowpass(f, rate, 12_000.0)
    t48 = np.arange(int(len(f) * BB_RATE / rate)) / BB_RATE
    return np.interp(t48, np.arange(len(f)) / rate, f)


def _on_region(z: np.ndarray, frac: float = 0.5) -> tuple[int, int]:
    env = np.abs(z)
    if not len(env) or env.max() <= 0:
        return 0, 0
    on = np.nonzero(env >= frac * env.max())[0]
    return int(on[0]), int(on[-1]) + 1


def welch_psd(z: np.ndarray, rate: float, res_hz: float = 50.0) -> tuple[np.ndarray, np.ndarray]:
    """Welch PSD (Hann, 50 % overlap); returns (frequency Hz, power per bin), centred (fftshift)."""
    nfft = 1 << int(math.ceil(math.log2(max(256.0, rate / res_hz))))
    z = np.asarray(z, np.complex128)
    if len(z) < nfft:
        nfft = 1 << int(math.floor(math.log2(max(16, len(z)))))
    w = np.hanning(nfft)
    step = nfft // 2
    acc = np.zeros(nfft)
    k = 0
    for i in range(0, len(z) - nfft + 1, step):
        acc += np.abs(np.fft.fft(z[i:i + nfft] * w)) ** 2
        k += 1
    acc /= max(1, k) * np.sum(w ** 2) * nfft
    return np.fft.fftshift(np.fft.fftfreq(nfft, 1 / rate)), np.fft.fftshift(acc)


def _db(x: float) -> float:
    return round(10 * math.log10(max(x, 1e-30)), 2)


# ---- analysis -------------------------------------------------------------------------------------------------------
def _symbol_levels(f48: np.ndarray, symbols: np.ndarray) -> dict:
    """Align the known symbol stream with the 48 kHz deviation by cross-correlation and read the deviation at the
    symbol centres, with and without the receiver's RRC matched filter."""
    from m17link import core
    ref = np.zeros((len(symbols) + 8) * SPS48)
    ref[(np.arange(len(symbols)) + 4) * SPS48] = symbols
    # correlate the deviation with the impulse train (sign and lag)
    n = 1 << int(math.ceil(math.log2(len(f48) + len(ref))))
    xc = np.fft.irfft(np.fft.rfft(f48, n) * np.conj(np.fft.rfft(ref, n)), n)
    lag = int(np.argmax(xc))
    if lag > n // 2:
        lag -= n
    centres = lag + (np.arange(len(symbols)) + 4) * SPS48
    ok = (centres >= 0) & (centres < len(f48))
    taps = np.array(core.rrc_taps(SPS48, 8), np.float64)
    mf = np.convolve(f48, taps / taps.sum(), "same")
    out = {"alignment_lag_samples_48k": lag, "symbols_used": int(ok.sum())}

    def levels(x):
        res = {}
        for s in (3, 1, -1, -3):
            v = x[centres[ok & (symbols == s)]]
            res[str(s)] = {"mean_hz": round(float(v.mean()), 1), "std_hz": round(float(v.std()), 1),
                           "min_hz": round(float(v.min()), 1), "max_hz": round(float(v.max()), 1),
                           "n": int(len(v)), "nominal_hz": NOMINAL_DEV_HZ[s]} if len(v) else None
        return res

    tx = levels(f48)
    rx = levels(mf)
    for name, lv in (("tx_only", tx), ("after_rx_rrc", rx)):
        if lv["3"] and lv["1"] and lv["-1"] and lv["-3"]:
            outer = (lv["3"]["mean_hz"] - lv["-3"]["mean_hz"]) / 2
            inner = (lv["1"]["mean_hz"] - lv["-1"]["mean_hz"]) / 2
            # eye opening: the gap between adjacent levels' extremes, as a fraction of the nominal level spacing
            spacing = (outer - inner) if outer > inner else 1.0
            eye = min(lv["1"]["min_hz"] - lv["-1"]["max_hz"], lv["3"]["min_hz"] - lv["1"]["max_hz"],
                      lv["-1"]["min_hz"] - lv["-3"]["max_hz"]) / spacing
            out[name] = {"levels": lv, "outer_hz": round(outer, 1), "inner_hz": round(inner, 1),
                         "outer_inner_ratio": round(outer / inner, 4) if inner else None,
                         "outer_vs_nominal_2400": round(outer / 2400.0, 4),
                         "eye_opening_fraction": round(float(eye), 4)}
    out["method"] = ("Symbols from the C core, impulse train cross-correlated with the 48 kHz deviation "
                     "(discriminator, 12 kHz low-pass, interpolated). 'tx_only' samples the transmitted deviation at "
                     "the symbol centres (a lone RRC is not a Nyquist pulse, so ISI is expected there); "
                     "'after_rx_rrc' applies the receiver's RRC (alpha 0.5, span 8, unit DC gain) first: RRC*RRC is "
                     "Nyquist, so the levels should be clean there. Eye opening 1.0 = no ISI, <= 0 = closed.")
    return out


def analyze_baseband(dev_hz: np.ndarray, symbols: np.ndarray | None = None, label: str = "SYNTHETIC") -> dict:
    """The 48 kHz deviation (Hz) as m17link.core.synth_packet_baseband produces it."""
    dev = np.asarray(dev_hz, np.float64)
    r = {"label": label, "note": NOT_COMPLIANCE, "rate_hz": BB_RATE,
         "deviation": {"peak_hz": round(float(np.max(np.abs(dev))), 1),
                       "p999_hz": round(float(np.percentile(np.abs(dev), 99.9)), 1), "unit": "Hz",
                       "method": "the generator's own baseband, before FM"}}
    if symbols is not None:
        r["symbol_levels"] = _symbol_levels(dev, np.asarray(symbols, np.int8))
    return r


def analyze_iq(z: np.ndarray, rate: float, offset_hz: float = 0.0, symbols: np.ndarray | None = None, *,
               label: str = "SYNTHETIC", n_frames: int | None = None, full_scale: float = 1.0) -> dict:
    """Analyse one transmission of complex IQ centred at ``offset_hz``. ``symbols``: the on-air symbol stream (from
    :func:`packet_symbols`), for per-level deviation and eye. ``n_frames``: payload frames expected (packet or
    stream frames), for the duration check."""
    z = np.asarray(z, np.complex64)
    a, b = _on_region(z)
    zon = z[a:b]
    rep: dict = {"label": label, "note": NOT_COMPLIANCE, "rate_hz": rate, "offset_hz": offset_hz,
                 "samples": int(len(z)), "on_samples": int(b - a)}
    f = discriminate(zon, rate, offset_hz)
    rep["inst_freq"] = {"mean_hz": round(float(f.mean()), 1) if len(f) else None,
                        "std_hz": round(float(f.std()), 1) if len(f) else None,
                        "unit": "Hz", "method": "angle(z[n] conj(z[n-1])) * rate / 2pi over the envelope-on region"}
    f48 = _to48k(f, rate) if len(f) else f
    rep["deviation"] = {"peak_hz": round(float(np.max(np.abs(f48))), 1) if len(f48) else None,
                        "p999_hz": round(float(np.percentile(np.abs(f48), 99.9)), 1) if len(f48) else None,
                        "peak_raw_hz": round(float(np.max(np.abs(f))), 1) if len(f) else None, "unit": "Hz",
                        "method": "discriminator, 12 kHz low-pass, resampled to 48 kHz (raw: before the low-pass)"}
    if symbols is not None and len(f48):
        rep["symbol_levels"] = _symbol_levels(f48, np.asarray(symbols, np.int8))
    # spectrum
    fr, p = welch_psd(zon if len(zon) else z, rate)
    fr = fr - offset_hz
    tot = float(p.sum())
    c = np.cumsum(p) / tot
    lo, hi = fr[np.searchsorted(c, 0.005)], fr[min(len(fr) - 1, np.searchsorted(c, 0.995))]
    ps = np.convolve(p, np.ones(5) / 5, "same")
    above = np.nonzero(ps >= ps.max() * 10 ** (-26 / 10))[0]
    main = np.abs(fr) <= CHANNEL_HZ / 2
    adj_u = (fr > CHANNEL_HZ / 2) & (fr <= 1.5 * CHANNEL_HZ)
    adj_l = (fr < -CHANNEL_HZ / 2) & (fr >= -1.5 * CHANNEL_HZ)
    oob = np.abs(fr) > CHANNEL_HZ
    rep["spectrum"] = {
        "obw99_hz": round(float(hi - lo), 1), "obw99_edges_hz": [round(float(lo), 1), round(float(hi), 1)],
        "bw_26db_hz": round(float(fr[above[-1]] - fr[above[0]]), 1) if len(above) else None,
        "in_channel_fraction": round(float(p[main].sum()) / tot, 6),
        "acpr_upper_dbc": _db(float(p[adj_u].sum()) / tot), "acpr_lower_dbc": _db(float(p[adj_l].sum()) / tot),
        "oob_beyond_12k5_dbc": _db(float(p[oob].sum()) / tot),
        "resolution_hz": round(float(fr[1] - fr[0]), 2),
        "method": ("Welch PSD (Hann, 50 % overlap) of the envelope-on region, relative to the channel centre. OBW: "
                   "0.5 %/99.5 % cumulative power. -26 dB: outermost points of the 5-bin-smoothed PSD within 26 dB "
                   "of its maximum (relative to the PSD peak, at this resolution). Adjacent channels: 12.5 kHz wide, "
                   "centred +/-12.5 kHz, in dB relative to the total power. OOB: everything beyond +/-12.5 kHz."),
    }
    if b - a < len(z):
        # the same over the whole input, silence and on/off edges included: a hard on/off step spreads energy
        fw, pw_ = welch_psd(z, rate)
        fw = fw - offset_hz
        tw = float(pw_.sum())
        rep["spectrum"]["whole_input"] = {
            "acpr_upper_dbc": _db(float(pw_[(fw > CHANNEL_HZ / 2) & (fw <= 1.5 * CHANNEL_HZ)].sum()) / tw),
            "acpr_lower_dbc": _db(float(pw_[(fw < -CHANNEL_HZ / 2) & (fw >= -1.5 * CHANNEL_HZ)].sum()) / tw),
            "oob_beyond_12k5_dbc": _db(float(pw_[np.abs(fw) > CHANNEL_HZ].sum()) / tw),
            "method": "as above over every input sample, including the switch-on and switch-off edges"}
    m = complex(np.mean(zon)) if len(zon) else 0j
    pw = float(np.mean(np.abs(zon) ** 2)) if len(zon) else 0.0
    rep["dc"] = {"dbc": _db(abs(m) ** 2 / pw) if pw else None, "unit": "dBc",
                 "method": "|mean(z)|^2 / mean(|z|^2) over the on region (an FM carrier at the channel centre "
                           "contributes here when offset_hz is 0)"}
    env = np.abs(zon)
    rep["envelope"] = {"min": round(float(env.min()), 5) if len(env) else None,
                       "max": round(float(env.max()), 5) if len(env) else None,
                       "std_over_mean": round(float(env.std() / env.mean()), 6) if len(env) else None,
                       "crest_factor_db": _db(float(env.max() ** 2) / pw) if pw else None,
                       "method": "|z| over the on region; FM is constant-envelope: std/mean ~ 0, crest ~ 0 dB"}
    x = z.view(np.float32)
    rep["clipping"] = {"fraction": round(float(np.count_nonzero(np.abs(x) >= 0.999 * full_scale)) / max(1, len(x)), 7),
                       "full_scale": full_scale, "method": "|I| or |Q| >= 0.999 full scale, over all samples"}
    dphi = np.abs(np.angle(zon[1:] * np.conj(zon[:-1]))) if len(zon) > 1 else np.zeros(0)
    nominal = 2 * np.pi * 2400.0 * 1.6 / rate
    rep["discontinuities"] = {
        "phase_jumps": int(np.count_nonzero(dphi > max(0.5, 4 * nominal))),
        "envelope_steps": int(np.count_nonzero(np.abs(np.diff(env)) > 0.1 * (env.max() if len(env) else 1))),
        "method": "phase steps > max(0.5 rad, 4x the step of 1.6x peak nominal deviation); |z| steps > 10 % of max",
    }
    # leading / trailing behaviour
    full = np.abs(z)
    mx = float(full.max()) if len(full) else 0.0
    nz = np.nonzero(full > 1e-3 * mx)[0] if mx else np.array([], int)
    if len(nz):
        first, last = int(nz[0]), int(nz[-1])
        up = np.nonzero(full >= 0.9 * mx)[0]
        rise = int(up[0] - first)
        fall = int(last - up[-1])
        rep["edges"] = {
            "leading_silence_s": round(first / rate, 6), "trailing_silence_s": round((len(z) - 1 - last) / rate, 6),
            "rise_samples_to_90pct": rise, "fall_samples_from_90pct": fall,
            "hard_on_step": rise <= 2, "hard_off_step": fall <= 2,
            "method": ("silence = samples below 1e-3 of the peak |z| at the ends; rise/fall = samples between the "
                       "first non-silent sample and the first at 90 % of the peak. A hard step (<= 2 samples) "
                       "means the carrier is switched on/off without an amplitude ramp: key clicks in a real "
                       "transmitter."),
        }
    dur = (b - a) / rate
    rep["duration"] = {"on_s": round(dur, 6), "frames_40ms": round(dur / FRAME_S, 3),
                       "method": "envelope-on region; the core adds 8 symbols (4 lead-in, 4 tail, 1.667 ms) to the "
                                 "(N + 3) x 40 ms of preamble + LSF + N frames + EOT"}
    if n_frames is not None:
        exp = (n_frames + 3) * FRAME_S + 8 / 4800
        rep["duration"].update(expected_s=round(exp, 6), consistent=abs(dur - exp) <= 2 / rate + 1e-4,
                               n_frames=n_frames)
    return rep


def compare_golden(z1: np.ndarray, z2: np.ndarray) -> dict:
    """Normalised correlation and largest sample difference of two IQ vectors (the shorter length)."""
    n = min(len(z1), len(z2))
    a, b = np.asarray(z1[:n], np.complex128), np.asarray(z2[:n], np.complex128)
    den = np.linalg.norm(a) * np.linalg.norm(b)
    return {"samples_compared": n, "length_diff": int(len(z1) - len(z2)),
            "correlation": float(abs(np.vdot(a, b)) / den) if den else None,
            "max_abs_diff": float(np.max(np.abs(a - b))) if n else None}


def _git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5,
                              cwd=pathlib.Path(__file__).resolve().parent).stdout.strip() or None
    except Exception:  # noqa: BLE001
        return None


def make_fixture(path, text: str, kind: str = "sms", rate: float = 1_000_000.0, offset_hz: float = 0.0, *,
                 src: str = "4Z5ABC", dst: str = "@ALL", amplitude: float = 0.5, pad_s: float = 0.05) -> dict:
    """Write an offline SYNTHETIC lab fixture (SigMF, cf32_le): one transmission with ``pad_s`` of silence each
    side. Returns {"meta": path, "data": path, "samples": n}."""
    from . import synth
    bb = synth.baseband(kind, text, src, dst)
    zz = synth.to_iq(bb, rate, offset_hz) * np.float32(amplitude)
    pad = np.zeros(int(pad_s * rate), np.complex64)
    z = np.concatenate([pad, zz, pad]).astype(np.complex64)
    p = pathlib.Path(path)
    if p.suffix in (".sigmf-meta", ".sigmf-data"):
        p = p.with_suffix("")
    p.parent.mkdir(parents=True, exist_ok=True)
    data, meta = p.with_name(p.name + ".sigmf-data"), p.with_name(p.name + ".sigmf-meta")
    data.write_bytes(z.view(np.float32).astype("<f4").tobytes())
    doc = {"global": {"core:datatype": "cf32_le", "core:sample_rate": rate, "core:version": "1.0.0",
                      "core:description": f"SYNTHETIC M17 {kind} fixture generated by the M17Link C core",
                      "m17link:synthetic": True, "m17link:label": "SYNTHETIC", "m17link:kind": kind,
                      "m17link:text": text, "m17link:src": src, "m17link:dst": dst,
                      "m17link:offset_hz": offset_hz, "m17link:amplitude": amplitude,
                      "m17link:generator_commit": _git_commit(),
                      "m17link:tx_safe_note": ("For offline analysis and authorized laboratory use only. Generating "
                                               "this file transmits nothing; transmitting it needs a licence, an "
                                               "authorized setup and the operator's own decision.")},
           "captures": [{"core:sample_start": 0,
                         "core:datetime": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00",
                                                                                                            "Z")}],
           "annotations": [{"core:sample_start": len(pad), "core:sample_count": len(zz),
                            "core:label": f"M17 {kind}"}]}
    meta.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"meta": meta, "data": data, "samples": len(z)}


def read_fixture(path) -> tuple[np.ndarray, dict]:
    p = pathlib.Path(path)
    if p.suffix in (".sigmf-meta", ".sigmf-data"):
        p = p.with_suffix("")
    meta = json.loads(p.with_name(p.name + ".sigmf-meta").read_text(encoding="utf-8"))
    from .sources import DTYPES
    dt = meta.get("global", {}).get("core:datatype") or "cf32_le"
    if dt not in DTYPES:
        raise ValueError(f"unsupported SigMF datatype {dt!r} (supported: {', '.join(DTYPES)})")
    np_dt, scale, bias = DTYPES[dt]
    # the same conversion as sources.FileSource: lab recordings from 'run --record' are ci16_le
    raw = np.fromfile(p.with_name(p.name + ".sigmf-data"), np_dt).astype(np.float32)
    x = (raw - np.float32(bias)) / np.float32(scale)
    z = x[: len(x) // 2 * 2].view(np.complex64)
    return z, meta


def plot(z: np.ndarray, rate: float, path, offset_hz: float = 0.0, symbols: np.ndarray | None = None,
         title: str = "") -> str | None:
    """PSD, instantaneous frequency and (with symbols) the eye after the receiver RRC, to a PNG. None without
    matplotlib."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    a, b = _on_region(z)
    fr, p = welch_psd(z[a:b], rate)
    f = discriminate(z[a:b], rate, offset_hz)
    f48 = _to48k(f, rate)
    fig, ax = plt.subplots(1, 3 if symbols is not None else 2, figsize=(13, 3.6), dpi=100)
    ax[0].plot((fr - offset_hz) / 1e3, 10 * np.log10(p / p.max() + 1e-15), lw=0.7)
    ax[0].set_xlim(-30, 30)
    ax[0].set_ylim(-90, 3)
    ax[0].set_xlabel("kHz from channel centre")
    ax[0].set_ylabel("dB rel. peak")
    ax[0].axvline(-6.25, ls=":", c="k")
    ax[0].axvline(6.25, ls=":", c="k")
    ax[0].set_title("PSD (Welch)", fontsize=9)
    t = np.arange(len(f48)) / BB_RATE * 1e3
    ax[1].plot(t[:2400], f48[:2400] / 1e3, lw=0.6)
    ax[1].set_xlabel("ms")
    ax[1].set_ylabel("kHz")
    ax[1].set_title("instantaneous frequency (first 50 ms)", fontsize=9)
    if symbols is not None:
        from m17link import core
        taps = np.array(core.rrc_taps(SPS48, 8))
        mf = np.convolve(f48, taps / taps.sum(), "same")
        lag = _symbol_levels(f48, symbols)["alignment_lag_samples_48k"]
        for k in range(0, min(len(symbols) - 2, 400)):
            c = lag + (k + 4) * SPS48
            if c - SPS48 >= 0 and c + SPS48 < len(mf):
                ax[2].plot(np.arange(-SPS48, SPS48 + 1), mf[c - SPS48:c + SPS48 + 1] / 1e3, c="C0", alpha=0.08,
                           lw=0.6)
        ax[2].set_title("eye after RX RRC (2 symbols)", fontsize=9)
        ax[2].set_xlabel("samples at 48 kHz")
    fig.suptitle((title + "  " if title else "") + "[SYNTHETIC; not a compliance measurement]", fontsize=9)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return str(path)
