# SPDX-License-Identifier: MIT
"""Realistic offline reporting study (RC2.2 round 4, SIMULATION, deterministic seeds).

Replaces the optimistic straight-segment route of ``policysim`` for the policy comparison. Everything is synthetic:
local metres (east, north), one-second steps, nothing transmitted. Results: docs/rc2-2/LOCATION_V2_PROPOSAL.md §6b.

Scenarios (3600 s each): ``urban_drive`` (80-250 m blocks, 90 deg turns, roundabouts, traffic lights, unexpected
stops), ``walk`` (frequent heading changes, pauses), ``stationary`` (correlated GNSS jitter only) and ``mixed``
(stationary, walk, drive, stationary). GNSS: correlated jitter sigma 4 m, speed noise 0.3 m/s, course noise growing
at low speed and random while stopped, outages. Link: 10 % of reports lost, 0.3-3 s delay. Channel: voice and text
seconds (both stations) during which the handheld does not send (the decision repeats next second, as POSREP does).

Policies: ``posrep`` (firmware rules, handheld defaults), ``fixed_60s``, ``adaptive`` (50 m from the last report),
``adaptive_pred`` (50 m from the receiver's prediction), ``proposed`` (stationary 300 s, walking 60 s, vehicle 30 s,
events for turns, stops and GPS recovery at >= 10 s), ``proposed_paced`` (the same, paced inside the budget) and
``proposed_lowbat`` (intervals and event spacing x2). ``posrep`` runs without a budget, as the firmware does.
Budgets (evaluated, not applied to any real mechanism): automatic positions 120 per rolling hour, periodic DT1
12 per rolling hour; manual PTT is never limited.

Two receiver views are kept apart: REPORTED (the last report received, a measurement) and ESTIMATED (``predict``
rules: dead reckoning from that report, at most 60 s, else the report itself).
"""
from __future__ import annotations

import math
import random
import statistics
from collections import deque
from dataclasses import dataclass
from typing import Optional

from . import predict as PR

FRAME_S = 0.040
REPORT_S = 4 * FRAME_S                 # preamble, LSF, one data frame, EOT
POS_BUDGET_H, TEL_BUDGET_H, TEL_EVERY_S = 120, 12, 300
LOSS, DELAY = 0.10, (0.3, 3.0)
SCENARIOS = ("urban_drive", "walk", "stationary", "mixed")
POLICIES = ("posrep", "fixed_60s", "adaptive", "adaptive_pred", "proposed", "proposed_paced", "proposed_lowbat")
UNBUDGETED = ("posrep",)               # the firmware's POSREP has no hourly budget: simulated as it is
# pacing inside the rolling budget: a bucket of BURST reports refilled at (budget - BURST) per hour, so no rolling
# hour exceeds the budget and a report is never held longer than 3600 / (budget - BURST) s by the budget
BURST = 20
SEEDS = (1, 2, 3)


@dataclass(frozen=True)
class S:                               # one second of truth and measurement
    t: int
    x: float
    y: float
    speed: float
    mode: str
    fix: bool
    mx: float
    my: float
    mspeed: float
    mcourse: Optional[float]


