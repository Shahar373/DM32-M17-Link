# SPDX-License-Identifier: MIT
"""SYNTHETIC routes and the smart-reporting study (RC2.2, EXPERIMENTAL, offline only).

Everything here is artificial: a deterministic route (seeded jitter) around an arbitrary point, and a model of two
reporting policies. No radio setting is read or changed; the reporting policies are evaluated on paper only.

Study metrics per policy: report count, on-air bytes and air time (VD v1 packet sizes from ``locv2.cost``), position
error of the last report against the synthetic truth (freshness), mean age of the last report, and a battery-cost proxy
(transmit seconds x an assumed relative TX power; NOT a measured battery figure). A ``budget_per_hour`` caps both
policies (rolling hour), so the smart policy can never send more than the budget it is compared against.
"""
from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass
from typing import Optional

from . import locv2
from .geo import distance_m

ORIGIN = (32.0000, 34.9000)          # arbitrary synthetic point
TX_POWER_PROXY_W = 5.0               # assumed relative transmit power for the proxy (not a radio setting)


@dataclass(frozen=True)
class TruthPoint:
    t: float
    lat: float
    lon: float
    alt: float
    speed: float                     # m/s, true
    course: Optional[float]
    fix: bool                        # GPS has a fix at this second
    phase: str
    jitter_lat: float
    jitter_lon: float


def _move(lat, lon, course, dist):
    dlat = dist * math.cos(math.radians(course)) / 111_320.0
    dlon = dist * math.sin(math.radians(course)) / (111_320.0 * math.cos(math.radians(lat)))
    return lat + dlat, lon + dlon


PHASES = (  # (name, seconds, speed m/s, course changes [(at_s, course)])
    ("stationary", 600, 0.0, ()),
    ("walking", 900, 1.4, ((0, 45.0), (450, 90.0))),
    ("vehicle", 1200, 14.0, ((0, 90.0), (300, 135.0), (700, 180.0), (1000, 270.0))),
    ("gps_loss", 120, 14.0, ((0, 270.0),)),
    ("vehicle", 300, 12.0, ((0, 300.0),)),
    ("stationary", 600, 0.0, ()),
)


def route(seed: int = 7, jitter_m: float = 4.0, t0: float = 1_798_000_000.0,
          origin: tuple = ORIGIN) -> list[TruthPoint]:
    rnd = random.Random(seed)
    lat, lon = origin
    pts, t, course = [], t0, 0.0
    for name, secs, spd, turns in PHASES:
        tmap = dict(turns)
        for s in range(secs):
            if s in tmap:
                course = tmap[s]
            if spd:
                lat, lon = _move(lat, lon, course, spd)
            j = rnd.gauss(0, jitter_m)
            jc = rnd.uniform(0, 360)
            jl, jo = _move(lat, lon, jc, j)
            pts.append(TruthPoint(t, lat, lon, 50.0 + 0.002 * (t - t0), spd, course if spd else None,
                                  name != "gps_loss", name, jl, jo))
            t += 1
    return pts


@dataclass
class Policy:
    name: str
    interval_s: Optional[float] = None     # fixed
    min_s: float = 30.0                    # smart
    max_s: float = 600.0
    distance_m: float = 150.0
    turn_deg: float = 30.0
    turn_min_speed: float = 1.0


def _decide(p: Policy, pt: TruthPoint, last: Optional[TruthPoint]) -> bool:
    if last is None:
        return True
    dt = pt.t - last.t
    if p.interval_s is not None:
        return dt >= p.interval_s
    if dt < p.min_s:
        return False
    if dt >= p.max_s:
        return True
    if distance_m(last.jitter_lat, last.jitter_lon, pt.jitter_lat, pt.jitter_lon) >= p.distance_m:
        return True
    if pt.speed >= p.turn_min_speed and pt.course is not None and last.course is not None:
        d = abs((pt.course - last.course + 180) % 360 - 180)
        if d >= p.turn_deg:
            return True
    return False


def simulate(p: Policy, pts: list[TruthPoint], budget_per_hour: Optional[int] = None) -> dict:
    """Reports are sent only with a fix. Returns the metrics and the report times."""
    c = locv2.cost("v1")
    sent: list[TruthPoint] = []
    window: deque = deque()
    blocked = 0
    errs, ages = [], []
    for pt in pts:
        last = sent[-1] if sent else None
        if pt.fix and _decide(p, pt, last):
            while window and pt.t - window[0] >= 3600:
                window.popleft()
            if budget_per_hour is not None and len(window) >= budget_per_hour:
                blocked += 1                   # seconds in which the policy wanted to send but the budget said no
            else:
                sent.append(pt)
                window.append(pt.t)
                last = pt
        if last is not None:
            errs.append(distance_m(last.jitter_lat, last.jitter_lon, pt.lat, pt.lon))
            ages.append(pt.t - last.t)
    errs.sort()
    n = len(sent)
    hours = (pts[-1].t - pts[0].t + 1) / 3600.0
    return {"policy": p.name, "reports": n, "reports_per_hour": round(n / hours, 1),
            "bytes_on_air": n * c["packet_payload_bytes"], "airtime_s": round(n * c["airtime_s"], 2),
            "battery_proxy_j": round(n * c["airtime_s"] * TX_POWER_PROXY_W, 1),
            "mean_error_m": round(sum(errs) / len(errs), 1), "p95_error_m": round(errs[int(0.95 * len(errs))], 1),
            "max_error_m": round(errs[-1], 1), "mean_age_s": round(sum(ages) / len(ages), 1),
            "budget_blocked_s": blocked, "report_times": [s.t for s in sent]}


DEFAULT_POLICIES = (Policy("fixed_60s", interval_s=60), Policy("fixed_300s", interval_s=300), Policy("smart"),
                    Policy("smart_sparse", min_s=60, distance_m=400, turn_deg=45))


def study(seed: int = 7, budget_per_hour: int = 60) -> list[dict]:
    pts = route(seed)
    out = []
    for p in DEFAULT_POLICIES:
        r = simulate(p, pts, budget_per_hour)
        r.pop("report_times")
        out.append(r)
    return out
