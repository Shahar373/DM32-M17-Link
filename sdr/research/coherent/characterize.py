"""Offline characterisation of a DM32 IQ recording (EXPERIMENTAL; receive-only, reads a file, touches no hardware).

    python -m coherent.characterize RECORDING.sigmf-meta [--offset-hz 50000] [--json out.json]

Pipeline: SigMF -> 48 kS/s -> burst detection -> acquisition from preamble+sync -> decode (core FEC) -> when a frame
passes its CRC the transmitted symbols are known, so the observed waveform is fitted against a CPM model with free
deviation scale (modulation index h), pulse roll-off alpha and audio-path low-pass; also CFO/phase noise/EVM and the
local timing drift. Every number is a property of THAT recording (that DM32, that receiver chain). The model error
the fit leaves behind (residual) is reported so a bad fit is visible instead of silently trusted.
"""
from __future__ import annotations

import argparse
import json
import pathlib

import numpy as np

from . import acquire as A
from . import frames as F
from . import rx as R
from .trellis import Trellis

FS, SPS = F.FS, F.SPS


def load_sigmf(meta_path, offset_hz=None):
    from m17link_sdr import replay
    data, meta = replay._paths(meta_path)
    m = json.loads(meta.read_text(encoding="utf-8"))
    g = m["global"]
    rate = float(g["core:sample_rate"])
    dt = g.get("core:datatype", "ci16_le")
    raw = np.fromfile(data, "<i2" if dt == "ci16_le" else "<f4").astype(np.float32)
    if dt == "ci16_le":
        raw /= 32768.0
    z = raw.view(np.complex64)
    off = offset_hz if offset_hz is not None else g.get("m17link:offset_hz") or 0.0
    return z, rate, float(off), m


def _score(r: np.ndarray, ref: np.ndarray) -> float:
    """Coherent correlation with a free residual carrier frequency (FFT peak), normalised."""
    n = min(len(r), len(ref))
    x = r[:n] * np.conj(ref[:n])
    X = np.abs(np.fft.fft(x, 1 << 15))
    return float(X.max() / (np.linalg.norm(r[:n]) * np.linalg.norm(ref[:n]) + 1e-30))


def fit_model(r: np.ndarray, sym: np.ndarray, tau: int, start: F.TxModel = F.TxModel()) -> dict:
    """Coordinate descent on (dev_scale, alpha, lpf_hz) maximising the normalised coherent correlation of the burst
    with the modulated known symbols. Returns the fit and the score at nominal for comparison."""
    seg = r[tau:tau + (len(sym) + 8) * SPS]

    def sc(tx):
        ref, _ = F.tx_baseband(sym, tx)
        return _score(seg, ref)

    tx = start
    best = sc(tx)
    nominal = best
    grids = {"dev_scale": np.round(np.arange(0.80, 1.201, 0.01), 3), "alpha": np.round(np.arange(0.2, 1.001, 0.05), 3),
             "lpf_hz": np.array([0.0, 8000, 6000, 5000, 4000, 3000, 2400, 2000, 1500, 1000])}
    for _ in range(2):
        for k, g in grids.items():
            for v in g:
                t2 = F.TxModel(**{**tx.__dict__, k: float(v)})
                s = sc(t2)
                if s > best + 1e-6:
                    best, tx = s, t2
    return {"dev_scale": tx.dev_scale, "h": round(tx.dev_scale / 3.0, 4), "alpha": tx.alpha, "lpf_hz": tx.lpf_hz,
            "score_fit": round(best, 4), "score_nominal": round(nominal, 4)}