# ---------------------------------------------------------------- truth
class _Walker:
    def __init__(self, rnd):
        self.r, self.x, self.y, self.h, self.out = rnd, 0.0, 0.0, rnd.uniform(0, 360), []

    def step(self, v, mode, dh=0.0):
        self.h = (self.h + dh) % 360
        self.x += v * math.sin(math.radians(self.h))
        self.y += v * math.cos(math.radians(self.h))
        self.out.append((self.x, self.y, v, mode))

    def still(self, n):
        for _ in range(n):
            self.step(0.0, "stationary")

    def turn(self, angle, v, mode, rate=20.0):
        n = max(1, round(abs(angle) / rate))
        for _ in range(n):
            self.step(v, mode, angle / n)

    def drive(self, secs):
        r, end = self.r, len(self.out) + secs
        while len(self.out) < end:
            v, left = r.uniform(8, 13), r.uniform(80, 250)
            while left > 0 and len(self.out) < end:
                if r.random() < 1 / 300:                       # unexpected stop
                    self.still(r.randint(5, 20))
                self.step(v, "vehicle")
                left -= v
            k = r.random()
            if k < 0.15:                                       # roundabout: 5 m/s on a 15 m circle
                self.turn(-r.choice((90, 180, 270)), 5.0, "vehicle", rate=19.0)
            elif k < 0.55:
                if r.random() < 0.3:                           # traffic light
                    self.still(r.randint(10, 45))
                self.turn(r.choice((-90, 90)), 4.0, "vehicle")
            elif r.random() < 0.15:
                self.still(r.randint(10, 45))
        del self.out[end:]

    def walk(self, secs):
        r, end = self.r, len(self.out) + secs
        while len(self.out) < end:
            if r.random() < 0.1:
                self.still(r.randint(10, 60))
            v, n = r.uniform(1.2, 1.6), r.randint(8, 40)
            for _ in range(n):
                self.step(v, "walking")
            self.h = (self.h + r.choice((-1, 1)) * r.uniform(20, 120)) % 360
        del self.out[end:]


def scenario(name: str, seed: int) -> list:
    r = random.Random(f"{name}:{seed}")
    w = _Walker(r)
    if name == "urban_drive":
        w.drive(3600)
        outages = [(r.randint(60, 3400), r.randint(20, 90)) for _ in range(3)]
    elif name == "walk":
        w.walk(3600)
        outages = [(r.randint(60, 3400), r.randint(30, 60))]
    elif name == "stationary":
        w.still(3600)
        outages = [(r.randint(60, 3400), 60)]
    elif name == "mixed":
        w.still(600), w.walk(900), w.drive(1500), w.still(600)
        outages = [(r.randint(1500, 2900), r.randint(30, 90)) for _ in range(2)]
    else:
        raise ValueError(name)
    lost = set()
    for a, n in outages:
        lost.update(range(a, a + n))
    out, ex, ey, sig = [], 0.0, 0.0, 4.0
    for t, (x, y, v, mode) in enumerate(w.out):
        ex = 0.9 * ex + r.gauss(0, sig * math.sqrt(1 - 0.81))
        ey = 0.9 * ey + r.gauss(0, sig * math.sqrt(1 - 0.81))
        if v > 0:
            prev = w.out[t - 1] if t else (x, y, v, mode)
            course = math.degrees(math.atan2(x - prev[0], y - prev[1])) % 360 if t else None
            mc = None if course is None else (course + r.gauss(0, 3 + 20 / (v + 0.5))) % 360
            ms = max(0.0, v + r.gauss(0, 0.3))
        else:
            mc, ms = r.uniform(0, 360), abs(r.gauss(0, 0.2))      # a stopped receiver reports a random course
        out.append(S(t, x, y, v, mode, t not in lost, x + ex, y + ey, ms, mc))
    return out


def busy_seconds(seed: int, secs: int = 3600) -> set:
    """Voice (handheld 6 x 10 s, Gateway 3 x 10 s per hour) and texts + ACKs (24 x 1 s, rounded up)."""
    r, b = random.Random(f"busy:{seed}"), set()
    for _ in range(9):
        a = r.randint(0, secs - 10)
        b.update(range(a, a + 10))
    for _ in range(24):
        b.add(r.randint(0, secs - 1))
    return b


# ---------------------------------------------------------------- receiver view
@dataclass(frozen=True)
class Rep:
    t: int
    x: float
    y: float
    speed: Optional[float]       # D1 quantized (0.5 m/s), None when unknown
    course: Optional[float]      # D1 quantized (5 deg)


def report_of(s: S) -> Rep:
    return Rep(s.t, s.mx, s.my, round(s.mspeed / 0.5) * 0.5,
               None if s.mcourse is None else (round(s.mcourse / 5) * 5) % 360)


