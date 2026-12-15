# SPDX-License-Identifier: MIT
"""Export (CSV, JSON, GeoJSON, GPX, KML) and import (JSON, JSONL, CSV) of location data.

* Times are RFC 3339 UTC (``Z``). GeoJSON and KML order coordinates longitude, latitude[, altitude]; GPX and CSV
  name them explicitly.
* GeoJSON lines that cross the antimeridian are split (RFC 7946 §3.1.9).
* CSV cells that a spreadsheet would run as a formula (``= + - @``) are prefixed with ``'``.
* Imports are bounded (size, lines, errors) and every line is validated like a live event. Imported events get
  ``source = "file-replay"`` (the original is kept in ``x-original-source``) so the source allow-list still decides.
"""
from __future__ import annotations

import csv
import io
import json
from typing import Any, Iterable
from xml.sax.saxutils import escape, quoteattr

from . import timeutil
from .model import SCHEMA_VERSION
from .validation import parse_json_event

FORMATS = {
    "csv": ("text/csv; charset=utf-8", "csv"),
    "json": ("application/json", "json"),
    "geojson": ("application/geo+json", "geojson"),
    "gpx": ("application/gpx+xml", "gpx"),
    "kml": ("application/vnd.google-earth.kml+xml", "kml"),
}
CSV_COLUMNS = ["station_id", "callsign", "time_utc", "fix_time_utc", "received_time_utc", "latitude", "longitude",
               "altitude_m", "speed_kmh", "heading_deg", "accuracy_m", "receiver_id", "channel", "source",
               "simulation", "late"]
MAX_IMPORT_BYTES = 50 * 1024 * 1024
MAX_IMPORT_LINES = 2_000_000
MAX_REPORTED_ERRORS = 50
IMPORT_SOURCE = "file-replay"


def _csv_safe(v: Any) -> Any:
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def group(points: list[dict], callsigns: dict[str, str | None]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for p in sorted(points, key=lambda r: (r["station_id"], r["t"])):
        out.setdefault(p["station_id"], []).append(p)
    return out


def to_csv(points: list[dict], callsigns: dict[str, str | None]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)
    for p in sorted(points, key=lambda r: (r["t"], r["station_id"])):
        s = _csv_safe
        w.writerow([
            s(p["station_id"]), s(callsigns.get(p["station_id"])), timeutil.iso(p["t"]), timeutil.iso(p["fix_time"]),
            timeutil.iso(p["received_time"]), f"{p['lat']:.7f}", f"{p['lon']:.7f}", p["alt"], p["speed"],
            p["heading"], p["accuracy"], s(p["receiver_id"]), s(p["channel"]), s(p["source"]), bool(p["simulation"]),
            bool(p.get("late"))])
    return buf.getvalue()


def to_events(points: list[dict], callsigns: dict[str, str | None]) -> list[dict]:
    """Position history as ``m17link.location.v1`` events (re-importable)."""
    out = []
    for p in sorted(points, key=lambda r: (r["t"], r["station_id"])):
        cs = callsigns.get(p["station_id"])
        out.append({
            "schema_version": SCHEMA_VERSION, "station_id": p["station_id"], "callsign": cs,
            "latitude": p["lat"], "longitude": p["lon"], "altitude_m": p["alt"], "speed_kmh": p["speed"],
            "heading_deg": p["heading"], "accuracy_m": p["accuracy"], "fix_valid": True,
            "fix_time_utc": timeutil.iso(p["fix_time"]), "received_time_utc": timeutil.iso(p["received_time"]),
            "receiver_id": p["receiver_id"], "channel": p["channel"], "source": p["source"] or IMPORT_SOURCE,
            "simulation": bool(p["simulation"]), "consent_state": "shared",
        })
    return out


def to_json(points: list[dict], callsigns: dict[str, str | None]) -> str:
    return json.dumps({"format": "m17link.station-map.export.v1", "exported_at": timeutil.iso(timeutil.now()),
                       "events": to_events(points, callsigns)}, ensure_ascii=False, indent=1)


def _split_antimeridian(coords: list[list[float]]) -> list[list[list[float]]]:
    parts: list[list[list[float]]] = [[coords[0]]] if coords else []
    for c in coords[1:]:
        prev = parts[-1][-1]
        if abs(c[0] - prev[0]) > 180:
            # interpolate the crossing latitude
            lon1, lat1 = prev[0], prev[1]
            lon2 = c[0] + (360 if c[0] < lon1 else -360)
            f = (180 * (1 if lon1 > 0 else -1) - lon1) / (lon2 - lon1) if lon2 != lon1 else 0.5
            lat_x = lat1 + f * (c[1] - lat1)
            edge = 180.0 if lon1 > 0 else -180.0
            parts[-1].append([edge, round(lat_x, 7)])
            parts.append([[-edge, round(lat_x, 7)], c])
        else:
            parts[-1].append(c)
    return parts


def _coord(p: dict) -> list[float]:
    c = [round(p["lon"], 7), round(p["lat"], 7)]
    if p.get("alt") is not None:
        c.append(p["alt"])
    return c


def to_geojson(points: list[dict], callsigns: dict[str, str | None]) -> str:
    feats = []
    for sid, pts in group(points, callsigns).items():
        props = {"station_id": sid, "callsign": callsigns.get(sid), "points": len(pts),
                 "start_utc": timeutil.iso(pts[0]["t"]), "end_utc": timeutil.iso(pts[-1]["t"]),
                 "simulation": bool(pts[-1]["simulation"])}
        if len(pts) >= 2:
            parts = _split_antimeridian([_coord(p) for p in pts])
            geom = ({"type": "LineString", "coordinates": parts[0]} if len(parts) == 1 else
                    {"type": "MultiLineString", "coordinates": parts})
            feats.append({"type": "Feature", "geometry": geom,
                          "properties": {**props, "kind": "track",
                                         "times_utc": [timeutil.iso(p["t"]) for p in pts]}})
        last = pts[-1]
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": _coord(last)},
                      "properties": {**props, "kind": "last_position", "time_utc": timeutil.iso(last["t"])}})
    return json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False)


