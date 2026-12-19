# SPDX-License-Identifier: MIT
"""Audio conversion and measurement: OGG/Opus <-> 8 kHz mono PCM (ffmpeg), level checks, normalisation.

All PCM here is signed 16-bit little-endian, mono, 8000 Hz: what Codec 2 consumes and produces. Perceptual quality is
NOT measured (no MOS, no intelligibility score); only objective, labelled quantities are reported."""
from __future__ import annotations

import shutil
import subprocess

import numpy as np

RATE = 8000
FS16 = 32767


class AudioError(RuntimeError):
    pass


def ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def _run(args: list[str], data: bytes, timeout: float = 60.0) -> bytes:
    exe = ffmpeg()
    if not exe:
        raise AudioError("ffmpeg not found")
    p = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-nostdin", *args], input=data,
                       capture_output=True, timeout=timeout)
    if p.returncode:
        raise AudioError(p.stderr.decode(errors="replace").strip()[-300:] or f"ffmpeg exit {p.returncode}")
    return p.stdout


def decode_to_pcm(data: bytes, max_seconds: float | None = None) -> np.ndarray:
    """Any container ffmpeg understands (OGG/Opus from Telegram, WAV) -> int16 mono 8 kHz. `max_seconds` truncates
    in ffmpeg itself, so an oversized message is never fully decoded into memory."""
    args = ["-i", "pipe:0"]
    if max_seconds:
        args += ["-t", f"{max_seconds:.3f}"]
    args += ["-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"]
    out = _run(args, data)
    return np.frombuffer(out, dtype="<i2").copy()


def probe_duration(data: bytes) -> float:
    """Decoded duration in seconds without keeping the PCM."""
    return len(decode_to_pcm(data)) / RATE


def pcm_to_wav(pcm: np.ndarray, rate: int = RATE) -> bytes:
    import io
    import wave
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.asarray(pcm, "<i2").tobytes())
    return b.getvalue()


def wav_to_pcm(data: bytes) -> np.ndarray:
    return decode_to_pcm(data)


def pcm_to_ogg_opus(pcm: np.ndarray, bitrate: str = "24k") -> bytes:
    """8 kHz PCM -> OGG/Opus for Telegram sendVoice. Opus is coded at 48 kHz (ffmpeg resamples); the stream is
    narrowband content in a wideband container, which is what the Codec 2 path delivers anyway."""
    raw = np.asarray(pcm, "<i2").tobytes()
    enc = ["-c:a", "libopus"] if _has_encoder("libopus") else ["-c:a", "opus", "-strict", "-2"]
    return _run(["-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "pipe:0", "-ar", "48000", *enc,
                 "-b:a", bitrate, "-f", "ogg", "pipe:1"], raw)


_ENC: dict[str, bool] = {}


def _has_encoder(name: str) -> bool:
    if name not in _ENC:
        exe = ffmpeg()
        out = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout if exe else ""
        _ENC[name] = any(line.split()[1:2] == [name] for line in out.splitlines() if line[:2] == " A")
    return _ENC[name]


# ---- measurements ---------------------------------------------------------------------------------------------------
def dbfs(x: float) -> float:
    return -120.0 if x <= 0 else float(20 * np.log10(x / FS16))


