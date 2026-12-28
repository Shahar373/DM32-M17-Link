# SPDX-License-Identifier: MIT
"""IQ recordings from SDR programs, offline. One entry: load(path). Nothing is guessed silently: what the file does not say is None or an issue.

  .wav            RIFF, RF64 or BW64; two channels; 8, 16, 24, 32 bit integer or 32 bit float. Walks the chunks, whatever their order; the center frequency comes
                  from an "auxi" chunk (layout: SpectraVue manual 3.18, section 5.1) when there is one. First channel = I
  .sigmf-meta     SigMF: c + f32, f64, i32, i16, i8, u8 + _le or _be, one channel (key names: schema of the sigmf 1.16.1 package)
  anything else   raw interleaved samples, only with a sidecar NAME.json: {"sample_format": "cs16le", "sample_rate_hz": ..., "center_frequency_hz": ..., "iq_order": "IQ"}

Amplitude is a share of the file's full scale (dBFS). It is NOT power at the antenna: gain settings are carried beside the samples and never applied."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import struct
from fractions import Fraction
from pathlib import Path

import numpy as np
from scipy import signal

from .capture import Issue

RAW = {"cs16le": "<i2", "cs16be": ">i2", "cf32le": "<f4", "cf32be": ">f4", "cs8": "i1", "cu8": "u1", "cs32le": "<i4", "cf64le": "<f8"}
MOST = 120_000_000                                          # samples read at once: 1 GB in memory
SETTINGS = ("gain", "attenu", "agc", "lna", "if_gain", "antenna", "calib", "reference", "ppm", "bandwidth")


@dataclasses.dataclass
class Iq:
    z: np.ndarray                                           # complex64, 1.0 = full scale of the file's format
    rate: float
    center: float | None
    kind: str
    issues: list
    meta: dict                                              # everything the file said, unchanged
    settings: dict                                          # gain and calibration remarks, NOT applied to z
    label: str = "UNKNOWN"
    start_utc: str | None = None
    gaps: list = dataclasses.field(default_factory=list)
    clipped: int = 0                                        # numbers at the end of the scale
    path: str = ""
    total: int = 0                                          # samples in the file

    @property
    def ok(self):
        return not any(i.level == "error" for i in self.issues)

    def segments(self, least=1):
        cut = [0, *sorted({g[0] for g in self.gaps if 0 < g[0] < self.z.size}), self.z.size]
        return [(a, b) for a, b in zip(cut, cut[1:]) if b - a >= max(1, least)]


def _take(path, at, size, dt, start, seconds, rate, issues, order="IQ", trailing=0):
    """Interleaved pairs of dt at byte `at` -> z, clipped count, total pairs. Big files are mapped, only the wanted stretch is read."""
    w = 3 if dt == "s24" else np.dtype(dt).itemsize
    have = path.stat().st_size - at - trailing
    if size is None or size > have:
        if size is not None:
            issues.append(Issue("error" if size - have > 2 * w else "warning", "truncated", f"the header promises {size} bytes of samples, the file has {have}: cut short"))
        size = have
    n = max(size, 0) // (2 * w)
    if size % (2 * w):
        issues.append(Issue("warning", "truncated", "the data does not end on a whole I/Q pair"))
    a = min(n, int(start * rate))
    b = n if seconds is None else min(n, a + int(seconds * rate))
    if b - a > MOST:
        b = a + MOST
        issues.append(Issue("warning", "long", f"only {MOST / rate:.0f} s are read at once at this sample rate. Record at a lower rate, or choose the start by hand"))
    if a or b < n:
        issues.append(Issue("note", "shortened", f"samples {a} to {b} of {n} are used"))
    if b <= a:
        return np.zeros(0, np.complex64), 0, n
    m = np.memmap(path, np.uint8, "r", at + a * 2 * w, ((b - a) * 2 * w,))
    if dt == "s24":
        q = m.reshape(-1, 3).astype(np.int32)
        v, top = ((q[:, 0] | q[:, 1] << 8 | q[:, 2] << 16) << 8 >> 8).astype(np.float32), 2. ** 23
    else:
        v = np.frombuffer(m, dt)
        k = np.dtype(dt)
        top = {"f": 1., "i": 2. ** (8 * k.itemsize - 1), "u": 2. ** (8 * k.itemsize - 1)}[k.kind]
        v = v.astype(np.float32) - (np.float32(top - .5) if k.kind == "u" else 0)          # 127.5 is the middle of 8 bit unsigned
    if not np.isfinite(v).all():
        issues.append(Issue("error", "not-a-number", "the samples hold NaN or infinity: wrong format or byte order"))
        v = np.nan_to_num(v, posinf=0, neginf=0)
    if top == 1 and v.size and np.abs(v).max() > 1.001:
        issues.append(Issue("warning", "scale", f"float samples up to {np.abs(v).max():.3g}: full scale is not 1 and not stated. Levels are relative, and clipping cannot be seen"))
        top = float(np.abs(v).max())
        lim = np.inf
    else:
        lim = top - 1.5 if top > 1 else .99999
    c = int((np.abs(v) >= lim).sum())
    p = (v / np.float32(top)).reshape(-1, 2)
    z = np.empty(len(p), np.complex64)
    z.real, z.imag = (p[:, 0], p[:, 1]) if order == "IQ" else (p[:, 1], p[:, 0])
    return z, c, n


def _auxi(b):
    """SpectraVue's block: two SYSTEMTIMEs, then 32 bit words starting with the center frequency."""
    if len(b) < 52:
        return {}
    t = struct.unpack("<16H", b[:32])

    def when(v):
        ok = 1990 <= v[0] <= 2100 and 1 <= v[1] <= 12 and 1 <= v[3] <= 31 and v[4] < 24 and v[5] < 60 and v[6] < 60
        return f"{v[0]:04}-{v[1]:02}-{v[3]:02}T{v[4]:02}:{v[5]:02}:{v[6]:02}.{v[7]:03}" if ok else None
    f, ad, i_f, bw, off = struct.unpack("<5I", b[32:52])
    return dict(start=when(t[:8]), stop=when(t[8:]), center_frequency_hz=f, ad_frequency_hz=ad, if_frequency_hz=i_f, bandwidth_hz=bw, iq_offset_milli=off)


