# SPDX-License-Identifier: MIT
"""WAV in and out, resampling to 8 kHz, level, and splitting a recording at its pauses. numpy only."""
from __future__ import annotations

import struct

import numpy as np

FS = 8000
LEVEL_DB = -26.0                # active speech level of everything that goes into a codec and out of the lab, dB re full scale
PEAK = 32000


def read_wav(data):
    """-> float mono, sample rate. PCM 8/16/24/32 bit and float, any number of channels, WAVE_FORMAT_EXTENSIBLE too."""
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("הקובץ אינו WAV")
    i, fmt, pcm = 12, None, None
    while i + 8 <= len(data):
        tag, n = data[i:i + 4], struct.unpack("<I", data[i + 4:i + 8])[0]
        body = data[i + 8:i + 8 + n]
        if tag == b"fmt " and len(body) >= 16:
            fmt = struct.unpack("<HHIIHH", body[:16])
            if fmt[0] == 0xFFFE and len(body) >= 26:
                fmt = (struct.unpack("<H", body[24:26])[0], *fmt[1:])
        elif tag == b"data":
            pcm = body
            break
        i += 8 + n + (n & 1)
    if fmt is None or pcm is None:
        raise ValueError("קובץ ה־WAV חסר או קטוע")
    kind, ch, rate, _, _, bits = fmt
    if not ch or not 4000 <= rate <= 384000:
        raise ValueError(f"קצב דגימה {rate} לא נתמך")
    w = bits // 8
    pcm = pcm[:len(pcm) // (w * ch) * (w * ch)] if w else b""
    if kind == 3 and bits in (32, 64):
        x = np.frombuffer(pcm, f"<f{w}").astype(float)
    elif kind == 1 and bits == 8:
        x = (np.frombuffer(pcm, np.uint8).astype(float) - 128) / 128
    elif kind == 1 and bits in (16, 32):
        x = np.frombuffer(pcm, f"<i{w}") / 2.0 ** (bits - 1)
    elif kind == 1 and bits == 24:
        b = np.frombuffer(pcm, np.uint8).reshape(-1, 3).astype(np.int32)
        x = ((b[:, 0] | b[:, 1] << 8 | b[:, 2] << 16) ^ 0x800000) - 0x800000
        x = x / 2.0 ** 23
    else:
        raise ValueError(f"סוג WAV לא נתמך (קידוד {kind}, {bits} סיביות). יש לשמור כ־PCM רגיל")
    if not x.size or not np.isfinite(x).all():
        raise ValueError("בקובץ אין שמע תקין")
    return x.reshape(-1, ch).mean(1), rate


def wav_bytes(pcm, fs=FS):
    """16-bit mono with the smallest header there is: no name, no date, no comment."""
    b = np.asarray(pcm).astype("<i2").tobytes()
    return b"RIFF" + struct.pack("<I", 36 + len(b)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, fs, 2 * fs, 2, 16) + b"data" + struct.pack("<I", len(b)) + b


def to_8k(x, rate):
    """Windowed-sinc low-pass at 3.7 kHz and resampling at any ratio."""
    x = np.asarray(x, float)
    if rate == FS:
        return x
    fc, half = min(3700.0, 0.46 * rate) / rate, int(np.ceil(16 * max(1.0, rate / FS)))
    n = int(len(x) * FS // rate)
    x, out = np.pad(x, half + 1), np.zeros(n)
    k = np.arange(-half, half + 1)
    for s in range(0, n, 4096):
        t = np.arange(s, min(n, s + 4096)) * (rate / FS)
        i = np.floor(t).astype(int)
        d = k[None] - (t - i)[:, None]
        h = 2 * fc * np.sinc(2 * fc * d) * np.cos(np.pi * np.clip(d / (half + 1), -1, 1) / 2) ** 2
        out[s:s + len(t)] = (x[i[:, None] + k[None] + half + 1] * (h / h.sum(1, keepdims=True))).sum(1)
    return out


def _frames(x, n=160):
    f = np.asarray(x, float)
    f = f[:len(f) // n * n].reshape(-1, n)
    return np.sqrt((f ** 2).mean(1))


def active(x):
    """Which 20 ms frames hold speech: within 30 dB of the loud ones."""
    r = _frames(x)
    return r > max(np.percentile(r, 95) * 10 ** (-30 / 20), 1e-9) if r.size else np.zeros(0, bool)


def active_level(x):
    r = _frames(x)
    a = active(x)
    return float(np.sqrt((r[a] ** 2).mean())) if a.any() else 0.0


def to_pcm(x):
    """Any float signal -> int16 at the nominal level, with 100 ms of quiet around it. The level drops if a peak would clip."""
    x = np.asarray(x, float) - np.mean(x)
    lv = active_level(x)
    if lv < 1e-5:
        raise ValueError("ההקלטה שקטה מדי")
    g = min(32768 * 10 ** (LEVEL_DB / 20) / lv, PEAK / np.abs(x).max())
    return np.pad(np.round(x * g), 800).astype(np.int16)


def match(ref, clean, versions):
    """The level rule of the lab. Every codec gets one fixed gain, the one that brings its loss-free output of this clip to the level of ref;
    the same gain is used for its lossy versions, so that lost speech stays lost. If any version would clip, all versions of the clip and ref
    get quieter together. -> {key: int16}, {codec: gain in dB}. clean: {codec: pcm}, versions: {(codec, ...): pcm}; codec None is ref itself."""
    lv = active_level(ref)
    g = {None: 1.0, **{c: lv / max(active_level(y), 1e-9) for c, y in clean.items()}}
    top = max(float(np.abs(y.astype(float)).max()) * g[k[0]] for k, y in versions.items())
    s = min(1.0, PEAK / max(top, 1.0))
    return ({k: np.round(y * (g[k[0]] * s)).astype(np.int16) for k, y in versions.items()},
            {c: round(20 * float(np.log10(v)), 2) for c, v in g.items() if c})


def split(x, fs, lo=3.0, hi=7.5, pause=0.3):
    """Cut a long recording at its pauses into pieces of lo..hi seconds. -> [(start, end)] in samples."""
    if len(x) <= hi * 1.3 * fs:
        return [(0, len(x))]
    n = fs // 50
    r = _frames(x, n)
    quiet = r < max(np.percentile(r, 95) * 10 ** (-28 / 20), 1e-9)
    cuts, run = [], 0
    for i, q in enumerate(np.append(quiet, False)):
        if q:
            run += 1
            continue
        if run * .02 >= pause:
            cuts.append((i - run / 2) * n)
        run = 0
    out, start = [], 0
    for c in [*cuts, len(x)]:
        while c - start > hi * 1.3 * fs:                    # no pause for a long time: cut anyway
            out.append((int(start), int(start + hi * fs)))
            start += hi * fs
        if c - start >= lo * fs:
            out.append((int(start), int(c)))
            start = c
    return out or [(0, len(x))]