def residual_stats(r: np.ndarray, sym: np.ndarray, tau: int, tx: F.TxModel) -> dict:
    ref, _ = F.tx_baseband(sym, tx)
    n = min(len(ref), len(r) - tau)
    seg = r[tau:tau + n]
    x = seg * np.conj(ref[:n])
    X = np.fft.fft(x, 1 << 16)
    k = int(np.argmax(np.abs(X)))
    f = np.fft.fftfreq(1 << 16, 1 / FS)[k]
    t = np.arange(n)
    g = np.sum(x * np.exp(-2j * np.pi * f * t / FS)) / n
    e = seg - g * ref[:n] * np.exp(2j * np.pi * f * t / FS)
    evm = float(np.sqrt(np.mean(np.abs(e) ** 2) / np.mean(np.abs(g * ref[:n]) ** 2)))
    # slow phase wander: phase of block gains after removing the linear term
    B = 20 * SPS
    nb = n // B
    gb = (x * np.exp(-2j * np.pi * f * t / FS))[:nb * B].reshape(nb, B).sum(axis=1)
    ph = np.unwrap(np.angle(gb))
    p = np.polyfit(np.arange(nb), ph, 1)
    wander = float(np.degrees(np.std(ph - np.polyval(p, np.arange(nb)))))
    # timing drift: delay of each 40 ms block against the model (parabolic peak), slope in samples per second
    drifts = []
    for b in range(nb // 4):
        a = b * 4 * B
        s_ = seg[a:a + 4 * B]
        rf = (ref[:n] * np.exp(2j * np.pi * f * t / FS))[a:a + 4 * B]
        cc = [abs(np.vdot(rf, np.roll(s_, -d))) for d in (-2, -1, 0, 1, 2)]
        i = int(np.argmax(cc))
        if 0 < i < 4:
            den = cc[i - 1] - 2 * cc[i] + cc[i + 1]
            drifts.append((a + 2 * B) / FS + 0.0, ) if False else drifts.append(((a + 2 * B) / FS, (i - 2) + (0.0 if abs(den) < 1e-12 else 0.5 * (cc[i - 1] - cc[i + 1]) / den)))
    slope = None
    if len(drifts) >= 3:
        tt, dd = np.array(drifts).T
        slope = float(np.polyfit(tt, dd, 1)[0])
    return {"residual_cfo_hz": round(float(f), 2), "evm_pct": round(100 * evm, 2), "phase_wander_deg_rms": round(wander, 2),
            "timing_slope_samples_per_s": None if slope is None else round(slope, 3),
            "timing_slope_ppm_of_48k": None if slope is None else round(slope / FS * 1e6, 0),
            "note_timing": "burst is short: the slope's resolution is of the order of thousands of ppm; informative only for long bursts"}


def characterise(z, rate, offset_hz) -> dict:
    x48 = A.to_48k(z, rate, offset_hz)
    out = {"label": "FILE_REPLAY (analysis of a recording)", "bursts": []}
    tr = Trellis(4)
    for q in R.receive(x48, tr):
        d = q["det"]
        rec = {"acquired": True, "tau": int(d.tau + d.seg0), "cfo_hz": round(d.df_hz, 2), "sync_ratio": round(d.sync_ratio, 2),
               "lsf_ok": bool(q["info"].get("lsf_ok")), "text": R.body_to_text(q["body"]) if q["body"] else None}
        if q["body"] is not None and q["info"].get("lsf_ok"):
            # known symbols: re-encode the decoded burst with the core, so the whole transmitted sequence is known
            try:
                from m17link_sdr import synth
                body = q["body"]
                lsf = None
                rec["fit"] = "needs the LSF bytes of the burst: use characterise_known() with the decoded LSF"
            except Exception:  # noqa: BLE001
                pass
        out["bursts"].append(rec)
    return out


def characterise_known(z, rate, offset_hz, sym: np.ndarray) -> dict:
    """When the transmitted symbols are known (a decoded burst re-encoded, or the operator's known test message)."""
    x48 = A.to_48k(z, rate, offset_hz)
    acq = A.acquire(x48)
    res = []
    for det, y, cfo0 in acq:
        df_res = det.df_hz - cfo0
        n = np.arange(len(y))
        r = y * np.exp(-1j * (2 * np.pi * df_res / FS * (n - det.tau) + det.phase)) / max(det.amp, 1e-9)
        if abs(det.dtau) > 1e-3:
            X = np.fft.fft(r)
            f = np.fft.fftfreq(len(r), 1 / FS)
            r = np.fft.ifft(X * np.exp(2j * np.pi * f * det.dtau / FS))
        fit = fit_model(r, sym, det.tau)
        stats = residual_stats(r, sym, det.tau, F.TxModel(dev_scale=fit["dev_scale"], alpha=fit["alpha"], lpf_hz=fit["lpf_hz"]))
        res.append({"cfo_total_hz": round(det.df_hz, 2), "fit": fit, "residual": stats})
    return {"label": "FILE_REPLAY (analysis of a recording)", "bursts": res}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("recording")
    ap.add_argument("--offset-hz", type=float)
    ap.add_argument("--known-text", help="the exact SMS the operator sent (enables the model fit)")
    ap.add_argument("--src", default="4Z5ABC")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    z, rate, off, meta = load_sigmf(a.recording, a.offset_hz)
    if a.known_text:
        b = F.burst(a.known_text, src=a.src)
        rep = characterise_known(z, rate, off, b.sym)
    else:
        rep = characterise(z, rate, off)
    rep["recording"] = pathlib.Path(a.recording).name
    rep["sample_rate"] = rate
    s = json.dumps(rep, indent=1, ensure_ascii=False)
    print(s)
    if a.json:
        pathlib.Path(a.json).write_text(s, encoding="utf-8")


if __name__ == "__main__":
    main()
