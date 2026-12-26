# SPDX-License-Identifier: MIT
"""Deterministic SYNTHETIC lab experiments: a vehicle (radio A) drives out from a fixed radio B and back, both ways,
with a fixed or adaptive-looking mode policy. The "channel" is a made-up function of distance for exercising the
software; it says NOTHING about real radio range. Everything is category SYNTHETIC."""
from __future__ import annotations

import math
import random

from . import measure as M
from .fieldplan import CHECKPOINTS_KM
from .geo import distance_m

SOURCE = "labsynth"
ORIGIN = (31.8969, 35.0095)          # the same artificial origin the RC2.2 demo uses
T0 = 1_798_100_000.0                 # fixed, so a seed gives the same bytes


def _offset(lat: float, lon: float, north_m: float, east_m: float) -> tuple[float, float]:
    return (lat + north_m / 111_320.0, lon + east_m / (111_320.0 * math.cos(math.radians(lat))))


def _quality(d_km: float, link: str) -> float:
    """A made-up success probability that falls with distance and differs a little by direction."""
    edge = 13.0 if link == M.A_TO_B else 11.0
    return 1.0 / (1.0 + math.exp((d_km - edge) / 2.2))


# "fixed" is the primary baseline, IMBE 4400. "adaptive" is a HYPOTHETICAL policy no radio has
POLICIES = ("fixed", "m17_3200", "m17_1600", "adaptive")
CODEC_OF = {"hd_live": "imbe_4400", "m17_3200": "codec2_3200", "m17_1600": "codec2_1600"}


