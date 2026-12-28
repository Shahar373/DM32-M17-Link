# SPDX-License-Identifier: MIT
"""LRD-CAPTURE-V1: a folder with capture.json + capture.raw. LRD-S1 owns the format; this is an independent reader and writer of its SPEC.md at
commit 3accdc3b9ddf9dd413f2d864cfa3db5a7ec9dc2d, with S1's fault codes (E_, W_). Findings of the laboratory's own begin with L_.

Nothing is repaired, scaled or resampled. null is UNKNOWN and stays so. A gap cuts the recording: phase is never carried across, see segments()."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

SCHEMA = "lrd-capture-v1"
NOMINAL = dict(status="nominal", hz_per_count=.171, uncertainty_percent=10, polarity=None)          # S1: a DM32 without its own measurement
NO_AFC, NO_FILTER = dict(state="unknown", register=None, pull_range_hz=None), dict(state="unknown", register=None, half_bandwidth_hz=None, weak_signal_half_bandwidth_hz=None)
NO_GAIN = dict(status="unknown", hz_per_count=None, uncertainty_percent=None, polarity=None)

whole = lambda least: lambda v: type(v) is int and v >= least                                      # noqa: E731
number = lambda v: type(v) in (int, float) and abs(v) <= sys.float_info.max                       # noqa: E731
above0 = lambda v: number(v) and v > 0                                                             # noqa: E731
from0 = lambda v: number(v) and v >= 0                                                             # noqa: E731
text = lambda v: isinstance(v, str) and v != ""                                                    # noqa: E731
one_of = lambda *a: lambda v: any(v is x or (isinstance(v, str) and v == x) for x in a)            # noqa: E731
like = lambda p: lambda v: isinstance(v, str) and re.fullmatch(p, v, re.ASCII) is not None         # noqa: E731
null_or = lambda f: lambda v: v is None or f(v)                                                    # noqa: E731
group = lambda **k: lambda v: isinstance(v, dict) and v.keys() == k.keys() and all(f(v[n]) for n, f in k.items())      # noqa: E731

REASONS = ("overrun", "transport", "source_restart", "multiple", "unknown")
_gain = group(status=one_of("exact", "measured", "nominal", "unknown"), hz_per_count=null_or(above0), uncertainty_percent=null_or(from0), polarity=one_of("positive_is_higher", "positive_is_lower", None))
_gap = group(sample_index=whole(0), missing_samples=null_or(whole(1)), reason=one_of(*REASONS))
FIELDS = dict(
    schema_version=one_of(SCHEMA), capture_id=like(r"[A-Za-z0-9._-]{1,64}"), device_type=text, device_revision=null_or(text), firmware_commit=null_or(like(r"[0-9a-f]{7,40}")), sample_domain=one_of("fm_discriminator"),
    sample_rate_hz=above0, sample_format=one_of("s16le"), channel_count=lambda v: type(v) is int and v == 1, sample_count=whole(1), center_frequency_hz=null_or(whole(1)),
    capture_start_utc=null_or(like(r"\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])T([01]\d|2[0-3]):[0-5]\d:[0-5]\d(\.\d{1,6})?Z")), duration_seconds=above0, dropped_samples=null_or(whole(0)), overrun_count=null_or(whole(0)),
    discontinuities=lambda v: isinstance(v, list) and all(map(_gap, v)), afc_state=group(state=one_of("on", "off", "unknown", "not_applicable"), register=null_or(text), pull_range_hz=null_or(from0)),
    channel_filter=group(state=one_of("known", "unknown", "not_applicable"), register=null_or(text), half_bandwidth_hz=null_or(above0), weak_signal_half_bandwidth_hz=null_or(above0)),
    gain_calibration=lambda v: _gain(v) and (v["status"] == "unknown") == (v["hz_per_count"] is None), measurement_source=one_of("synthetic", "host_test", "hardware"), raw_sha256=like(r"[0-9a-f]{64}"))
UNKNOWN_IF = dict(afc_state="state", channel_filter="state", gain_calibration="status")


@dataclasses.dataclass
class Issue:
    level: str                                               # error: rejected | warning: usable with care | note
    code: str
    text: str


@dataclasses.dataclass
class Capture:
    x: np.ndarray                                            # raw integers, exactly as in the file
    meta: dict
    issues: list
    path: str = ""
    gaps: list = dataclasses.field(default_factory=list)     # (first sample after the gap, missing samples or None, reason)

    @property
    def ok(self):
        return not any(i.level == "error" for i in self.issues)

    @property
    def codes(self):
        return [i.code for i in self.issues]

    @property
    def rate(self):
        r = self.meta.get("sample_rate_hz")
        return float(r) if above0(r) else None

    @property
    def label(self):
        """What the file says about itself; the samples cannot prove it."""
        return {"synthetic": "SYNTHETIC", "host_test": "HOST TEST", "hardware": "HARDWARE"}.get(self.meta.get("measurement_source"), "UNKNOWN")

    @property
    def counts(self):
        """Counts per Hz as the file gives them, with the sign of the polarity; None when unknown."""
        g = self.meta.get("gain_calibration")
        return 1 / g["hz_per_count"] * (-1 if g.get("polarity") == "positive_is_lower" else 1) if isinstance(g, dict) and above0(g.get("hz_per_count")) else None

    def segments(self, least=1):
        """[(first, last + 1)]: stretches without a gap, at least `least` samples long."""
        cut = [0, *sorted({min(max(g[0], 0), self.x.size) for g in self.gaps}), self.x.size]
        return [(a, b) for a, b in zip(cut, cut[1:]) if b - a >= max(1, least)]

    def longest(self):
        s = self.segments()
        return max(s, key=lambda v: v[1] - v[0]) if s else (0, 0)

    def time_of(self, i):
        """Sample periods from the first sample, lost ones counted; None after a gap of unknown length."""
        k = [g[1] for g in self.gaps if g[0] <= i]
        return None if None in k else i + sum(k)


def swapped_bytes(x):
    """Do neighbouring samples fit together better with the two bytes exchanged? -> (mean step / mean size as read, the same exchanged)"""
    def jump(v):
        v = v.astype(float)
        return float(np.abs(np.diff(v)).mean() / (np.abs(v - np.median(v)).mean() + 1e-9))
    return jump(x), jump(x.byteswap())


def check(meta, data):
    """The contract's checks, in its order. -> [Issue]"""
    out = []
    bad = lambda c, t: out.append(Issue("error", c, t))      # noqa: E731
    if not isinstance(meta, dict):
        bad("E_SCHEMA", "capture.json does not hold an object")
        return out
    for k in FIELDS:
        if k not in meta:
            bad("E_SCHEMA", f"{k} is missing")
        elif not FIELDS[k](meta[k]):
            bad("E_SCHEMA", f"{k} is {json.dumps(meta[k], ensure_ascii=False)[:80]}: not allowed by the contract")
    for k in meta.keys() - FIELDS.keys() - {"extensions"}:
        bad("E_SCHEMA", f"{k} is not a field of the contract (extras belong under extensions)")
    if not isinstance(meta.get("extensions", {}), dict):
        bad("E_SCHEMA", "extensions is not an object")
    if out:
        return out
    n, g = meta["sample_count"], meta["discontinuities"]
    if len(data) != 2 * n:
        bad("E_SIZE", f"capture.raw has {len(data)} bytes, {n} samples need {2 * n}" + (": cut short" if len(data) < 2 * n else ""))
    if hashlib.sha256(data).hexdigest() != meta["raw_sha256"]:
        bad("E_SHA", "the SHA-256 of capture.raw is not the one in capture.json: this is not the recording the metadata describes")
    if abs(meta["duration_seconds"] - n / meta["sample_rate_hz"]) > 1.5e-6:
        bad("E_DURATION", f"duration_seconds {meta['duration_seconds']}, but {n} samples are {n / meta['sample_rate_hz']:.6f} s")
    at = [d["sample_index"] for d in g]
    for i in at:
        if not 1 <= i < n:
            bad("E_GAP_RANGE", f"a gap at sample {i} does not lie inside the recording of {n} samples")
    if any(b <= a for a, b in zip(at, at[1:])):
        bad("E_GAP_ORDER", "the gaps are not in rising order")
    lost = [d["missing_samples"] for d in g]
    if meta["dropped_samples"] != (None if None in lost else sum(lost)):
        bad("E_GAP_SUM", f"dropped_samples is {meta['dropped_samples']}, the gaps add up to {None if None in lost else sum(lost)}")
    if meta["measurement_source"] == "hardware" and (meta["firmware_commit"] is None or meta["device_revision"] is None):
        out.append(Issue("warning", "W_HARDWARE_UNKNOWN", "a hardware capture without firmware commit or device revision"))
    if meta["overrun_count"] and not g:
        out.append(Issue("warning", "W_OVERRUN_NO_GAP", f"{meta['overrun_count']} overrun(s) counted, but no gap says where: phase results from this file cannot be trusted"))
    return out


