# SPDX-License-Identifier: MIT
"""Where was the radio when a measurement was made, and how sure is that? (FP3.1 S6)

The answer is one of four classes: ``observed`` (the radio's own fix, or a report at practically the same moment),
``interpolated`` (between two valid fixes), ``estimated`` (one nearby fix, held) or ``unlocated``. Every located answer
carries an uncertainty radius; one larger than ``max_uncertainty_m`` is refused, not drawn.

The radius is a bound, not a standard deviation. It holds when (1) each fix is within its accuracy of the truth,
(2) the radio never moved faster than the declared speed bound, and (3) the clocks agree within the declared
uncertainty. None of these is checked by this code except that two fixes which imply a higher speed raise the bound.
Standard library only.
"""
from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass, replace
from typing import Iterable, Optional

from . import measure as M

OBSERVED, INTERPOLATED, ESTIMATED, UNLOCATED = "observed", "interpolated", "estimated", "unlocated"
CLASSES = (OBSERVED, INTERPOLATED, ESTIMATED, UNLOCATED)

# declared upper speed bounds, m/s. "unknown" is deliberately generous (162 km/h).
PROFILES = {"stationary": 0.5, "walking": 2.5, "urban": 22.0, "highway": 36.0, "unknown": 45.0}
M_PER_DEG = 111_320.0


@dataclass(frozen=True)
class Policy:
    profile: str = "unknown"
    max_uncertainty_m: float = 100.0
    max_bracket_gap_s: float = 120.0
    max_hold_s: float = 120.0               # one-sided: never hold a fix longer than this, whatever the bound says
    observed_within_s: float = 2.0
    default_accuracy_m: float = 20.0        # used, and flagged, when a fix states none
    clock_offset_s: float = 0.0             # added to the measurement time to reach the fixes' clock
    clock_uncertainty_s: float = 1.0
    drift_ppm: float = 20.0
    # a fix without a fix time: usable only if the operator declares how long a report can take to arrive
    unknown_age_s: Optional[float] = None
    implied_speed_margin: float = 1.25

    def __post_init__(self):
        if self.profile not in PROFILES:
            raise ValueError(f"profile: one of {', '.join(PROFILES)}")
        for n in ("max_uncertainty_m", "max_bracket_gap_s", "max_hold_s", "observed_within_s", "default_accuracy_m",
                  "clock_uncertainty_s", "drift_ppm"):
            v = getattr(self, n)
            if not (math.isfinite(v) and v >= 0):
                raise ValueError(f"{n}: a number of 0 or more")


@dataclass(frozen=True)
class Fix:
    t: float                                # fix time (GPS time)
    lat: float
    lon: float
    accuracy_m: Optional[float] = None
    time_slack_s: float = 0.0               # >0 when t is a report time, not a fix time


@dataclass(frozen=True)
class Located:
    cls: str
    lat: Optional[float] = None
    lon: Optional[float] = None
    uncertainty_m: Optional[float] = None
    dt_s: Optional[float] = None
    reason: str = ""                        # unlocated: no_fixes | too_uncertain | too_far_in_time
    accuracy_assumed: bool = False
    profile_exceeded: bool = False          # two fixes imply more speed than declared


