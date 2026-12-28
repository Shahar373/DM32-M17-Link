# SPDX-License-Identifier: MIT
"""LRD-CAPTURE-V1: capture.json + capture.raw. Reads, checks and writes; never repairs, scales or resamples anything on its own.

Written from the task's description of the contract; LRD-S1 owns the authoritative text (docs/CAPTURE_FORMAT.md says what was assumed). A value that is
missing or null is UNKNOWN and stays so. Where samples are missing, the stretch before and the stretch after are separate signals: segments()."""
from __future__ import annotations

import dataclasses
import datetime
import hashlib
import json
from pathlib import Path

import numpy as np

SCHEMA = "lrd-capture-v1"
FIELDS = ("capture_id", "device_type", "device_revision", "firmware_commit", "sample_domain", "sample_rate_hz", "sample_format", "channel_count", "sample_count", "center_frequency_hz",
          "capture_start_utc", "duration_seconds", "dropped_samples", "overrun_count", "discontinuities", "afc_state", "channel_filter", "gain_calibration", "measurement_source", "raw_sha256")
MUST = ("sample_domain", "sample_rate_hz", "sample_format", "channel_count", "sample_count", "raw_sha256", "measurement_source")          # without these the bytes have no meaning
FORMATS = {"s16le": "<i2", "s16be": ">i2"}
NOTHING = (None, "", "unknown", "UNKNOWN", "null")


@dataclasses.dataclass
class Issue:
    level: str                                               # error: the capture is not usable as it is; warning: usable with care; note
    code: str
    text: str


@dataclasses.dataclass
class Capture:
    x: np.ndarray                                            # raw integers, exactly as in the file
    meta: dict
    issues: list
    path: str = ""
    gaps: list = dataclasses.field(default_factory=list)     # (index of the first sample after the gap, missing samples or None)

    @property
    def ok(self):
        return not any(i.level == "error" for i in self.issues)

    @property
    def rate(self):
        r = self.meta.get("sample_rate_hz")
        return float(r) if isinstance(r, (int, float)) and r > 0 else None

    @property
    def label(self):
        """SYNTHETIC, HARDWARE (as the file says; nobody can check that from the samples) or UNKNOWN."""
        s = str(self.meta.get("measurement_source") or "").lower()
        return "SYNTHETIC" if any(w in s for w in ("synth", "simul", "generated", "host")) else "HARDWARE" if any(w in s for w in ("hardware", "radio", "physical", "dm32", "bench", "measure")) else "UNKNOWN"

    def segments(self, least=1):
        """[(first, last + 1)]: stretches without a gap, at least `least` samples long."""
        cut = [0, *sorted({min(max(g[0], 0), self.x.size) for g in self.gaps}), self.x.size]
        return [(a, b) for a, b in zip(cut, cut[1:]) if b - a >= max(1, least)]

    def longest(self):
        s = self.segments()
        return max(s, key=lambda v: v[1] - v[0]) if s else (0, 0)


def known(meta, key):
    v = meta.get(key)
    return None if isinstance(v, (str, type(None))) and v in NOTHING else v


def _gaps(v, n, out):
    """The contract leaves the form of a record open: a number, {"at_sample", "missing_samples"} or a pair. S1's names win once published."""
    g = []
    for d in v if isinstance(v, list) else []:
        try:
            if isinstance(d, dict):
                at = next(d[k] for k in ("at_sample", "sample_index", "index", "sample", "start_sample", "offset") if d.get(k) is not None)
                k = next((d[k] for k in ("missing_samples", "missing", "dropped_samples", "dropped", "count", "gap_samples", "length") if d.get(k) is not None), None)
            elif isinstance(d, (list, tuple)):
                at, k = d[0], d[1] if len(d) > 1 else None
            else:
                at, k = d, None
            at, k = int(at), None if k is None else int(k)
        except (StopIteration, TypeError, ValueError, IndexError):
            out.append(Issue("error", "gap-record", f"discontinuity record not understood: {json.dumps(d)[:80]}"))
            continue
        if not 0 <= at <= n or (k is not None and k < 0):
            out.append(Issue("error", "gap-record", f"discontinuity at sample {at} is outside the recording of {n} samples"))
            continue
        g.append((at, k))
    return sorted(g)


