# SPDX-License-Identifier: MIT
"""Device telemetry "DT1": OFFLINE reference encoder/decoder (RC2.2 design proposal, EXPERIMENTAL).

Not on air and not connected to any transmit path. Design and alternatives: docs/rc2-2/DEVICE_TELEMETRY_PROPOSAL.md.

DT1 is a 12-byte body for a NEW VD type (proposed 9; unassigned today, and m17l_vd.c ``body_ok`` refuses unknown
types, so today's firmware drops it cleanly). VD 20 bytes, packet payload 23 bytes: one M17 packet frame. 96 bits,
most significant first. Every field has an explicit "unknown" code: an encoder that has no measurement sends
"unknown", never a made-up value.

====  ==========  ===================================================================================
bits  field       encoding
====  ==========  ===================================================================================
2     version     0 (a decoder refuses any other value)
2     role        0 unknown, 1 handheld, 2 gateway, 3 other
12    bat_mv      10 mV steps (0 .. 40.94 V), 4095 unknown
7     bat_pct     0-100, 127 unknown, 101-126 malformed
2     charging    0 no, 1 yes, 3 unknown, 2 malformed
2     gps         0 no fix, 1 fix (2D or dimension not reported), 2 3D fix, 3 unknown / no receiver
5     sats        0-30 satellites used, 31 unknown
8     rssi        -v dBm for v 0-254, 255 unknown
2     rssi_kind   0 last packet, 1 running average (m17l_lq rssi_avg), 3 none, 2 malformed
8     rssi_age    4 s steps 0-253 (0 .. 1012 s), 254 older than 1012 s, 255 unknown
16    rssi_tag    CRC-16/CCITT-FALSE of the measured station's 6-byte M17 address, 0 with rssi_kind none
16    caps        capability bits (CAPS), unknown bits ignored by a decoder
3     tx_power    the configured power level: 0 low, 1 medium, 2 high, 7 unknown, 3-6 malformed (a level, not
                  watts: the radio does not measure its output)
10    uptime      2-minute steps 0-1021 (0 .. 34 h), 1022 longer, 1023 unknown; a smaller value than the last
                  report's means the device restarted (and, per firmware, location sharing is off again)
1     reserved    sent as 0, ignored by a decoder
====  ==========  ===================================================================================

The RSSI tag is a check, not an identity: the receiver compares it with the tag of its own address (or of the
gateway it expects). A match means "very probably measured from me" (1 in 65536 false match); no match means the
value is about another station and must not be shown as this link's RSSI.
"""
from __future__ import annotations

import binascii
from dataclasses import dataclass, field
from typing import Optional

from ..bearer import encode_callsign

VD_TYPE_PROPOSED = 9
LEN = 12
VERSION = 0
FIELDS = (("version", 2), ("role", 2), ("bat_mv", 12), ("bat_pct", 7), ("charging", 2), ("gps", 2), ("sats", 5),
          ("rssi", 8), ("rssi_kind", 2), ("rssi_age", 8), ("rssi_tag", 16), ("caps", 16), ("tx_power", 3), ("uptime", 10), ("reserved", 1))
assert sum(w for _, w in FIELDS) == LEN * 8

ROLES = {0: None, 1: "handheld", 2: "gateway", 3: "other"}
ROLE_CODE = {v: k for k, v in ROLES.items()}
GPS = {0: "no_fix", 1: "fix", 2: "fix_3d", 3: None}
GPS_CODE = {v: k for k, v in GPS.items()}
RSSI_KIND = {0: "last", 1: "average", 3: None}
RSSI_KIND_CODE = {v: k for k, v in RSSI_KIND.items()}
CAPS = ("location_v1", "location_d1", "posrep_auto", "devtel_dt1", "text", "ack", "voice", "gnss_receiver")
MV_STEP, MV_UNKNOWN = 10, 0xFFF
PCT_UNKNOWN, SATS_UNKNOWN, RSSI_UNKNOWN = 127, 31, 255
AGE_STEP, AGE_OLDER, AGE_UNKNOWN = 4, 254, 255
CHARGING = {0: False, 1: True, 3: None}
TX_POWER = {0: "low", 1: "medium", 2: "high", 7: None}
TX_POWER_CODE = {v: k for k, v in TX_POWER.items()}
UPTIME_STEP, UPTIME_LONGER, UPTIME_UNKNOWN = 120, 1022, 1023


class DT1Error(ValueError):
    pass


def addr_tag(callsign: str) -> int:
    return binascii.crc_hqx(encode_callsign(callsign).to_bytes(6, "big"), 0xFFFF)


@dataclass(frozen=True)
class DT1:
    role: Optional[str] = None
    battery_mv: Optional[int] = None
    battery_pct: Optional[int] = None
    charging: Optional[bool] = None
    gps: Optional[str] = None
    satellites: Optional[int] = None
    rssi_dbm: Optional[int] = None
    rssi_kind: Optional[str] = None
    rssi_age_s: Optional[int] = None          # lower bound when rssi_age_older
    rssi_age_older: bool = False
    rssi_tag: int = 0
    caps: frozenset = field(default_factory=frozenset)
    tx_power: Optional[str] = None
    uptime_s: Optional[int] = None            # lower bound when uptime_longer
    uptime_longer: bool = False

    def rssi_from(self, callsign: str) -> bool:
        """True when the RSSI is (very probably) a measurement of ``callsign``'s signal."""
        return self.rssi_kind is not None and self.rssi_tag == addr_tag(callsign)


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise DT1Error(msg)


