# SPDX-License-Identifier: MIT
"""Normalized telemetry record and a bounded per-station store (RC2.2, EXPERIMENTAL, host only).

One ``TelemetryRecord`` is one position/status report of one station as this host knows it. Every field is optional
except the station and the host's receive time. A field the sender did not carry stays ``None``; the record never
estimates it. Each present field carries a provenance label in ``provenance``:

* ``DECLARED``  - the sender put it in its report (coordinates, fix time, battery ...)
* ``MEASURED``  - this host or its own radio measured it at reception (RX_META RSSI/quality, host receive time)
* ``REMOTE``    - another station reported a measurement about this reception (kept apart from MEASURED)
* ``DERIVED``   - computed by this host from other fields (labelled with what it came from)

Two times are never interchangeable: ``fix_time`` is the sender's GPS fix time (DECLARED, often absent: VD v1 and META
GNSS carry none); ``received_time`` is this host's clock (MEASURED). Nothing here copies one into the other.

Backwards compatibility: ``from_inbound_position`` reads ``m17link.position_rx.InboundPosition`` and
``from_location_event`` reads an ``m17link.location.v1`` event; ``to_location_event`` writes one back, so the Station
Map, its import and its exports keep working unchanged.
"""
from __future__ import annotations

import datetime as _dt
from collections import OrderedDict, deque
from dataclasses import dataclass, field, fields, replace
from typing import Iterable, Optional

from .. import location as L

SCHEMA = "m17link.telemetry.v1"

DECLARED, MEASURED, REMOTE, DERIVED = "DECLARED", "MEASURED", "REMOTE", "DERIVED"

# field -> unit, for exports and documentation
UNITS = {
    "latitude": "deg (WGS84)", "longitude": "deg (WGS84)", "altitude_m": "m", "speed_mps": "m/s",
    "course_deg": "deg true (0-360)", "accuracy_m": "m (radius)", "satellites": "count", "battery_pct": "%",
    "rssi_dbm": "dBm", "snr_db": "dB", "quality": "radio 0-255 scale", "fix_time": "s since 1970 UTC",
    "received_time": "s since 1970 UTC",
}
OPTIONAL_FIELDS = ("latitude", "longitude", "altitude_m", "speed_mps", "course_deg", "fix_time", "accuracy_m",
                   "satellites", "fix_valid", "battery_pct", "rssi_dbm", "snr_db", "quality")


class TelemetryError(ValueError):
    """A record that cannot be normalized (bad range, missing station). Count it and drop it: never guess."""


def iso(t: Optional[float]) -> Optional[str]:
    return L.iso(t)


def parse_iso(s: Optional[str]) -> Optional[float]:
    if not s:
        return None
    return _dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