def wav(path, start=0., seconds=None, order="IQ"):
    path, iss, meta = Path(path), [], {}
    n, size, aux, at, fmt, big = path.stat().st_size, None, {}, None, None, None
    with open(path, "rb") as f:
        h = f.read(12)
        if len(h) < 12 or h[:4] not in (b"RIFF", b"RF64", b"BW64") or h[8:] != b"WAVE":
            raise ValueError(f"{path.name} is not a WAV file" + (" (big-endian RIFX is not supported)" if h[:4] == b"RIFX" else ""))
        meta["container"] = h[:4].decode()
        p, chunks = 12, []
        while p + 8 <= n and len(chunks) < 1000:
            f.seek(p)
            i, k = struct.unpack("<4sI", f.read(8))
            chunks.append(i.decode("latin1"))
            if i == b"ds64":
                b = f.read(min(k, 28))
                if len(b) >= 16:
                    big = struct.unpack("<Q", b[8:16])[0]
            elif i == b"fmt ":
                b = f.read(min(k, 64))
                if len(b) >= 16:
                    fmt = list(struct.unpack("<HHIIHH", b[:16]))
                    if fmt[0] == 0xFFFE and len(b) >= 26:
                        fmt[0] = struct.unpack("<H", b[24:26])[0]
            elif i == b"auxi":
                aux = _auxi(f.read(min(k, 256)))
            elif i == b"data":
                at = p + 8
                size = big if k == 0xFFFFFFFF and big is not None else k
                if (k == 0xFFFFFFFF and big is None) or (not size and n - at >= 4):
                    size = None
                    iss.append(Issue("warning", "size", "the data size was never filled in (recording not closed?): the rest of the file is taken"))
                if size is None or p + 8 + size + 8 > n:
                    break
                k = size
            p += 8 + k + (k & 1)
    meta["chunks"], meta["auxi"] = chunks, aux
    if fmt is None or at is None:
        raise ValueError(f"{path.name}: no {'format' if fmt is None else 'data'} chunk (found {chunks})")
    code, ch, rate, byterate, align, bits = fmt
    meta.update(format_code=code, channels=ch, bits=bits)
    dt = {(1, 8): "u1", (1, 16): "<i2", (1, 24): "s24", (1, 32): "<i4", (3, 32): "<f4", (3, 64): "<f8"}.get((code, bits))
    if dt is None:
        raise ValueError(f"{path.name}: WAV format code {code} with {bits} bits is not supported")
    if ch != 2:
        raise ValueError(f"{path.name}: {ch} channel(s). An IQ recording has two, I and Q; this looks like an audio recording")
    if not rate:
        raise ValueError(f"{path.name}: sample rate is zero")
    if align != ch * bits // 8:
        iss.append(Issue("warning", "header", f"block size {align} does not fit {ch} x {bits} bits"))
    z, c, total = _take(path, at, size, dt, start, seconds, rate, iss, order)
    fc = aux.get("center_frequency_hz") or None
    if fc is None:
        iss.append(Issue("warning", "center", "the file does not say its center frequency: give it by hand (it is not taken from the file name)"))
        m = re.search(r"(\d{8,10})\s*[Hh][Zz]", path.stem)
        if m:
            meta["name_suggests_hz"] = int(m[1])
    iss.append(Issue("note", "iq-order", "WAV: first channel taken as I. The samples cannot prove it; a known signal or a paired DM32 recording can"))
    return Iq(z, float(rate), float(fc) if fc else None, f"WAV {meta['container']}, {bits} bit {'float' if code == 3 else 'integer'}", iss, meta, {k: v for k, v in aux.items() if k in ("ad_frequency_hz", "bandwidth_hz") and v}, "UNKNOWN", aux.get("start"), [], c, str(path), total)