def analyze(pcm: np.ndarray, clip_level: int = 32000, silence_dbfs: float = -50.0) -> dict:
    """Peak, RMS, DC offset, clipped samples and the fraction of 20 ms blocks below `silence_dbfs`."""
    x = np.asarray(pcm, np.float64)
    if x.size == 0:
        return {"samples": 0, "seconds": 0.0, "peak_dbfs": -120.0, "rms_dbfs": -120.0, "dc": 0.0, "clipped": 0,
                "silence_fraction": 1.0}
    blocks = x[: len(x) // 160 * 160].reshape(-1, 160) if len(x) >= 160 else x.reshape(1, -1)
    brms = np.sqrt(np.mean(blocks ** 2, axis=1))
    return {"samples": int(x.size), "seconds": round(x.size / RATE, 3), "peak_dbfs": round(dbfs(np.max(np.abs(x))), 1),
            "rms_dbfs": round(dbfs(float(np.sqrt(np.mean(x ** 2)))), 1), "dc": round(float(np.mean(x)), 1),
            "clipped": int(np.sum(np.abs(x) >= clip_level)),
            "silence_fraction": round(float(np.mean([dbfs(r) < silence_dbfs for r in brms])), 3)}


def normalize(pcm: np.ndarray, target_peak_dbfs: float = -3.0, max_gain_db: float = 12.0,
              min_active_dbfs: float = -60.0) -> tuple[np.ndarray, dict]:
    """Remove DC, then scale so the peak sits at `target_peak_dbfs`. Gain is capped at `max_gain_db` (so a noise-only
    clip is not blown up) and a clip quieter than `min_active_dbfs` is left alone. Returns (pcm, info)."""
    x = np.asarray(pcm, np.float64)
    if x.size == 0:
        return np.asarray(pcm, "<i2"), {"gain_db": 0.0, "applied": False}
    x = x - np.mean(x)
    peak = float(np.max(np.abs(x)))
    if dbfs(peak) < min_active_dbfs:
        return np.clip(x, -FS16, FS16).astype("<i2"), {"gain_db": 0.0, "applied": False, "reason": "too quiet"}
    gain_db = min(max_gain_db, target_peak_dbfs - dbfs(peak))
    y = np.clip(np.round(x * 10 ** (gain_db / 20)), -FS16, FS16).astype("<i2")
    return y, {"gain_db": round(gain_db, 2), "applied": True}


def trim_silence(pcm: np.ndarray, threshold_dbfs: float = -45.0, keep_ms: int = 100) -> np.ndarray:
    """Cut leading and trailing silence (20 ms blocks), keeping `keep_ms` of margin; a silent clip stays unchanged."""
    x = np.asarray(pcm, "<i2")
    n = len(x) // 160
    if n == 0:
        return x
    r = np.sqrt(np.mean(x[: n * 160].astype(np.float64).reshape(n, 160) ** 2, axis=1))
    act = np.nonzero([dbfs(v) >= threshold_dbfs for v in r])[0]
    if act.size == 0:
        return x
    keep = keep_ms // 20
    a, b = max(0, act[0] - keep), min(n, act[-1] + 1 + keep)
    return x[a * 160:b * 160 if b < n else len(x)]


def best_lag_correlation(ref: np.ndarray, test: np.ndarray, max_lag: int = 400) -> dict:
    """Objective similarity after removing a constant delay: peak normalised cross-correlation and the lag (samples).
    Codec 2 is lossy and its decoder is not bit-deterministic, so 1.0 is never expected for PCM."""
    a, b = np.asarray(ref, np.float64), np.asarray(test, np.float64)
    n = min(len(a), len(b))
    if n < 2 * max_lag:
        return {"corr": None, "lag": None}
    a, b = a[:n] - a[:n].mean(), b[:n] - b[:n].mean()
    best = (-2.0, 0)
    for lag in range(-max_lag, max_lag + 1, 4):
        s = a[max(0, lag):n + min(0, lag)], b[max(0, -lag):n - max(0, lag)]
        d = np.linalg.norm(s[0]) * np.linalg.norm(s[1])
        c = float(np.dot(*s) / d) if d else 0.0
        best = max(best, (c, lag))
    return {"corr": round(best[0], 4), "lag": best[1]}


def log_spectral_distance_db(ref: np.ndarray, test: np.ndarray, lo: float = 100.0, hi: float = 3400.0,
                             floor_dbfs: float = -60.0) -> float | None:
    """Mean RMS difference (dB) of the 100-3400 Hz log magnitude spectra over 32 ms frames (hop 16 ms) where both
    signals are above `floor_dbfs`. Phase-blind, so it suits vocoders (Codec 2 does not preserve the waveform).
    0 dB = identical spectra. An objective distance, NOT a quality or intelligibility score."""
    a, b = np.asarray(ref, np.float64), np.asarray(test, np.float64)
    n, w = min(len(a), len(b)), 256
    if n < w:
        return None
    win, f = np.hanning(w), np.fft.rfftfreq(w, 1 / RATE)
    band = (f >= lo) & (f <= hi)
    d = []
    for i in range(0, n - w + 1, 128):
        x, y = a[i:i + w], b[i:i + w]
        if dbfs(np.sqrt(np.mean(x ** 2))) < floor_dbfs or dbfs(np.sqrt(np.mean(y ** 2))) < floor_dbfs:
            continue
        X = 20 * np.log10(np.abs(np.fft.rfft(x * win))[band] + 1e-3)
        Y = 20 * np.log10(np.abs(np.fft.rfft(y * win))[band] + 1e-3)
        d.append(np.sqrt(np.mean((X - Y) ** 2)))
    return round(float(np.mean(d)), 2) if d else None


def spectral_centroid_hz(pcm: np.ndarray) -> float:
    x = np.asarray(pcm, np.float64)
    if x.size < 256:
        return 0.0
    sp = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    return round(float(np.sum(f * sp) / max(np.sum(sp), 1e-9)), 1)


def spectrogram_png(pcm: np.ndarray, path: str, title: str = "") -> bool:
    """Optional spectrogram (matplotlib if installed); returns False when it is not."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    fig, ax = plt.subplots(figsize=(7, 3))
    ax.specgram(np.asarray(pcm, np.float64), NFFT=256, Fs=RATE, noverlap=128)
    ax.set_title(title)
    fig.savefig(path, dpi=90, bbox_inches="tight")
    plt.close(fig)
    return True
