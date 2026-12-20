# SPDX-License-Identifier: MIT
"""Gateway session v1: the device status record (docs/protocol/GATEWAY_SESSION_V1.md 3) and a host-side model of it.

READ ONLY. GET_DEVICE changes nothing in the radio: it never sets a role, arms TX or opens a stream. A value counts only
with its VALID_* bit; without it the value is UNKNOWN (None here), never a default.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

REC_VERSION = 1
REC_CORE = 69        # the first record; everything above it is additive within version 1
REC_OWNER = 74       # core + the ownership block
REC_LEN = 93         # what this firmware writes: + the message identity block
AGE_UNKNOWN = 0xFFFFFFFF

# valid bits
V_SESSION, V_CHANNEL, V_LAST_RX, V_COUNTERS, V_INHIBIT, V_HOSTROLE = 1, 2, 4, 8, 16, 32
V_HOSTTX, V_RXACK = 128, 256   # host_pkt_* (the latest packet the host sent) / rxack_* (the latest receipt addressed to this station)
V_OWNER = 64   # ack_owner, link, link_why, host_role_lost (a record of 74 bytes or more, and a build with gateway metadata)
# device roles (what the operator selected on the radio)
ROLE_HANDHELD, ROLE_GATEWAY, ROLE_PC = 0, 1, 2
ROLE_NAMES = {ROLE_HANDHELD: "HANDHELD", ROLE_GATEWAY: "GATEWAY", ROLE_PC: "PC / TERMINAL"}
# authorization of host TX now
AUTH_NONE, AUTH_ASKED, AUTH_ARMED, AUTH_INHIBITED, AUTH_NO_SESSION = range(5)
OWNER_RADIO, OWNER_HOST = 0, 1
LINK_DISCONNECTED, LINK_CONNECTED, LINK_DEGRADED, LINK_HELD = range(4)
LINKWHY_MISMATCH, LINKWHY_INHIBIT, LINKWHY_NO_CHANNEL = 1, 2, 4
AUTH_NAMES = ["none", "asked", "armed", "inhibited", "no session"]
F_SESSION, F_HELD, F_BUSY, F_RX, F_INHIBIT = 1, 2, 4, 8, 16

_COUNTERS = ("rx_lsf", "rx_packets", "rx_stream_frames", "tx_packets", "tx_streams")
_ERRORS = ("err_ring_drops", "err_untrusted", "err_tx_rejected", "err_tx_refused", "err_stream_aborts", "err_protocol")


@dataclass
class DeviceStatus:
    valid: int
    role: int
    auth: int
    session: bool
    held: bool
    channel_busy: bool
    rx_active: bool
    tx_inhibit: bool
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
    host_pkt_id: int = 0
    host_pkt_result: int = 0
    host_pkt_refusal: int = 0
    host_pkt_vd_type: int = 0
    host_pkt_vd_id: int = 0
    rxack_result: int = 0xFF
    rxack_id: int = 0
    rxack_src: int = 0
    rxack_age_ms: int = AGE_UNKNOWN

    def known(self, bit: int) -> bool:
        return bool(self.valid & bit)

    # the accessors a host uses: None means UNKNOWN
    @property
    def role_name(self) -> str:
        return ROLE_NAMES.get(self.role, "UNKNOWN")

    @property
    def channel(self) -> str | None:
        if not self.known(V_CHANNEL):
            return None
        return "receiving" if self.rx_active else "busy" if self.channel_busy else "clear"

    @property
    def declared_host_role(self) -> int | None:
        return self.host_role if self.known(V_HOSTROLE) else None

    @property
    def last_heard(self) -> tuple[int, int] | None:
        return (self.last_rx_src, self.last_rx_age_ms) if self.known(V_LAST_RX) else None

    @property
    def receipt_owner(self) -> str | None:
        """Who acknowledges addressed messages now: 'host' (the gateway host, this session) or 'radio'. None: unknown."""
        if not self.known(V_OWNER):
            return None
        return "host" if self.ack_owner == OWNER_HOST else "radio"

    @property
    def link_name(self) -> str | None:
        if not self.known(V_OWNER):
            return None
        return ["disconnected", "connected", "degraded", "held"][self.link] if self.link < 4 else None

    @property
    def last_host_packet(self) -> dict | None:
        """The latest packet the host sent through the radio. result: the TNC's PACKET_* outcome (handed to the TX pipeline is
        not the same as aired). vd_type 0: it was not an M17Link VD message. None: unknown (an older radio)."""
        if not self.known(V_HOSTTX):
            return None
        return {"packet_id": self.host_pkt_id, "result": self.host_pkt_result, "refusal": self.host_pkt_refusal,
                "vd_type": self.host_pkt_vd_type, "vd_id": self.host_pkt_vd_id}

    @property
    def last_receipt(self) -> dict | None:
        """The latest receipt (VD ack) addressed to this station, seen on air: which message, with what result, from whom."""
        if not self.known(V_RXACK):
            return None
        return {"acked_id": self.rxack_id, "result": self.rxack_result, "src": self.rxack_src, "age_ms": self.rxack_age_ms}

    @property
    def tx_authorized(self) -> bool:
        """True only for ARMED. Everything else, including an unknown field, is not authorization."""
        return self.auth == AUTH_ARMED


def pack_record(valid: int, role: int, auth: int, flags: int, host_role: int, caps: int, last_rx_src: int,
                last_rx_age_ms: int, counters: dict, role_switches: int, rights_dropped: int,
                ack_owner: int = 0, link: int = 0, link_why: int = 0, host_role_lost: int = 0,
                host_pkt: tuple = (0, 0, 0, 0, 0), rxack: tuple = (0xFF, 0, 0, AGE_UNKNOWN)) -> bytes:
    nums = [counters.get(k, 0) for k in _COUNTERS + _ERRORS]
    return (struct.pack(">BHBBBBI", REC_VERSION, valid, role, auth, flags, host_role, caps)
            + last_rx_src.to_bytes(6, "big") + struct.pack(">I", last_rx_age_ms)
            + struct.pack(">11I", *nums) + struct.pack(">HH", min(role_switches, 0xFFFF), min(rights_dropped, 0xFFFF))
            + struct.pack(">BBBH", ack_owner, link, link_why, min(host_role_lost, 0xFFFF))
            + struct.pack(">BBBBH", *host_pkt) + struct.pack(">BH", rxack[0], rxack[1]) + rxack[2].to_bytes(6, "big")
            + struct.pack(">I", rxack[3]))


def parse_record(b: bytes) -> DeviceStatus | None:
    """None: a version this parser does not know, or a short record. A longer v1 record is read as v1 (additive)."""
    if len(b) < REC_CORE or b[0] != REC_VERSION:
        return None
    _, valid, role, auth, flags, host_role, caps = struct.unpack(">BHBBBBI", b[:11])
    src = int.from_bytes(b[11:17], "big")
    age = struct.unpack(">I", b[17:21])[0]
    nums = struct.unpack(">11I", b[21:65])
    sw, rd = struct.unpack(">HH", b[65:69])
    own = (0, 0, 0, 0)
    if len(b) >= REC_OWNER:
        o, lk, why, lost = struct.unpack(">BBBH", b[69:74])
        own = (o, lk, why, lost)
    else:
        valid &= ~V_OWNER                       # an older radio: UNKNOWN, never a default shown as a value
    ident = (0, 0, 0, 0, 0, 0xFF, 0, 0, AGE_UNKNOWN)
    if len(b) >= REC_LEN:
        ident = struct.unpack(">BBBBH", b[74:80]) + (b[80], struct.unpack(">H", b[81:83])[0],
                                                     int.from_bytes(b[83:89], "big"), struct.unpack(">I", b[89:93])[0])
    else:
        valid &= ~(V_HOSTTX | V_RXACK)
    return DeviceStatus(valid, role, auth, bool(flags & F_SESSION), bool(flags & F_HELD), bool(flags & F_BUSY),
                        bool(flags & F_RX), bool(flags & F_INHIBIT), host_role, caps, src, age,
                        dict(zip(_COUNTERS + _ERRORS, nums)), sw, rd, *own, *ident)
