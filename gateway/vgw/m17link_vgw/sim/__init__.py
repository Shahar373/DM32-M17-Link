# SPDX-License-Identifier: MIT
"""Simulated world: handheld stations that move along routes, talk, send voice, report positions and run down their
batteries; plus the faults the gateway must survive. Everything it produces is labelled simulated.

The world is deterministic for a given seed (``random.Random(seed)``) so tests can rely on it. It knows nothing about
the gateway: it yields :class:`~m17link_vgw.radio.base.RxFrame` objects to whoever drives it (the simulator backend)
and receives the gateway's transmissions through :meth:`SimWorld.hear`.
"""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field

from ..config import SimStation, SimulationCfg, default_sim_stations
from ..radio.base import RxFrame, SignalReport

TEXTS_HE = ["הכול תקין", "מגיע לנקודה בעוד עשר דקות", "יש קליטה טובה כאן", "חוזר לרכב", "עצרתי למנוחה",
            "רואה את השביל", "צריך מים", "הסוללה נמוכה"]
TEXTS_EN = ["All OK", "Reached the ridge", "Signal is good here", "Heading back to the vehicle", "Taking a break",
            "Battery low", "Copy that"]
TEXTS_MIX = ["OK, מגיע ב-15:30", "נקודה 3 / checkpoint 3 reached", "GPS fix טוב, 8 sats", "Battery 40% - חוזר",
             "ערוץ 433.475 MHz תקין"]


def text_crc(text: str) -> int:
    """CRC-16 of a message text (the duplicate key of the contract, section 4)."""
    import binascii
    return binascii.crc_hqx(text.encode("utf-8"), 0xFFFF)


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


@dataclass
class _St:
    cfg: SimStation
    lat: float
    lon: float
    seg: int = 0
    frac: float = 0.0
    battery: float = 90.0
    speed: float = 0.0
    course: float = 0.0
    last_pos_tx: float = 0.0
    next_msg: float = 0.0
    seq: int = 0
    heard: list = field(default_factory=list)
    gps_ok: bool = True
    seen: set = field(default_factory=set)      # (src, wire id, crc) of VD texts already shown (duplicate suppression)
    shown: list = field(default_factory=list)   # texts shown to this station's user, once each


