# SPDX-License-Identifier: MIT
"""Location v2 "D1": OFFLINE reference encoder/decoder (RC2.2 design proposal, EXPERIMENTAL).

Not on air and not connected to any transmit path. The live protocol stays VD location v1 (11 bytes). The design and
its alternatives are in docs/rc2-2/LOCATION_V2_PROPOSAL.md.

Owner decision (round 4): D1 and DT1 are the preferred designs, approved for offline validation only.

D1 is a 12-byte VD LOCATION body (type 2), so the VD message is 20 bytes and the packet payload 23 bytes: one M17
packet frame. The length (12) tells it apart from v1 (11), C1/C2 (14) and B (16). 96 bits, most significant first:

====  =========  =====================================================================================
bits  field      encoding
====  =========  =====================================================================================
2     version    0 (a decoder refuses any other value)
2     fix        0 no fix (coordinates 0, decoded as None), 1 GNSS fix (2D or dimension not reported),
                 2 GNSS 3D fix, 3 position not from the radio's GNSS (typed in / fixed; ``fix_valid`` False)
25    lat        signed, lat = q * 90 / 2^24 deg (0.597 m); +90 is sent as 2^24 - 1
26    lon        signed, lon = q * 180 / 2^25 deg (<= 0.597 m); +180 is sent as -180
6     age_s      fix age when the packet was built: 0-61 s exact, 62 = 62 s or older, 63 unknown
12    alt        alt_m = -500 + 2 * v (-500 .. 7688 m), 4095 unknown
8     speed      0.5 m/s steps (0 .. 127 m/s), 255 unknown
7     course     5 deg steps (0 .. 355), 127 unknown, 72-126 malformed
4     acc        horizontal error upper bound 2^(n/2) m for n 0-13 (1 .. 90.5 m), 14 worse than 90.5 m,
                 15 unknown
4     reserved   sent as 0, ignored by a decoder (room for a later revision of version 0)
====  =========  =====================================================================================
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

LEN = 12
VERSION = 0
FIX_NONE, FIX_GNSS, FIX_3D, FIX_OTHER = 0, 1, 2, 3
FIX_NAMES = {FIX_NONE: "none", FIX_GNSS: "gnss", FIX_3D: "gnss_3d", FIX_OTHER: "not_gnss"}
# (name, width) most significant first
FIELDS = (("version", 2), ("fix", 2), ("lat", 25), ("lon", 26), ("age", 6), ("alt", 12), ("speed", 8),
          ("course", 7), ("acc", 4), ("reserved", 4))
assert sum(w for _, w in FIELDS) == LEN * 8

AGE_MAX, AGE_OLDER, AGE_UNKNOWN = 61, 62, 63
ALT_BASE, ALT_STEP, ALT_UNKNOWN = -500, 2, 0xFFF
SPEED_STEP, SPEED_UNKNOWN = 0.5, 0xFF
COURSE_STEP, COURSE_UNKNOWN, COURSE_MAX = 5, 0x7F, 71
ACC_WORSE, ACC_UNKNOWN = 14, 15
LAT_SCALE = (1 << 24) / 90.0
LON_SCALE = (1 << 25) / 180.0
RESOLUTION_M = 90.0 / (1 << 24) * 111_319.49   # ~0.597 m, latitude and (at the equator) longitude


class D1Error(ValueError):
    pass


@dataclass(frozen=True)
class D1:
    fix: int
    lat: Optional[float]
    lon: Optional[float]
    age_s: Optional[int]          # None unknown; with age_older the true age is >= age_s
    age_older: bool
    alt_m: Optional[int]
    speed_mps: Optional[float]
    course_deg: Optional[int]
    acc_max_m: Optional[float]    # upper bound of the horizontal error; None unknown
    acc_worse: bool               # error above the largest bound (acc_max_m is then that bound)

    @property
    def fix_valid(self) -> Optional[bool]:
        return {FIX_NONE: False, FIX_GNSS: True, FIX_3D: True, FIX_OTHER: False}[self.fix]

    def fix_time(self, rx_time: float) -> Optional[float]:
        """Fix time on the receiver's clock: no sender clock is needed. None when the age is unknown."""
        return None if self.age_s is None else rx_time - self.age_s


def _pack(values: dict) -> bytes:
    n = 0
    for name, w in FIELDS:
        v = values[name]
        if not 0 <= v < (1 << w):
            raise D1Error(f"{name} {v} does not fit {w} bits")
        n = (n << w) | v
    return n.to_bytes(LEN, "big")