def _digest(path, kind):
    h = hashlib.new(kind)
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def _label(text):
    t = text.lower()
    return "SYNTHETIC" if "synth" in t or "simul" in t else "UNKNOWN"


def sigmf(path, start=0., seconds=None, order="IQ"):
    p = Path(path)
    p = p if p.suffix == ".sigmf-meta" else p.with_suffix(".sigmf-meta")
    m, iss = json.loads(p.read_text("utf-8")), []
    g, caps = m.get("global", {}), sorted(m.get("captures") or [{}], key=lambda c: c.get("core:sample_start", 0))
    k = re.fullmatch(r"(c|r)(f64|f32|i32|i16|i8|u8)(_le|_be)?", str(g.get("core:datatype")))
    if not k or k[1] != "c" or (k[3] is None and k[2] not in ("i8", "u8")):
        raise ValueError(f"{p.name}: core:datatype {g.get('core:datatype')!r} is not a supported complex format")
    if g.get("core:num_channels", 1) != 1:
        raise ValueError(f"{p.name}: {g['core:num_channels']} channels; one receiver per file is supported")
    rate = g.get("core:sample_rate")
    if not isinstance(rate, (int, float)) or rate <= 0:
        raise ValueError(f"{p.name}: no core:sample_rate")
    dt = {"_be": ">", "_le": "<", None: ""}[k[3]] + k[2][0] + str(int(k[2][1:]) // 8)
    d = p.with_suffix(".sigmf-data")
    if not d.exists():
        raise ValueError(f"{d.name} is missing")
    if any(c.get("core:header_bytes") for c in caps[1:]):
        raise ValueError(f"{p.name}: header bytes in the middle of the data are not supported")
    z, c, total = _take(d, int(caps[0].get("core:header_bytes", 0) or 0), None, dt, start, seconds, rate, iss, order, int(g.get("core:trailing_bytes", 0) or 0))
    if len({c_.get("core:frequency") for c_ in caps}) > 1:
        iss.append(Issue("error", "retuned", "the center frequency changes inside the recording: cut it into one file per frequency"))
    a = int(start * rate)
    gaps = []
    for q, c1 in zip(caps, caps[1:]):                                          # a new capture segment is a break; global_index says how long
        s0, s1 = q.get("core:sample_start", 0), c1.get("core:sample_start", 0)
        i0, i1 = q.get("core:global_index"), c1.get("core:global_index")
        gaps.append((s1 - a, None if i0 is None or i1 is None else int(i1 - i0 - (s1 - s0))))
    if g.get("core:sha512"):
        if _digest(d, "sha512") != str(g["core:sha512"]).lower():
            iss.append(Issue("error", "hash", "SHA-512 of the data differs from the metadata"))
    s = {k_: v for k_, v in {**g, **caps[0]}.items() if any(w in k_.lower() for w in SETTINGS)}
    fc = caps[0].get("core:frequency")
    if fc is None:
        iss.append(Issue("warning", "center", "the metadata does not say the center frequency"))
    lab = str(g.get("m17link:label") or g.get("core:description") or "")
    return Iq(z, float(rate), fc, f"SigMF {k[0]}", iss, m, s, _label(lab), caps[0].get("core:datetime"), [q for q in gaps if 0 < q[0] < z.size], c, str(p), total)


def raw(path, start=0., seconds=None, order=None):
    p = Path(path)
    j = next((q for q in (p.with_suffix(".json"), Path(str(p) + ".json")) if q.exists()), None)
    if j is None:
        raise ValueError(f"{p.name}: raw samples need a sidecar {p.stem}.json with sample_format and sample_rate_hz; rate and format cannot be read off the bytes")
    m, iss = json.loads(j.read_text("utf-8-sig")), []
    f, rate = str(m.get("sample_format")), m.get("sample_rate_hz")
    if f not in RAW:
        raise ValueError(f"{j.name}: sample_format {f!r}; known: {', '.join(RAW)}")
    if not isinstance(rate, (int, float)) or rate <= 0:
        raise ValueError(f"{j.name}: no sample_rate_hz")
    if m.get("channel_count", 2) not in (1, 2):
        raise ValueError(f"{j.name}: channel_count {m['channel_count']} is not one IQ pair")
    o = order or m.get("iq_order")
    if o not in ("IQ", "QI"):
        iss.append(Issue("warning", "iq-order", "iq_order is not stated: I first is assumed. If wrong, the spectrum is mirrored"))
        o = "IQ"
    z, c, total = _take(p, int(m.get("header_bytes", 0)), None, RAW[f], start, seconds, rate, iss, o)
    n = m.get("sample_count")
    if n is not None and n != total:
        iss.append(Issue("error", "sample-count", f"the sidecar says {n} samples, the file holds {total}"))
    if m.get("raw_sha256"):
        if _digest(p, "sha256") != str(m["raw_sha256"]).lower():
            iss.append(Issue("error", "hash", "SHA-256 of the data differs from the sidecar"))
    fc = m.get("center_frequency_hz")
    if fc is None:
        iss.append(Issue("warning", "center", "the sidecar does not say the center frequency"))
    gaps = [(d["sample_index"] - int(start * rate), d.get("missing_samples")) for d in m.get("discontinuities") or []]          # as in LRD-CAPTURE-V1
    s = {k: v for k, v in m.items() if any(w in k.lower() for w in SETTINGS)}
    return Iq(z, float(rate), fc, f"raw {f}", iss, m, s, _label(str(m.get("measurement_source"))), m.get("capture_start_utc"), [g for g in gaps if 0 < g[0] < z.size], c, str(p), total)


def load(path, start=0., seconds=None, order=None, center=None):
    """Any supported IQ file -> Iq, with the checks every recording gets."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(p)
    q = wav(p, start, seconds, order or "IQ") if p.suffix.lower() in (".wav", ".rf64") else sigmf(p, start, seconds, order or "IQ") if p.suffix in (".sigmf-meta", ".sigmf-data") else raw(p, start, seconds, order)
    if center is not None:
        q.center = float(center)
        q.issues = [i for i in q.issues if i.code != "center"] + [Issue("note", "center", "center frequency given by hand")]
    check(q)
    return q


def check(q: Iq):
    add = lambda *a: q.issues.append(Issue(*a))                                # noqa: E731
    if not q.z.size:
        add("error", "empty", "no samples")
        return
    v = q.z[:4_000_000]
    if not np.isfinite(v).all() or np.abs(v).max() > 1e6:                     # reported by the reader, or nonsense: float data in the wrong byte order
        if np.isfinite(v).all():
            add("error", "level", f"values up to {np.abs(v).max():.3g} of full scale: wrong format or byte order")
        return
    p = float(np.mean(np.abs(v) ** 2)) + 1e-30
    if q.clipped:
        s = q.clipped / (2 * q.z.size)
        add("error" if s > 1e-3 else "warning", "clipping", f"{q.clipped} numbers ({s:.2%}) at the end of the scale: reduce the SDR's gain")
    if 10 * np.log10(p) < -80:
        add("warning", "level", f"very low level, {10 * np.log10(p):.0f} dBFS: quantisation may matter")
    dc = abs(complex(v.mean())) ** 2 / p
    if dc > .05:
        add("warning", "dc", f"{dc:.0%} of the power stands at zero frequency: SDR offset or a signal tuned exactly to the center. Tune the SDR beside the channel")
    i, r = v.real - v.real.mean(), v.imag - v.imag.mean()
    a, b = float((i * i).mean()), float((r * r).mean())
    if min(a, b) < 1e-4 * max(a, b):
        add("error", "one-channel", "only one of the two channels carries a signal: this is not IQ")
    elif abs(10 * np.log10(a / b)) > 1:
        add("warning", "imbalance", f"I and Q differ by {10 * np.log10(a / b):+.1f} dB")
    if abs(float((i * r).mean())) > .98 * np.sqrt(a * b):
        add("error", "one-channel", "both channels carry the same signal: this is an audio recording, not IQ")
    if q.kind.endswith(("cs16le", "cs16be")) or "i16" in q.kind or "16 bit" in q.kind:
        b = np.round(v[:200000].real * 32768).clip(-32768, 32767).astype("<i2").view(np.uint8).reshape(-1, 2)
        lo, hi = (float(-(k[k > 0] * np.log2(k[k > 0])).sum()) for k in (np.bincount(b[:, i], minlength=256) / len(b) for i in (0, 1)))
        if hi > lo + .3 and hi > 7.5 and lo < 7:              # the high byte of real samples is the orderly one
            add("error", "byte-order", "the bytes look swapped")


def channel(q: Iq, offset_hz, half_hz=12000., fs=24000, a=0, b=None):
    """One channel at offset_hz from the center -> complex samples at fs. The filter is flat inside, so the DM32's own filter can follow."""
    z = q.z[a:b]
    if abs(offset_hz) + min(half_hz, 6000.) > q.rate / 2:
        raise ValueError(f"offset {offset_hz:g} Hz lies outside the recorded {q.rate:g} Hz")
    f = Fraction(int(fs), int(round(q.rate))).limit_denominator(100000)
    u, d = f.numerator, f.denominator
    edge = 12 * max(u, d) // (u * d) + 2                                        # the filter's half length, in steps of d samples in and u out
    step, out = max(4 * edge, 2_000_000 // d), []
    for i in range(0, -(-z.size // d), step):                                  # in pieces: a long recording at 2 MHz would not fit in memory
        s = max(0, i - edge)
        w = z[s * d:(i + step + edge) * d]
        w = w * np.exp(-2j * np.pi * offset_hz * (np.arange(w.size) + s * d) / q.rate)
        o = signal.resample_poly(w, u, d, window=("kaiser", 8.))[(i - s) * u:]
        out.append(o[:step * u] if (i + step) * d < z.size else o)
    return np.concatenate(out) if out else np.zeros(0, complex)


def write_wav(path, z, rate, center=None, bits=16, rf64=False, start=(2026, 1, 4, 1, 0, 0, 0, 0), gain=.5):
    """Synthetic fixtures only: a WAV as SDR programs write it."""
    v = np.empty(2 * z.size)
    v[::2], v[1::2] = z.real * gain, z.imag * gain
    d = v.astype("<f4").tobytes() if bits == 32 else np.clip(np.round(v * 32767), -32768, 32767).astype("<i2").tobytes()
    aux = b"" if center is None else b"auxi" + struct.pack("<I", 68) + struct.pack("<16H", *start, *start) + struct.pack("<9I", int(center), int(rate), 0, int(rate), 0, 0, 0, 0, 0)
    fm = b"fmt " + struct.pack("<IHHIIHH", 16, 3 if bits == 32 else 1, 2, int(rate), int(rate) * 2 * bits // 8, 2 * bits // 8, bits)
    if rf64:
        ds = b"ds64" + struct.pack("<IQQQI", 28, 4 + 36 + len(fm) + len(aux) + 8 + len(d), len(d), z.size, 0)
        body, head, k = ds + fm + aux, b"RF64" + b"\xff" * 4, b"\xff" * 4
    else:
        body, k = fm + aux, struct.pack("<I", len(d))
        head = b"RIFF" + struct.pack("<I", 4 + len(body) + 8 + len(d))
    Path(path).write_bytes(head + b"WAVE" + body + b"data" + k + d)
    return Path(path)