class SimWorld:
    def __init__(self, cfg: SimulationCfg, gateway_pos: tuple[float, float], seed: int | None = None):
        self.cfg = cfg
        self.rng = random.Random(cfg.seed if seed is None else seed)
        self.gw = gateway_pos
        stations = cfg.stations or default_sim_stations()
        self.stations: dict[str, _St] = {}
        now = time.time()
        for s in stations:
            lat, lon = (s.route[0] if s.route else (gateway_pos[0] + self.rng.uniform(-0.003, 0.003),
                                                    gateway_pos[1] + self.rng.uniform(-0.003, 0.003)))
            self.stations[s.callsign] = _St(s, lat, lon, battery=s.battery_pct,
                                            next_msg=now + self.rng.uniform(3, 12) / cfg.time_scale)
        self.t_last = now
        self.connected = True
        self.internet = cfg.internet
        self.pending: list[tuple[float, RxFrame]] = []        # delayed deliveries (due wall time, frame)
        self.voice_seconds = 3.0
        self.counters = {"positions": 0, "texts": 0, "voices": 0, "duplicates": 0, "invalid": 0, "delayed": 0,
                         "out_of_order": 0, "heard": 0, "acks": 0, "acks_lost": 0, "vd_texts": 0, "vd_repeats": 0,
                         "acks_never": 0}
        self.drop_acks = 0                                     # fault injection: lose the next N acknowledgements

    # ---- movement -------------------------------------------------------------------------------------------
    def _move(self, st: _St, dt: float) -> None:
        route = st.cfg.route
        if len(route) < 2:
            st.speed = 0.0
            return
        dist = st.cfg.speed_mps * dt * self.rng.uniform(0.7, 1.3)
        while dist > 0:
            a, b = route[st.seg % len(route)], route[(st.seg + 1) % len(route)]
            seg_len = max(1.0, haversine_m(*a, *b))
            left = seg_len * (1 - st.frac)
            if dist < left:
                st.frac += dist / seg_len
                dist = 0
            else:
                dist -= left
                st.seg += 1
                st.frac = 0.0
            a, b = route[st.seg % len(route)], route[(st.seg + 1) % len(route)]
            st.lat = a[0] + (b[0] - a[0]) * st.frac
            st.lon = a[1] + (b[1] - a[1]) * st.frac
            st.course = bearing_deg(*a, *b)
        st.speed = st.cfg.speed_mps

    def _signal(self, st: _St) -> SignalReport:
        d = haversine_m(st.lat, st.lon, *self.gw)
        rssi = self.cfg.signal_dbm - 20 * math.log10(max(d, 50) / 500) + self.rng.gauss(0, 3)
        return SignalReport(rssi_dbm=round(rssi, 1), snr_db=round(max(-3.0, rssi + 121 + self.rng.gauss(0, 2)), 1))

    # ---- generation -----------------------------------------------------------------------------------------
    def step(self, now: float | None = None) -> list[RxFrame]:
        now = time.time() if now is None else now
        dt = max(0.0, (now - self.t_last)) * self.cfg.time_scale
        self.t_last = now
        out: list[RxFrame] = []
        for cs, st in self.stations.items():
            self._move(st, dt)
            st.battery = max(1.0, st.battery - dt * (0.004 if st.speed < 2 else 0.006))
            moving = st.speed > 0.5
            interval = (15.0 if moving else 60.0) / self.cfg.time_scale
            interval = min(interval, self.cfg.position_interval_s / self.cfg.time_scale) if moving else interval
            if now - st.last_pos_tx >= interval:
                st.last_pos_tx = now
                out.append(self.position_frame(cs, now))
            if now >= st.next_msg:
                st.next_msg = now + self.rng.expovariate(1.0 / (self.cfg.message_interval_s / max(st.cfg.talkative,
                                                                                                    0.05))) \
                    / self.cfg.time_scale
                r = self.rng.random()
                if r < 0.08:
                    out.append(self.voice_frame(cs, now))
                else:
                    out.append(self.text_frame(cs, now))
        due = [f for t, f in self.pending if t <= now]
        self.pending = [(t, f) for t, f in self.pending if t > now]
        out.extend(due)
        return out if self.connected else []

    def position_frame(self, cs: str, now: float, *, fix_age_s: float = 0.0, valid: bool = True) -> RxFrame:
        st = self.stations[cs]
        st.seq += 1
        self.counters["positions"] += 1
        loc = {"lat": round(st.lat, 6), "lon": round(st.lon, 6), "alt_m": round(80 + 30 * math.sin(st.lat * 900), 1),
               "speed_mps": round(st.speed, 1), "course_deg": round(st.course, 1),
               "accuracy_m": round(self.rng.uniform(3, 12), 1), "fix_valid": valid and st.gps_ok,
               "fix_time": now - fix_age_s, "protocol": "simulator", "seq": st.seq}
        return RxFrame("location", cs, location=loc, battery_pct=round(st.battery, 1), signal=self._signal(st),
                       rx_time=now, simulated=True, raw_id=f"pos:{cs}:{st.seq}")

    def text_frame(self, cs: str, now: float, text: str | None = None) -> RxFrame:
        st = self.stations[cs]
        st.seq += 1
        self.counters["texts"] += 1
        if text is None:
            pool = self.rng.choice([TEXTS_HE, TEXTS_EN, TEXTS_MIX])
            text = self.rng.choice(pool)
        return RxFrame("text", cs, "@ALL", text=text, battery_pct=round(st.battery, 1), signal=self._signal(st),
                       rx_time=now, simulated=True, raw_id=f"txt:{cs}:{st.seq}")

    def voice_frame(self, cs: str, now: float, seconds: float | None = None, mode: int = 3200) -> RxFrame:
        from ..audio import Codec, speech_like_pcm
        st = self.stations[cs]
        st.seq += 1
        self.counters["voices"] += 1
        pcm = speech_like_pcm(seconds or self.voice_seconds, seed=st.seq)
        c = Codec()
        frames = c.encode(pcm, mode) if c.available else b""
        return RxFrame("voice", cs, "@ALL", voice_frames=frames, voice_mode=mode, signal=self._signal(st),
                       rx_time=now, simulated=True, raw_id=f"voice:{cs}:{st.seq}")

    # ---- faults (driven by the API / tests) ------------------------------------------------------------------
    def duplicate(self, f: RxFrame) -> list[RxFrame]:
        self.counters["duplicates"] += 1
        return [f, RxFrame(**{**f.__dict__})]

    def invalid_frame(self, cs: str, now: float) -> RxFrame:
        self.counters["invalid"] += 1
        return RxFrame("location", cs, location={"lat": 123.4, "lon": 0.0, "fix_valid": True, "fix_time": now,
                                                 "protocol": "simulator"}, rx_time=now, simulated=True,
                       raw_id=f"bad:{cs}:{now}")

    def delayed(self, f: RxFrame, delay_s: float, now: float) -> None:
        self.counters["delayed"] += 1
        self.pending.append((now + delay_s, f))

    def out_of_order(self, cs: str, now: float) -> list[RxFrame]:
        """A newer fix, then one taken 40 s earlier that arrives late."""
        self.counters["out_of_order"] += 1
        new = self.position_frame(cs, now)
        old = self.position_frame(cs, now, fix_age_s=40.0)
        old.location["lat"] -= 0.0004
        return [new, old]

    def hear(self, src: str, dst: str, kind: str, text: str | None, ref: str = "", *, vd_id: int | None = None,
             ackreq: bool = False, payload: bytes = b"") -> None:
        """A gateway transmission reached the simulated stations (all of them, or the addressed one).

        A station addressed directly by a text answers with an ACK for ``ref`` after 1-3 s (simulated time), with
        probability ``ack_probability``; the rest are lost, so TRANSMITTED and ACKNOWLEDGED stay visibly different.
        """
        self.counters["heard"] += 1
        now = time.time()
        for cs, st in self.stations.items():
            if dst in ("@ALL", cs):
                st.heard.append((now, kind, text))
                del st.heard[:-20]
                if kind == "text" and dst == cs and vd_id is not None:
                    self._vd_text(st, cs, src, vd_id, text or "", ackreq, now)
                    continue
                if kind == "text" and dst == cs and ref:
                    if self.rng.random() < self.cfg.ack_probability:
                        self.counters["acks"] += 1
                        self.pending.append((now + self.rng.uniform(1.0, 3.0) / self.cfg.time_scale,
                                             RxFrame("ack", cs, src, payload=ref.encode(), signal=self._signal(st),
                                                     rx_time=now, simulated=True, raw_id=f"ack:{cs}:{ref}")))
                    else:
                        self.counters["acks_lost"] += 1

    def _vd_text(self, st: _St, cs: str, src: str, vd_id: int, text: str, ackreq: bool, now: float) -> None:
        """A VD text addressed to a simulated station (contract section 4): shown once per (sender, id, CRC), a repeat is
        acknowledged again as a duplicate, an old radio (``acks = False``) never acknowledges, and acknowledgements can
        be lost (``ack_probability`` and ``drop_acks``)."""
        self.counters["vd_texts"] += 1
        key = (src, vd_id, text_crc(text))
        dup = key in st.seen
        if dup:
            self.counters["vd_repeats"] += 1
        else:
            st.seen.add(key)
            st.shown.append(text)
        if not ackreq:
            return
        if not st.cfg.acks:
            self.counters["acks_never"] += 1
            return
        if self.drop_acks > 0:
            self.drop_acks -= 1
            self.counters["acks_lost"] += 1
            return
        if self.rng.random() >= self.cfg.ack_probability:
            self.counters["acks_lost"] += 1
            return
        self.counters["acks"] += 1
        self.pending.append((now + self.rng.uniform(1.0, 3.0) / self.cfg.time_scale,
                             RxFrame("ack", cs, src, ack_for=vd_id, ack_result=1 if dup else 0,
                                     signal=self._signal(st), rx_time=now, simulated=True,
                                     raw_id=f"vdack:{cs}:{vd_id}:{now:.3f}")))

    def snapshot(self) -> dict:
        return {"connected": self.connected, "internet": self.internet, "time_scale": self.cfg.time_scale,
                "counters": dict(self.counters),
                "stations": [{"callsign": cs, "name": st.cfg.name, "lat": st.lat, "lon": st.lon,
                              "battery_pct": round(st.battery, 1), "speed_mps": st.speed, "gps_ok": st.gps_ok,
                              "heard": len(st.heard)} for cs, st in self.stations.items()]}