def swapped_bytes(x):
    """Bits of disorder in the high byte minus that in the low byte. Signals leave the high byte orderly; when bytes are swapped it is the other way round."""
    if x.size < 2000:
        return None
    b = x.astype("<i2").view(np.uint8).reshape(-1, 2)

    def h(v):
        p = np.bincount(v, minlength=256) / v.size
        return float(-(p[p > 0] * np.log2(p[p > 0])).sum())

    def jump(v):                                             # neighbours differ little in a band-limited signal
        d = np.abs(np.diff(v.astype(np.int64)))
        return float(d.mean() / (np.abs(v.astype(np.int64) - int(np.median(v))).mean() + 1e-9))
    return dict(high=h(b[:, 1]), low=h(b[:, 0]), jump=jump(x), jump_swapped=jump(x.byteswap()))


def read(path, limit_s=None):
    """capture.json, capture.raw, or the folder that holds them -> Capture. Problems are listed, never hidden; only files that cannot be read raise."""
    p, out = Path(path), []
    if p.is_dir():
        j = sorted(p.glob("*.json"))
        p = next((q for q in j if q.name == "capture.json"), j[0] if j else p / "capture.json")
    if p.suffix == ".raw":
        p = p.with_suffix(".json")
    if not p.exists():
        raise FileNotFoundError(f"{p}: no metadata file. A bare .raw has no rate, format or origin and is not guessed at")
    try:
        meta = json.loads(p.read_text("utf-8-sig"), parse_constant=lambda c: None)
        if not isinstance(meta, dict):
            raise ValueError("not an object")
    except ValueError as e:
        return Capture(np.zeros(0, np.int16), {}, [Issue("error", "metadata", f"{p.name} is not valid JSON: {e}")], str(p))
    err = lambda c, t: out.append(Issue("error", c, t))                    # noqa: E731
    warn = lambda c, t: out.append(Issue("warning", c, t))                 # noqa: E731
    raw = p.with_suffix(".raw")
    name = known(meta, "raw_file")
    if name:
        if Path(str(name)).name != name:
            err("path", "raw_file must be a bare file name in the same folder")
        else:
            raw = p.with_name(name)
    if known(meta, "schema_version") != SCHEMA:
        (err if known(meta, "schema_version") else warn)("schema", f"schema_version is {meta.get('schema_version')!r}, expected {SCHEMA!r}")
    for k in MUST:
        if known(meta, k) is None:
            err("missing-field", f"{k} is missing: the samples cannot be interpreted without it")
    lost = [k for k in FIELDS if k not in MUST and known(meta, k) is None]
    if lost:
        out.append(Issue("note", "unknown", "unknown, and kept unknown: " + ", ".join(lost)))
    fmt = known(meta, "sample_format")
    if fmt is not None and fmt not in FORMATS:
        err("sample-format", f"sample_format {fmt!r} is not one of {sorted(FORMATS)}")
    if known(meta, "sample_domain") not in (None, "fm_discriminator"):
        err("sample-domain", f"sample_domain {meta['sample_domain']!r}: this reader takes fm_discriminator (IQ recordings go through the IQ import)")
    ch = known(meta, "channel_count")
    if ch is not None and ch != 1:
        err("channels", f"channel_count is {ch!r}; a discriminator capture has 1")
    rate = known(meta, "sample_rate_hz")
    if rate is not None and (isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 1000 <= rate <= 1e6):
        err("sample-rate", f"sample_rate_hz {rate!r} is not a usable rate")
        rate = None
    elif rate not in (None, 8000):
        warn("sample-rate", f"sample_rate_hz is {rate}, not 8000: analyses that rest on the DM32's audio response are left out")
    if not raw.exists():
        err("raw-missing", f"{raw.name} is missing")
        return Capture(np.zeros(0, np.int16), meta, out, str(p))
    data = raw.read_bytes()
    if len(data) % 2:
        err("truncated", f"{raw.name} has an odd number of bytes ({len(data)}): cut off in the middle of a sample")
    x = np.frombuffer(data[:len(data) // 2 * 2], FORMATS.get(fmt, "<i2")).astype(np.int16)
    want = known(meta, "raw_sha256")
    got = hashlib.sha256(data).hexdigest()
    if want is not None and str(want).lower() != got:
        err("hash", f"SHA-256 differs: file {got[:16]}..., metadata {str(want)[:16]}...: this is not the recording the metadata describes")
    n = known(meta, "sample_count")
    if n is not None and (isinstance(n, bool) or not isinstance(n, int) or n != x.size):
        err("sample-count", f"metadata says {n!r} samples, the file holds {x.size}" + (": cut short" if isinstance(n, int) and n > x.size else ""))
    if not x.size:
        err("empty", "no samples")
        return Capture(x, meta, out, str(p))
    d = known(meta, "duration_seconds")
    miss = known(meta, "dropped_samples")
    gaps = _gaps(known(meta, "discontinuities"), x.size, out)
    if known(meta, "discontinuities") is not None and not isinstance(meta["discontinuities"], list):
        err("gap-record", "discontinuities must be a list")
    if rate and isinstance(d, (int, float)):
        a, b = x.size / rate, (x.size + (miss if isinstance(miss, int) else 0)) / rate
        if min(abs(d - a), abs(d - b)) > max(.05, .002 * a):
            warn("duration", f"duration_seconds {d} does not fit {x.size} samples at {rate:g}/s ({a:.3f} s)")
    if isinstance(miss, int) and miss > 0 and not gaps:
        err("gap-place", f"{miss} samples were dropped but no discontinuity says where: the phase cannot be followed across an unknown place")
    s = [g[1] for g in gaps]
    if gaps and None not in s and isinstance(miss, int) and sum(s) != miss:
        warn("gap-sum", f"dropped_samples is {miss}, the discontinuities add up to {sum(s)}")
    o = known(meta, "overrun_count")
    if isinstance(o, int) and o > 0 and not gaps:
        err("gap-place", f"overrun_count is {o} but no discontinuity says where")
    if gaps:
        out.append(Issue("note", "gaps", f"{len(gaps)} gap(s): analysed as {len(gaps) + 1} separate stretches"))
    t = known(meta, "capture_start_utc")
    if t is not None:
        try:
            u = datetime.datetime.fromisoformat(str(t).replace("Z", "+00:00"))
            if u.tzinfo is None:
                warn("time", "capture_start_utc has no time zone")
        except ValueError:
            warn("time", f"capture_start_utc {t!r} is not an ISO 8601 time")
    w = swapped_bytes(x)
    if w and w["high"] > w["low"] + .3 and w["jump_swapped"] < .8 * w["jump"]:
        err("byte-order", f"the bytes look swapped (disorder: high byte {w['high']:.1f} bits, low byte {w['low']:.1f}; neighbours fit together better the other way round)")
    if x.size > 1000 and x.min() == x.max():
        err("constant", "every sample has the same value")
    if limit_s and rate and x.size > limit_s * rate:
        x = x[:int(limit_s * rate)]
        gaps = [g for g in gaps if g[0] < x.size]
        out.append(Issue("note", "shortened", f"only the first {limit_s:g} s are analysed"))
    return Capture(x, meta, out, str(p), gaps)


def write(folder, x, name="capture", gaps=(), **meta):
    """Samples + metadata -> folder/name.json, .raw. Counts, duration and hash are computed; what is not given is written as null."""
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    x = np.asarray(x)
    if x.dtype != np.int16:
        raise TypeError("int16 samples only: scaling is the caller's decision")
    b = x.astype("<i2").tobytes()
    m = {"schema_version": SCHEMA, **{k: None for k in FIELDS}, "sample_domain": "fm_discriminator", "sample_rate_hz": 8000, "sample_format": "s16le", "channel_count": 1}
    lost = [g[1] for g in gaps]
    m.update(dropped_samples=0 if not lost else None if None in lost else sum(lost), overrun_count=len(lost), discontinuities=[{"at_sample": int(a), "missing_samples": k} for a, k in gaps])
    m.update(meta)
    m.update(sample_count=int(x.size), duration_seconds=round(x.size / m["sample_rate_hz"], 6), raw_sha256=hashlib.sha256(b).hexdigest())
    (d / f"{name}.raw").write_bytes(b)
    (d / f"{name}.json").write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n", "utf-8")
    return d / f"{name}.json"
