# SPDX-License-Identifier: MIT
"""Location reports received over M17, as ``m17link.location.v1`` events (Phase 16).

This module is the host-side reference for the three location formats (docs/protocol/M17LINK_VD.md section 1.1,
docs/phase16/GPS_INTEGRATION.md). The SDR receiver and the gateway use it. The Station Map keeps its own copy in
``station_map/m17link_station_map/adapters/m17.py`` because it installs on its own (three packages, no SDK). A parity
test (tests/integration/test_location_parity.py) keeps the two identical.

* **VD location v1** (type 2, 11 bytes): ``lat_e7:i32 lon_e7:i32 alt_m:i16 flags:u8``. No fix time, no source.
  The event has ``fix_time_utc = null``, so the map shows "fix time unknown" and never a current GPS position.
* **VD location v2, "format B"** (16 bytes): v1 followed by ``fix_time:u32`` (UTC seconds, 0 unknown) and ``src_q:u8``
  (bits 0-2 source: 0 GPS, 1 fixed, 2 DMR, 3 other, 4 host NMEA; bits 3-4 fix dimension; bits 5-7 zero). **Host and
  simulation only**: no firmware sends it, and it is accepted here only with ``accept_v2=True``.
* **M17 LSF META GNSS** (META type 1): decoded as ``core/src/m17_packet.c`` does. No time field.

Rules kept everywhere: a typed-in ("fixed") position is never a GPS fix (``fix_valid = false``, so the map drops its
coordinates), a missing fix gives no coordinates, nothing is estimated (in particular never a position from RSSI),
and ``consent_state = "shared"`` only because the radio sends a location only after its operator turned sharing on.
"""
from __future__ import annotations

import datetime as _dt
import struct
from typing import Optional

SCHEMA_VERSION = "m17link.location.v1"
VD_LOC_V1_LEN = 11
VD_LOC_V2_LEN = 16
SRC_NAMES = {0: "gps", 1: "fixed", 2: "dmr", 3: "other", 4: "host"}
LIVE_SOURCES = ("gps", "host")          # sources that are a live fix (format B); "dmr" and "other" are kept as given


class LocationError(ValueError):
    """A location body that is not one of the formats above. Count it and drop it: never guess."""


