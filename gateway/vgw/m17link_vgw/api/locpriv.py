# SPDX-License-Identifier: MIT
"""What the API may say and give away about positions (contract C13, docs/fp31/LOCATION_POLICY.md, rules 6-9)."""
from __future__ import annotations

import csv
import io
import json

from starlette.responses import Response

from fastapi import HTTPException
from m17link.location_policy import EXPORT, REFUSED, withhold

_POSITION_REPORTS = ("d1", "v1")          # their raw bytes are the position
EXPORT_HEADER = "X-Location-Export"        # an answer that is an export the person asked for, under the export switch


def _no_bytes(obj):
    if isinstance(obj, dict):
        return {k: "" if k == "raw" and str(obj.get("kind", "")).lower() in _POSITION_REPORTS else _no_bytes(v) for k, v in obj.items()}
    return [_no_bytes(v) for v in obj] if isinstance(obj, list) else obj


def shown(gw, obj):
    """``obj`` as a page or a socket may get it: with display off, for everybody, without any coordinate."""
    if gw.location_policy.local_display:
        return obj
    out = _no_bytes(withhold(obj))
    cfg = obj.get("config") if isinstance(obj, dict) else None
    if isinstance(cfg, dict) and "telemetry" in cfg:       # an alert's threshold, not somebody's distance
        out["config"]["telemetry"]["distance_m"] = cfg["telemetry"].get("distance_m")
    return out


async def shown_response(gw, resp):
    """The same for an HTTP answer that is JSON. Files have their own rule (``export_allowed``)."""
    if (gw.location_policy.local_display or EXPORT_HEADER in resp.headers
            or not resp.headers.get("content-type", "").startswith("application/json")):
        return resp
    body = json.dumps(shown(gw, json.loads(b"".join([c async for c in resp.body_iterator]) or b"null")),
                      ensure_ascii=False, separators=(",", ":")).encode()
    out = Response(body, resp.status_code)
    out.raw_headers = [h for h in resp.raw_headers if h[0].lower() != b"content-length"]
    out.raw_headers.append((b"content-length", str(len(body)).encode()))
    return out


def export_allowed(gw, sid: str, asked: bool) -> bool:
    """Coordinates of this station in a file: the switch is on, the person asked this time, and the station agrees."""
    st = gw.stations.get(sid)
    return asked and gw.location_policy.allows(EXPORT, station_allows=not st or bool(st["allow_location"]))


def refuse() -> HTTPException:
    return HTTPException(409, {"error": REFUSED[EXPORT], "detail": "exporting coordinates is switched off, or was not asked for"})


def csv_without_coordinates(body: str) -> tuple[str, int]:
    """The same table with its coordinate columns empty, and the number of rows that had one."""
    lines = body.splitlines(keepends=True)
    notes = 0
    while notes < len(lines) and lines[notes].startswith("#"):    # the telemetry export says its units first
        notes += 1
    rows = list(csv.reader(io.StringIO("".join(lines[notes:]))))
    if not rows:
        return body, 0
    cols = [i for i, name in enumerate(rows[0]) if withhold({name: 1}).get(name) is None]
    n = 0
    for r in rows[1:]:
        had = [i for i in cols if i < len(r) and r[i] != ""]
        n += bool(had)
        for i in had:
            r[i] = ""
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return "".join(lines[:notes]) + out.getvalue(), n
