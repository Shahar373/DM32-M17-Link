# SPDX-License-Identifier: MIT
"""Deterministic simulated GPS network.

Every identity is synthetic (``SIM-...``) and every event carries ``simulation: true`` and ``source: simulator``.
Stations move under physical limits (acceleration, turn rate, speed per profile) between waypoints drawn from a
seeded generator: no teleporting. The same seed and the same sequence of clock values give the same events.

Simulation speed accelerates *movement and scenario time*. Timestamps stay on the real UTC clock so that the
position-age display (current, recent, stale, old) keeps its real meaning.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

from .. import geo
from ..model import SCHEMA_VERSION
from ..timeutil import iso

SOURCE = "simulator"

PROFILES = {
    #             speed range km/h, max accel m/s^2, max turn deg/s, pause probability
    "stationary": ((0, 0), 0.0, 0.0, 0.0),
    "pedestrian": ((3, 6), 0.5, 45.0, 0.25),
    "cyclist": ((12, 25), 1.0, 30.0, 0.15),
    "vehicle": ((40, 90), 2.5, 12.0, 0.1),
}

RECEIVERS = [("rx-sim-north", 0.12, 0.0), ("rx-sim-south", -0.12, 0.02), ("rx-sim-west", 0.0, -0.14)]
CHANNELS = [("SIM-CH1", 433_475_000), ("SIM-CH2", 438_812_500), ("SIM-CH3", 145_375_000)]


@dataclass
class Behaviour:
    kind: str          # stop | gps_loss | lost | delayed | out_of_order | channel_change | multi_rx | restart | silent
    start: float       #               | withdraw
    end: float
    param: float = 0.0


@dataclass
class Scenario:
    id: str
    name_en: str
    name_he: str
    stations: int
    interval_s: float
    radius_km: float
    center: tuple[float, float]
    period_s: float = 0.0   # behaviours repeat with this period (0: once)
    description: str = ""
    mix: dict[str, float] = field(default_factory=lambda: {"pedestrian": .25, "cyclist": .15, "vehicle": .6})

    def info(self) -> dict:
        return {"id": self.id, "name_en": self.name_en, "name_he": self.name_he, "stations": self.stations,
                "interval_s": self.interval_s, "radius_km": self.radius_km, "center": list(self.center),
                "period_s": self.period_s, "description": self.description}


DEMO_CENTER = (30.62, 34.80)     # a synthetic scenario centre in an open desert area; nobody's location
WIDE_CENTER = (31.05, 34.85)

SCENARIOS: dict[str, Scenario] = {s.id: s for s in [
    Scenario("demo", "Demo: 1 fixed + 5 moving", "הדגמה: תחנה קבועה וחמש ניידות", 6, 2.0, 12, DEMO_CENTER, 600,
             "Each moving station cycles through stops, GPS loss and recovery, lost and delayed updates, channel "
             "changes, reports heard by several receivers and a radio restart."),
    Scenario("edge-cases", "Edge cases, one per station", "מקרי קצה, אחד לכל תחנה", 12, 2.0, 10, DEMO_CENTER, 480,
             "One behaviour per station: stop, GPS loss, lost updates, delays, out of order, channel change, "
             "multiple receivers, restart, stale, return to live, sharing withdrawn."),
    Scenario("single", "One stationary station", "תחנה קבועה אחת", 1, 5.0, 1, DEMO_CENTER),
    Scenario("ten", "10 stations", "10 תחנות", 10, 3.0, 20, DEMO_CENTER, 900),
    Scenario("fifty", "50 stations", "50 תחנות", 50, 5.0, 40, WIDE_CENTER, 900),
    Scenario("hundred", "100 stations", "100 תחנות", 100, 5.0, 60, WIDE_CENTER, 900),
    Scenario("five-hundred", "500 stations (performance)", "500 תחנות (ביצועים)", 500, 5.0, 80, WIDE_CENTER, 900),
    Scenario("thousand", "1000 stations (performance)", "1000 תחנות (ביצועים)", 1000, 10.0, 90, WIDE_CENTER, 900),
]}


def demo_behaviours(i: int) -> list[Behaviour]:
    B = Behaviour
    return {
        0: [],  # fixed station
        1: [B("multi_rx", 0, 600), B("stop", 90, 150)],
        2: [B("channel_change", 60, 600, 90), B("gps_loss", 200, 250)],
        3: [B("gps_loss", 120, 170), B("lost", 330, 380), B("multi_rx", 400, 600)],
        4: [B("stop", 40, 100), B("restart", 300, 340), B("delayed", 420, 470, 25)],
        5: [B("delayed", 150, 210, 40), B("out_of_order", 260, 320), B("silent", 470, 560)],
    }.get(i, [])


def edge_behaviours(i: int) -> list[Behaviour]:
    B = Behaviour
    return [
        [],
        [B("stop", 30, 200)],
        [B("gps_loss", 60, 160)],
        [B("lost", 60, 140)],
        [B("delayed", 40, 200, 45)],
        [B("out_of_order", 40, 200)],
        [B("channel_change", 20, 480, 45)],
        [B("multi_rx", 0, 480)],
        [B("restart", 90, 130)],
        [B("silent", 60, 480)],                 # goes stale, then old
        [B("silent", 60, 300)],                 # returns to live data
        [B("withdraw", 120, 300)],              # sharing withdrawn, then shared again
    ][i % 12]


def mass_behaviours(i: int, rng: random.Random) -> list[Behaviour]:
    out = []
    if i % 10 == 3:
        out.append(Behaviour("multi_rx", 0, 900))
    if i % 25 == 7:
        s = rng.uniform(100, 600)
        out.append(Behaviour("gps_loss", s, s + 60))
    if i % 40 == 11:
        out.append(Behaviour("channel_change", 0, 900, 120))
    if i % 50 == 19:
        s = rng.uniform(200, 700)
        out.append(Behaviour("silent", s, s + 120))
    return out


class SimStation:
    def __init__(self, idx: int, sc: Scenario, seed: int):
        self.idx = idx
        self.rng = random.Random((seed * 1_000_003) ^ (idx * 7919))
        r = self.rng
        self.center = sc.center
        self.radius_m = sc.radius_km * 1000
        if sc.id in ("demo", "edge-cases", "single") and idx == 0:
            self.profile = "stationary"
        elif sc.id == "edge-cases" and idx == 1:
            self.profile = "vehicle"
        else:
            roll, acc = r.random(), 0.0
            self.profile = "vehicle"
            for name, p in sc.mix.items():
                acc += p
                if roll < acc:
                    self.profile = name
                    break
        if sc.id == "demo":
            self.profile = ["stationary", "vehicle", "vehicle", "cyclist", "pedestrian", "vehicle"][idx % 6]
        self.lat, self.lon = self._random_point(0.15 if self.profile == "stationary" else 0.8)
        self.alt = round(r.uniform(350, 900), 1)
        self.heading = r.uniform(0, 360)
        self.speed = 0.0   # m/s
        lo, hi = PROFILES[self.profile][0]
        self.cruise = r.uniform(lo, hi) / 3.6
        self.target = self._random_point(1.0)
        self.pause_until = 0.0
        self.next_report = r.uniform(0, sc.interval_s)
        self.seq = 0
        self.boot = 1
        self.battery = r.uniform(55, 100)
        self.channel = idx % len(CHANNELS)
        self.receiver = idx % len(RECEIVERS)
        n = idx + 1
        if sc.id in ("demo", "edge-cases", "single"):
            letter = "ABCDEFGHIJKLMNOP"[idx % 16]
            self.callsign = f"SIM-{letter}{n:02d}"
        else:
            self.callsign = f"SIM-{n:04d}"
        kind = {"stationary": "fixed", "pedestrian": "walker", "cyclist": "cyclist", "vehicle": "vehicle"}
        self.display = f"Simulated {kind[self.profile]} {n}"
        if sc.id == "demo":
            self.behaviours = demo_behaviours(idx)
        elif sc.id == "edge-cases":
            self.behaviours = edge_behaviours(idx)
        else:
            self.behaviours = mass_behaviours(idx, r)
        self.restart_done: set[int] = set()
        self.msg_every = r.uniform(90, 240)
        self.next_msg = r.uniform(20, self.msg_every)

    def _random_point(self, frac: float) -> tuple[float, float]:
        d = self.radius_m * frac * math.sqrt(self.rng.random())
        return geo.destination(self.center[0], self.center[1], self.rng.uniform(0, 360), d)

    def active(self, kind: str, t: float, period: float) -> Behaviour | None:
        tt = t % period if period else t
        for b in self.behaviours:
            if b.kind == kind and b.start <= tt < b.end:
                return b
        return None

    def move(self, dt: float, t: float, period: float) -> None:
        _, accel, turn, pause_p = PROFILES[self.profile]
        if self.profile == "stationary":
            return
        stopped = self.active("stop", t, period) is not None or t < self.pause_until
        dist = geo.distance_m(self.lat, self.lon, *self.target)
        if dist < 60:
            self.target = self._random_point(1.0)
            if self.rng.random() < pause_p:
                self.pause_until = t + self.rng.uniform(10, 45)
            dist = geo.distance_m(self.lat, self.lon, *self.target)
        want = geo.bearing_deg(self.lat, self.lon, *self.target) or self.heading
        diff = (want - self.heading + 540) % 360 - 180
        step = max(-turn * dt, min(turn * dt, diff))
        self.heading = (self.heading + step) % 360
        # slow down for sharp turns and near the waypoint, as a driver would
        v_goal = 0.0 if stopped else self.cruise * (0.35 if abs(diff) > 45 else 1.0)
        v_goal = min(v_goal, max(1.0, dist / 6.0)) if not stopped else 0.0
        dv = max(-accel * dt, min(accel * dt, v_goal - self.speed))
        self.speed = max(0.0, self.speed + dv)
        if self.speed > 0:
            self.lat, self.lon = geo.destination(self.lat, self.lon, self.heading, self.speed * dt)
        self.battery = max(5.0, self.battery - dt * 0.0015)


class Simulator:
    """Produces raw ``m17link.location.v1`` dicts. Pure: give it the clock, get the events."""

    def __init__(self, scenario: str = "demo", seed: int = 1, station_count: int | None = None,
                 interval_s: float | None = None, speed: float = 1.0):
        if scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario {scenario!r}")
        base = SCENARIOS[scenario]
        self.scenario = Scenario(**{**base.__dict__})
        if station_count is not None:
            self.scenario.stations = max(1, min(int(station_count), 5000))
        if interval_s is not None:
            self.scenario.interval_s = max(0.2, float(interval_s))
        self.seed = seed
        self.speed = max(0.1, min(float(speed), 100.0))
        self.stations = [SimStation(i, self.scenario, seed) for i in range(self.scenario.stations)]
        self.sim_t = 0.0
        self.last_wall: float | None = None
        self.pending: list[tuple[float, dict]] = []   # delayed deliveries (deliver at wall time)
        self.held: dict[int, dict] = {}                # out-of-order: the report held back
        self.emitted = 0
        self.run_id: str | None = None   # set from the first clock value: a new run is a new radio session

    def info(self) -> dict:
        return {**self.scenario.info(), "seed": self.seed, "speed": self.speed, "sim_time_s": round(self.sim_t, 1),
                "emitted": self.emitted}

    def step(self, wall: float) -> list[dict]:
        if self.last_wall is None:
            self.last_wall = wall
            self.run_id = f"r{int(wall) % 1_000_000:06d}"
        dt_wall = max(0.0, min(wall - self.last_wall, 5.0))
        self.last_wall = wall
        dt = dt_wall * self.speed
        out: list[dict] = []
        sc = self.scenario
        # integrate movement in sub-steps of at most 1 s of simulated time
        n_sub = max(1, int(math.ceil(dt / 1.0)))
        for _ in range(n_sub):
            h = dt / n_sub
            self.sim_t += h
            for s in self.stations:
                s.move(h, self.sim_t, sc.period_s)
        for s in self.stations:
            if self.sim_t < s.next_report:
                continue
            s.next_report = self.sim_t + sc.interval_s * s.rng.uniform(0.85, 1.15)
            out.extend(self._report(s, wall))
        due = [p for p in self.pending if p[0] <= wall]
        self.pending = [p for p in self.pending if p[0] > wall]
        for deliver_at, ev in due:
            ev["received_time_utc"] = iso(deliver_at)
            out.append(ev)
        self.emitted += len(out)
        return out

    def _report(self, s: SimStation, wall: float) -> list[dict]:
        sc = self.scenario
        t, period = self.sim_t, sc.period_s
        if s.active("silent", t, period) or s.active("lost", t, period):
            s.seq += 1  # the radio sent it; nobody heard it
            return []
        rs = s.active("restart", t, period)
        if rs is not None:
            key = int((t // period) if period else 0)
            if key not in s.restart_done:
                s.restart_done.add(key)
                s.boot += 1
                s.seq = 0
            if (t % period if period else t) < rs.start + 20:
                return []  # rebooting: off air
        cc = s.active("channel_change", t, period)
        if cc is not None and cc.param > 0:
            s.channel = int((t % (period or 1e9)) // cc.param + s.idx) % len(CHANNELS)
        s.seq += 1
        consent = "withdrawn" if s.active("withdraw", t, period) else "shared"
        cold = rs is not None and (t % period if period else t) < rs.start + 30
        no_fix = s.active("gps_loss", t, period) is not None or cold
        fix_time = wall - s.rng.uniform(0.2, 1.0)
        ch, freq = CHANNELS[s.channel]
        rx_name, rlat, rlon = RECEIVERS[s.receiver]
        rx_pos = (self.scenario.center[0] + rlat, self.scenario.center[1] + rlon)
        dist_km = geo.distance_m(s.lat, s.lon, *rx_pos) / 1000
        rssi = round(-60 - 20 * math.log10(max(dist_km, 0.05) / 0.05) / 2 + s.rng.uniform(-3, 3), 1)
        ev: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "event_id": f"{s.callsign}:{self.run_id}:{s.boot}:{s.seq}",
            "source": SOURCE,
            "callsign": s.callsign,
            "display_name": s.display,
            "latitude": None if no_fix or consent != "shared" else round(s.lat, 7),
            "longitude": None if no_fix or consent != "shared" else round(s.lon, 7),
            "altitude_m": None if no_fix or consent != "shared" else s.alt,
            "speed_kmh": None if no_fix or consent != "shared" else round(s.speed * 3.6, 1),
            "heading_deg": None if no_fix or consent != "shared" or s.speed < 0.5 else round(s.heading, 1),
            "accuracy_m": None if no_fix else round(s.rng.uniform(3, 12), 1),
            "fix_time_utc": None if no_fix else iso(fix_time),
            "received_time_utc": iso(wall),
            "fix_valid": False if no_fix else True,
            "receiver_id": rx_name,
            "channel": ch,
            "frequency_hz": freq,
            "protocol": "simulation",
            "battery_percent": round(s.battery),
            "link_quality": {"rssi_dbm": max(-130.0, rssi), "snr_db": round(max(0.0, 30 + (rssi + 60) / 2), 1)},
            "simulation": True,
            "consent_state": consent,
            "boot_id": f"{s.callsign}-{self.run_id}-boot{s.boot}",
            "sequence": s.seq,
        }
        if consent != "shared":
            ev["fix_valid"] = None
            ev["accuracy_m"] = None
            ev["fix_time_utc"] = None
        if t >= s.next_msg:
            s.next_msg = t + s.msg_every
            ev["message"] = {"text": f"Simulated status #{s.seq}"}
        out = [ev]
        if s.active("multi_rx", t, period):
            for k in (1, 2):
                if s.rng.random() < 0.8:
                    dup = dict(ev)
                    dup["receiver_id"] = RECEIVERS[(s.receiver + k) % len(RECEIVERS)][0]
                    dup["event_id"] = f"{dup['receiver_id']}:{s.callsign}:{self.run_id}:{s.boot}:{s.seq}"  # each receiver its own id
                    dup["link_quality"] = {"rssi_dbm": max(-130.0, rssi - 6 * k), "snr_db": None}
                    out.append(dup)
        dl = s.active("delayed", t, period)
        if dl is not None:
            delay = dl.param or 30.0
            for e in out:
                self.pending.append((wall + delay / self.speed, e))
            return []
        if s.active("out_of_order", t, period):
            held = self.held.pop(s.idx, None)
            if held is None:
                self.held[s.idx] = out[0]
                return out[1:]
            held["received_time_utc"] = iso(wall)
            return out + [held]  # newer first, then the older one
        if s.idx in self.held:
            held = self.held.pop(s.idx)
            held["received_time_utc"] = iso(wall)
            return out + [held]
        return out
