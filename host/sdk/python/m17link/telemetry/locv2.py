# SPDX-License-Identifier: MIT
"""Location v2: OFFLINE reference encoder/decoder and size comparison (RC2.2, EXPERIMENTAL).

Nothing here is on air. The live protocol stays VD location v1 (11 bytes); no firmware sends anything below. The
layouts come from docs/protocol/LOCATION_V2_PROPOSAL.md:

* ``v1``       11 B  ``lat_e7 i32, lon_e7 i32, alt_m i16, flags u8`` (bit 0 altitude valid). LIVE.
* ``B``        16 B  v1 + ``fix_time u32`` (UTC s, 0 unknown) + ``src_q u8``. In the proposal and the SDK
                     (``m17link.location``, reused here, not re-implemented); host and simulation only.
* ``C1``       14 B  v1 + ``fix_time u24`` in 2-second units modulo 2^24 (~388 days). Proposal section 2, first
                     example of a one-frame layout. Decoding needs a reference time (the host receive time).
* ``C2``       14 B  v1 + ``src_q u8`` + ``tod u16`` (UTC time of day in 2-second units, 0xFFFF unknown).
                     Proposal section 2, second example. Date resolved against the receive time (+-12 h).

C1 and C2 have the same length, so a receiver cannot tell them apart: they are alternatives, and only a capability
bit (proposal 4.3) could select one. ``decode`` therefore takes the variant explicitly. Fields NOT in the proposal
(speed, course, satellites, battery, HDOP) are listed in ``FUTURE_FIELDS`` only; no layout here carries them.
"""
from __future__ import annotations

import math
import struct
from typing import Optional

from .. import location as L

FRAME_BYTES = 25              # M17 packet frame payload
VD_OVERHEAD = 8               # magic, type, flags, id(2), len, CRC(2)  (m17link.vdata.Message.encode)
VD_DST = 6                    # destination address when the message is addressed
PKT_OVERHEAD = 3              # RAW type byte + packet CRC(2)
FRAME_S = 0.040               # one M17 frame on air
# preamble + LSF + EOT around the packet frames (one frame each)
PACKET_FIXED_FRAMES = 3

LAYOUTS = {"v1": 11, "B": 16, "C1": 14, "C2": 14}
FUTURE_FIELDS = ("speed", "course", "satellites", "hdop", "battery")
C1_MOD = 1 << 24             # 2-second units
TOD_UNKNOWN = 0xFFFF
SRC = {v: k for k, v in L.SRC_NAMES.items()}


def _v1(lat: float, lon: float, alt_m: Optional[int]) -> bytes:
    return struct.pack(">iihB", round(lat * 1e7), round(lon * 1e7), int(alt_m or 0), 1 if alt_m is not None else 0)


def _srcq(source: str, fix_dimension: Optional[int]) -> int:
    return SRC[source] | ({None: 0, 2: 1, 3: 2}[fix_dimension] << 3)


