#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""LRD-CAPTURE-V1: read, write, check and generate captures (SPEC.md). Standard library only."""
from __future__ import annotations

import array
import hashlib
import json
import re
import sys
from pathlib import Path

VERSION = "lrd-capture-v1"
NOMINAL_DM32_GAIN = {"status": "nominal", "hz_per_count": 0.171, "uncertainty_percent": 10, "polarity": None}
AFC = ("on", "off", "unknown", "not_applicable")
FILTER = ("known", "unknown", "not_applicable")
GAIN = ("exact", "measured", "nominal", "unknown")
POLARITY = ("positive_is_higher", "positive_is_lower", None)
SOURCES = ("synthetic", "host_test", "hardware")
REASONS = ("overrun", "transport", "source_restart", "multiple", "unknown")


# ---------------------------------------------------------------- samples
def to_bytes(samples) -> bytes:
    """Signed 16-bit little endian. A value out of range raises: nothing is clipped here."""
    a = array.array("h", samples)
    if sys.byteorder == "big":
        a.byteswap()
    return a.tobytes()


def from_bytes(raw: bytes) -> array.array:
    a = array.array("h")
    a.frombytes(raw)
    if sys.byteorder == "big":
        a.byteswap()
    return a


# ---------------------------------------------------------------- writing
def make_meta(raw: bytes, *, capture_id, device_type, measurement_source, sample_rate_hz=8000, device_revision=None, firmware_commit=None,
              center_frequency_hz=None, capture_start_utc=None, discontinuities=(), overrun_count=0, afc_state=None, channel_filter=None,
              gain_calibration=None, extensions=None) -> dict:
    """capture.json for raw. Everything not given is null or unknown, never a default that looks like knowledge."""
    n = len(raw) // 2
    gaps = [dict(d) for d in discontinuities]
    meta = {
        "schema_version": VERSION, "capture_id": capture_id, "device_type": device_type, "device_revision": device_revision,
        "firmware_commit": firmware_commit, "sample_domain": "fm_discriminator", "sample_rate_hz": sample_rate_hz, "sample_format": "s16le",
        "channel_count": 1, "sample_count": n, "center_frequency_hz": center_frequency_hz, "capture_start_utc": capture_start_utc,
        "duration_seconds": round(n / sample_rate_hz, 6), "dropped_samples": dropped(gaps), "overrun_count": overrun_count,
        "discontinuities": gaps,
        "afc_state": afc_state or {"state": "unknown", "register": None, "pull_range_hz": None},
        "channel_filter": channel_filter or {"state": "unknown", "register": None, "half_bandwidth_hz": None,
                                             "weak_signal_half_bandwidth_hz": None},
        "gain_calibration": gain_calibration or {"status": "unknown", "hz_per_count": None, "uncertainty_percent": None, "polarity": None},
        "measurement_source": measurement_source, "raw_sha256": hashlib.sha256(raw).hexdigest(),
    }
    if extensions is not None:
        meta["extensions"] = extensions
    return meta


def dropped(gaps):
    lost = [d["missing_samples"] for d in gaps]
    return None if None in lost else sum(lost)


