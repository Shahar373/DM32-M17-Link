# SPDX-License-Identifier: MIT
"""Minimal Python client for the Station Map ingest API (standard library only).

    from m17link_station_map.client import StationMapClient, make_event
    c = StationMapClient("http://127.0.0.1:8417", token=open(".../ingest_token").read().strip())
    c.send([make_event("SIM-A01", 30.61, 34.80, source="file-replay", simulation=True)])

The token file is ``<data folder>/ingest_token`` (``python -m m17link_station_map token`` prints the path).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Iterable

from .model import SCHEMA_VERSION
from .timeutil import iso, now


class StationMapError(RuntimeError):
    pass


def make_event(callsign: str, lat: float | None, lon: float | None, *, source: str, simulation: bool,
               fix_time: float | None = None, consent_state: str = "shared", **fields) -> dict:
    """Build one ``m17link.location.v1`` event. Pass ``lat=None, lon=None`` for a report without a fix."""
    ev = {"schema_version": SCHEMA_VERSION, "source": source, "callsign": callsign, "latitude": lat,
          "longitude": lon, "fix_valid": lat is not None and lon is not None,
          "fix_time_utc": iso(fix_time) if fix_time is not None else None, "received_time_utc": iso(now()),
          "simulation": simulation, "consent_state": consent_state}
    ev.update(fields)
    return ev


class StationMapClient:
    def __init__(self, url: str = "http://127.0.0.1:8417", token: str = "", timeout: float = 10.0):
        self.url = url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _req(self, method: str, path: str, body: bytes | None = None, ctype: str = "application/json"):
        req = urllib.request.Request(self.url + path, data=body, method=method)
        if body is not None:
            req.add_header("Content-Type", ctype)
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            raise StationMapError(f"HTTP {e.code}: {e.read()[:300].decode(errors='replace')}") from None
        except urllib.error.URLError as e:
            raise StationMapError(f"cannot reach {self.url}: {e.reason}") from None

    def health(self) -> dict:
        return self._req("GET", "/api/v1/health")

    def send(self, events: Iterable[dict]) -> list[dict]:
        evs = list(events)
        out: list[dict] = []
        for i in range(0, len(evs), 1000):
            body = json.dumps(evs[i:i + 1000]).encode()
            out.extend(self._req("POST", "/api/v1/events", body)["results"])
        return out

    def stations(self) -> list[dict]:
        return self._req("GET", "/api/v1/stations")["stations"]
