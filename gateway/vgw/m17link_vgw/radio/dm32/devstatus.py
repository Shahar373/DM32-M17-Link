# SPDX-License-Identifier: MIT
"""GET_DEVICE status record, version 1 (docs/protocol/GATEWAY_SESSION_V1.md section 3), read side.

A Gateway-owned parser of the documented byte layout, so the Gateway does not depend on the SDK change (PR #51) being merged.
The golden vectors of the contract are checked in ``tests/unit/test_dm32_devstatus.py`` (and, when the SDK has
``m17link.gwsession``, against its parser as well). Rules the contract fixes and this module keeps:

* a field counts only with its valid bit; without it the value is ``None`` (UNKNOWN), never the zero in the bytes;
* version byte other than 1: the whole record is refused (``parse`` returns ``None`` and ``why`` says so);
* three known lengths (PR #51/#53): 69 (core), 74 (+ ownership block), 93 (+ message identity block); a shorter record leaves the
  later blocks UNKNOWN, a length between two blocks is a truncated block and that block stays UNKNOWN (never half-read), a
  longer record (a future extension) is read at the offsets known here and the extra bytes are ignored and noted;
* a record shorter than the 69-byte core is incomplete and refused;
* the identity block is EVIDENCE ONLY: "queued" means handed to the radio's TX pipeline, never aired and never delivered; only a
  receipt (rxack_*) for that message id says anything about delivery, and only for the id it names;
* an unknown enum value is UNKNOWN, never mapped to the nearest known one;
* ``auth == armed`` is information, never authorization for the Gateway (the Gateway's own TX gate decides).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

OP_GET_DEVICE = 0x0A
CAP_DEVICE_STATUS = 1 << 13
REC_CORE, REC_OWNER, REC_LEN = 69, 74, 93
V_SESSION, V_CHANNEL, V_LAST_RX, V_COUNTERS, V_INHIBIT, V_HOSTROLE, V_OWNER, V_HOSTTX, V_RXACK = 1, 2, 4, 8, 16, 32, 64, 128, 256
KNOWN_VALID = 0x1FF
PKT_RESULT = {8: "queued in the radio's TX pipeline (not aired, not delivered)", 6: "refused by the radio",
              1: "sent", 3: "taken back before its end", 7: "ended by the radio on air"}      # 1, 3 and 7: later firmware (contract revisions 3 and 4)
PKT_REFUSAL = {0: None}
RX_RESULT = {0: "ok", 1: "duplicate", 2: "rejected"}
B40 = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/."


def b40(v: int) -> str | None:
    """M17 base-40 callsign; None for the broadcast / reserved range and for 0 (never a made-up name)."""
    if v <= 0 or v > 262143999999:
        return None
    out = ""
    while v:
        out += B40[v % 40]
        v //= 40
    return out.strip() or None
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
    host_pkt: tuple = (0, 0, 0, 0, 0)            # packet_id, result, refusal, vd_type, vd_id
    rxack: tuple = (0xFF, 0, 0, 0xFFFFFFFF)       # result, acked id, src, age_ms
    extra_bytes: int = 0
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
            "unknown_valid_bits": self.valid & ~KNOWN_VALID,
            "last_host_packet": self._hostpkt(), "last_receipt": self._receipt(), "extra_bytes_ignored": self.extra_bytes,
        }

    def _hostpkt(self) -> dict | None:
        if not self.known(V_HOSTTX):
            return None
        pid, res, ref, vt, vid = self.host_pkt
        return {"packet_id": pid, "result_code": res, "result": PKT_RESULT.get(res), "refusal_code": ref if res == 6 else None,
                "vd_type": vt or None, "vd_id": vid if vt else None,
                "queued": res == 8, "aired": True if res == 1 else None, "delivered": None,       # never "delivered"
                "note": "evidence of what the radio was handed, not of transmission or delivery"}

    def _receipt(self) -> dict | None:
        if not self.known(V_RXACK):
            return None
        res, aid, src, age = self.rxack
        if res == 0xFF:
            return {"heard": False}
        return {"heard": True, "result_code": res, "result": RX_RESULT.get(res), "acked_id": aid, "src_code": src, "src": b40(src),
                "age_ms": None if age == 0xFFFFFFFF else age}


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
        if len(b) >= REC_OWNER:
            own = struct.unpack(">BBBH", b[69:74])
        else:
            valid &= ~V_OWNER
            notes.append(("truncated ownership block" if len(b) > REC_CORE else "older radio: ownership block not reported")
                         + " (UNKNOWN)")
        ident = (0, 0, 0, 0, 0)
        ack = (0xFF, 0, 0, 0xFFFFFFFF)
        if len(b) >= REC_LEN:
            ident = struct.unpack(">BBBBH", b[74:80])
            ack = (b[80], struct.unpack(">H", b[81:83])[0], int.from_bytes(b[83:89], "big"), struct.unpack(">I", b[89:93])[0])
        else:
            valid &= ~(V_HOSTTX | V_RXACK)
            if len(b) > REC_OWNER:
                notes.append("truncated identity block (UNKNOWN)")
            elif len(b) >= REC_OWNER:
                notes.append("older radio: message identity block not reported (UNKNOWN)")
        if len(b) > REC_LEN:
            notes.append(f"{len(b) - REC_LEN} byte(s) of a newer extension ignored")
    except struct.error as e:
        return None, f"malformed record: {e}"
    return Device(len(b), valid, role, auth, flags, host_role, caps, src, age, dict(zip(_COUNTERS + _ERRORS, nums)), sw, rd, *own,
                  host_pkt=ident, rxack=ack, extra_bytes=max(0, len(b) - REC_LEN), notes=notes), ""


def pack(*, valid: int = 0x7F, role: int = 0, auth: int = 0, flags: int = 0, host_role: int = 0, caps: int = 0, last_rx_src: int = 0,
         last_rx_age_ms: int = 0xFFFFFFFF, counters: dict | None = None, role_switches: int = 0, rights_dropped: int = 0,
         ack_owner: int = 0, link: int = 1, link_why: int = 0, host_role_lost: int = 0, short: bool = False,
         host_pkt: tuple | None = None, rxack: tuple | None = None, length: int | None = None) -> bytes:
    """Builds a record (used by the SIMULATION fixture and the tests; the radio is the only real writer)."""
    c = counters or {}
    nums = [c.get(k, 0) for k in _COUNTERS + _ERRORS]
    core = (struct.pack(">BHBBBBI", 1, valid, role, auth, flags, host_role, caps) + last_rx_src.to_bytes(6, "big")
            + struct.pack(">I", last_rx_age_ms) + struct.pack(">11I", *nums)
            + struct.pack(">HH", min(role_switches, 0xFFFF), min(rights_dropped, 0xFFFF)))
    own = core + struct.pack(">BBBH", ack_owner, link, link_why, min(host_role_lost, 0xFFFF))
    if host_pkt is None and rxack is None and length is None:
        return core if short else own                  # the 74-byte record of PR #51 (what the Phase-10 fixtures write)
    ra = rxack or (0xFF, 0, 0, 0xFFFFFFFF)
    full = own + struct.pack(">BBBBH", *(host_pkt or (0, 0, 0, 0, 0))) + struct.pack(">BH", ra[0], ra[1]) \
        + ra[2].to_bytes(6, "big") + struct.pack(">I", ra[3])
    return full if length is None else (full + b"\x00" * (length - len(full)) if length > len(full) else full[:length])