def iso(t: Optional[float]) -> Optional[str]:
    if t is None:
        return None
    d = _dt.datetime.fromtimestamp(float(t), _dt.timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"   # as the Station Map's timeutil.iso


def decode_vd_location(body: bytes, *, accept_v2: bool = False) -> dict:
    n = len(body)
    if n != VD_LOC_V1_LEN and not (accept_v2 and n == VD_LOC_V2_LEN):
        raise LocationError(f"VD location body of {n} bytes (v1 is {VD_LOC_V1_LEN}"
                            f"{', format B ' + str(VD_LOC_V2_LEN) if accept_v2 else ''})")
    lat_e7, lon_e7, alt, flags = struct.unpack(">iihB", body[:11])
    if not (-900_000_000 <= lat_e7 <= 900_000_000 and -1_800_000_000 <= lon_e7 <= 1_800_000_000):
        raise LocationError("VD location out of range")       # the firmware's own check, m17l_vd.c
    out = {"latitude": lat_e7 / 1e7, "longitude": lon_e7 / 1e7, "altitude_m": float(alt) if flags & 1 else None,
           "fix_time": None, "position_source": None, "fix_dimension": None, "version": 1}
    if n == VD_LOC_V2_LEN:
        fix_s, q = struct.unpack(">IB", body[11:16])
        src, dim = q & 7, (q >> 3) & 3
        if src not in SRC_NAMES or dim > 2 or q & 0xE0:
            raise LocationError(f"VD location format B: invalid source/quality byte 0x{q:02x}")
        out.update(fix_time=float(fix_s) if fix_s else None, position_source=SRC_NAMES[src],
                   fix_dimension=(None, 2, 3)[dim], version=2)
    return out


def encode_vd_location_v2(lat: float, lon: float, *, fix_time: Optional[float], source: str = "gps",
                          alt_m: Optional[int] = None, fix_dimension: Optional[int] = None) -> bytes:
    """Format B body, for simulations and tests only."""
    src = {v: k for k, v in SRC_NAMES.items()}[source]
    dim = {None: 0, 2: 1, 3: 2}[fix_dimension]
    return struct.pack(">iihBIB", round(lat * 1e7), round(lon * 1e7), alt_m or 0, 1 if alt_m is not None else 0,
                       int(fix_time or 0), src | (dim << 3))


def _s24(v: int) -> int:
    return v - (1 << 24) if v & 0x800000 else v


def decode_meta_gnss(meta: bytes) -> dict:
    """The 14-byte LSF META field of type GNSS, field for field as ``m17_meta_gnss_decode``."""
    if len(meta) != 14:
        raise LocationError("META GNSS is 14 bytes")
    m = meta
    return {
        "source": m[0] >> 4, "station_type": m[0] & 15, "validity": m[1] >> 4, "radius_log2": (m[1] >> 1) & 7,
        "bearing": ((m[1] & 1) << 8) | m[2],
        "lat_deg": _s24((m[3] << 16) | (m[4] << 8) | m[5]) * 90.0 / 8388607.0,
        "lon_deg": _s24((m[6] << 16) | (m[7] << 8) | m[8]) * 180.0 / 8388607.0,
        "alt_m": ((m[9] << 8) | m[10]) * 0.5 - 500.0,
        "speed_kmh": ((m[11] << 4) | (m[12] >> 4)) * 0.5,
    }


def vd_location_event(loc: dict, *, callsign: str, source: str, received_time: float,
                      receiver_id: Optional[str] = None, channel: Optional[str] = None,
                      frequency_hz: Optional[int] = None, rssi_dbm: Optional[float] = None,
                      snr_db: Optional[float] = None, message_id: Optional[int] = None,
                      simulation: bool = False) -> dict:
    """``loc`` from ``decode_vd_location``. The event follows ``m17link.location.v1`` exactly."""
    fixed = loc["position_source"] == "fixed"
    ev = {
        "schema_version": SCHEMA_VERSION, "source": source, "callsign": callsign,
        "latitude": loc["latitude"], "longitude": loc["longitude"], "altitude_m": loc["altitude_m"],
        # A typed-in position is not a GPS fix: no fix_valid, so the map does not show it as a GPS position.
        "fix_valid": not fixed,
        "fix_time_utc": iso(loc["fix_time"]) if loc["fix_time"] else None,
        "received_time_utc": iso(received_time), "receiver_id": receiver_id, "channel": channel,
        "frequency_hz": int(frequency_hz) if frequency_hz is not None else None,
        "protocol": f"m17-vd-location-v{loc['version']}",
        "link_quality": {"rssi_dbm": rssi_dbm, "snr_db": snr_db} if (rssi_dbm is not None or snr_db is not None)
        else None,
        "simulation": simulation, "consent_state": "shared",
    }
    if message_id is not None:
        # The VD message id is per sender; with a 30 s receive-time window it lets two receivers agree on one event.
        ev["event_id"] = f"vd:{callsign.upper()}:{message_id}:{int(received_time // 30)}"
    return ev


def meta_gnss_event(g: dict, *, callsign: str, source: str, received_time: float,
                    receiver_id: Optional[str] = None, channel: Optional[str] = None,
                    frequency_hz: Optional[int] = None, simulation: bool = False) -> dict:
    v = int(g.get("validity", 0))
    pos_ok, alt_ok, mot_ok, rad_ok = bool(v & 8), bool(v & 4), bool(v & 2), bool(v & 1)
    return {
        "schema_version": SCHEMA_VERSION, "source": source, "callsign": callsign,
        "latitude": g.get("lat_deg") if pos_ok else None, "longitude": g.get("lon_deg") if pos_ok else None,
        "fix_valid": pos_ok, "altitude_m": g.get("alt_m") if alt_ok else None,
        "speed_kmh": g.get("speed_kmh") if mot_ok else None,
        "heading_deg": float(g["bearing"]) if mot_ok and g.get("bearing") is not None and g["bearing"] < 360 else None,
        "accuracy_m": float(2 ** int(g["radius_log2"])) if rad_ok and g.get("radius_log2") is not None else None,
        "fix_time_utc": None, "received_time_utc": iso(received_time), "receiver_id": receiver_id,
        "channel": channel, "frequency_hz": int(frequency_hz) if frequency_hz is not None else None,
        "protocol": "m17-meta-gnss", "simulation": simulation, "consent_state": "shared",
    }


def encode_meta_gnss(lat_deg: float, lon_deg: float, *, validity: int = 8, alt_m: float = 0.0,
                     speed_kmh: float = 0.0, bearing: int = 0, radius_log2: int = 0, source: int = 0,
                     station_type: int = 0) -> bytes:
    """The 14-byte META GNSS field, as ``m17_meta_gnss_encode`` (for simulations and tests)."""
    lat = round(lat_deg / 90.0 * 8388607.0) & 0xFFFFFF
    lon = round(lon_deg / 180.0 * 8388607.0) & 0xFFFFFF
    alt = min(65535, max(0, round((alt_m + 500.0) * 2.0)))
    sp = min(4095, max(0, round(speed_kmh * 2.0)))
    m = bytearray(14)
    m[0] = ((source & 15) << 4) | (station_type & 15)
    m[1] = ((validity & 15) << 4) | ((radius_log2 & 7) << 1) | ((bearing >> 8) & 1)
    m[2] = bearing & 0xFF
    m[3:6] = lat.to_bytes(3, "big")
    m[6:9] = lon.to_bytes(3, "big")
    m[9:11] = alt.to_bytes(2, "big")
    m[11] = sp >> 4
    m[12] = (sp & 15) << 4
    return bytes(m)