def encode(t: DT1) -> bytes:
    v = dict(version=VERSION, reserved=0)
    _check(t.role in ROLE_CODE, "role")
    v["role"] = ROLE_CODE[t.role]
    if t.battery_mv is None:
        v["bat_mv"] = MV_UNKNOWN
    else:
        q = round(t.battery_mv / MV_STEP)
        _check(0 <= q < MV_UNKNOWN, "battery mV out of range")
        v["bat_mv"] = q
    _check(t.battery_pct is None or 0 <= t.battery_pct <= 100, "battery % 0-100")
    v["bat_pct"] = PCT_UNKNOWN if t.battery_pct is None else t.battery_pct
    v["charging"] = {False: 0, True: 1, None: 3}[t.charging]
    _check(t.gps in GPS_CODE, "gps")
    v["gps"] = GPS_CODE[t.gps]
    _check(t.satellites is None or 0 <= t.satellites <= 30, "satellites 0-30")
    v["sats"] = SATS_UNKNOWN if t.satellites is None else t.satellites
    _check(t.rssi_kind in RSSI_KIND_CODE, "rssi kind")
    v["rssi_kind"] = RSSI_KIND_CODE[t.rssi_kind]
    if t.rssi_kind is None:
        _check(t.rssi_dbm is None and t.rssi_age_s is None and t.rssi_tag == 0, "rssi fields without a measurement")
        v["rssi"], v["rssi_age"], v["rssi_tag"] = RSSI_UNKNOWN, AGE_UNKNOWN, 0
    else:
        _check(t.rssi_dbm is not None and -254 <= t.rssi_dbm <= 0, "rssi -254..0 dBm")
        _check(0 < t.rssi_tag <= 0xFFFF, "a measurement needs the measured station's tag")
        v["rssi"], v["rssi_tag"] = -t.rssi_dbm, t.rssi_tag
        if t.rssi_age_s is None:
            v["rssi_age"] = AGE_UNKNOWN
        else:
            _check(t.rssi_age_s >= 0, "rssi age >= 0")
            v["rssi_age"] = min(int(t.rssi_age_s) // AGE_STEP, AGE_OLDER)
    bad = set(t.caps) - set(CAPS)
    _check(not bad, f"unknown capability {sorted(bad)}")
    v["caps"] = sum(1 << CAPS.index(c) for c in t.caps)
    _check(t.tx_power in TX_POWER_CODE, "tx power")
    v["tx_power"] = TX_POWER_CODE[t.tx_power]
    if t.uptime_s is None:
        v["uptime"] = UPTIME_UNKNOWN
    else:
        _check(t.uptime_s >= 0, "uptime >= 0")
        v["uptime"] = min(int(t.uptime_s) // UPTIME_STEP, UPTIME_LONGER)
    n = 0
    for name, w in FIELDS:
        n = (n << w) | v[name]
    return n.to_bytes(LEN, "big")


def decode(body: bytes) -> DT1:
    _check(isinstance(body, (bytes, bytearray)) and len(body) == LEN, f"DT1 body is {LEN} bytes")
    n, v, shift = int.from_bytes(bytes(body), "big"), {}, LEN * 8
    for name, w in FIELDS:
        shift -= w
        v[name] = (n >> shift) & ((1 << w) - 1)
    _check(v["version"] == VERSION, f"unknown version {v['version']}")
    _check(v["bat_pct"] <= 100 or v["bat_pct"] == PCT_UNKNOWN, "battery % code 101-126")
    _check(v["charging"] in CHARGING, "charging code 2")
    _check(v["rssi_kind"] in RSSI_KIND, "rssi kind code 2")
    _check(v["tx_power"] in TX_POWER, "tx power code 3-6")
    if RSSI_KIND[v["rssi_kind"]] is None:
        _check(v["rssi"] == RSSI_UNKNOWN and v["rssi_age"] == AGE_UNKNOWN and v["rssi_tag"] == 0,
               "rssi fields without a measurement")
    else:
        _check(v["rssi"] != RSSI_UNKNOWN and v["rssi_tag"] != 0, "measurement without value or tag")
    age = v["rssi_age"]
    return DT1(role=ROLES[v["role"]],
               battery_mv=None if v["bat_mv"] == MV_UNKNOWN else v["bat_mv"] * MV_STEP,
               battery_pct=None if v["bat_pct"] == PCT_UNKNOWN else v["bat_pct"],
               charging=CHARGING[v["charging"]], gps=GPS[v["gps"]],
               satellites=None if v["sats"] == SATS_UNKNOWN else v["sats"],
               rssi_dbm=None if v["rssi"] == RSSI_UNKNOWN else -v["rssi"],
               rssi_kind=RSSI_KIND[v["rssi_kind"]],
               rssi_age_s=None if age == AGE_UNKNOWN else age * AGE_STEP, rssi_age_older=age == AGE_OLDER,
               rssi_tag=v["rssi_tag"],
               caps=frozenset(c for i, c in enumerate(CAPS) if v["caps"] >> i & 1),
               tx_power=TX_POWER[v["tx_power"]],
               uptime_s=None if v["uptime"] == UPTIME_UNKNOWN else v["uptime"] * UPTIME_STEP,
               uptime_longer=v["uptime"] == UPTIME_LONGER)


def from_firmware_battery(mv: int, pct: int) -> dict:
    """What today's firmware battery data supports (m17l_rf_glue.c g_battery): mV when non-zero, % when 1-100
    (0 means not known), charging never measured."""
    return dict(battery_mv=mv or None, battery_pct=pct if 1 <= pct <= 100 else None, charging=None)
