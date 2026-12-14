# SPDX-License-Identifier: MIT
"""Converters from the M17 location formats that already exist in this project to ``m17link.location.v1``.

No new wire format is defined here. See ``docs/station-map/GPS_FIRMWARE_AUDIT.md``.

* **M17Link VD type 2 "location"** (``docs/protocol/M17LINK_VD.md``): body ``lat_e7:i32 lon_e7:i32 alt_m:i16
  flags:u8`` (big-endian, bit 0 of flags = altitude valid). It carries **no fix time**, so the event has
  ``fix_time_utc = null`` and the map shows "fix time unknown". The radio sends it only while its operator has
  turned "Share my position" on, so ``consent_state = "shared"``.
* **VD location v2, "format B" (PROPOSAL, host and simulation only; no firmware sends it)**: the v1 body followed by
  ``fix_time:u32`` (UTC seconds, 0 unknown) and ``src_q:u8`` (bits 0-2 source: 0 GPS, 1 fixed, 2 DMR, 3 other, 4 host
  NMEA; bits 3-4 fix dimension; bits 5-7 zero). Option B of the audit, as specified in Phase 16
  (docs/protocol/M17LINK_VD.md section 1.1). ``host/sdk/python/m17link/location.py`` is the same code for the SDR and
  the gateway; tests/integration/test_location_parity.py keeps the two identical.
* **M17 LSF META GNSS** (M17 specification, META type 1; decoded in ``core/src/m17_packet.c``): a dict with the
  fields of ``m17_gnss_t``. The validity nibble is used as bit 3 position, bit 2 altitude, bit 1 bearing and speed,
  bit 0 radius. Also without a time field.

Fields the format does not carry are ``None``. Nothing is estimated (in particular no position from RSSI).
"""
from __future__ import annotations

import struct

from ..model import SCHEMA_VERSION
from ..timeutil import iso

VD_LOCATION_V1_LEN = 11
VD_LOCATION_V2_LEN = 16
SRC_NAMES = {0: "gps", 1: "fixed", 2: "dmr", 3: "other", 4: "host"}


class FormatError(ValueError):
    pass


def decode_vd_location(body: bytes) -> dict:
    if len(body) not in (VD_LOCATION_V1_LEN, VD_LOCATION_V2_LEN):
        raise FormatError(f"VD location body must be {VD_LOCATION_V1_LEN} (v1) or {VD_LOCATION_V2_LEN} (v2) bytes")
    lat_e7, lon_e7, alt, flags = struct.unpack(">iihB", body[:11])
    if not (-900_000_000 <= lat_e7 <= 900_000_000 and -1_800_000_000 <= lon_e7 <= 1_800_000_000):
        raise FormatError("VD location out of range")  # the firmware's own range check, m17l_vd.c
    out = {"latitude": lat_e7 / 1e7, "longitude": lon_e7 / 1e7, "altitude_m": float(alt) if flags & 1 else None,
           "fix_time": None, "position_source": None, "version": 1}
    if len(body) == VD_LOCATION_V2_LEN:
        fix_s, src_q = struct.unpack(">IB", body[11:16])
        if (src_q & 7) not in SRC_NAMES or ((src_q >> 3) & 3) > 2 or src_q & 0xE0:
            raise FormatError(f"VD location v2: invalid source/quality byte 0x{src_q:02x}")
        out.update(fix_time=float(fix_s) if fix_s else None, position_source=SRC_NAMES[src_q & 7], version=2)
    return out


def vd_location_event(body: bytes, *, callsign: str, source: str, received_time: float,
                      receiver_id: str | None = None, channel: str | None = None, frequency_hz: int | None = None,
                      rssi_dbm: float | None = None, snr_db: float | None = None, message_id: int | None = None,
                      simulation: bool = False) -> dict:
    loc = decode_vd_location(body)
    fixed = loc["position_source"] == "fixed"
    ev = {
        "schema_version": SCHEMA_VERSION, "source": source, "callsign": callsign,
        "latitude": loc["latitude"], "longitude": loc["longitude"], "altitude_m": loc["altitude_m"],
        # A typed-in fixed position is not a GPS fix: it is sent as coordinates without fix_valid, so the map does
        # not show it as a live GPS position.
        "fix_valid": not fixed,
        "fix_time_utc": iso(loc["fix_time"]) if loc["fix_time"] else None,
        "received_time_utc": iso(received_time), "receiver_id": receiver_id, "channel": channel,
        "frequency_hz": frequency_hz, "protocol": f"m17-vd-location-v{loc['version']}",
        "link_quality": {"rssi_dbm": rssi_dbm, "snr_db": snr_db} if (rssi_dbm is not None or snr_db is not None)
        else None,
        "simulation": simulation, "consent_state": "shared",
    }
    if message_id is not None:
        # The VD message id is per sender; with the receive time window it lets two receivers agree on one event.
        ev["event_id"] = f"vd:{callsign.upper()}:{message_id}:{int(received_time // 30)}"
    return ev


def meta_gnss_event(g: dict, *, callsign: str, source: str, received_time: float, receiver_id: str | None = None,
                    channel: str | None = None, frequency_hz: int | None = None, simulation: bool = False) -> dict:
    """``g`` has the fields of ``m17_gnss_t``: validity, lat_deg, lon_deg, alt_m, speed_kmh, bearing, radius_log2."""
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
        "channel": channel, "frequency_hz": frequency_hz, "protocol": "m17-meta-gnss", "simulation": simulation,
        "consent_state": "shared",
    }