def _unpack(body: bytes) -> dict:
    n = int.from_bytes(body, "big")
    out, shift = {}, LEN * 8
    for name, w in FIELDS:
        shift -= w
        out[name] = (n >> shift) & ((1 << w) - 1)
    return out


def _signed(v: int, w: int) -> int:
    return v - (1 << w) if v >> (w - 1) else v


def acc_code(acc_m: Optional[float]) -> int:
    if acc_m is None:
        return ACC_UNKNOWN
    if acc_m < 0 or math.isnan(acc_m):
        raise D1Error("accuracy must be >= 0")
    for n in range(ACC_WORSE):
        if acc_m <= 2 ** (n / 2) + 1e-9:
            return n
    return ACC_WORSE


def encode(*, fix: int, lat: Optional[float] = None, lon: Optional[float] = None, age_s: Optional[float] = None,
           alt_m: Optional[float] = None, speed_mps: Optional[float] = None, course_deg: Optional[float] = None,
           acc_m: Optional[float] = None) -> bytes:
    if fix not in FIX_NAMES:
        raise D1Error("fix must be 0-3")
    v = dict(version=VERSION, fix=fix, reserved=0)
    if fix == FIX_NONE:
        if lat is not None or lon is not None:
            raise D1Error("no fix: no coordinates")
        v["lat"] = v["lon"] = 0
    else:
        if lat is None or lon is None:
            raise D1Error("a fix needs coordinates")
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise D1Error("coordinates out of range")
        q = min(round(lat * LAT_SCALE), (1 << 24) - 1)
        r = round(lon * LON_SCALE)
        r = -(1 << 25) if r >= (1 << 25) else r
        v["lat"], v["lon"] = q & ((1 << 25) - 1), r & ((1 << 26) - 1)
    if age_s is None:
        v["age"] = AGE_UNKNOWN
    elif age_s < 0:
        raise D1Error("age must be >= 0")
    else:
        v["age"] = min(int(age_s), AGE_OLDER)       # truncated: a fix is never reported younger than it is
    if alt_m is None:
        v["alt"] = ALT_UNKNOWN
    else:
        a = round((alt_m - ALT_BASE) / ALT_STEP)
        if not 0 <= a < ALT_UNKNOWN:
            raise D1Error("altitude out of range")
        v["alt"] = a
    if speed_mps is None:
        v["speed"] = SPEED_UNKNOWN
    else:
        s = round(speed_mps / SPEED_STEP)
        if not 0 <= s < SPEED_UNKNOWN:
            raise D1Error("speed out of range")
        v["speed"] = s
    if course_deg is None:
        v["course"] = COURSE_UNKNOWN
    else:
        if not 0 <= course_deg < 360 + 1e-9:
            raise D1Error("course out of range")
        v["course"] = round(course_deg / COURSE_STEP) % 72
    v["acc"] = acc_code(acc_m)
    return _pack(v)


def decode(body: bytes) -> D1:
    if not isinstance(body, (bytes, bytearray)) or len(body) != LEN:
        raise D1Error(f"D1 body is {LEN} bytes")
    v = _unpack(bytes(body))
    if v["version"] != VERSION:
        raise D1Error(f"unknown version {v['version']}")
    if v["fix"] == FIX_NONE:
        if v["lat"] or v["lon"]:
            raise D1Error("no fix with coordinates")
        lat = lon = None
    else:
        lat = _signed(v["lat"], 25) / LAT_SCALE
        lon = _signed(v["lon"], 26) / LON_SCALE
    if COURSE_MAX < v["course"] < COURSE_UNKNOWN:
        raise D1Error("course code 72-126")
    acc = v["acc"]
    return D1(fix=v["fix"], lat=lat, lon=lon,
              age_s=None if v["age"] == AGE_UNKNOWN else v["age"], age_older=v["age"] == AGE_OLDER,
              alt_m=None if v["alt"] == ALT_UNKNOWN else ALT_BASE + ALT_STEP * v["alt"],
              speed_mps=None if v["speed"] == SPEED_UNKNOWN else v["speed"] * SPEED_STEP,
              course_deg=None if v["course"] == COURSE_UNKNOWN else v["course"] * COURSE_STEP,
              acc_max_m=None if acc == ACC_UNKNOWN else 2 ** (min(acc, ACC_WORSE - 1) / 2),
              acc_worse=acc == ACC_WORSE)


def legacy_v1_accepts(body: bytes) -> bool:
    """Today's firmware (m17l_vd.c body_ok) and the SDK v1 decoder take only 11-byte bodies (16 with LOC_V2)."""
    return len(body) == 11
