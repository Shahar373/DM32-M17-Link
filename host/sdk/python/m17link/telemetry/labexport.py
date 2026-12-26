# SPDX-License-Identifier: MIT
"""CSV and GPX export of lab records (S6). Coordinates leave the program only when the caller asks
(``include_positions``), and only for callsigns the privacy switch allows. Missing values are empty cells, never 0.
CSV cells a spreadsheet would run as a formula are prefixed with ``'``."""
from __future__ import annotations

import csv
import io
from typing import Callable, Iterable, Optional
from xml.sax.saxutils import escape, quoteattr

from . import measure as M
from .model import iso

METRIC_COLUMNS = ("rssi", "snr", "rel_power", "freq_offset", "fer", "ber", "crc_fail", "sync_loss",
                  "frames_expected", "frames_received", "frame_loss", "max_consecutive_loss", "ack_latency",
                  "recovery_time")
BASE_COLUMNS = ("event_id", "experiment_id", "type", "utc_iso", "utc", "observer", "link", "callsign", "device_id",
                "codec", "mode_requested", "mode_effective", "message_key", "delivery_state", "category", "source",
                "note")
POSITION_COLUMNS = ("lat", "lon", "position_validity", "position_age_s", "accuracy_m")
Allow = Callable[[str], bool]


def _safe(v):
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def _pos_allowed(r: M.Record, include: bool, allow: Optional[Allow]) -> bool:
    return include and r.position is not None and (allow is None or allow(r.callsign or ""))


def preview(records: Iterable[M.Record], *, include_positions: bool, allow_location: Optional[Allow] = None) -> dict:
    """What an export would contain, to show before writing it."""
    n = pos = withheld = 0
    calls, cats = set(), set()
    t0 = t1 = None
    for r in records:
        n += 1
        t0 = r.utc if t0 is None else min(t0, r.utc)
        t1 = r.utc if t1 is None else max(t1, r.utc)
        cats.add(r.category)
        if r.callsign:
            calls.add(r.callsign)
        if r.position is not None and r.position.lat is not None:
            if _pos_allowed(r, include_positions, allow_location):
                pos += 1
            else:
                withheld += 1
    return {"records": n, "with_coordinates": pos, "coordinates_withheld": withheld, "callsigns": sorted(calls),
            "categories": sorted(cats), "from": t0, "to": t1}


def to_csv(records: Iterable[M.Record], *, include_positions: bool = False,
           allow_location: Optional[Allow] = None, cut: str = "") -> str:
    """``cut`` says, in the file itself, that older records were left out."""
    metric_cols = []
    for m in METRIC_COLUMNS:
        metric_cols += [f"{m}", f"{m}_kind", f"{m}_outbound", f"{m}_outbound_kind"]
    columns = list(BASE_COLUMNS) + list(POSITION_COLUMNS) + metric_cols
    buf = io.StringIO()
    buf.write("# m17link.lab export v1; empty cell = not available (see the *_kind column); times are UTC\n")
    if cut:
        buf.write(f"# {cut}\n")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(columns)
    for r in records:
        row = {c: "" for c in columns}
        d = r.delivery
        row.update({"event_id": r.event_id, "experiment_id": r.experiment_id, "type": r.type, "utc_iso": iso(r.utc),
                    "utc": repr(float(r.utc)), "observer": r.observer, "link": r.link,
                    "callsign": r.callsign or "", "device_id": r.device_id or "", "codec": r.codec or "",
                    "mode_requested": r.mode_requested or "", "mode_effective": r.mode_effective or "",
                    "message_key": d.message_key if d else "", "delivery_state": d.state if d else "",
                    "category": r.category, "source": r.source, "note": r.note or ""})
        if r.position is not None:
            row["position_validity"] = r.position.validity
            row["position_age_s"] = "" if r.position.age_s is None else r.position.age_s
            if r.position.lat is not None and _pos_allowed(r, include_positions, allow_location):
                row["lat"], row["lon"] = f"{r.position.lat:.7f}", f"{r.position.lon:.7f}"
                row["accuracy_m"] = "" if r.position.accuracy_m is None else r.position.accuracy_m
        for m in r.metrics:
            if m.name not in METRIC_COLUMNS:
                continue
            key = m.name + ("_outbound" if m.direction == M.OUTBOUND else "")
            row[key] = "" if m.value is None else m.value
            row[f"{key}_kind"] = m.kind
        if d and d.latency_s is not None and row["ack_latency"] == "":
            row["ack_latency"], row["ack_latency_kind"] = d.latency_s, M.MEASURED
        w.writerow([row[c] if isinstance(row[c], (int, float)) else _safe(row[c]) for c in columns])
    return buf.getvalue()


def _labelled(name: str, records: list) -> str:
    """A track that was not measured on hardware says so in its own name, which every map program shows."""
    other = sorted({r.category for r in records} - {"HARDWARE"})
    return f"[{', '.join(other)}] {name}" if other else name


def to_gpx(records: Iterable[M.Record], *, include_positions: bool = True,
           allow_location: Optional[Allow] = None, cut: str = "") -> str:
    """GPX 1.1 tracks (one per observer and callsign) and waypoints for markers. ``<time>`` is the fix time only; a
    stale or undated fix says so in ``<cmt>``. Invalid or missing fixes are not drawn."""
    tracks: dict = {}
    marks, seen = [], set()
    categories: set = set()
    for r in sorted(records, key=M.sort_key):
        categories.add(r.category)
        p = r.position
        if p is None or p.lat is None or not _pos_allowed(r, include_positions, allow_location):
            continue
        if r.type == "marker":
            marks.append(r)
            continue
        key = (r.observer, r.callsign or r.observer, p.fix_time or r.utc, p.lat, p.lon)
        if key in seen:
            continue
        seen.add(key)
        tracks.setdefault((r.observer, r.callsign or r.observer), []).append(r)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<gpx version="1.1" creator="m17link-lab" xmlns="http://www.topografix.com/GPX/1/1">']
    note = " · ".join(filter(None, [", ".join(sorted(categories)), cut]))
    if note:
        out.append(f"<metadata><desc>{escape(note)}</desc></metadata>")
    for r in marks:
        out.append(f"<wpt lat={quoteattr(f'{r.position.lat:.7f}')} lon={quoteattr(f'{r.position.lon:.7f}')}>"
                   f"<name>{escape(_labelled(r.note or 'marker', [r]))}</name></wpt>")
    for (observer, call), rs in sorted(tracks.items()):
        out.append(f"<trk><name>{escape(_labelled(f'{observer} {call}', rs))}</name><trkseg>")
        for r in sorted(rs, key=lambda r: r.position.fix_time or r.utc):
            p = r.position
            pt = f"<trkpt lat={quoteattr(f'{p.lat:.7f}')} lon={quoteattr(f'{p.lon:.7f}')}>"
            if p.fix_time is not None:
                pt += f"<time>{iso(p.fix_time)}</time>"
            if p.validity != M.GPS_VALID:
                pt += f"<cmt>{escape(p.validity)}</cmt>"
            out.append(pt + "</trkpt>")
        out.append("</trkseg></trk>")
    out.append("</gpx>")
    return "\n".join(out) + "\n"