def read(path, limit_s=None):
    """The folder, or one of its two files -> Capture. Faults are listed in .issues; a capture with an error is rejected (.ok is False) but still described."""
    p = Path(path)
    d = p.parent if p.name in ("capture.json", "capture.raw") or p.is_file() else p
    fail = lambda c, t: Capture(np.zeros(0, np.int16), {}, [Issue("error", c, t)], str(d))          # noqa: E731
    try:
        data, s = (d / "capture.raw").read_bytes(), (d / "capture.json").read_text("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return fail("E_FILES", f"capture.json and capture.raw are both needed: {e}")
    try:
        meta = json.loads(s)
    except (ValueError, RecursionError) as e:                                 # also a number of 5000 digits
        return fail("E_JSON", f"capture.json: {e}")
    out = check(meta, data)
    x = np.frombuffer(data[:len(data) // 2 * 2], "<i2").astype(np.int16)
    if not isinstance(meta, dict):
        return Capture(x, {}, out, str(d))
    g = []
    if not any(i.code in ("E_SCHEMA", "E_GAP_RANGE") for i in out):
        g = sorted((v["sample_index"], v["missing_samples"], v["reason"]) for v in meta["discontinuities"])
    c = Capture(x, meta, out, str(d), g)
    if x.size > 2000:
        a, b = swapped_bytes(x)
        if b < .8 * a:
            out.append(Issue("error", "L_BYTES_SWAPPED", f"neighbouring samples fit together better with their bytes exchanged ({b:.2f} against {a:.2f}): probably big-endian data under a little-endian label"))
    if x.size > 1000 and x.min() == x.max():
        out.append(Issue("error", "L_CONSTANT", "every sample has the same value"))
    if c.ok:
        u = [k for k in FIELDS if meta[k] is None or (k in UNKNOWN_IF and meta[k][UNKNOWN_IF[k]] == "unknown")]
        if u:
            out.append(Issue("note", "L_UNKNOWN", "unknown, and kept unknown: " + ", ".join(u)))
        if g:
            out.append(Issue("note", "L_GAPS", f"{len(g)} gap(s): analysed as {len(g) + 1} separate stretches"))
        if meta["sample_rate_hz"] != 8000:
            out.append(Issue("warning", "L_RATE", f"{meta['sample_rate_hz']} samples a second, not 8000: what rests on the DM32's audio response is left out"))
        if limit_s and x.size > limit_s * c.rate:
            c.x = x[:int(limit_s * c.rate)]
            c.gaps = [v for v in g if v[0] < c.x.size]
            out.append(Issue("note", "L_SHORTENED", f"only the first {limit_s:g} s are analysed"))
    return c


def write(folder, x, capture_id=None, gaps=(), **meta):
    """int16 samples + metadata -> folder. Counts, duration, sums and hash are computed; what is not given is written as unknown."""
    d, x = Path(folder), np.asarray(x)
    if x.dtype != np.int16:
        raise TypeError("int16 samples only: scaling is the caller's decision")
    b = x.astype("<i2").tobytes()
    g = [dict(sample_index=int(v[0]), missing_samples=v[1], reason=v[2] if len(v) > 2 else "unknown") for v in gaps]
    lost = [v["missing_samples"] for v in g]
    rate = meta.get("sample_rate_hz", 8000)
    m = dict(schema_version=SCHEMA, capture_id=capture_id or d.name, device_type="synthetic", device_revision=None, firmware_commit=None, sample_domain="fm_discriminator", sample_rate_hz=rate, sample_format="s16le", channel_count=1,
             sample_count=int(x.size), center_frequency_hz=None, capture_start_utc=None, duration_seconds=round(x.size / rate, 6), dropped_samples=None if None in lost else sum(lost), overrun_count=None, discontinuities=g,
             afc_state=dict(NO_AFC), channel_filter=dict(NO_FILTER), gain_calibration=dict(NO_GAIN), measurement_source="synthetic", raw_sha256=hashlib.sha256(b).hexdigest())
    if meta.keys() - m.keys() - {"extensions"}:
        raise ValueError(f"not in the contract: {sorted(meta.keys() - m.keys())}")
    m.update(meta)
    e = [i.text for i in check(m, b) if i.level == "error"]
    if e:
        raise ValueError(f"not a valid capture: {e}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "capture.raw").write_bytes(b)
    (d / "capture.json").write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", "utf-8", newline="\n")
    return d
