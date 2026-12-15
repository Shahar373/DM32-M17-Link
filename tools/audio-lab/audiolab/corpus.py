# SPDX-License-Identifier: MIT
"""Reproducible synthetic test corpus (Phase 22A.4).

Everything here is generated from a fixed seed by code in this file: no recording of any person is used, no voice is
imitated, and the output is MIT-licensed like the code. The "speech" is a source-filter vowel synthesiser (Rosenberg
glottal pulses through formant resonators, syllable envelopes, pitch contours, fricative noise bursts). It exercises a
speech codec's pitch, voicing and spectral-envelope paths, but it is NOT human speech: words, numbers and Hebrew
cannot be synthesised this way. For those, see RECORDING_SCRIPT_HE.md / RECORDING_SCRIPT_EN.md (owner recordings,
kept local) and the optional local reference samples of the Codec 2 project (corpus_sources()).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import CODEC_RATE

FS = CODEC_RATE

# (F1, F2, F3) Hz, bandwidths (Hz) for a handful of vowels: an adult "male" tract; "female" scales by 1.17
VOWELS = {
    "a": (730, 1090, 2440), "e": (530, 1840, 2480), "i": (270, 2290, 3010),
    "o": (570, 840, 2410), "u": (300, 870, 2240),
}
BW = (90, 110, 170)


def _resonator(x: np.ndarray, f: float, bw: float) -> np.ndarray:
    r = np.exp(-np.pi * bw / FS)
    c = 2 * r * np.cos(2 * np.pi * f / FS)
    d = -r * r
    g = 1 - c - d
    y = np.zeros_like(x)
    y1 = y2 = 0.0
    for i, v in enumerate(x):
        y0 = g * v + c * y1 + d * y2
        y[i] = y0
        y2, y1 = y1, y0
    return y


def _glottal(f0: np.ndarray, rng: np.random.Generator, jitter: float = 0.004) -> np.ndarray:
    """Rosenberg pulse train following an f0 contour (Hz per sample)."""
    out = np.zeros(f0.size)
    phase = 0.0
    for i, f in enumerate(f0):
        if f <= 0:
            phase = 0.0
            continue
        phase += f * (1 + jitter * rng.standard_normal()) / FS
        p = phase % 1.0
        if p < 0.4:
            out[i] = 0.5 * (1 - np.cos(np.pi * p / 0.4))
        elif p < 0.56:
            out[i] = np.cos(np.pi * (p - 0.4) / 0.32)
    d = np.diff(out, prepend=0.0)  # derivative: lip radiation
    return d


def synth_speech(seconds: float, *, f0: float = 115.0, female: bool = False, rate: float = 4.0, level_db: float = -20,
                 seed: int = 1) -> np.ndarray:
    """Speech-like syllables: voiced vowels with a falling-rising pitch contour and noise onsets."""
    rng = np.random.default_rng(seed)
    n = int(seconds * FS)
    scale = 1.17 if female else 1.0
    f0c = np.zeros(n)
    env = np.zeros(n)
    fric = np.zeros(n)
    vowel_track = np.empty(n, dtype=object)
    syl = int(FS / rate)
    t = 0
    keys = list(VOWELS)
    while t < n:
        L = int(syl * rng.uniform(0.75, 1.25))
        gap = int(L * rng.uniform(0.1, 0.25))
        v = min(L - gap, n - t)
        if v <= 0:
            break
        k = np.arange(v)
        contour = f0 * (1 + 0.12 * np.sin(np.pi * k / v) - 0.08 * k / v) * rng.uniform(0.92, 1.08)
        f0c[t:t + v] = contour
        a = np.minimum(1, np.minimum(k / (0.15 * v + 1), (v - k) / (0.25 * v + 1)))
        env[t:t + v] = a ** 1.5
        on = min(int(0.04 * FS), v)
        if rng.random() < 0.5:
            fric[t:t + on] = np.hanning(2 * on)[:on] * 0.6
        vowel_track[t:t + L] = keys[rng.integers(len(keys))]
        t += L
        if rng.random() < 0.12:  # a pause between words
            t += int(FS * rng.uniform(0.15, 0.35))
    vowel_track[vowel_track == None] = "a"  # noqa: E711
    src = _glottal(f0c, rng) * env
    y = np.zeros(n)
    # piecewise-constant formants per syllable segment (segments are long enough for the resonators to settle)
    bounds = [0] + [i for i in range(1, n) if vowel_track[i] != vowel_track[i - 1]] + [n]
    for s, e in zip(bounds[:-1], bounds[1:]):
        seg = src[max(0, s - 200):e]
        fs3 = VOWELS[vowel_track[s]]
        acc = np.zeros(seg.size)
        for f, b, g in zip(fs3, BW, (1.0, 0.6, 0.3)):
            acc += g * _resonator(seg, f * scale, b)
        y[s:e] = acc[seg.size - (e - s):]
    noise = rng.standard_normal(n) * fric
    noise = np.convolve(noise, [1, -0.9], mode="same")  # bright fricative
    y = y + 0.15 * noise * (np.max(np.abs(y)) + 1e-9)
    return _set_level(y, level_db)


def _set_level(y: np.ndarray, level_db: float) -> np.ndarray:
    """Set the active-speech RMS to level_db dBFS (frames above the median energy)."""
    fr = y[: y.size // 160 * 160].reshape(-1, 160)
    e = np.sqrt(np.mean(fr ** 2, axis=1))
    act = e[e > np.median(e)] if e.size else e
    rms = float(np.sqrt(np.mean(act ** 2))) if act.size else 0.0
    return y * (10 ** (level_db / 20) / rms) if rms > 0 else y


def pink_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    w = rng.standard_normal(n)
    f = np.fft.rfft(w)
    k = np.arange(f.size)
    k[0] = 1
    p = np.fft.irfft(f / np.sqrt(k), n)
    return p / (np.std(p) + 1e-12)


def office_noise(n: int, seed: int = 7) -> np.ndarray:
    """Synthetic office: HVAC rumble + pink noise + faint keyboard clicks + distant unintelligible 'babble'."""
    rng = np.random.default_rng(seed)
    t = np.arange(n) / FS
    hvac = 0.4 * np.sin(2 * np.pi * 50 * t) + 0.2 * np.sin(2 * np.pi * 100 * t)
    pk = pink_noise(n, rng)
    clicks = np.zeros(n)
    for c in rng.integers(0, max(1, n - 40), size=max(1, n // 2400)):
        clicks[c:c + 40] += rng.standard_normal(40) * np.exp(-np.arange(40) / 6)
    babble = sum(synth_speech(n / FS, f0=rng.uniform(100, 220), female=bool(i % 2), seed=100 + i, level_db=-30)
                 for i in range(3))
    y = 0.3 * hvac + pk + 0.8 * clicks + 3 * babble / (np.std(babble) + 1e-12)
    return y / (np.std(y) + 1e-12)


def outdoor_noise(n: int, seed: int = 11) -> np.ndarray:
    """Synthetic outdoor: gusting wind (low-passed, amplitude-modulated noise) + traffic rumble."""
    rng = np.random.default_rng(seed)
    w = np.cumsum(rng.standard_normal(n))
    w = w - np.convolve(w, np.ones(400) / 400, mode="same")     # brown noise without drift
    gust = 0.6 + 0.4 * np.sin(2 * np.pi * 0.3 * np.arange(n) / FS + rng.uniform(0, 6))
    traffic = np.convolve(rng.standard_normal(n), np.ones(30) / 30, mode="same")
    y = w / (np.std(w) + 1e-12) * gust + 0.7 * traffic / (np.std(traffic) + 1e-12)
    return y / (np.std(y) + 1e-12)


def mix_at_snr(speech: np.ndarray, noise: np.ndarray, snr_db: float) -> np.ndarray:
    fr = speech[: speech.size // 160 * 160].reshape(-1, 160)
    e = np.sqrt(np.mean(fr ** 2, axis=1))
    act = e[e > np.median(e)]
    s_rms = float(np.sqrt(np.mean(act ** 2)))
    n = noise[: speech.size] / (np.std(noise[: speech.size]) + 1e-12)
    return speech + n * s_rms * 10 ** (-snr_db / 20)


@dataclass
class Item:
    id: str
    title: str
    title_he: str
    category: str
    make: object
    note: str = ""


def _items() -> list[Item]:
    def sp(sec, **k):
        return lambda: synth_speech(sec, **k)

    def noisy(kind, snr):
        def f():
            s = synth_speech(6, seed=3)
            n = office_noise(s.size) if kind == "office" else outdoor_noise(s.size)
            return mix_at_snr(s, n, snr)
        return f

    def clipped():
        s = synth_speech(5, seed=4, level_db=-6)
        return np.clip(s * 4.0, -1.0, 32767 / 32768)

    def silence():
        return np.zeros(3 * FS)

    def low_noise_silence():
        return 10 ** (-60 / 20) * pink_noise(3 * FS, np.random.default_rng(5))

    def tones():
        t = np.arange(4 * FS) / FS
        f = 100 * (35 ** (t / 4))                     # 100 Hz .. 3.5 kHz log sweep
        return 0.25 * np.sin(2 * np.pi * np.cumsum(f) / FS)

    return [
        Item("demo_male", "Synthetic voice, male-range pitch (demo)", "קול סינתטי, גובה צליל גברי (הדגמה)", "speech",
             sp(6, f0=115, seed=1)),
        Item("female", "Synthetic voice, female-range pitch", "קול סינתטי, גובה צליל נשי", "speech",
             sp(6, f0=210, female=True, seed=2)),
        Item("slow", "Slow syllable rate (2.5/s)", "קצב הברות איטי", "speech", sp(6, rate=2.5, seed=21)),
        Item("fast", "Fast syllable rate (7/s)", "קצב הברות מהיר", "speech", sp(6, rate=7.0, seed=22)),
        Item("low_volume", "Low-volume speech (-42 dBFS)", "דיבור בעוצמה נמוכה", "level", sp(5, level_db=-42, seed=23)),
        Item("high_volume", "High-volume speech (-6 dBFS)", "דיבור בעוצמה גבוהה", "level", sp(5, level_db=-6, seed=24)),
        Item("clipped", "Clipped speech (overdriven input)", "דיבור קטוע (עומס יתר)", "level", clipped),
        Item("office_10db", "Speech + synthetic office noise, SNR 10 dB", "דיבור + רעש משרד, SNR 10 dB", "noise",
             noisy("office", 10)),
        Item("outdoor_5db", "Speech + synthetic outdoor noise, SNR 5 dB", "דיבור + רעש חוץ, SNR 5 dB", "noise",
             noisy("outdoor", 5)),
        Item("silence", "Digital silence", "שקט דיגיטלי", "silence", silence),
        Item("noise_floor", "Near-silence (-60 dBFS pink noise)", "כמעט שקט (רעש ‎-60 dBFS)", "silence",
             low_noise_silence),
        Item("short", "Short phrase (1.2 s)", "משפט קצר", "length", sp(1.2, seed=25)),
        Item("long", "Long passage (30 s)", "קטע ארוך (30 שניות)", "length", sp(30, seed=26)),
        Item("sweep", "Sine sweep 100 Hz - 3.5 kHz (not speech)", "סריקת תדר (לא דיבור)", "test", tones),
    ]


ITEMS = {i.id: i for i in _items()}


def generate(item_id: str) -> np.ndarray:
    if item_id not in ITEMS:
        raise KeyError(f"unknown corpus item {item_id!r}")
    y = np.asarray(ITEMS[item_id].make(), dtype=np.float64)
    return np.clip(y, -1.0, 1.0)


def corpus_sources() -> list[dict]:
    """Optional local sources that are NOT committed: Codec 2's own sample recordings (fetched with the pinned
    reference by research/codec2/fetch.sh) and owner recordings in tools/audio-lab/recordings/."""
    here = Path(__file__).resolve().parents[1]
    raw = here.parents[1] / "research" / "codec2" / "_work" / "codec2" / "raw"
    out = []
    for name in ("hts1a", "hts2a", "kristoff", "ve9qrp_10s"):
        p = raw / f"{name}.raw"
        if p.exists():
            out.append({"id": f"codec2:{name}", "path": str(p), "kind": "raw_s16_8k",
                        "licence": "LGPL-2.1 Codec 2 test vector; used locally, not redistributed by this project"})
    rec = here / "recordings"
    if rec.is_dir():
        for p in sorted(rec.glob("*.wav")):
            out.append({"id": f"local:{p.stem}", "path": str(p), "kind": "wav",
                        "licence": "owner recording, local only"})
    return out


def write_corpus(dest: Path) -> list[Path]:
    from .wavio import write_wav
    paths = []
    for k in ITEMS:
        paths.append(write_wav(Path(dest) / f"{k}.wav", generate(k), FS))
    return paths