def to_gpx(points: list[dict], callsigns: dict[str, str | None]) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<gpx version="1.1" creator="M17Link Station Map" xmlns="http://www.topografix.com/GPX/1/1">',
           f"<metadata><time>{timeutil.iso_seconds(timeutil.now())}</time></metadata>"]
    for sid, pts in group(points, callsigns).items():
        out.append(f"<trk><name>{escape(callsigns.get(sid) or sid)}</name><desc>{escape(sid)}</desc><trkseg>")
        for p in pts:
            ele = f"<ele>{p['alt']}</ele>" if p.get("alt") is not None else ""
            out.append(f'<trkpt lat="{p["lat"]:.7f}" lon="{p["lon"]:.7f}">{ele}'
                       f"<time>{timeutil.iso_seconds(p['t'])}</time></trkpt>")
        out.append("</trkseg></trk>")
    out.append("</gpx>")
    return "\n".join(out) + "\n"


def to_kml(points: list[dict], callsigns: dict[str, str | None]) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
           "<name>M17Link Station Map export</name>"]
    for sid, pts in group(points, callsigns).items():
        name = escape(callsigns.get(sid) or sid)
        out.append(f"<Folder><name>{name}</name>")

        def kc(p):
            return f"{p['lon']:.7f},{p['lat']:.7f}" + (f",{p['alt']}" if p.get("alt") is not None else "")

        if len(pts) >= 2:
            out.append(f"<Placemark><name>{name} track</name><LineString><tessellate>1</tessellate><coordinates>"
                       + " ".join(kc(p) for p in pts) + "</coordinates></LineString></Placemark>")
        last = pts[-1]
        out.append(f"<Placemark><name>{name}</name><TimeStamp><when>{timeutil.iso_seconds(last['t'])}</when>"
                   f"</TimeStamp><Point><coordinates>{kc(last)}</coordinates></Point></Placemark></Folder>")
    out.append("</Document></kml>")
    return "\n".join(out) + "\n"