def write(folder, raw: bytes, meta: dict, *, check=True) -> Path:
    folder = Path(folder)
    if check:
        bad = [f for f in check_meta(meta, raw) if f[0].startswith("E_")]
        if bad:
            raise ValueError(f"not a valid capture: {bad}")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "capture.raw").write_bytes(raw)
    (folder / "capture.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return folder


# ---------------------------------------------------------------- checking
def _int(v, lo=0):
    return isinstance(v, int) and not isinstance(v, bool) and v >= lo


def _num(v, lo=None, above=None):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf") and \
        (lo is None or v >= lo) and (above is None or v > above)


def _text(v):
    return isinstance(v, str) and v != ""


def _match(pattern):
    return lambda v: isinstance(v, str) and re.fullmatch(pattern, v) is not None


def _or_null(f):
    return lambda v: v is None or f(v)


def _obj(fields):
    return lambda v: isinstance(v, dict) and set(v) == set(fields) and all(f(v[k]) for k, f in fields.items())


FIELDS = {
    "schema_version": lambda v: v == VERSION,
    "capture_id": _match(r"[A-Za-z0-9._-]{1,64}"),
    "device_type": _text,
    "device_revision": _or_null(_text),
    "firmware_commit": _or_null(_match(r"[0-9a-f]{7,40}")),
    "sample_domain": lambda v: v == "fm_discriminator",
    "sample_rate_hz": lambda v: _num(v, above=0),
    "sample_format": lambda v: v == "s16le",
    "channel_count": lambda v: _int(v) and v == 1,
    "sample_count": lambda v: _int(v, 1),
    "center_frequency_hz": _or_null(lambda v: _int(v, 1)),
    "capture_start_utc": _or_null(_match(r"\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])T([01]\d|2[0-3]):[0-5]\d:[0-5]\d(\.\d{1,6})?Z")),
    "duration_seconds": lambda v: _num(v, above=0),
    "dropped_samples": _or_null(_int),
    "overrun_count": _or_null(_int),
    "discontinuities": lambda v: isinstance(v, list) and all(
        _obj({"sample_index": lambda i: _int(i), "missing_samples": _or_null(lambda i: _int(i, 1)), "reason": lambda r: r in REASONS})(d)
        for d in v),
    "afc_state": _obj({"state": lambda v: v in AFC, "register": _or_null(_text), "pull_range_hz": _or_null(lambda v: _num(v, 0))}),
    "channel_filter": _obj({"state": lambda v: v in FILTER, "register": _or_null(_text),
                            "half_bandwidth_hz": _or_null(lambda v: _num(v, above=0)),
                            "weak_signal_half_bandwidth_hz": _or_null(lambda v: _num(v, above=0))}),
    "gain_calibration": lambda v: _obj({"status": lambda s: s in GAIN, "hz_per_count": _or_null(lambda g: _num(g, above=0)),
                                        "uncertainty_percent": _or_null(lambda u: _num(u, 0)), "polarity": lambda p: p in POLARITY})(v)
    and (v["status"] == "unknown") == (v["hz_per_count"] is None),
    "measurement_source": lambda v: v in SOURCES,
    "raw_sha256": _match(r"[0-9a-f]{64}"),
}


def check_meta(meta, raw: bytes) -> list[tuple[str, str]]:
    """Faults (E_...) and warnings (W_...), empty when all is good."""
    if not isinstance(meta, dict):
        return [("E_SCHEMA", "not an object")]
    out = [("E_SCHEMA", f"missing {k}") for k in FIELDS if k not in meta]
    out += [("E_SCHEMA", f"unknown key {k}") for k in meta if k not in FIELDS and k != "extensions"]
    out += [("E_SCHEMA", f"{k}: {json.dumps(meta[k])[:80]}") for k, f in FIELDS.items() if k in meta and not f(meta[k])]
    if not isinstance(meta.get("extensions", {}), dict):
        out.append(("E_SCHEMA", "extensions is not an object"))
    if out:
        return out
    n, gaps = meta["sample_count"], meta["discontinuities"]
    if len(raw) != 2 * n:
        out.append(("E_SIZE", f"capture.raw has {len(raw)} bytes, {2 * n} expected"))
    if hashlib.sha256(raw).hexdigest() != meta["raw_sha256"]:
        out.append(("E_SHA", "capture.raw is not the file described"))
    if abs(meta["duration_seconds"] - n / meta["sample_rate_hz"]) > 1.5e-6:
        out.append(("E_DURATION", f"{meta['duration_seconds']} s, {n / meta['sample_rate_hz']:.6f} expected"))
    at = [d["sample_index"] for d in gaps]
    out += [("E_GAP_RANGE", f"sample_index {i}") for i in at if not 1 <= i <= n - 1]
    if any(b <= a for a, b in zip(at, at[1:])):
        out.append(("E_GAP_ORDER", "sample_index does not rise"))
    if dropped(gaps) != meta["dropped_samples"]:
        out.append(("E_GAP_SUM", f"dropped_samples {meta['dropped_samples']}, entries give {dropped(gaps)}"))
    if meta["measurement_source"] == "hardware" and None in (meta["firmware_commit"], meta["device_revision"]):
        out.append(("W_HARDWARE_UNKNOWN", "hardware capture without firmware commit or device revision"))
    if meta["overrun_count"] and not gaps:
        out.append(("W_OVERRUN_NO_GAP", f"{meta['overrun_count']} overruns and no discontinuity"))
    return out


def _load(folder):
    folder = Path(folder)
    try:
        raw, text = (folder / "capture.raw").read_bytes(), (folder / "capture.json").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return None, None, [("E_FILES", str(e))]
    try:
        return json.loads(text), raw, []
    except json.JSONDecodeError as e:
        return None, raw, [("E_JSON", str(e))]


def validate(folder) -> list[tuple[str, str]]:
    meta, raw, faults = _load(folder)
    return faults or check_meta(meta, raw)


def read(folder):
    """(meta, samples as array('h')). Raises ValueError on any fault."""
    meta, raw, faults = _load(folder)
    faults = faults or [f for f in check_meta(meta, raw) if f[0].startswith("E_")]
    if faults:
        raise ValueError(f"{folder}: {faults}")
    return meta, from_bytes(raw)


def segments(meta) -> list[tuple[int, int, int | None]]:
    """Runs without a gap: (first index, end index, time of the first in sample periods from raw[0], None once unknown)."""
    out, start, lost = [], 0, 0
    for d in meta["discontinuities"]:
        out.append((start, d["sample_index"], None if lost is None else start + lost))
        start = d["sample_index"]
        lost = None if lost is None or d["missing_samples"] is None else lost + d["missing_samples"]
    return out + [(start, meta["sample_count"], None if lost is None else start + lost)]


# ---------------------------------------------------------------- the deterministic generator (integers only, the same bytes everywhere)
class Rng:
    """SplitMix64."""
    def __init__(self, seed):
        self.s = seed & 0xFFFFFFFFFFFFFFFF

    def u64(self):
        self.s = (self.s + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
        z = self.s
        z = ((z ^ z >> 30) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
        z = ((z ^ z >> 27) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
        return z ^ z >> 31

    def bell(self, spread):
        """Sum of four uniform numbers in -spread..spread: roughly a bell, standard deviation 1.155 x spread."""
        return sum(self.u64() % (2 * spread + 1) - spread for _ in range(4))


def clip(v):
    return max(-32768, min(32767, v))


def noise_clicks(n, seed, spread=4000, click_every=400):
    """Bell-shaped noise with single large peaks of either sign, clipped at the 16-bit limits as a converter would."""
    r = Rng(seed)
    return [clip(r.bell(spread) + (0 if r.u64() % click_every else (1 if r.u64() & 1 else -1) * 30000)) for _ in range(n)]


def steps(n, levels, per_symbol, seed, spread=300):
    """Constant levels held per_symbol samples each, in a random order, with a little noise."""
    r, out = Rng(seed), []
    while len(out) < n:
        lv = levels[r.u64() % len(levels)]
        out += [lv + r.bell(spread) for _ in range(per_symbol)]
    return out[:n]


def extremes(n):
    """-32768, 32767, -1, 0, 1 and a ramp over the whole range: byte order and sign faults show at once."""
    head = [-32768, 32767, -1, 0, 1, 256, -256, 255, -255, 127, 128, -128, -129]
    return (head + [(i * 7919) % 65536 - 32768 for i in range(n)])[:n]


def punch(samples, cuts):
    """Takes samples out: cuts = [(index in the whole stream, how many, reason)] -> (what is left, discontinuities)."""
    out, gaps, pos = [], [], 0
    for at, n, why in sorted(cuts):
        out += samples[pos:at]
        gaps.append({"sample_index": len(out), "missing_samples": n, "reason": why})
        pos = at + n
    return out + samples[pos:], gaps


def _synthetic(cid, samples, **kw):
    raw = to_bytes(samples)
    kw.setdefault("gain_calibration", {"status": "exact", "hz_per_count": 0.171, "uncertainty_percent": 0, "polarity": "positive_is_higher"})
    na = {"state": "not_applicable", "register": None}
    return raw, make_meta(raw, capture_id=cid, device_type="synthetic", measurement_source="synthetic",
                          afc_state=dict(na, pull_range_hz=None),
                          channel_filter=dict(na, half_bandwidth_hz=None, weak_signal_half_bandwidth_hz=None), **kw)


def examples():
    """name -> (raw, meta)"""
    out = {}
    out["extremes"] = _synthetic("extremes", extremes(1024))
    out["noise-clicks"] = _synthetic("noise-clicks", noise_clicks(8000, 1), extensions={"generator": {"name": "noise_clicks", "seed": 1}})
    out["slow-fsk"] = _synthetic("slow-fsk", steps(8000, [-585, -195, 195, 585], 240, 2), center_frequency_hz=433500000,
                                 capture_start_utc="2026-01-01T00:00:00.000Z",
                                 extensions={"generator": {"name": "steps", "seed": 2, "levels_counts": [-585, -195, 195, 585],
                                                           "samples_per_symbol": 240}})
    whole = noise_clicks(8192, 3)
    kept, gaps = punch(whole, [(2048, 256, "overrun"), (4096, 512, "overrun"), (7000, 1, "transport")])
    out["gaps-known"] = _synthetic("gaps-known", kept, discontinuities=gaps, overrun_count=2,
                                   extensions={"generator": {"name": "noise_clicks", "seed": 3, "samples_before_the_cuts": 8192}})
    kept, gaps = punch(noise_clicks(4096, 4), [(1000, 100, "overrun"), (3000, 50, "unknown")])
    gaps[1]["missing_samples"] = None
    out["gap-unknown"] = _synthetic("gap-unknown", kept, discontinuities=gaps, overrun_count=None)
    out["metadata-unknown"] = _synthetic("metadata-unknown", noise_clicks(256, 5), overrun_count=None,
                                         gain_calibration={"status": "unknown", "hz_per_count": None, "uncertainty_percent": None,
                                                           "polarity": None})
    for part in ("afc_state", "channel_filter"):
        out["metadata-unknown"][1][part]["state"] = "unknown"
    return out


def negatives():
    """name -> (raw, meta or text, the fault codes it must give)"""
    ex = examples()

    def broken(change, codes, base="gaps-known", raw=None):
        good_raw, good = ex[base]
        meta = json.loads(json.dumps(good))
        change(meta)
        return (good_raw if raw is None else raw(good_raw)), meta, codes

    def same(m):
        return None

    def gap(m, i, **kw):
        m["discontinuities"][i].update(kw)

    return {
        "truncated-raw": broken(same, ["E_SIZE", "E_SHA"], raw=lambda b: b[:-2]),
        "odd-byte": broken(same, ["E_SIZE", "E_SHA"], raw=lambda b: b[:-1]),
        "one-bit-changed": broken(same, ["E_SHA"], raw=lambda b: b[:100] + bytes([b[100] ^ 1]) + b[101:]),
        "big-endian": broken(same, ["E_SHA"], raw=lambda b: bytes(x for i in range(0, len(b), 2) for x in (b[i + 1], b[i]))),
        "wrong-duration": broken(lambda m: m.update(duration_seconds=1.024), ["E_DURATION"]),
        "gap-sum": broken(lambda m: m.update(dropped_samples=768), ["E_GAP_SUM"]),
        "gap-sum-hides-unknown": broken(lambda m: m.update(dropped_samples=100), ["E_GAP_SUM"], base="gap-unknown"),
        "gap-order": broken(lambda m: m["discontinuities"].reverse(), ["E_GAP_ORDER"]),
        "gap-at-zero": broken(lambda m: gap(m, 0, sample_index=0), ["E_GAP_RANGE"]),
        "gap-past-end": broken(lambda m: gap(m, 2, sample_index=m["sample_count"]), ["E_GAP_RANGE"]),
        "gap-of-zero": broken(lambda m: gap(m, 0, missing_samples=0), ["E_SCHEMA"]),
        "missing-field": broken(lambda m: m.pop("overrun_count"), ["E_SCHEMA"]),
        "unknown-field": broken(lambda m: m.update(sample_rate=8000), ["E_SCHEMA"]),
        "wav-format": broken(lambda m: m.update(sample_format="wav"), ["E_SCHEMA"]),
        "stereo": broken(lambda m: m.update(channel_count=2), ["E_SCHEMA"]),
        "iq-domain": broken(lambda m: m.update(sample_domain="iq"), ["E_SCHEMA"]),
        "string-number": broken(lambda m: m.update(sample_rate_hz="8000"), ["E_SCHEMA"]),
        "unknown-source": broken(lambda m: m.update(measurement_source="radio"), ["E_SCHEMA"]),
        "wrong-version": broken(lambda m: m.update(schema_version="lrd-capture-v2"), ["E_SCHEMA"]),
        "gain-claimed-unknown": broken(lambda m: m["gain_calibration"].update(status="unknown"), ["E_SCHEMA"]),
        "local-time": broken(lambda m: m.update(capture_start_utc="2026-01-01T00:00:00+02:00"), ["E_SCHEMA"]),
        "not-json": (ex["extremes"][0], "{\"schema_version\": ", ["E_JSON"]),
    }


def fixtures() -> dict:
    good = {k: {"sample_count": m["sample_count"], "raw_bytes": len(r), "raw_sha256": m["raw_sha256"], "dropped_samples": m["dropped_samples"],
                "first_samples": list(from_bytes(r)[:8])} for k, (r, m) in examples().items()}
    return {"schema_version": VERSION, "valid": good, "negative": {k: v[2] for k, v in negatives().items()}}


# ---------------------------------------------------------------- command line
def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 1 or argv[0] not in ("validate", "examples", "negatives", "info", "fixtures") or (argv[0] != "fixtures" and len(argv) < 2):
        print(__doc__ + "\nusage: lrdcap.py validate DIR... | info DIR... | examples OUT | negatives OUT | fixtures")
        return 2
    cmd, args = argv[0], argv[1:]
    if cmd == "fixtures":
        print(json.dumps(fixtures(), indent=1))
    elif cmd == "examples":
        for k, (raw, meta) in examples().items():
            write(Path(args[0]) / k, raw, meta)
    elif cmd == "negatives":
        for k, (raw, meta, _) in negatives().items():
            write(Path(args[0]) / k, raw, {} if isinstance(meta, str) else meta, check=False)
            if isinstance(meta, str):
                (Path(args[0]) / k / "capture.json").write_text(meta, encoding="utf-8")
    elif cmd == "info":
        for d in args:
            meta, x = read(d)
            full = sum(v in (-32768, 32767) for v in x)
            print(f"{d}: {meta['sample_count']} samples, {meta['duration_seconds']} s, source {meta['measurement_source']}, min {min(x)}, "
                  f"max {max(x)}, mean {sum(x) / len(x):.1f}, at the limits {full}, pieces {segments(meta)}")
    else:
        bad = 0
        for d in args:
            faults = validate(d)
            bad += any(c.startswith("E_") for c, _ in faults)
            print(f"{d}: {'OK' if not faults else '; '.join(f'{c} {t}' for c, t in faults)}")
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
