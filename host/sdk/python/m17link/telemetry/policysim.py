# SPDX-License-Identifier: MIT
"""Combined reporting-policy simulation for one vehicle Gateway and one field handheld (RC2.2, SIMULATION).

Offline only: a synthetic route (``sim.route``), a synthetic traffic mix and airtime arithmetic. Nothing is sent and
no limit is changed. Results go into docs/rc2-2/LOCATION_V2_PROPOSAL.md section 6.

Location policies (the handheld reports to the Gateway):

* ``posrep``     a Python re-statement of the firmware rules in firmware/apps/m17l_posrep.h with the handheld
                 defaults (M17L_POSREP_CFG_HANDHELD: min 10 s, periodic 300 s, move 100 m confirmed on 2 checks,
                 stale 10 s, x2 periodic after 2 stationary reports). Checks once a second. Not the C code.
* ``fixed_60s``  one report every 60 s while there is a fix.
* ``adaptive``   min 10 s; a report when the receiver's estimate is 50 m off (last report for v1, dead reckoning
                 with the reported speed and course for ``adaptive_dr``, which needs D1); at least every 120 s while
                 moving and 600 s while stationary.

Device telemetry (DT1) every 300 s or 600 s. Position error and age are measured every second against the true
position, from the receiver's point of view (last report, or dead reckoning for ``adaptive_dr``).
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Optional

from . import sim
from .geo import distance_m

FRAME_S = 0.040
FIXED_FRAMES = 3                      # preamble, LSF, EOT


def packet_s(data_frames: int) -> float:
    return (FIXED_FRAMES + data_frames) * FRAME_S


LOC_S = packet_s(1)                   # v1, D1 and DT1 are each one data frame
TEXT_S = packet_s(2)                  # a short text (up to 39 body bytes without in-VD destination)
ACK_S = packet_s(1)

# Gateway TX limits, read-only from gateway/vgw/m17link_vgw/config (RadioConfig / queue): unchanged
GATEWAY_LIMITS = {"max_tx_per_hour": 120, "max_airtime_s_per_hour": 360.0, "min_tx_gap_s": 1.0,
                  "urgent_reserve": 0.1}
# Handheld: the firmware has no hourly TX budget for reports; POSREP spacing (min 10 s) is the only automatic limit
HANDHELD_LIMITS = {"posrep_min_interval_s": 10, "max_reports_per_hour_by_min_interval": 360}

# Synthetic traffic per hour (an assumption, labelled SYNTHETIC; not measured)
TRAFFIC = {"handheld": {"voice": (6, 10.0), "text": 6}, "gateway": {"voice": (3, 10.0), "text": 6}}


@dataclass(frozen=True)
class LocPolicy:
    name: str
    kind: str                          # posrep | fixed | adaptive | adaptive_dr
    interval_s: float = 60.0


POLICIES = (LocPolicy("posrep", "posrep"), LocPolicy("fixed_60s", "fixed", 60.0),
            LocPolicy("adaptive", "adaptive"), LocPolicy("adaptive_dr", "adaptive_dr"))


@dataclass(frozen=True)
class _Rep:
    """What the receiver holds: the reported (jittered) position and, as D1 carries them, the speed and course after
    GNSS noise (sigma 0.3 m/s, 3 deg) and D1 quantization (0.5 m/s, 5 deg)."""
    t: float
    lat: float
    lon: float
    speed: Optional[float]
    course: Optional[float]


def _report(pt: sim.TruthPoint, rnd) -> _Rep:
    spd = crs = None
    if pt.course is not None:
        spd = max(0.0, round((pt.speed + rnd.gauss(0, 0.3)) / 0.5) * 0.5)
        crs = (round((pt.course + rnd.gauss(0, 3.0)) / 5.0) * 5.0) % 360
    return _Rep(pt.t, pt.jitter_lat, pt.jitter_lon, spd, crs)


def _dr(rep: _Rep, t: float) -> tuple:
    """The receiver's dead-reckoned position (at most 300 s ahead) from a report's position, speed and course."""
    if rep.course is None or not rep.speed:
        return rep.lat, rep.lon
    return sim._move(rep.lat, rep.lon, rep.course, rep.speed * min(t - rep.t, 300.0))


class _Posrep:
    MIN, EVERY, MOVE, CONFIRM, STILL_AFTER, STILL_MULT, STILL_M, STILL_MAX = 10, 300, 100, 2, 2, 2, 25, 3600

    def __init__(self):
        self.last = None
        self.confirm = 0
        self.still = 0

    def decide(self, pt: sim.TruthPoint) -> bool:
        if self.last is None:
            return True
        dt = pt.t - self.last.t
        d = distance_m(self.last.jitter_lat, self.last.jitter_lon, pt.jitter_lat, pt.jitter_lon)
        self.confirm = self.confirm + 1 if d > self.MOVE else 0       # acc_m unknown: 2 x acc does not apply
        if dt < self.MIN:
            return False
        if self.confirm >= self.CONFIRM:
            return True
        every = self.EVERY * (self.STILL_MULT if self.still >= self.STILL_AFTER else 1)
        return dt >= min(every, self.STILL_MAX)

    def sent(self, pt: sim.TruthPoint) -> None:
        if self.last is not None:
            d = distance_m(self.last.jitter_lat, self.last.jitter_lon, pt.jitter_lat, pt.jitter_lon)
            self.still = self.still + 1 if d <= self.STILL_M else 0
        self.last, self.confirm = pt, 0


def location_reports(p: LocPolicy, pts: list, seed: int = 11) -> tuple:
    """Report times and the per-second (error_m, age_s) seen by the receiver."""
    import random
    rnd = random.Random(seed)
    pr = _Posrep()
    last: Optional[_Rep] = None
    sent, errs, ages = [], [], []
    for pt in pts:
        go = False
        if pt.fix:
            if p.kind == "posrep":
                go = pr.decide(pt)
            elif last is None:
                go = True
            elif p.kind == "fixed":
                go = pt.t - last.t >= p.interval_s
            else:
                dt = pt.t - last.t
                if p.kind == "adaptive_dr":
                    elat, elon = _dr(last, pt.t)
                else:
                    elat, elon = last.lat, last.lon
                off = distance_m(elat, elon, pt.jitter_lat, pt.jitter_lon)
                cap = 300.0 if pt.speed < 0.5 else 120.0
                go = dt >= 10 and (off >= 50.0 or dt >= cap)
        if go:
            sent.append(pt.t)
            last = _report(pt, rnd)
            pr.sent(pt)
        if last is not None:
            elat, elon = _dr(last, pt.t) if p.kind == "adaptive_dr" else (last.lat, last.lon)
            errs.append(distance_m(elat, elon, pt.lat, pt.lon))
            ages.append(pt.t - last.t)
    return sent, errs, ages


def max_per_rolling_hour(times: list) -> int:
    w, best = deque(), 0
    for t in times:
        w.append(t)
        while t - w[0] >= 3600:
            w.popleft()
        best = max(best, len(w))
    return best


def device_budget(device: str, loc_per_h: float, tel_per_h: float) -> dict:
    tr = TRAFFIC[device]
    other = "gateway" if device == "handheld" else "handheld"
    nv, vs = tr["voice"]
    acks = TRAFFIC[other]["text"]                       # this device acknowledges the other's texts
    tx = nv + tr["text"] + acks + loc_per_h + tel_per_h
    air = nv * vs + tr["text"] * TEXT_S + acks * ACK_S + (loc_per_h + tel_per_h) * LOC_S
    return {"tx_per_h": round(tx, 1), "airtime_s_per_h": round(air, 2),
            "report_airtime_s_per_h": round((loc_per_h + tel_per_h) * LOC_S, 2)}


def study(seed: int = 7) -> list:
    pts = sim.route(seed)
    hours = len(pts) / 3600.0
    out = []
    for p in POLICIES:
        sent, errs, ages = location_reports(p, pts)
        e = sorted(errs)
        loc_h = max_per_rolling_hour(sent)
        for tel_s in (300, 600):
            tel_h = 3600 / tel_s
            hh = device_budget("handheld", loc_h, tel_h)
            gw = device_budget("gateway", 0, 0)
            normal = GATEWAY_LIMITS["max_tx_per_hour"] * (1 - GATEWAY_LIMITS["urgent_reserve"])
            frames = (len(sent) + round(tel_h * hours)) * (FIXED_FRAMES + 1)
            out.append({
                "policy": p.name, "telemetry_s": tel_s, "location_reports": len(sent),
                "location_max_per_rolling_hour": loc_h, "telemetry_per_hour": tel_h,
                "report_frames_total": frames,
                "report_airtime_s_total": round((len(sent) + round(tel_h * hours)) * LOC_S, 2),
                "mean_error_m": round(sum(e) / len(e), 1), "p95_error_m": round(e[int(0.95 * len(e))], 1),
                "max_age_s": int(max(ages)), "handheld": hh, "gateway": gw,
                "channel_occupancy_pct": round(100 * (hh["airtime_s_per_h"] + gw["airtime_s_per_h"]) / 3600, 2),
                "report_occupancy_pct": round(100 * hh["report_airtime_s_per_h"] / 3600, 3),
                "gateway_within_limits": gw["tx_per_h"] <= normal and
                gw["airtime_s_per_h"] <= GATEWAY_LIMITS["max_airtime_s_per_hour"] * 0.9,
                "handheld_within_gateway_style_limits": hh["tx_per_h"] <= normal and
                hh["airtime_s_per_h"] <= GATEWAY_LIMITS["max_airtime_s_per_hour"] * 0.9,
            })
    return out


if __name__ == "__main__":                              # pragma: no cover
    import json
    print(json.dumps(study(), indent=1))
