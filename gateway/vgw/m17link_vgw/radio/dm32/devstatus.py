# SPDX-License-Identifier: MIT
"""GET_DEVICE status record, version 1 (docs/protocol/GATEWAY_SESSION_V1.md section 3), read side.

A Gateway-owned parser of the documented byte layout, so the Gateway does not depend on the SDK change (PR #51) being merged.
The golden vectors of the contract are checked in ``tests/unit/test_dm32_devstatus.py`` (and, when the SDK has
``m17link.gwsession``, against its parser as well). Rules the contract fixes and this module keeps:

* a field counts only with its valid bit; without it the value is ``None`` (UNKNOWN), never the zero in the bytes;
* version byte other than 1: the whole record is refused (``parse`` returns ``None`` and ``why`` says so);
* a record shorter than the 69-byte core is incomplete and refused; a 69-byte record (older radio) leaves the ownership block UNKNOWN;
* an unknown enum value is UNKNOWN, never mapped to the nearest known one;
* ``auth == armed`` is information, never authorization for the Gateway (the Gateway's own TX gate decides).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

OP_GET_DEVICE = 0x0A
CAP_DEVICE_STATUS = 1 << 13
REC_CORE, REC_LEN = 69, 74
V_SESSION, V_CHANNEL, V_LAST_RX, V_COUNTERS, V_INHIBIT, V_HOSTROLE, V_OWNER = 1, 2, 4, 8, 16, 32, 64
ROLES = {0: "HANDHELD", 1: "GATEWAY", 2: "PC / TERMINAL"}
AUTHS = {0: "none", 1: "asked", 2: "armed", 3: "inhibited", 4: "no session"}
LINKS = {0: "disconnected", 1: "connected", 2: "degraded", 3: "held"}
LINK_WHY = {1: "role and host declaration disagree", 2: "TX inhibit", 4: "gateway role without a channel report"}
_COUNTERS = ("rx_lsf", "rx_packets", "rx_stream_frames", "tx_packets", "tx_streams")
_ERRORS = ("err_ring_drops", "err_untrusted", "err_tx_rejected", "err_tx_refused", "err_stream_aborts", "err_protocol")


@dataclass
class Device:
    length: int
    valid: int
    role: int
    auth: int
    flags: int
    host_role: int
    caps: int
    last_rx_src: int
    last_rx_age_ms: int
    counters: dict
    role_switches: int
    rights_dropped: int
    ack_owner: int = 0
    link: int = 0
    link_why: int = 0
    host_role_lost: int = 0
    notes: list[str] = field(default_factory=list)

    def known(self, bit: int) -> bool:
        return bool(self.valid & bit)

    def to_view(self) -> dict:
        """What the management page and API show: every unknown field is ``None`` (never a default)."""
        k = self.known
        owner = k(V_OWNER)
        return {
            "record_bytes": self.length,
            "role": ROLES.get(self.role),                       # the operator's choice on the radio; an unknown value stays None
            "role_code": self.role if self.role in ROLES else None,
            "authorization": AUTHS.get(self.auth),
            "session": bool(self.flags & 1) if k(V_SESSION) else None,
            "held": bool(self.flags & 2) if k(V_SESSION) else None,
            "channel": (("receiving" if self.flags & 8 else "busy" if self.flags & 4 else "clear") if k(V_CHANNEL) else None),
            "tx_inhibit": bool(self.flags & 16) if k(V_INHIBIT) else None,
            "host_role_declared": (self.host_role if self.host_role in (0, 1) else None) if k(V_HOSTROLE) else None,
            "last_rx": ({"src": self.last_rx_src, "age_ms": None if self.last_rx_age_ms == 0xFFFFFFFF else self.last_rx_age_ms}
                        if k(V_LAST_RX) else None),
            "counters": dict(self.counters) if k(V_COUNTERS) else None,
            "role_switches": self.role_switches, "rights_dropped": self.rights_dropped,
            "ack_owner": (("host" if self.ack_owner == 1 else "radio" if self.ack_owner == 0 else None) if owner else None),
            "link": LINKS.get(self.link) if owner else None,
            "link_why": ([v for b, v in LINK_WHY.items() if self.link_why & b] if owner else None),
            "host_role_lost": self.host_role_lost if owner else None,
            "capabilities": self.caps, "notes": list(self.notes),
        }


def parse(b: bytes) -> tuple[Device | None, str]:
    """``(record, "")`` or ``(None, why)``. Never raises."""
    if len(b) < REC_CORE:
        return None, f"incomplete record: {len(b)} bytes (the core is {REC_CORE})"
    if b[0] != 1:
        return None, f"unknown record version {b[0]} (only 1 is understood)"
    try:
        _, valid, role, auth, flags, host_role, caps = struct.unpack(">BHBBBBI", b[:11])
        src = int.from_bytes(b[11:17], "big")
        age = struct.unpack(">I", b[17:21])[0]
        nums = struct.unpack(">11I", b[21:65])
        sw, rd = struct.unpack(">HH", b[65:69])
        own = (0, 0, 0, 0)
        notes: list[str] = []
        if len(b) >= REC_LEN:
            own = struct.unpack(">BBBH", b[69:74])
        else:
            valid &= ~V_OWNER
            notes.append("older radio: ownership block not reported (UNKNOWN)")
    except struct.error as e:
        return None, f"malformed record: {e}"
    return Device(len(b), valid, role, auth, flags, host_role, caps, src, age, dict(zip(_COUNTERS + _ERRORS, nums)), sw, rd, *own,
                  notes=notes), ""


def pack(*, valid: int = 0x7F, role: int = 0, auth: int = 0, flags: int = 0, host_role: int = 0, caps: int = 0, last_rx_src: int = 0,
         last_rx_age_ms: int = 0xFFFFFFFF, counters: dict | None = None, role_switches: int = 0, rights_dropped: int = 0,
         ack_owner: int = 0, link: int = 1, link_why: int = 0, host_role_lost: int = 0, short: bool = False) -> bytes:
    """Builds a record (used by the SIMULATION fixture and the tests; the radio is the only real writer)."""
    c = counters or {}
    nums = [c.get(k, 0) for k in _COUNTERS + _ERRORS]
    core = (struct.pack(">BHBBBBI", 1, valid, role, auth, flags, host_role, caps) + last_rx_src.to_bytes(6, "big")
            + struct.pack(">I", last_rx_age_ms) + struct.pack(">11I", *nums)
            + struct.pack(">HH", min(role_switches, 0xFFFF), min(rights_dropped, 0xFFFF)))
    return core if short else core + struct.pack(">BBBH", ack_owner, link, link_why, min(host_role_lost, 0xFFFF))
