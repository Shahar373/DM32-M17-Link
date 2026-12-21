# SPDX-License-Identifier: MIT
"""RC2.3 receive-side parser: Legacy Location v1, Directed Location D1 and Directed Device Telemetry DT1.

Pure functions, no I/O, no transmission. ``parse(raw)`` validates one complete VD envelope (magic, flags, type,
length, CRC, body length, version) and returns an :class:`Rc23Packet` or raises :class:`Rc23Reject` with a stable
``reason`` code. Packets that are not one of the three RC2.3 reports raise ``Rc23Reject("not_rc23")`` so a caller
can hand them to its existing VD path unchanged.

Destination rules (D1/DT1 directed-only, broadcast v1) need the LSF and are applied by the receiver
(``gateway/vgw/m17link_vgw/rc23.py``), not here. Contract: docs/rc2-3/PHASE_C2.md, "Firmware-to-Gateway contract".
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Optional, Union

from .. import vdata
from . import devtel, locv2d

V1, D1, DT1 = "v1", "d1", "dt1"
V1_LEN = 11
REASONS = ("not_vd", "short", "length", "flags", "crc", "not_rc23", "body_length", "version", "field_invalid")


class Rc23Reject(ValueError):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class V1Location:
    lat: float
    lon: float
    alt_m: Optional[int]


@dataclass(frozen=True)
class Rc23Packet:
    kind: str                       # v1 | d1 | dt1
    vd_type: int
    vd_id: int
    flags: int
    body: bytes
    report: Union[V1Location, locv2d.D1, devtel.DT1]


def kind_of(raw: bytes) -> Optional[str]:
    """Cheap pre-check used by receive hooks: the RC2.3 kind the header announces, or None. No validation."""
    if len(raw) < 6 or raw[0] != vdata.MAGIC or raw[2] & vdata.F_DST:
        return None
    if raw[1] == vdata.LOCATION:
        return D1 if raw[5] == locv2d.LEN else V1 if raw[5] == V1_LEN else None
    if raw[1] == devtel.VD_TYPE_PROPOSED:
        return DT1
    return None


def parse(raw: bytes) -> Rc23Packet:
    raw = bytes(raw)
    if not raw or raw[0] != vdata.MAGIC:
        raise Rc23Reject("not_vd")
    if len(raw) < 6:
        raise Rc23Reject("short")
    t, flags = raw[1], raw[2]
    if t not in (vdata.LOCATION, devtel.VD_TYPE_PROPOSED):
        raise Rc23Reject("not_rc23", f"type {t}")
    if flags & vdata.F_DST:
        # RC2.3 never sets F_DST: the destination is the LSF destination (PHASE_C2 contract point 2).
        raise Rc23Reject("flags", f"0x{flags:02x}")
    n = raw[5]
    total = 6 + n + 2
    if len(raw) < total:
        raise Rc23Reject("short")
    if len(raw) != total:
        raise Rc23Reject("length", f"{len(raw)} != {total}")
    if struct.unpack(">H", raw[-2:])[0] != vdata.crc16(raw[:-2]):
        raise Rc23Reject("crc")
    vd_id = struct.unpack(">H", raw[3:5])[0]
    body = raw[6:6 + n]
    if t == vdata.LOCATION and n == V1_LEN:
        if flags & ~vdata.F_KNOWN:
            raise Rc23Reject("flags", f"0x{flags:02x}")
        if not vdata.body_ok(t, body):
            raise Rc23Reject("field_invalid", "v1 coordinates")
        lat, lon, alt, have_alt = struct.unpack(">iihB", body)
        return Rc23Packet(V1, t, vd_id, flags, body, V1Location(lat / 1e7, lon / 1e7, alt if have_alt & 1 else None))
    if flags:
        # D1/DT1: flags are always 0 (no ACK request, no destination field). Never ACKed.
        raise Rc23Reject("flags", f"0x{flags:02x}")
    if t == vdata.LOCATION:
        if n != locv2d.LEN:
            raise Rc23Reject("body_length", f"location {n}")
        try:
            return Rc23Packet(D1, t, vd_id, flags, body, locv2d.decode(body))
        except locv2d.D1Error as e:
            raise Rc23Reject("version" if "version" in str(e) else "field_invalid", str(e)) from None
    if n != devtel.LEN:
        raise Rc23Reject("body_length", f"dt1 {n}")
    try:
        return Rc23Packet(DT1, t, vd_id, flags, body, devtel.decode(body))
    except devtel.DT1Error as e:
        raise Rc23Reject("version" if "version" in str(e) else "field_invalid", str(e)) from None
