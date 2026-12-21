# SPDX-License-Identifier: MIT
"""Position prediction (dead reckoning) for display and simulation only (RC2.2, EXPERIMENTAL).

An ESTIMATE, never a measurement: it is never stored as a position, never exported as one and never sent. Rules:

* only from a report with a valid fix, a known fix time, a known course and a speed of at least ``MIN_SPEED_MPS``;
* only up to ``HORIZON_S`` seconds after the fix: older reports are not predicted (the receiver shows the report);
* always with an uncertainty radius that grows with time: the report's accuracy (or ``ASSUMED_ACC_M`` when unknown,
  flagged) plus ``SPEED_ERR_MPS + HEADING_FRAC * speed`` metres per second.
"""
from __future__ import annotations

import math
from typing import Optional

HORIZON_S = 60.0
MIN_SPEED_MPS = 0.5
ASSUMED_ACC_M = 10.0
SPEED_ERR_MPS = 0.5
HEADING_FRAC = 0.15          # ~8.6 deg of course error, in metres per metre travelled


def radius_m(acc_m: Optional[float], speed_mps: float, dt_s: float) -> float:
    base = ASSUMED_ACC_M if acc_m is None else acc_m
    return base + dt_s * (SPEED_ERR_MPS + HEADING_FRAC * speed_mps)


def why_not(fix_valid: Optional[bool], fix_age_s: Optional[float], speed_mps: Optional[float],
            course_deg: Optional[float]) -> Optional[str]:
    """None when a prediction is allowed, else the reason (a stable code)."""
    if fix_valid is False:
        return "fix_invalid"
    if fix_age_s is None:
        return "fix_time_unknown"
    if fix_age_s < 0:
        return "fix_time_in_future"
    if fix_age_s > HORIZON_S:
        return "stale"
    if speed_mps is None or course_deg is None:
        return "no_speed_or_course"
    if speed_mps < MIN_SPEED_MPS:
        return "not_moving"
    return None


def offset_m(speed_mps: float, course_deg: float, dt_s: float) -> tuple:
    """(east, north) metres travelled."""
    d = speed_mps * dt_s
    c = math.radians(course_deg)
    return d * math.sin(c), d * math.cos(c)


def estimate(lat: float, lon: float, *, fix_valid: Optional[bool], fix_age_s: Optional[float],
             speed_mps: Optional[float], course_deg: Optional[float], accuracy_m: Optional[float]) -> dict:
    reason = why_not(fix_valid, fix_age_s, speed_mps, course_deg)
    if reason:
        return {"available": False, "reason": reason, "estimated": True}
    e, n = offset_m(speed_mps, course_deg, fix_age_s)
    plat = lat + n / 111_320.0
    plon = lon + e / (111_320.0 * max(math.cos(math.radians(lat)), 1e-6))
    plon = (plon + 180.0) % 360.0 - 180.0
    return {"available": True, "estimated": True, "lat": plat, "lon": plon, "dt_s": round(fix_age_s, 1),
            "horizon_s": HORIZON_S, "radius_m": round(radius_m(accuracy_m, speed_mps, fix_age_s), 1),
            "accuracy_assumed": accuracy_m is None, "basis": "dead_reckoning(speed, course)"}
