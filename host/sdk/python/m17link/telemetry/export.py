# SPDX-License-Identifier: MIT
"""Telemetry exports: CSV, GeoJSON, GPX, and Station Map events (RC2.2, EXPERIMENTAL).

The Station Map already exports map points (``station_map/m17link_station_map/export.py``: CSV, JSON, GeoJSON, GPX,
KML) and imports ``m17link.location.v1`` JSONL. This module does not replace it: ``to_location_jsonl`` writes events
that its import accepts, and the three formats below add only what a map point lacks (fix/receive time split,
provenance, satellites, battery, reception metadata, units, schema version). Missing values stay empty, never zero.
CSV cells that a spreadsheet would run as a formula are prefixed with ``'`` (as the Station Map does).
"""
from __future__ import annotations

import csv
import io
import json
from typing import Iterable
from xml.sax.saxutils import escape, quoteattr

from .model import SCHEMA, UNITS, TelemetryRecord, iso

CSV_COLUMNS = ["schema", "station", "fix_time_utc", "received_time_utc", "latitude", "longitude", "altitude_m",
               "speed_mps", "course_deg", "accuracy_m", "satellites", "fix_valid", "battery_pct", "rssi_dbm",
               "snr_db", "quality", "reception_source", "message_id", "protocol", "simulation", "provenance"]


def _safe(v):
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        return "'" + v
    return v


def _row(r: TelemetryRecord) -> dict:
    d = r.to_dict()
    d["provenance"] = ";".join(f"{k}={v}" for k, v in sorted(d["provenance"].items()))
    return {c: ("" if d.get(c) is None else _safe(d.get(c))) for c in CSV_COLUMNS}


def to_csv(records: Iterable[TelemetryRecord]) -> str:
    buf = io.StringIO()
    buf.write(f"# {SCHEMA}; units: " + ", ".join(f"{k}={v}" for k, v in UNITS.items()) + "\n")
    w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    w.writeheader()
    for r in records:
        w.writerow(_row(r))
    return buf.getvalue()


def to_geojson(records: Iterable[TelemetryRecord]) -> str:
    feats = []
    by: dict = {}
    for r in records:
        if not r.has_position:
            continue
        d = r.to_dict()
        coords = [r.longitude, r.latitude] + ([r.altitude_m] if r.altitude_m is not None else [])
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": coords}, "properties": d})
        if r.usable_position:
            by.setdefault(r.station, []).append([r.longitude, r.latitude])
    for st, cs in by.items():
        if len(cs) > 1:
            feats.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": cs},
                          "properties": {"station": st, "kind": "track", "schema": SCHEMA}})
    return json.dumps({"type": "FeatureCollection", "schema": SCHEMA, "units": UNITS, "features": feats},
                      ensure_ascii=False, indent=1)


def to_gpx(records: Iterable[TelemetryRecord]) -> str:
    """GPX 1.1. ``<time>`` is the fix time; a point without one has no ``<time>`` (GPX time means fix time). The
    receive time and provenance go in ``<extensions>``. Invalid fixes are left out of the track."""
    by: dict = {}
    for r in records:
        if r.usable_position:
            by.setdefault(r.station, []).append(r)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<gpx version="1.1" creator="m17link-telemetry" xmlns="http://www.topografix.com/GPX/1/1" '
           'xmlns:m17="https://m17link.invalid/telemetry/1">',
           f"<metadata><desc>{escape(SCHEMA)}</desc></metadata>"]
    for st, rs in by.items():
        out.append(f"<trk><name>{escape(st)}</name><trkseg>")
        for r in rs:
            pt = [f"<trkpt lat={quoteattr(f'{r.latitude:.7f}')} lon={quoteattr(f'{r.longitude:.7f}')}>"]
            if r.altitude_m is not None:
                pt.append(f"<ele>{r.altitude_m:g}</ele>")
            if r.fix_time is not None:
                pt.append(f"<time>{iso(r.fix_time)}</time>")
            if r.satellites is not None:
                pt.append(f"<sat>{int(r.satellites)}</sat>")
            ext = [f"<m17:received_time>{iso(r.received_time)}</m17:received_time>"]
            for k in ("speed_mps", "course_deg", "accuracy_m", "battery_pct", "rssi_dbm", "snr_db"):
                v = getattr(r, k)
                if v is not None:
                    ext.append(f"<m17:{k}>{v:g}</m17:{k}>")
            pt.append("<extensions>" + "".join(ext) + "</extensions></trkpt>")
            out.append("".join(pt))
        out.append("</trkseg></trk>")
    out.append("</gpx>")
    return "\n".join(out) + "\n"


def to_location_jsonl(records: Iterable[TelemetryRecord], source: str = "dm32-gateway") -> str:
    """``m17link.location.v1`` events, one per line, for the Station Map import (existing functionality)."""
    lines = [json.dumps(ev, ensure_ascii=False) for ev in (r.to_location_event(source) for r in records) if ev]
    return "\n".join(lines) + ("\n" if lines else "")


EXPORTERS = {"csv": to_csv, "geojson": to_geojson, "gpx": to_gpx, "jsonl": to_location_jsonl}
