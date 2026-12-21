#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""RC2.3 Phase C2: check, byte for byte, the reports the firmware's transmit stage built (SIMULATION).

Input: the JSON lines of ``test_m17l_rtx --endurance FILE HOURS`` (tests/unit/test_m17l_rtx.c). Every line is one report
the simulated radio put "on air", with the inputs the firmware built it from. This script rebuilds every report from
those inputs with the Python reference implementation of PR #66 (``m17link.vdata``, ``m17link.telemetry.locv2d``,
``m17link.telemetry.devtel``; give the PR #66 checkout's ``host/sdk/python`` as --ref) and compares the bytes. The
mapping from the radio's values to the fields (``to_d1`` / ``to_dt1``) is the contract of docs/rc2-2/RC23_FIRMWARE_HANDOFF.md,
written again here from that document, not from the C source.

It also checks the stream: no destination flag in any report, v1 only to broadcast, at most 120 positions and 12 DT1
in any rolling hour, no repeated message id, and that the envelope decodes. Exit 0 when everything matches.

    python tools/rc23/verify_c2_packets.py --ref <PR #66>/host/sdk/python packets.jsonl [--golden OUT.json]
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from collections import deque

BROADCAST = 0xFFFFFFFFFFFF
U16_NONE = 0xFFFF
ALT_NONE = -(1 << 31)
RSSI_NONE = -(1 << 15)
LOCATION = 2
DT1_TYPE = 9
# the capabilities the firmware of profile m17link-rc23-c2 announces (handoff section 5): what it can do, no guess
CAPS_ALWAYS = ("location_v1", "location_d1", "posrep_auto", "devtel_dt1", "text", "ack", "voice")


def envelope(vdata, t: int, wire_id: int, body: bytes) -> bytes:
    out = bytearray([vdata.MAGIC, t, 0]) + struct.pack(">H", wire_id) + bytes([len(body)]) + body
    return bytes(out + struct.pack(">H", vdata.crc16(bytes(out))))


def to_d1(locv2d, i: dict) -> bytes | None:
    """D1 from the radio's own receiver only; a fix outside the field is not sent (None), never clamped."""
    if not (i["have"] and i["receiver"]):
        return None              # the stage sends nothing without a fix of its own receiver
    lat, lon = i["lat_e7"] / 1e7, i["lon_e7"] / 1e7
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    age = (i["now_ms"] - i["fix_ms"]) & 0xFFFFFFFF
    alt = i["alt_m"]
    alt = alt if alt != ALT_NONE and -500 <= alt <= -500 + 2 * 4094 else None
    kmh = i["speed_kmh"]
    cmps = None if kmh == U16_NONE else (kmh * 250 + 4) // 9
    cmps = cmps if cmps is not None and cmps <= 12724 else None
    course = i["course_deg"] if i["course_deg"] < 360 else None
    return locv2d.encode(fix=locv2d.FIX_3D if i["gsa"] == 3 else locv2d.FIX_GNSS, lat=lat, lon=lon,
                         age_s=None if age >= 0x80000000 else age / 1000.0, alt_m=alt,
                         speed_mps=None if cmps is None else cmps / 100.0, course_deg=course, acc_m=None)


def to_v1(vdata, i: dict, wire_id: int) -> bytes | None:
    if not (i["have"] and i["receiver"]):
        return None
    lat, lon = i["lat_e7"] / 1e7, i["lon_e7"] / 1e7
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return vdata.Message.location(lat, lon, None, id=wire_id).encode()


def to_dt1(devtel, callsign, i: dict) -> bytes:
    own = i["have"] and i["receiver"]
    gps = None if not i["gps_on"] else "no_fix" if not own else "fix_3d" if i["gsa"] == 3 else "fix"
    sats = i["sats"] if i["gps_on"] and 1 <= i["sats"] <= 30 else None
    rssi = dict(rssi_kind=None, rssi_dbm=None, rssi_age_s=None, rssi_tag=0)
    age = (i["now_ms"] - i["heard_ms"]) & 0xFFFFFFFF
    if i["peer"] and i["lq_have"] and i["rssi"] != RSSI_NONE and -254 <= i["rssi"] <= 0 and age < 0x80000000:
        rssi = dict(rssi_kind="last", rssi_dbm=i["rssi"], rssi_age_s=age // 1000,
                    rssi_tag=devtel.addr_tag(callsign(i["peer"])))
    mv = i["bat_mv"] if i["bat_mv"] <= 40940 else 0
    five = ("low", "low", "medium", "high", "high")
    power = five[i["power_idx"]] if i["power_count"] == 5 and i["power_idx"] < 5 else None
    caps = frozenset(CAPS_ALWAYS + (("gnss_receiver",) if i["gps_on"] else ()))
    return devtel.encode(devtel.DT1(role="handheld", battery_mv=mv or None,
                                    battery_pct=i["bat_pct"] if 1 <= i["bat_pct"] <= 100 else None, charging=None,
                                    gps=gps, satellites=sats, caps=caps, tx_power=power, uptime_s=i["uptime_s"],
                                    **rssi))