def estimate(rep: Rep, t: float) -> tuple:
    """(x, y, predicted) under the ``predict`` rules."""
    if PR.why_not(True, t - rep.t, rep.speed, rep.course):
        return rep.x, rep.y, False
    e, n = PR.offset_m(rep.speed, rep.course, t - rep.t)
    return rep.x + e, rep.y + n, True


# ---------------------------------------------------------------- sender policies
class Sender:
    def __init__(self, policy: str):
        self.p, self.last, self.last_s = policy, None, None
        self.confirm = self.still = self.turn_n = 0
        self.speeds: deque = deque(maxlen=5)
        self.no_fix = 0
        self.recovered = False
        self.last_mode = "stationary"

    def mode(self) -> str:
        v = sum(self.speeds) / len(self.speeds) if self.speeds else 0.0
        return "stationary" if v < 0.7 else "walking" if v < 3.0 else "vehicle"

    def decide(self, s: S) -> bool:
        self.speeds.append(s.mspeed)
        if self.last is None:
            return True
        dt = s.t - self.last.t
        d_rep = math.hypot(s.mx - self.last.x, s.my - self.last.y)
        p = self.p
        if p == "posrep":
            self.confirm = self.confirm + 1 if d_rep > 100 else 0
            if dt < 10:
                return False
            return self.confirm >= 2 or dt >= min(300 * (2 if self.still >= 2 else 1), 3600)
        if p == "fixed_60s":
            return dt >= 60
        if p in ("adaptive", "adaptive_pred"):
            if p == "adaptive_pred":
                ex, ey, _ = estimate(self.last, s.t)
                d_rep = math.hypot(s.mx - ex, s.my - ey)
            cap = 300 if s.mspeed < 0.5 else 120
            return dt >= 10 and (d_rep >= 50 or dt >= cap)
        k = 2 if p == "proposed_lowbat" else 1           # proposed, proposed_paced: the same decisions
        m = self.mode()
        every = {"stationary": 300, "walking": 60, "vehicle": 30}[m] * k
        if self.last_s and self.last_s.mcourse is not None and m != "stationary" and s.mcourse is not None:
            dc = abs((s.mcourse - self.last.course + 180) % 360 - 180) if self.last.course is not None else 0
            self.turn_n = self.turn_n + 1 if dc >= 30 else 0
        else:
            self.turn_n = 0
        event = self.turn_n >= 3 or self.recovered or \
            (self.last_mode != "stationary" and m == "stationary")
        return dt >= every or (event and dt >= 10 * k)

    def tick_fix(self, fix: bool) -> None:
        if not fix:
            self.no_fix += 1
        else:
            self.recovered = self.recovered or self.no_fix >= 10
            self.no_fix = 0

    def sent(self, s: S) -> None:
        if self.last is not None:
            self.still = self.still + 1 if math.hypot(s.mx - self.last.x, s.my - self.last.y) <= 25 else 0
        self.last, self.last_s, self.confirm, self.turn_n = report_of(s), s, 0, 0
        self.last_mode, self.recovered = self.mode(), False


def _stats(v: list) -> dict:
    v = sorted(v)
    return {"mean": round(statistics.fmean(v), 1), "median": round(statistics.median(v), 1),
            "p95": round(v[int(0.95 * (len(v) - 1))], 1), "max": round(v[-1], 1)}