def experiment(seed: int = 1, *, experiment_id: str = "synthetic-1", policy: str = "fixed", peer_a: str = "N0SYN-A",
               peer_b: str = "N0SYN-B", max_km: float = 18.0, step_s: float = 60.0, points: int = 40,
               t0: float = T0, gps_loss: bool = True) -> list:
    """Records in receive order: samples, voice transmissions, messages, positions, checkpoint markers, a GPS loss
    (no coordinates), one duplicate and one late record."""
    if policy not in POLICIES:
        raise ValueError(f"policy is one of {', '.join(POLICIES)}")
    rnd = random.Random(seed)
    out: list = []
    n = 0

    def rec(type_, utc, observer, link, **kw):
        nonlocal n
        n += 1
        call = {"A": peer_a, "B": peer_b}.get(observer)
        kw.setdefault("callsign", call)
        return M.Record(event_id=f"{experiment_id}:{n:06d}", experiment_id=experiment_id, type=type_, utc=utc,
                        observer=observer, link=link, mono_ns=int((utc - t0) * 1e9), mono_boot="synthetic",
                        source=SOURCE, category="SYNTHETIC", **kw)

    b_pos = M.position(*ORIGIN, at=t0, fix_time=t0, accuracy_m=5.0, source="synthetic")
    out.append(rec("position", t0, "B", M.UNKNOWN_LINK, position=b_pos))
    for obs in ("A", "B"):
        out.append(rec("marker", t0, obs, M.UNKNOWN_LINK, note="log start"))
    passed: set = set()
    half = points // 2
    for i in range(points):
        leg = "outbound" if i < half else "return"
        frac = (i + 1) / half if i < half else (points - i - 1) / half
        d_km = max(0.2, max_km * frac)
        t = t0 + 10 + i * step_s
        lat, lon = _offset(*ORIGIN, north_m=d_km * 1000 * 0.35, east_m=d_km * 1000 * math.sqrt(1 - 0.35 ** 2))
        lat, lon = round(lat + rnd.uniform(-3e-5, 3e-5), 7), round(lon + rnd.uniform(-3e-5, 3e-5), 7)
        lost_gps = gps_loss and i in (points // 4, points // 4 + 1)
        pos = M.Position(M.GPS_MISSING, source="synthetic") if lost_gps else \
            M.position(lat, lon, at=t, fix_time=t - (95.0 if i % 9 == 4 else rnd.choice((2.0, 2.0, 3.0, 4.0))),
                       accuracy_m=8.0, source="synthetic")
        for km in CHECKPOINTS_KM:
            if leg == "outbound" and d_km >= km and km not in passed:
                passed.add(km)
                out.append(rec("marker", t, "A", M.UNKNOWN_LINK, position=pos, note=f"checkpoint {km} km"))
        for link in (M.A_TO_B, M.B_TO_A):
            obs = "B" if link == M.A_TO_B else "A"
            q = _quality(d_km, link)
            adaptive = policy == "adaptive"
            fixed = "hd_live" if policy == "fixed" else policy
            mode = fixed if not adaptive else "hd_live" if q > 0.55 else "m17_1600"
            if adaptive and mode == "m17_1600":
                q = min(1.0, q * 1.3)                 # SYNTHETIC: pretend the narrower mode helps
            tt = t + (0 if link == M.A_TO_B else 7)
            expected = 125
            got = sum(rnd.random() < q for _ in range(expected))
            heard = got > 0
            sender = "A" if link == M.A_TO_B else "B"
            out.append(rec("attempt", tt, sender, link, traffic="voice", tx_seq=i))
            common = dict(mode_requested="auto" if adaptive else fixed, mode_effective=mode, codec=CODEC_OF[mode])
            obs_pos = pos if obs == "A" else b_pos
            if heard:
                longest = 0 if got == expected else max(1, int((expected - got) * rnd.uniform(0.2, 0.6)))
                out.append(rec("voice", tt, obs, link, position=obs_pos, metrics=(
                    M.metric("frames_expected", expected, source=SOURCE, kind=M.DERIVED),
                    M.metric("frames_received", got, source=SOURCE),
                    M.metric("frame_loss", round(1 - got / expected, 4), source=SOURCE, kind=M.DERIVED),
                    M.metric("max_consecutive_loss", longest, source=SOURCE, kind=M.DERIVED),
                    M.metric("rssi", round(-55 - 22 * math.log10(d_km * 10) + rnd.gauss(0, 2), 1), source=SOURCE,
                             kind=M.ESTIMATED, basis="estimated"),
                    M.unavailable("snr", source=SOURCE, why="the synthetic radio reports none"),
                    M.metric("crc_fail", max(0, int(round((1 - q) * 3 + rnd.uniform(-0.5, 0.5)))), source=SOURCE),
                    M.metric("sync_loss", 1 if q < 0.6 and rnd.random() < 0.5 else 0, source=SOURCE),
                    M.unavailable("ber", source=SOURCE)), **common))
            delivered = rnd.random() < q
            unknown = not delivered and rnd.random() < 0.2
            latency = round(1.2 + rnd.expovariate(1.6) + (1 - q) * 4, 2) if delivered else None
            state = "ACKNOWLEDGED" if delivered else "DELIVERY_UNKNOWN" if unknown else "FAILED"
            out.append(rec("attempt", tt + 15, sender, link, traffic="message", tx_id=f"{experiment_id}-m{i}-{link}"))
            out.append(rec("message", tt + 15, sender, link, position=pos if sender == "A" else b_pos,
                           delivery=M.Delivery(f"{experiment_id}-m{i}-{link}", state, latency),
                           metrics=(M.metric("ack_latency", latency, source=SOURCE),) if latency is not None
                           else (M.unavailable("ack_latency", source=SOURCE, why="no acknowledgement"),), **common))
        if rnd.random() < _quality(d_km, M.A_TO_B):
            out.append(rec("position", t + 30, "A", M.A_TO_B, position=pos))
    for obs in ("A", "B"):
        out.append(rec("marker", t0 + 10 + points * step_s, obs, M.UNKNOWN_LINK, note="log stop"))
    out.sort(key=M.sort_key)
    out.append(out[min(5, len(out) - 1)])                 # an exact duplicate
    late = out.pop(len(out) // 3)                        # one record arrives late
    out.append(late)
    return out


def max_distance_m(records: list) -> float:
    pts = [r.position for r in records if r.position and r.position.lat is not None]
    return max((distance_m(ORIGIN[0], ORIGIN[1], p.lat, p.lon) for p in pts), default=0.0)