EXPORTERS = {"csv": to_csv, "json": to_json, "geojson": to_geojson, "gpx": to_gpx, "kml": to_kml}


# ---- import ------------------------------------------------------------------------------------------------
class ImportError_(ValueError):
    pass


def _csv_row_to_event(row: dict) -> dict:
    def num(k):
        v = (row.get(k) or "").strip()
        return float(v) if v else None

    def text(k):
        v = (row.get(k) or "").strip()
        if v.startswith("'"):
            v = v[1:]
        return v or None

    return {"schema_version": SCHEMA_VERSION, "station_id": text("station_id"), "callsign": text("callsign"),
            "latitude": num("latitude"), "longitude": num("longitude"), "altitude_m": num("altitude_m"),
            "speed_kmh": num("speed_kmh"), "heading_deg": num("heading_deg"), "accuracy_m": num("accuracy_m"),
            "fix_valid": True, "fix_time_utc": text("fix_time_utc"), "received_time_utc": text("received_time_utc"),
            "receiver_id": text("receiver_id"), "channel": text("channel"), "source": text("source") or "csv",
            "simulation": (row.get("simulation") or "").strip().lower() == "true", "consent_state": "shared"}


def _no_constant(c):
    raise ValueError(f"JSON constant {c} is not allowed")


def _jsonl(text: str, events: list, err) -> None:
    for i, line in enumerate(text.splitlines(), start=1):
        if i > MAX_IMPORT_LINES:
            raise ImportError_("too many lines")
        if not line.strip():
            continue
        try:
            events.append(parse_json_event(line))
        except (ValueError, RecursionError) as e:
            err(i, str(e)[:60] or "invalid_json")


def parse_import(data: bytes, filename: str = "") -> tuple[list[dict], list[dict]]:
    """Return (events, errors). Raises ImportError_ for a file that cannot be read at all."""
    if len(data) > MAX_IMPORT_BYTES:
        raise ImportError_(f"file larger than {MAX_IMPORT_BYTES // (1024 * 1024)} MB")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportError_("the file is not UTF-8 text") from None
    events: list[dict] = []
    errors: list[dict] = []
    stripped = text.lstrip()
    name = filename.lower()

    def err(line: int, code: str):
        if len(errors) < MAX_REPORTED_ERRORS:
            errors.append({"line": line, "error": code})

    if name.endswith(".csv") or stripped.startswith("station_id,"):
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or "latitude" not in reader.fieldnames:
            raise ImportError_("CSV without a latitude column")
        for i, row in enumerate(reader, start=2):
            if i > MAX_IMPORT_LINES:
                raise ImportError_("too many lines")
            try:
                events.append(_csv_row_to_event(row))
            except (ValueError, TypeError):
                err(i, "csv_value")
    elif stripped[:1] in ("{", "[") and not name.endswith(".jsonl"):
        doc = None
        try:
            doc = json.loads(text, parse_constant=_no_constant)
        except (ValueError, RecursionError):
            if stripped[:1] == "[":
                raise ImportError_("invalid JSON") from None
        if doc is not None:
            items = doc.get("events") if isinstance(doc, dict) else doc
            if isinstance(doc, dict) and not isinstance(items, list):
                items = [doc]
            for i, it in enumerate(items, start=1):
                (events.append(it) if isinstance(it, dict) else err(i, "not_object"))
        else:
            _jsonl(text, events, err)
    else:
        _jsonl(text, events, err)
    for e in events:
        orig = e.get("source")
        e["x-original-source"] = orig if isinstance(orig, str) else None
        e["source"] = IMPORT_SOURCE
    return events, errors


def iter_jsonl(lines: Iterable[str]) -> Iterable[tuple[int, dict | None, str | None]]:
    for i, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            yield i, parse_json_event(line), None
        except (ValueError, RecursionError) as e:
            yield i, None, str(e)[:80]