def _xy(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    return ((lon - lon0) * M_PER_DEG * math.cos(math.radians(lat0)), (lat - lat0) * M_PER_DEG)


def farthest_in_lens(d: float, r0: float, r1: float, p: float) -> float:
    """Two discs, radius r0 at x=0 and r1 at x=d (r0+r1 >= d): the largest distance from the point (p, 0), 0<=p<=d, to
    any point of their intersection. This is exactly how far off a point drawn on the chord can be."""
    if d < 1e-9:
        return min(r0, r1)
    if d + r1 <= r0:
        return abs(d - p) + r1
    if d + r0 <= r1:
        return p + r0
    x = (d * d + r0 * r0 - r1 * r1) / (2 * d)
    y = math.sqrt(max(0.0, r0 * r0 - x * x))
    return max(math.hypot(x - p, y), r0 - p, p - (d - r1))


def track(positions: Iterable[tuple[float, M.Position]], policy: Policy) -> list[Fix]:
    """Usable fixes from ``(report_utc, position)``, in fix-time order. Invalid and missing ones are left out; one with
    an unknown age is used only with ``policy.unknown_age_s``. A stale report still tells where the radio was at its
    own fix time."""
    out = {}
    for utc, p in positions:
        if p is None or p.lat is None:
            continue
        if p.fix_time is not None:
            f = Fix(p.fix_time, p.lat, p.lon, p.accuracy_m)
        elif policy.unknown_age_s is not None:
            f = Fix(utc, p.lat, p.lon, p.accuracy_m, policy.unknown_age_s)
        else:
            continue
        out[(f.t, f.lat, f.lon)] = f
    return [out[k] for k in sorted(out)]


def associate(t_meas: float, fixes: list[Fix], policy: Policy, *, since_sync_s: float = 0.0,
              times: Optional[list] = None) -> Located:
    """``since_sync_s``: time since the clocks were compared (drift grows the uncertainty)."""
    if not fixes:
        return Located(UNLOCATED, reason="no_fixes")
    t = t_meas + policy.clock_offset_s
    dclk = policy.clock_uncertainty_s + policy.drift_ppm * 1e-6 * abs(since_sync_s)
    times = times if times is not None else [f.t for f in fixes]
    i = bisect_left(times, t)
    before = fixes[i - 1] if i else None
    after = fixes[i] if i < len(fixes) else None
    bound = PROFILES[policy.profile]
    options: list[Located] = []

    def acc(f: Fix) -> tuple[float, bool]:
        return (f.accuracy_m, False) if f.accuracy_m is not None else (policy.default_accuracy_m, True)

    speed, exceeded = bound, False
    if before and after and after.t - before.t > 0:
        gap = after.t - before.t
        x, y = _xy(before.lat, before.lon, after.lat, after.lon)
        d = math.hypot(x, y)
        (a0, f0), (a1, f1) = acc(before), acc(after)
        implied = max(0.0, d - a0 - a1) / (gap + before.time_slack_s + after.time_slack_s)
        if implied > bound:
            speed, exceeded = implied * policy.implied_speed_margin, True
        if gap <= policy.max_bracket_gap_s and not before.time_slack_s and not after.time_slack_s:
            f = (t - before.t) / gap
            r0 = speed * (t - before.t + dclk) + a0 + a1
            r1 = speed * (after.t - t + dclk) + a0 + a1
            # a0+a1 in the radii and max(a0, a1) below cover the error of both end points and of the chord
            u = farthest_in_lens(d, max(r0, 0.0), max(r1, 0.0), f * d) + max(a0, a1)
            options.append(Located(INTERPOLATED, before.lat + f * (after.lat - before.lat),
                                   before.lon + f * (after.lon - before.lon), u,
                                   min(t - before.t, after.t - t), accuracy_assumed=f0 or f1,
                                   profile_exceeded=exceeded))
    for f in (before, after):
        if f is None:
            continue
        dt = abs(t - f.t) + f.time_slack_s
        if dt > policy.max_hold_s:
            continue
        a, assumed = acc(f)
        u = a + speed * (dt + dclk)
        cls = OBSERVED if dt <= policy.observed_within_s else ESTIMATED
        options.append(Located(cls, f.lat, f.lon, u, dt, accuracy_assumed=assumed, profile_exceeded=exceeded))
    if not options:
        return Located(UNLOCATED, reason="too_far_in_time")
    seen = [o for o in options if o.cls == OBSERVED and o.uncertainty_m <= policy.max_uncertainty_m]
    best = min(seen or options, key=lambda o: o.uncertainty_m)
    if best.uncertainty_m > policy.max_uncertainty_m:
        return Located(UNLOCATED, uncertainty_m=round(best.uncertainty_m, 1), dt_s=best.dt_s, reason="too_uncertain",
                       profile_exceeded=exceeded)
    return replace(best, uncertainty_m=round(best.uncertainty_m, 1), dt_s=round(best.dt_s, 3))
