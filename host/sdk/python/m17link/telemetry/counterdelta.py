# SPDX-License-Identifier: MIT
"""Turn running totals into "how many since the last reading" (FP3.1 S6). Standard library only.

A metric whose ``basis`` starts with ``cumulative`` is a running total of one receiver session (``cumulative:16`` states
a counter width in bits). The records keep the totals; views and event lists use what this module returns:

* a delta of 0 means: read twice, nothing new
* ``unavailable`` means: the number of new errors is not known (no earlier reading of this session, or the counter went
  down: a restart or a reset)

History is per experiment, device, observer, source, session (``mono_boot``), link, direction and metric, so two
receivers, two runs or a live receiver and a replay never share a baseline. Order is by time, whatever order the
records arrived in. A restart that is not announced by a new session and reads higher than before cannot be seen.
"""
from __future__ import annotations

from typing import Iterable, Optional

from . import measure as M

CUMULATIVE = "cumulative"
# records written before the basis was stated: these SDR providers only ever wrote running totals
_LEGACY_SOURCES = ("synthetic", "replay", "rsp1b")
_LEGACY_NAMES = ("crc_fail", "fec_corrected")


def _width(r: "M.Record", m: "M.Metric") -> Optional[int]:
    """None: not a running total. 0: a total of unknown width."""
    if m.basis and m.basis.startswith(CUMULATIVE):
        _, _, w = m.basis.partition(":")
        return int(w) if w.isdigit() and 0 < int(w) <= 64 else 0
    if m.basis is None and r.observer == "SDR" and r.source in _LEGACY_SOURCES and m.name in _LEGACY_NAMES:
        return 0
    return None


def _delta(prev: float, value: float, width: int) -> tuple[Optional[float], str]:
    if value >= prev:
        return value - prev, ""
    if width:
        top = 1 << width
        if prev >= top * 3 // 4 and value < top // 4:       # near the end, then near the start: it wrapped
            return value + top - prev, ""
    return None, "the counter went down (restart or reset)"


def as_deltas(records: Iterable["M.Record"]) -> list:
    """The same records, in the same order, with every running total replaced by its delta."""
    records = list(records)
    last: dict = {}
    changed: dict = {}
    with_totals = [i for i, r in enumerate(records) if any(_width(r, m) is not None for m in r.metrics)]
    for i in sorted(with_totals, key=lambda i: M.sort_key(records[i])):
        r = records[i]
        metrics, touched = [], False
        for m in r.metrics:
            width = _width(r, m)
            if width is None or m.value is None:            # a missing reading keeps the baseline
                metrics.append(m)
                continue
            key = (r.experiment_id, r.device_id, r.observer, r.source, r.mono_boot, r.link, m.direction, m.name)
            prev = last.get(key)
            last[key] = m.value
            touched = True
            d, why = (None, "no earlier reading of this counter") if prev is None else _delta(prev, m.value, width)
            if d is None:
                metrics.append(M.unavailable(m.name, source=m.source, why=why, direction=m.direction))
            else:
                metrics.append(M.replace(m, value=d, kind=M.DERIVED, basis="delta"))
        if touched:
            changed[i] = M.replace(r, metrics=tuple(metrics))
    return [changed.get(i, r) for i, r in enumerate(records)]


def replayed_copies(records: Iterable["M.Record"]) -> bool:
    """True when the experiment holds both a live receiver and a replay: the replay may be a recording of the same
    signal, so its errors must not be counted beside the live ones."""
    sources = {r.source for r in records if r.observer == "SDR"}
    return "replay" in sources and "rsp1b" in sources


__all__ = ["CUMULATIVE", "as_deltas", "replayed_copies"]
