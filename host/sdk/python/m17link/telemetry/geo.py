# SPDX-License-Identifier: MIT
"""Geographic computations on telemetry records (RC2.2, EXPERIMENTAL, host only).

The distance and bearing formulas are the Station Map's ``haversine_m`` and ``bearing_deg``
(``station_map/m17link_station_map/geo.py``: haversine on the IUGG mean radius, initial great-circle bearing, no bearing
at a pole). The SDK installs without the Station Map, so they are repeated here and a parity test
(tests/sdk/test_telemetry.py) keeps them identical. The map's own ``distance_m`` is Vincenty on WGS-84; for the
distances of one Gateway and one handheld the two differ by less than 0.5 %.

Track rules (``track_summary``):

* a record without a position, or with ``fix_valid = False``, is skipped (counted ``invalid``);
* an exact repeat (same fix time and position, or same message id) is skipped (``duplicates``);
* a report whose fix time is older than the last accepted one is not used for distance (``out_of_order``);
* a step shorter than the jitter radius (``max(jitter_m, accuracy_m)``) is GPS jitter: no distance is added and the
  anchor point stays where it was (``jitter``);
* a step that implies more than ``max_speed_mps`` is an outlier and skipped (``outliers``).

Ordering and speeds use the fix time when the report carried one, else the host receive time; the basis is reported
(``time_basis``) and a speed derived from receive times is labelled as such. Nothing is interpolated.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Optional

from .model import TelemetryRecord

MEAN_RADIUS_M = 6371008.8
CARDINALS_16 = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")

STATIONARY_MAX_MPS = 0.5      # below: stationary (after jitter filtering)
WALKING_MAX_MPS = 2.5         # 9 km/h; above: vehicle
DEFAULT_JITTER_M = 15.0
DEFAULT_MAX_SPEED_MPS = 100.0  # 360 km/h: faster steps are outliers for a handheld or a vehicle


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians((lon2 - lon1 + 180.0) % 360.0 - 180.0)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * MEAN_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> Optional[float]:
    """Initial great-circle bearing, 0-360 degrees true; None for the same point or at a pole (no direction)."""
    if abs(lat1) >= 90.0 - 1e-9 or abs(lat2) >= 90.0 - 1e-9 or (lat1 == lat2 and (lon2 - lon1) % 360 == 0):
        return None
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians((lon2 - lon1 + 180.0) % 360.0 - 180.0)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def cardinal(bearing: Optional[float], points: int = 16) -> Optional[str]:
    if bearing is None:
        return None
    names = CARDINALS_16 if points == 16 else CARDINALS_16[::2]
    return names[int((bearing % 360) / (360 / len(names)) + 0.5) % len(names)]


@dataclass(frozen=True)
class Relative:
    distance_m: float
    bearing_deg: Optional[float]
    cardinal: Optional[str]
    altitude_diff_m: Optional[float]      # b - a; None unless both altitudes are present


def relative(a: TelemetryRecord, b: TelemetryRecord) -> Optional[Relative]:
    """From ``a`` to ``b``. None if either has no usable position."""
    if not (a.usable_position and b.usable_position):
        return None
    br = bearing_deg(a.latitude, a.longitude, b.latitude, b.longitude)
    alt = None if a.altitude_m is None or b.altitude_m is None else b.altitude_m - a.altitude_m
    return Relative(distance_m(a.latitude, a.longitude, b.latitude, b.longitude), br, cardinal(br), alt)


@dataclass(frozen=True)
class Age:
    seconds: Optional[float]
    basis: str                            # "fix_time" | "fix_time_unknown"
    report_age_s: float                   # since this host received it (always known)


def position_age(r: TelemetryRecord, now: float) -> Age:
    """Age of the POSITION (from the sender's fix time). Without a fix time the position age is unknown; the report
    age (host receive time) is given separately and is never presented as the position age."""
    if r.fix_time is None:
        return Age(None, "fix_time_unknown", now - r.received_time)
    return Age(now - r.fix_time, "fix_time", now - r.received_time)


def order_time(r: TelemetryRecord) -> tuple[float, str]:
    return (r.fix_time, "fix_time") if r.fix_time is not None else (r.received_time, "received_time")


def classify_speed(mps: Optional[float]) -> str:
    if mps is None:
        return "unknown"
    if mps < STATIONARY_MAX_MPS:
        return "stationary"
    return "walking" if mps <= WALKING_MAX_MPS else "vehicle"


@dataclass
class TrackSummary:
    station: str
    points_used: int = 0
    distance_m: float = 0.0
    invalid: int = 0
    duplicates: int = 0
    out_of_order: int = 0
    jitter: int = 0
    outliers: int = 0
    time_basis: str = "none"              # fix_time | received_time | mixed | none
    duration_s: Optional[float] = None
    mean_speed_mps: Optional[float] = None
    movement: str = "unknown"
    segments: list = field(default_factory=list)   # (t, lat, lon, step_m) of accepted anchor points

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d.pop("segments")
        return d


def track_summary(records: Iterable[TelemetryRecord], *, jitter_m: float = DEFAULT_JITTER_M,
                  max_speed_mps: float = DEFAULT_MAX_SPEED_MPS) -> TrackSummary:
    recs = list(records)
    ts = TrackSummary(station=recs[0].station if recs else "")
    seen = set()
    anchor = None                        # (t, lat, lon)
    first_t = last_t = None
    bases = set()
    declared = []
    for r in recs:
        if not r.usable_position:
            ts.invalid += 1
            continue
        key = r.message_id if r.message_id else \
            ((r.fix_time, r.latitude, r.longitude) if r.fix_time is not None else None)
        if key is not None and key in seen:
            ts.duplicates += 1
            continue
        if key is not None:
            seen.add(key)
        t, basis = order_time(r)
        if anchor is not None and t < anchor[0]:
            ts.out_of_order += 1
            continue
        bases.add(basis)
        if r.speed_mps is not None:
            declared.append(r.speed_mps)
        if anchor is None:
            anchor = (t, r.latitude, r.longitude)
            first_t = last_t = t
            ts.points_used = 1
            ts.segments.append((t, r.latitude, r.longitude, 0.0))
            continue
        step = distance_m(anchor[1], anchor[2], r.latitude, r.longitude)
        dt = t - anchor[0]
        if step <= max(jitter_m, r.accuracy_m or 0.0):
            ts.jitter += 1
            last_t = t
            continue
        if dt <= 0 or step / dt > max_speed_mps:
            ts.outliers += 1
            continue
        ts.distance_m += step
        anchor = (t, r.latitude, r.longitude)
        last_t = t
        ts.points_used += 1
        ts.segments.append((t, r.latitude, r.longitude, step))
    ts.time_basis = "none" if not bases else (bases.pop() if len(bases) == 1 else "mixed")
    if first_t is not None and last_t is not None and last_t > first_t:
        ts.duration_s = last_t - first_t
        ts.mean_speed_mps = ts.distance_m / ts.duration_s
    if declared:
        ts.movement = classify_speed(sorted(declared)[len(declared) // 2])     # median of declared speeds
    elif ts.mean_speed_mps is not None:
        ts.movement = classify_speed(ts.mean_speed_mps)
    return ts