def encode(variant: str, lat: float, lon: float, *, alt_m: Optional[int] = None, fix_time: Optional[float] = None,
           source: str = "gps", fix_dimension: Optional[int] = None) -> bytes:
    if variant == "v1":
        return _v1(lat, lon, alt_m)
    if variant == "B":
        return L.encode_vd_location_v2(lat, lon, fix_time=fix_time, source=source, alt_m=alt_m,
                                       fix_dimension=fix_dimension)
    if variant == "C1":
        # 0 means unknown; a real time that lands on 0 mod 2^24 is moved by one unit (2 s) rather than lost
        t = 0 if fix_time is None else (int(fix_time) // 2) % C1_MOD or 1
        return _v1(lat, lon, alt_m) + t.to_bytes(3, "big")
    if variant == "C2":
        tod = TOD_UNKNOWN if fix_time is None else (int(fix_time) % 86400) // 2
        return _v1(lat, lon, alt_m) + bytes([_srcq(source, fix_dimension)]) + struct.pack(">H", tod)
    raise ValueError(variant)


def decode(variant: str, body: bytes, *, reference_time: Optional[float] = None) -> dict:
    """``reference_time`` (the host receive time) resolves the C1/C2 truncated times; without it their fix time is
    unknown (None), never guessed."""
    if variant in ("v1", "B"):
        return L.decode_vd_location(body, accept_v2=variant == "B")
    if len(body) != LAYOUTS[variant]:
        raise L.LocationError(f"{variant} body is {LAYOUTS[variant]} bytes, got {len(body)}")
    base = L.decode_vd_location(body[:11])
    base["version"] = variant
    if variant == "C1":
        units = int.from_bytes(body[11:14], "big")
        if units and reference_time is not None:
            ref = int(reference_time) // 2
            cand = ref - ((ref - units) % C1_MOD)          # latest time <= reference with these low bits
            base["fix_time"] = float(cand * 2)
        return base
    q = body[11]
    src, dim = q & 7, (q >> 3) & 3
    if src not in L.SRC_NAMES or dim > 2 or q & 0xE0:
        raise L.LocationError(f"C2: invalid source/quality byte 0x{q:02x}")
    base.update(position_source=L.SRC_NAMES[src], fix_dimension=(None, 2, 3)[dim])
    tod = struct.unpack(">H", body[12:14])[0]
    if tod != TOD_UNKNOWN:
        if tod >= 43200:
            raise L.LocationError("C2: time of day out of range")
        if reference_time is not None:
            day = math.floor(reference_time / 86400) * 86400
            cands = [day + d * 86400 + tod * 2 for d in (-1, 0, 1)]
            base["fix_time"] = float(min(cands, key=lambda c: abs(c - reference_time)))
    return base


def legacy_accepts(body: bytes) -> bool:
    """Would a receiver with only v1 (today's firmware, ``accept_v2=False``) accept this body?"""
    try:
        L.decode_vd_location(body, accept_v2=False)
        return True
    except L.LocationError:
        return False


def cost(variant: str, addressed: bool = False) -> dict:
    body = LAYOUTS[variant]
    vd = body + VD_OVERHEAD + (VD_DST if addressed else 0)
    payload = vd + PKT_OVERHEAD
    frames = math.ceil(payload / FRAME_BYTES)
    return {"variant": variant, "body_bytes": body, "vd_bytes": vd, "packet_payload_bytes": payload,
            "data_frames": frames, "airtime_s": round((frames + PACKET_FIXED_FRAMES) * FRAME_S, 3),
            "overhead_pct": round(100.0 * (payload - body) / payload, 1)}


PRECISION = {
    # resolution of the carried values
    "v1": {"position_m": 0.011, "altitude_m": 1, "fix_time_s": None, "fix_time_range": "not carried"},
    "B": {"position_m": 0.011, "altitude_m": 1, "fix_time_s": 1, "fix_time_range": "until 2106"},
    "C1": {"position_m": 0.011, "altitude_m": 1, "fix_time_s": 2, "fix_time_range": "~388 days, needs receive time"},
    "C2": {"position_m": 0.011, "altitude_m": 1, "fix_time_s": 2, "fix_time_range": "+-12 h of receive time"},
    "meta_gnss": {"position_m": 1.19, "altitude_m": 0.5, "fix_time_s": None, "fix_time_range": "not carried"},
}

SUPPORT = {
    # field -> which layouts carry it.  "proposal" = in LOCATION_V2_PROPOSAL; "future" = not proposed
    "lat/lon": ("v1", "B", "C1", "C2", "meta_gnss"),
    "altitude": ("v1", "B", "C1", "C2", "meta_gnss"),
    "fix_time": ("B", "C1", "C2"),
    "source (gps/fixed)": ("B", "C2"),
    "fix dimension 2D/3D": ("B", "C2"),
    "accuracy radius": ("meta_gnss",),
    "speed/course": ("meta_gnss",),
    "satellites": (),
    "battery": (),
}


def comparison() -> list[dict]:
    out = []
    for v in LAYOUTS:
        c = cost(v)
        ca = cost(v, addressed=True)
        out.append({**c, "data_frames_addressed": ca["data_frames"], **{f"precision_{k}": x for k, x in
                                                                     PRECISION[v].items()},
                    "legacy_receiver": "accepts" if v == "v1" else "drops (length), never misreads",
                    "on_air": "live" if v == "v1" else "offline reference only"})
    return out