@dataclass(frozen=True)
class TelemetryRecord:
    station: str
    received_time: float                          # MEASURED: host clock at receipt; never a fix time
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    altitude_m: Optional[float] = None
    speed_mps: Optional[float] = None
    course_deg: Optional[float] = None
    fix_time: Optional[float] = None              # DECLARED by the sender; None when not carried
    accuracy_m: Optional[float] = None
    satellites: Optional[int] = None
    fix_valid: Optional[bool] = None              # None: the protocol carried no validity
    battery_pct: Optional[float] = None
    # reception metadata of THIS report
    rssi_dbm: Optional[float] = None
    snr_db: Optional[float] = None
    quality: Optional[int] = None
    reception_source: Optional[str] = None        # "local_rx_meta" | "remote_report" | None: no measurement
    message_id: Optional[str] = None              # identity of the report on air (VD id, event id), if any
    protocol: Optional[str] = None
    simulation: bool = False
    provenance: tuple = ()                        # ((field, label), ...) for every present optional field

    def __post_init__(self):
        if not self.station:
            raise TelemetryError("station is required")
        if (self.latitude is None) != (self.longitude is None):
            raise TelemetryError("latitude and longitude come together")
        if self.latitude is not None and not (-90 <= self.latitude <= 90 and -180 <= self.longitude <= 180):
            raise TelemetryError("position out of range")
        if self.course_deg is not None and not 0 <= self.course_deg < 360:
            raise TelemetryError("course out of range")
        if self.battery_pct is not None and not 0 <= self.battery_pct <= 100:
            raise TelemetryError("battery out of range")
        for name in ("speed_mps", "accuracy_m", "satellites"):
            v = getattr(self, name)
            if v is not None and v < 0:
                raise TelemetryError(f"{name} negative")
        prov = dict(self.provenance)
        for name in OPTIONAL_FIELDS:
            if getattr(self, name) is not None and name not in prov:
                raise TelemetryError(f"{name} has no provenance")
        if self.reception_source not in (None, "local_rx_meta", "remote_report"):
            raise TelemetryError("reception_source")

    # ---- views --------------------------------------------------------------------------------------------------
    @property
    def has_position(self) -> bool:
        return self.latitude is not None

    @property
    def usable_position(self) -> bool:
        """A position that may be drawn or measured: present and not declared invalid (``fix_valid`` None is
        "not carried", which the legacy map also accepts; ``False`` is never used)."""
        return self.has_position and self.fix_valid is not False

    def label(self, name: str) -> Optional[str]:
        return dict(self.provenance).get(name)

    def to_dict(self) -> dict:
        d = {f.name: getattr(self, f.name) for f in fields(self) if f.name != "provenance"}
        d["schema"] = SCHEMA
        d["fix_time_utc"] = iso(self.fix_time)
        d["received_time_utc"] = iso(self.received_time)
        d["provenance"] = dict(self.provenance)
        return d

    def to_location_event(self, source: str = "dm32-gateway") -> Optional[dict]:
        """An ``m17link.location.v1`` event for the Station Map (None without a position)."""
        if not self.has_position:
            return None
        ev = {"schema_version": L.SCHEMA_VERSION, "source": source, "callsign": self.station,
              "latitude": self.latitude, "longitude": self.longitude, "altitude_m": self.altitude_m,
              "fix_valid": True if self.fix_valid is None else self.fix_valid,   # legacy map contract (position_rx)
              "fix_time_utc": iso(self.fix_time), "received_time_utc": iso(self.received_time),
              "speed_kmh": None if self.speed_mps is None else self.speed_mps * 3.6,
              "heading_deg": self.course_deg, "accuracy_m": self.accuracy_m,
              "protocol": self.protocol or "m17link-telemetry", "simulation": self.simulation,
              "consent_state": "shared"}
        if self.rssi_dbm is not None or self.snr_db is not None:
            ev["link_quality"] = {"rssi_dbm": self.rssi_dbm, "snr_db": self.snr_db}
        return ev


def make(station: str, received_time: float, *, labels: Optional[dict] = None, **values) -> TelemetryRecord:
    """Build a record from explicit values; every present optional value is labelled DECLARED unless ``labels``
    says otherwise. ``None`` values are kept as None (absent)."""
    labels = labels or {}
    prov = tuple(sorted((k, labels.get(k, MEASURED if k in ("rssi_dbm", "snr_db", "quality") else DECLARED))
                        for k, v in values.items() if v is not None and k in OPTIONAL_FIELDS))
    return TelemetryRecord(station=station, received_time=received_time, provenance=prov, **values)


def from_inbound_position(p) -> TelemetryRecord:
    """``m17link.position_rx.InboundPosition`` -> record. RX_META values are MEASURED only when the radio paired them
    with this reception (``radio_meta``); otherwise they are absent."""
    vals = {"latitude": p.latitude, "longitude": p.longitude, "altitude_m": p.altitude_m,
            "speed_mps": None if p.speed_kmh is None else p.speed_kmh / 3.6, "course_deg": p.heading_deg,
            "fix_time": parse_iso(p.fix_time_utc), "accuracy_m": p.accuracy_m, "fix_valid": p.fix_valid}
    if p.radio_meta:
        vals.update(rssi_dbm=p.rssi_dbm, quality=p.quality)
    return make(p.source, parse_iso(p.received_time_utc), protocol=p.protocol,
                message_id=None if p.vd_id is None else f"vd:{p.source}:{p.vd_id}",
                reception_source="local_rx_meta" if p.radio_meta else None, **vals)