def run(name: str, policy: str, seed: int) -> dict:
    pts, busy = scenario(name, seed), busy_seconds(seed)
    lr = random.Random(f"link:{name}:{policy}:{seed}")
    snd = Sender(policy)
    pos_w: deque = deque()
    max_w = 0
    tel_w: deque = deque()
    arrivals: dict = {}
    sent = lost = deferred = blocked = tel = tel_deferred = 0
    rep: Optional[Rep] = None
    e_rep, e_est, ages, inside, predicted_s = [], [], [], 0, 0
    next_tel = 0
    tokens, rate = float(BURST), (POS_BUDGET_H - BURST) / 3600.0
    paced = policy.endswith("_paced")
    for s in pts:
        tokens = min(BURST, tokens + rate)
        t = s.t
        snd.tick_fix(s.fix)
        if s.fix and snd.decide(s):
            while pos_w and t - pos_w[0] >= 3600:
                pos_w.popleft()
            if t in busy:
                deferred += 1
            elif policy not in UNBUDGETED and (len(pos_w) >= POS_BUDGET_H or (paced and tokens < 1)):
                blocked += 1
            else:
                tokens -= 1
                pos_w.append(t)
                max_w = max(max_w, len(pos_w))
                sent += 1
                snd.sent(s)
                if lr.random() < LOSS:
                    lost += 1
                else:
                    arrivals.setdefault(t + math.ceil(lr.uniform(*DELAY)), []).append(report_of(s))
        if t >= next_tel:                                   # DT1, separate budget
            while tel_w and t - tel_w[0] >= 3600:
                tel_w.popleft()
            if t in busy:
                tel_deferred += 1
            elif len(tel_w) < TEL_BUDGET_H:
                tel_w.append(t)
                tel += 1
                next_tel = t + TEL_EVERY_S
        for r in arrivals.pop(t, []):
            if rep is None or r.t > rep.t:                  # a late report never replaces a newer one
                rep = r
        if rep is not None:
            e_rep.append(math.hypot(rep.x - s.x, rep.y - s.y))
            ex, ey, predicted = estimate(rep, t)
            err = math.hypot(ex - s.x, ey - s.y)
            e_est.append(err)
            if predicted:
                predicted_s += 1
                inside += err <= PR.radius_m(None, rep.speed, t - rep.t)
            ages.append(t - rep.t)
    return {"scenario": name, "policy": policy, "seed": seed, "sent": sent, "lost": lost, "deferred_s": deferred,
            "budget_blocked_s": blocked, "max_pos_per_rolling_h": max_w, "telemetry": tel,
            "telemetry_deferred_s": tel_deferred, "airtime_s": round((sent + tel) * REPORT_S, 2),
            "e_rep": e_rep, "e_est": e_est, "max_age_s": max(ages) if ages else None,
            "predicted_s": predicted_s, "inside_radius_s": inside}


def study(seeds=SEEDS, scenarios=SCENARIOS, policies=POLICIES) -> list:
    rows = []
    for sc in scenarios:
        for p in policies:
            rs = [run(sc, p, sd) for sd in seeds]
            k = len(rs)
            er = [e for r in rs for e in r["e_rep"]]
            ee = [e for r in rs for e in r["e_est"]]
            rows.append({"scenario": sc, "policy": p, "seeds": list(seeds),
                         "reports_per_h": round(sum(r["sent"] for r in rs) / k, 1),
                         "lost_per_h": round(sum(r["lost"] for r in rs) / k, 1),
                         "budget_blocked_s": sum(r["budget_blocked_s"] for r in rs),
                         "max_pos_per_rolling_h": max(r["max_pos_per_rolling_h"] for r in rs),
                         "budgeted": p not in UNBUDGETED,
                         "deferred_busy_s": sum(r["deferred_s"] for r in rs),
                         "telemetry_per_h": round(sum(r["telemetry"] for r in rs) / k, 1),
                         "airtime_s_per_h": round(sum(r["airtime_s"] for r in rs) / k, 2),
                         "reported_error_m": _stats(er), "estimated_error_m": _stats(ee),
                         "max_age_s": max(r["max_age_s"] for r in rs),
                         "predicted_share_pct": round(100 * sum(r["predicted_s"] for r in rs) / max(1, len(ee)), 1),
                         "truth_inside_radius_pct": round(100 * sum(r["inside_radius_s"] for r in rs) /
                                                          max(1, sum(r["predicted_s"] for r in rs)), 1)})
    return rows


if __name__ == "__main__":                              # pragma: no cover
    import json
    print(json.dumps(study(), indent=1))
