# SPDX-License-Identifier: MIT
"""Read Session 5's published adaptive-link results (CSV) for side-by-side viewing (FP3.1 S6). Read-only.

These are SIMULATION results. They are kept apart from link records on purpose: they are averages over simulated
conversations, on a simulated C/N0 axis that has no relation to RSSI or to uncalibrated SDR power, and their "usable"
share is a rule about lost frames, not a measurement of what a person understands. Standard library only.
Source: branch research/fp31-adaptive-link, research/fp31-adaptive-link/results/.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Optional

SCHEMA = "m17link.lab.research"
PUBLISHED = "ce51431e8a17aae16bbaf420b9fb5dc7e425f7e9"
PROVENANCE = ("SIMULATED", "HOST REPLAY", "HARDWARE LAB", "FIELD OBSERVATION", "HUMAN LISTENING")
MAX_BYTES, MAX_ROWS = 2_000_000, 5000

# S5's names -> what they are. "available": a mode the FP3 radios have today. S5's "Codec2 1600" is its own research
# format (outer symbols only), NOT the radio's M17 1600 mode, and is not mapped to it.
ALGORITHMS = {
    "fixed HD": ("fixed", "IMBE 4400 (HD)", True),
    "fixed Standard": ("fixed", "Codec2 3200 (M17)", True),
    "fixed long range": ("fixed", "MBE 2400 (research)", False),
    "fixed strong-code 3200": ("fixed", "Codec2 3200, stronger code (research)", False),
    "fixed Codec2 1600": ("fixed", "Codec2 1600, research frame (not M17 1600)", False),
    "A symmetric": ("adaptive", "A symmetric", False),
    "B directional": ("adaptive", "B directional", False),
    "C hybrid": ("adaptive", "C hybrid", False),
    "B, three modes": ("adaptive", "B with three modes", False),
    "own signal only": ("counterexample", "own signal only", False),
    "oracle (raw)": ("oracle", "oracle, usable time (not realisable)", False),
    "oracle (words)": ("oracle", "oracle, weighted (not realisable)", False),
}
# our name -> S5 column, what it means
VOICE_COLUMNS = {
    "frames_right": ("frames_right", "share of frames received exactly"),
    "availability_proxy": ("usable", "share of talk time with at most 10 % loss a second: a PROXY, not intelligibility"),
    "worst_direction_proxy": ("worst_direction", "the same, weaker direction"),
    "machine_weighted": ("words_weighted", "weighted by a machine recogniser: not human listening"),
    "recovery_down_s": ("recovery_down_s", "seconds to move to the more robust mode"),
    "recovery_up_s": ("recovery_up_s", "seconds to move back"),
    "longest_gap_s": ("longest_gap_s", "longest hole in speech"),
    "switches_per_min": ("changes_per_min", "mode changes per minute"),
}


def _num(v: Optional[str]) -> Optional[float]:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _read(path: Path, need: set) -> list:
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"{path.name}: larger than {MAX_BYTES} bytes")
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not need <= set(reader.fieldnames):
            raise ValueError(f"{path.name}: columns {', '.join(sorted(need))} expected")
        rows = []
        for r in reader:
            rows.append(r)
            if len(rows) > MAX_ROWS:
                raise ValueError(f"{path.name}: more than {MAX_ROWS} rows")
        return rows


def load(directory: str | Path, *, commit: Optional[str] = None) -> dict:
    """``system.csv`` (required) and ``delivery.csv``. ``commit`` is what the operator says the files came from; it is
    recorded, not verified."""
    d = Path(directory)
    voice = []
    for r in _read(d / "system.csv", {"scenario", "algorithm", "usable", "frames_right"}):
        kind, label, available = ALGORITHMS.get(r["algorithm"], ("unknown", r["algorithm"][:60], False))
        voice.append({"scenario": r["scenario"][:80], "algorithm": r["algorithm"][:60], "label": label, "kind": kind,
                      "available_in_radios": available, "conversations": _num(r.get("conversations")),
                      **{name: _num(r.get(col)) for name, (col, _) in VOICE_COLUMNS.items()}})
    text = []
    if (d / "delivery.csv").is_file():
        for r in _read(d / "delivery.csv", {"scenario", "kind", "direction", "how", "delivered"}):
            text.append({"scenario": r["scenario"][:80], "kind": r["kind"][:20],
                         "link": {"AB": "a_to_b", "BA": "b_to_a"}.get(r["direction"], "unknown"),
                         "how": {"fp3": "FP3 (current)", "robust": "robust frame (research)"}.get(r["how"], r["how"][:40]),
                         "available_in_radios": r["how"] == "fp3", "messages": _num(r.get("messages")),
                         "delivered": _num(r.get("delivered")), "confirmed": _num(r.get("confirmed")),
                         "seconds_median": _num(r.get("seconds_median")), "seconds_p95": _num(r.get("seconds_p95"))})
    return {"schema": SCHEMA, "version": 1, "provenance": "SIMULATED", "commit": commit,
            "columns": {k: v[1] for k, v in VOICE_COLUMNS.items()}, "voice": voice, "text": text}