def reading(vdata, locv2d, devtel, kind: str, raw: bytes) -> dict:
    """What the reference decoder reads in a packet (for the Gateway integration's expected values)."""
    body = raw[6:-2]
    if kind == "v1":
        lat, lon, alt = vdata.decode(raw).as_location()
        return {"lat": lat, "lon": lon, "alt_m": alt}
    d = locv2d.decode(body) if kind == "d1" else devtel.decode(body)
    out = {k: (sorted(v) if isinstance(v, frozenset) else v) for k, v in vars(d).items()}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ref", required=True, help="PR #66 host/sdk/python")
    ap.add_argument("jsonl")
    ap.add_argument("--golden", help="write a few verified packets of each kind as JSON")
    a = ap.parse_args()
    sys.path.insert(0, a.ref)
    from m17link import vdata                       # noqa: E402  (the reference, by path)
    from m17link.bearer import decode_callsign      # noqa: E402
    from m17link.telemetry import devtel, locv2d    # noqa: E402

    n = {"d1": 0, "v1": 0, "dt1": 0}
    bad, pos_t, tel_t, ids = [], deque(), deque(), deque(maxlen=64)
    max_pos = max_tel = 0
    golden: dict = {"d1": [], "v1": [], "dt1": []}
    seen: set = set()
    for ln, line in enumerate(open(a.jsonl, encoding="utf-8"), 1):
        r = json.loads(line)
        raw, i, t = bytes.fromhex(r["hex"]), r["in"], r["t_ms"]
        m = None
        if raw[1] == LOCATION and len(raw) > 5 and raw[5] == 11:
            try:
                m = vdata.decode(raw)        # v1: what every legacy radio and the SDK decode
            except vdata.VDError as e:
                bad.append((ln, f"v1 envelope: {e}"))
                continue
        elif len(raw) < 8 or struct.unpack(">H", raw[-2:])[0] != vdata.crc16(raw[:-2]) or raw[5] != len(raw) - 8:
            bad.append((ln, "envelope length or CRC"))
            continue
        wid = struct.unpack(">H", raw[3:5])[0]
        if raw[2] != 0:
            bad.append((ln, "flags set (a destination flag is never sent)"))
        if r["m17_type"] != 0:
            bad.append((ln, "M17 packet type is not 0x00"))
        if wid in ids:
            bad.append((ln, f"id {wid} repeated"))
        ids.append(wid)
        if raw[1] == DT1_TYPE:
            kind, want = "dt1", envelope(vdata, DT1_TYPE, wid, to_dt1(devtel, decode_callsign, i))
            if r["dst"] == BROADCAST:
                bad.append((ln, "DT1 to broadcast"))
        elif raw[5] == 12:
            body = to_d1(locv2d, i)
            kind, want = "d1", None if body is None else envelope(vdata, LOCATION, wid, body)
            if locv2d.legacy_v1_accepts(raw[6:-2]):
                bad.append((ln, "a legacy v1 decoder would take this D1 body"))
            if r["dst"] == BROADCAST or r["fmt_cfg"] != 1:
                bad.append((ln, "D1 to broadcast or not configured"))
        else:
            kind, want = "v1", to_v1(vdata, i, wid)
            if r["dst"] != BROADCAST and r["fmt_cfg"] != 0:
                bad.append((ln, "v1 directed while D1 was configured"))
            if m is not None and len(m.body) != 11:
                bad.append((ln, "v1 body length"))
        n[kind] += 1
        if want != raw:
            bad.append((ln, f"{kind} differs: firmware {raw.hex()} reference {want.hex() if want else None}"))
        else:
            sig = (kind, r["dst"] == BROADCAST, i["have"] and i["receiver"], i["gsa"] == 3, i["course_deg"] < 360,
                   i["gps_on"], i["lq_have"])
            if sig not in seen and len(golden[kind]) < 8:
                seen.add(sig)
                golden[kind].append({"hex": raw.hex(), "lsf_dst": "BROADCAST" if r["dst"] == BROADCAST else
                                     decode_callsign(r["dst"]), "m17_packet_type": r["m17_type"], "vd_id": wid,
                                     "decoded": reading(vdata, locv2d, devtel, kind, raw), "firmware_inputs": i})
        q = tel_t if kind == "dt1" else pos_t
        q.append(t)
        while t - q[0] >= 3_600_000:
            q.popleft()
        if kind == "dt1":
            max_tel = max(max_tel, len(q))
        else:
            max_pos = max(max_pos, len(q))
    if max_pos > 120:
        bad.append((0, f"{max_pos} positions in a rolling hour"))
    if max_tel > 12:
        bad.append((0, f"{max_tel} DT1 in a rolling hour"))
    print(json.dumps({"checked": n, "max_pos_rolling_hour": max_pos, "max_tel_rolling_hour": max_tel,
                      "mismatches": len(bad)}))
    for ln, why in bad[:20]:
        print(f"line {ln}: {why}")
    if a.golden:
        with open(a.golden, "w", encoding="utf-8") as f:
            json.dump(golden, f, indent=1)
            f.write("\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