def from_location_event(ev: dict) -> TelemetryRecord:
    """``m17link.location.v1`` event -> record. ``link_quality`` in an event is labelled MEASURED only for a local
    receiver source; anything else is REMOTE (another station's measurement)."""
    lq = ev.get("link_quality") or {}
    local = ev.get("source") in ("dm32-gateway", "sdr", "m17link-sdr")
    rs = None
    if lq.get("rssi_dbm") is not None or lq.get("snr_db") is not None:
        rs = "local_rx_meta" if local else "remote_report"
    lab = MEASURED if local else REMOTE
    spd = ev.get("speed_kmh")
    return make(ev["callsign"], parse_iso(ev["received_time_utc"]), protocol=ev.get("protocol"),
                message_id=ev.get("event_id"), simulation=bool(ev.get("simulation")), reception_source=rs,
                labels={"rssi_dbm": lab, "snr_db": lab},
                latitude=ev.get("latitude"), longitude=ev.get("longitude"), altitude_m=ev.get("altitude_m"),
                speed_mps=None if spd is None else spd / 3.6, course_deg=ev.get("heading_deg"),
                fix_time=parse_iso(ev.get("fix_time_utc")), accuracy_m=ev.get("accuracy_m"),
                fix_valid=ev.get("fix_valid"), rssi_dbm=lq.get("rssi_dbm"), snr_db=lq.get("snr_db"))


@dataclass
class StoreStats:
    added: int = 0
    duplicates: int = 0
    evicted_records: int = 0
    evicted_stations: int = 0


@dataclass
class TelemetryStore:
    """Bounded memory: at most ``max_stations`` stations (least recently heard evicted) and ``per_station`` records
    each (oldest evicted). Exact duplicates (same station and message id, or same station, fix time and position)
    are counted and dropped."""
    max_stations: int = 64
    per_station: int = 512
    stats: StoreStats = field(default_factory=StoreStats)
    _by: "OrderedDict[str, deque]" = field(default_factory=OrderedDict)

    def _key(self, r: TelemetryRecord):
        if r.message_id:
            return ("id", r.message_id)
        if r.fix_time is not None:
            return ("fix", r.fix_time, r.latitude, r.longitude)
        return None

    def add(self, r: TelemetryRecord) -> bool:
        q = self._by.get(r.station)
        k = self._key(r)
        if q is not None and k is not None and any(self._key(x) == k for x in q):
            self.stats.duplicates += 1
            return False
        if q is None:
            q = self._by[r.station] = deque(maxlen=self.per_station)
            while len(self._by) > self.max_stations:
                _, old = self._by.popitem(last=False)
                self.stats.evicted_stations += 1
                self.stats.evicted_records += len(old)
        else:
            self._by.move_to_end(r.station)
        if len(q) == q.maxlen:
            self.stats.evicted_records += 1
        q.append(r)
        self.stats.added += 1
        return True

    def extend(self, rs: Iterable[TelemetryRecord]) -> int:
        return sum(self.add(r) for r in rs)

    def stations(self) -> list[str]:
        return list(self._by)

    def records(self, station: str) -> list[TelemetryRecord]:
        return list(self._by.get(station, ()))

    def all(self) -> list[TelemetryRecord]:
        return [r for q in self._by.values() for r in q]

    def latest(self, station: str) -> Optional[TelemetryRecord]:
        q = self._by.get(station)
        return q[-1] if q else None

    def __len__(self) -> int:
        return sum(len(q) for q in self._by.values())


__all__ = ["SCHEMA", "UNITS", "TelemetryRecord", "TelemetryStore", "TelemetryError", "make",
           "from_inbound_position", "from_location_event", "DECLARED", "MEASURED", "REMOTE", "DERIVED", "replace"]
