# SPDX-License-Identifier: MIT
"""KISS framing and the M17 KISS v0.1 port map, pure Python.

Mirrors host/kiss/src/kiss.c byte for byte (cross-checked in tests).
Reference: "M17 KISS Protocol" v0.1, M17-Project/M17_KISS @ 86e9b5d3.

Port 0  basic packet   host->TNC: application payload only (<= 822 bytes); the
                       TNC prepends the RAW type specifier 0x00, builds the LSF
                       (SRC = TNC id, DST = @ALL) and the CRC. This follows
                       thombles/m17rt, the reference TNC; the v0.1 text is
                       ambiguous here.
Port 1  full packet    30-byte LSF + type specifier + data + 2-byte CRC.
Port 2  stream         30-byte LSF, then 26-byte data frames; a 0-byte frame
                       from the TNC signals loss of signal or TX underrun.
"""
from __future__ import annotations

from dataclasses import dataclass, field

FEND, FESC, TFEND, TFESC = 0xC0, 0xDB, 0xDC, 0xDD
CMD_DATA, CMD_TXDELAY, CMD_P, CMD_SLOTTIME, CMD_TXTAIL, CMD_FULLDUPLEX, CMD_SETHARDWARE = range(7)
PORT_BASIC, PORT_FULL, PORT_STREAM = 0, 1, 2
LSF_LEN = 30
STREAM_FRAME_LEN = 26
STREAM_FRAME_LEN_LEGACY = 24
BASIC_MAX = 822          # payload after the TNC adds the 1-byte RAW specifier: 823
FULL_DATA_MAX = 825      # type specifier + data (<= 823) + CRC
MAX_FRAME = 1024         # type byte + payload, same as KISS_MAX_FRAME in C


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x5935) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def escape(data: bytes) -> bytes:
    return data.replace(bytes([FESC]), bytes([FESC, TFESC])).replace(bytes([FEND]), bytes([FESC, TFEND]))


def encode(port: int, cmd: int, payload: bytes = b"") -> bytes:
    if not (0 <= port <= 15 and 0 <= cmd <= 15):
        raise ValueError("port and command must be 0..15")
    if len(payload) + 1 > MAX_FRAME:
        raise ValueError(f"frame longer than {MAX_FRAME} bytes")
    return bytes([FEND]) + escape(bytes([(port << 4) | cmd]) + bytes(payload)) + bytes([FEND])


@dataclass
class DecoderStats:
    frames: int = 0
    empty: int = 0
    overflow: int = 0
    bad_escape: int = 0
    noise_bytes: int = 0


@dataclass
class Frame:
    port: int
    cmd: int
    payload: bytes

    @property
    def type_byte(self) -> int:
        return (self.port << 4) | self.cmd


class Decoder:
    """Incremental, bounded KISS decoder. Same rules as kiss_decoder_feed()."""

    def __init__(self, max_frame: int = MAX_FRAME):
        self.max_frame = max_frame
        self.stats = DecoderStats()
        self._buf = bytearray()
        self._in = False
        self._esc = False
        self._discard = False

    def feed(self, data: bytes) -> list[Frame]:
        out: list[Frame] = []
        for b in data:
            if b == FEND:
                if self._in:
                    if self._esc:
                        self.stats.bad_escape += 1
                        self._discard = True
                    if self._discard:
                        pass
                    elif not self._buf:
                        self.stats.empty += 1
                    else:
                        self.stats.frames += 1
                        t = self._buf[0]
                        out.append(Frame(t >> 4, t & 0x0F, bytes(self._buf[1:])))
                self._in, self._esc, self._discard = True, False, False
                self._buf.clear()
                continue
            if not self._in:
                self.stats.noise_bytes += 1
                continue
            if self._discard:
                continue
            if self._esc:
                self._esc = False
                if b == TFEND:
                    b = FEND
                elif b == TFESC:
                    b = FESC
                else:
                    self.stats.bad_escape += 1
                    self._discard = True
                    continue
            elif b == FESC:
                self._esc = True
                continue
            if len(self._buf) >= self.max_frame:
                self.stats.overflow += 1
                self._discard = True
                continue
            self._buf.append(b)
        return out


# ---- M17 payloads -----------------------------------------------------------
def lsf_valid(lsf: bytes) -> bool:
    return len(lsf) == LSF_LEN and crc16(lsf) == 0


def lsf_is_stream(lsf: bytes) -> bool:
    return bool(lsf[13] & 1)


def lsf_finalize(lsf28: bytes) -> bytes:
    """Append the CRC to 28 bytes of DST/SRC/TYPE/META."""
    if len(lsf28) != 28:
        raise ValueError("need 28 bytes")
    return bytes(lsf28) + crc16(lsf28).to_bytes(2, "big")


@dataclass
class StreamFrame:
    lich: bytes            # 5 bytes
    lich_cnt: int          # 0..5
    fn: int                # 0..0x7FFF
    eos: bool
    payload: bytes         # 16 bytes
    crc_present: bool = True
    crc_ok: bool = True

    def pack(self) -> bytes:
        if len(self.lich) != 5 or len(self.payload) != 16 or not 0 <= self.lich_cnt <= 5:
            raise ValueError("bad stream frame fields")
        fn = (self.fn & 0x7FFF) | (0x8000 if self.eos else 0)
        body = bytes(self.lich) + bytes([self.lich_cnt << 5]) + fn.to_bytes(2, "big") + bytes(self.payload)
        return body + crc16(body[6:24]).to_bytes(2, "big")

    @classmethod
    def parse(cls, b: bytes) -> "StreamFrame":
        if len(b) not in (STREAM_FRAME_LEN, STREAM_FRAME_LEN_LEGACY):
            raise ValueError(f"stream frame must be 24 or 26 bytes, got {len(b)}")
        cnt = b[5] >> 5
        if cnt > 5 or b[5] & 0x1F:
            raise ValueError("bad LICH counter byte")
        fn = int.from_bytes(b[6:8], "big")
        present = len(b) == STREAM_FRAME_LEN
        ok = present and crc16(b[6:24]) == int.from_bytes(b[24:26], "big")
        return cls(bytes(b[0:5]), cnt, fn & 0x7FFF, bool(fn & 0x8000), bytes(b[8:24]), present, ok)


def lich_chunk(lsf: bytes, cnt: int) -> bytes:
    """Host builds the LICH (M17 KISS v0.1): 40-bit chunk cnt of the LSF."""
    return bytes(lsf[cnt * 5:cnt * 5 + 5])


def stream_frames(lsf: bytes, payloads: list[bytes], start_fn: int = 0) -> list[bytes]:
    """26-byte stream data frames for a sequence of 16-byte payloads; last one has EOS."""
    out = []
    for i, p in enumerate(payloads):
        cnt = i % 6
        out.append(StreamFrame(lich_chunk(lsf, cnt), cnt, (start_fn + i) & 0x7FFF,
                               i == len(payloads) - 1, bytes(p)).pack())
    return out


def full_packet(lsf: bytes, type_and_data: bytes) -> bytes:
    """Port 1 payload: LSF + type specifier + data + CRC (m17rt convention)."""
    if not lsf_valid(lsf):
        raise ValueError("LSF CRC invalid")
    if lsf_is_stream(lsf):
        raise ValueError("LSF is a stream LSF")
    if len(type_and_data) > 823:
        raise ValueError("packet data longer than 823 bytes")
    return bytes(lsf) + bytes(type_and_data) + crc16(type_and_data).to_bytes(2, "big")


# ---- M17Link control extension v1 (SetHardware on port 0) -------------------
CTL_MAGIC = b"M17L"
CTL_VERSION = 1
CTL_RESPONSE = 0x80
OP_PING, OP_GET_INFO, OP_GET_STATUS, OP_TX_DISARM, OP_TX_ARM_REQUEST, OP_SET_POLARITY, OP_ABORT = range(1, 8)
# Quick reply sync (capability QUICK_REPLIES, bit 9; Phase 9.5, docs/protocol/KISS_INTERFACE.md 2.3). Firmware
# without it answers ERR_UNKNOWN_OPCODE. QR_GET -> version, flags, set_seq, set_status, record;
# QR_SET(record) -> status, set_seq. The codec and parser are in quick_replies.py
OP_QR_GET, OP_QR_SET = 0x08, 0x09
# Device status (capability DEVICE_STATUS, bit 13; experimental, docs/protocol/GATEWAY_SESSION_V1.md 3): read only.
# GET_DEVICE -> the record gwsession.parse_record() reads. Firmware without the bit answers ERR_UNKNOWN_OPCODE
OP_GET_DEVICE = 0x0A
OP_ERROR = 0x7F
ERR_NONE, ERR_UNKNOWN_OPCODE, ERR_BAD_LENGTH, ERR_NOT_ALLOWED, ERR_BUSY, ERR_VERSION = range(6)
CAP_RX_STREAM, CAP_RX_PACKET, CAP_TX_STREAM, CAP_TX_PACKET = 1, 2, 4, 8
CAP_BERT, CAP_VOICE_3200, CAP_VOICE_1600 = 16, 32, 64
CAP_SIMULATION = 1 << 15
# TNC status extension (capability STATUS_EXT, bit 8): implemented in the firmware by Session 2 (CR-003..006,
# firmware/host_interface/m17_tnc.c at fef59f1; docs/protocol/KISS_INTERFACE.md section 2.1). GET_INFO appends
# info_ext_version, channel_can, own address; GET_STATUS appends 17 bytes (status_ext_version 2). Bytes 0..11 are the
# layout first proposed by Session 1 (version 1, 12 bytes, still parsed); bytes 12..16 are v2's. Without bit 8 both
# answers are the v1 bytes. A field the radio does not fill is unknown (its `valid` bit clear, or 0xFF/0xFFFFFFFF),
# never a zero: parse_status() returns None for it.
CAP_STATUS_EXT = 1 << 8
CAP_QUICK_REPLIES = 1 << 9
# Gateway metadata (capability GATEWAY_META, bit 10; post-RC1, docs/protocol/KISS_INTERFACE.md 2.4): channel activity
# in GET_STATUS (valid bit 0x20), GET_INFO's optional host-role argument and its gw_ext_version + role echo, and the
# unsolicited RX_META frame, which the radio sends only to a host that declared ROLE_GATEWAY
CAP_GATEWAY_META = 1 << 10
OP_RX_META = 0x40
ROLE_NONE, ROLE_GATEWAY = 0, 1
META_PACKET, META_STREAM_START, META_STREAM_END = 1, 2, 3
META_CRC_OK, META_LOCATION_VD = 0x01, 0x02
META_RSSI_UNKNOWN, META_QUALITY_UNKNOWN = 0x7F, 0xFF
# Session hold (capability SESSION_HOLD, bit 11; post-RC1, KISS_INTERFACE.md 2.5): once the host has gone quiet, the
# radio keeps the session open until the stream it is receiving has ended and reached the host. A host that sees this
# bit never needs to write to the radio during a received call. TX rights still lapse after 30 s of host silence
CAP_SESSION_HOLD = 1 << 11
# Reliable messaging (capability RELIABLE, bit 12; post-RC1, KISS_INTERFACE.md 2.6): the radio repeats only the messages of
# its own messenger. A packet the host sends is aired once and never repeated by the radio
CAP_RELIABLE = 1 << 12
CAP_DEVICE_STATUS = 1 << 13
# Receive event ids (capability RX_EVENT, bit 14; RC2.3 C5, KISS_INTERFACE.md 2.4.1): a host that sends HOST_F_RX_EVENT as
# GET_INFO's second argument gets an event id on every port 1 packet and the same id, with checks, in its RX_META.
# rx_assoc.py pairs the two. ROLE_KEEP as the first argument leaves the declared role as it is
CAP_RX_EVENT = 1 << 14
ROLE_KEEP, HOST_F_RX_EVENT = 0xFF, 0x01
META_EXT_ID, META_EXT_VERSION, META_EXT_LEN, META_AGE_UNKNOWN = 0x04, 1, 12, 0xFFFF
# FP3.1 automatic role and unit identity (docs/fp31/s3/ENABLING.md). FP3 has none of these bits and answers the operations
# with ERR_UNKNOWN_OPCODE: check the bit first. An accepted attach is never a permission to transmit
OP_ROLE_GET, OP_HOST_ATTACH, OP_HOST_DETACH, OP_IDENT, OP_LINK_REPORT = range(0x0B, 0x10)
CAP_IDENT, CAP_ROLE_AUTO, CAP_LINK_REPORT = 1 << 20, 1 << 21, 1 << 22      # LINK_REPORT: reserved, never set
HOSTCAP_RECEIPTS, HOSTCAP_STOP, HOSTCAP_NO_REPLAY, HOSTCAP_HDRAW = 1, 2, 4, 8
HOSTCAP_REQUIRED = HOSTCAP_RECEIPTS | HOSTCAP_STOP | HOSTCAP_NO_REPLAY
ROLEREC_VERSION, ROLEREC_LEN, ATTACH_VERSION, ATTACH_LEN, IDENT_VERSION, IDENT_LEN = 1, 20, 1, 16, 1, 13
# the values of contract C5 (docs/fp31/SHARED_CONTRACTS.md)
ROLE_POLICIES = {0: "auto", 1: "handheld", 2: "gateway", 3: "terminal"}
ROLE_EFFECTIVE = {0: "handheld", 1: "gateway", 2: "terminal"}
ROLE_SOURCES = {0: "default", 1: "radio_key", 2: "manual_setting", 3: "auto"}
ROLE_EVIDENCE = {1: "host_session", 2: "host_role_declared", 4: "host_attached", 8: "callsign_match", 16: "host_capabilities",
                 32: "host_fresh"}
ROLE_WHY = {0: None, 1: "manual_choice", 2: "no_session", 3: "role_not_declared", 4: "not_attached", 5: "callsign_mismatch",
            6: "capabilities_missing", 7: "stale", 8: "local_ptt", 9: "radio_busy"}
ATTACH_RESULTS = {0: "ok", 1: "bad_version", 2: "bad_role", 3: "no_station", 4: "callsign_mismatch", 5: "capabilities_missing",
                  6: "stale_nonce", 7: "role_not_declared", 8: "local_ptt", 0xFF: None}
IDENT_SOURCES = {1: "data_flash_uid"}
RSSI_UNKNOWN, RSSI_RAW, RSSI_ESTIMATED, RSSI_CALIBRATED = range(4)
RSSI_BASIS = {RSSI_RAW: "raw", RSSI_ESTIMATED: "estimated", RSSI_CALIBRATED: "calibrated"}
EVENT_TAG, EVENT_LEN = 0xE1, 5
STATUS_V1_LEN = 27
STATUS_EXT_VERSION = 1             # the oldest extension layout this parser accepts
STATUS_EXT_LEN = 12                # v1: ext_version, flags, zero_fill u32, tx_completed u32, channel_can, last_refusal
STATUS_EXT_V2 = 2
STATUS_EXT_V2_LEN = 17             # v2 adds last_result, result_seq, queued, capacity, valid
# v3 (Phase 9, S2-B) adds per-transaction results: stream_id, stream_result, stream_refusal, stream_drops, packet_id,
# packet_result, packet_refusal. Bytes 0..16 keep their v2 meaning, so a v2 reader reads a v3 answer unchanged
STATUS_EXT_V3 = 3
STATUS_EXT_V3_LEN = 24
ST_ON_AIR, ST_TX_INHIBIT, ST_CHANNEL_BUSY, ST_RX_ACTIVE = 1, 2, 4, 8
# `valid` (v2 byte 16): which radio-side fields the radio filled
V_ZERO_FILL, V_ON_AIR, V_QUEUE, V_INHIBIT, V_REFUSAL, V_CHANNEL = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20
UNKNOWN8, UNKNOWN32 = 0xFF, 0xFFFFFFFF
REFUSAL_REASONS = {0: "none", 1: "not armed", 2: "TX inhibit", 3: "busy channel", 4: "source callsign mismatch",
                   5: "not an M17 channel", 6: "encryption requested", 7: "previous transmission still on air",
                   8: "TX not supported by this profile", 9: "maximum TX time",
                   10: "the radio declined (its own checks, e.g. a CAN other than the channel's)",
                   11: "the radio's stream queue was full (frame dropped)",
                   12: "the status was not asked right before (send GET_STATUS, then the packet)",
                   13: "the operator pressed PTT (attach again; nothing is sent again by itself)"}
# last_result (v2 byte 12): what became of the latest host TX
RESULT_NONE, RESULT_SENT, RESULT_SENT_ZERO_FILL, RESULT_ABORTED, RESULT_UNDERRUN, RESULT_MAX_TIME, RESULT_REFUSED, \
    RESULT_RADIO_ENDED, RESULT_PACKET_QUEUED, RESULT_HANDED_OFF = range(10)
TX_RESULTS = {0: "none", 1: "sent (aired to its EOS frame)", 2: "sent with zero-filled frames", 3: "aborted",
              4: "underrun (80 ms watchdog)", 5: "maximum TX time", 6: "refused",
              7: "the radio ended it before the EOS frame", 8: "packet handed to the radio (air time not confirmed)",
              9: "stream handed off (this radio reports no end)"}


@dataclass
class Control:
    opcode: int
    seq: int
    args: bytes = b""
    version: int = CTL_VERSION

    def payload(self) -> bytes:
        return CTL_MAGIC + bytes([self.version, self.opcode, self.seq & 0xFF]) + bytes(self.args)

    def frame(self) -> bytes:
        return encode(0, CMD_SETHARDWARE, self.payload())

    @classmethod
    def parse(cls, payload: bytes) -> "Control | None":
        if len(payload) < 7 or payload[:4] != CTL_MAGIC:
            return None
        return cls(payload[5], payload[6], bytes(payload[7:]), payload[4])

    @property
    def is_response(self) -> bool:
        return bool(self.opcode & CTL_RESPONSE)


@dataclass
class TncInfo:
    protocol_version: int
    firmware: str
    capabilities: int
    profile: str
    max_tx_seconds: int
    channel_can: int | None = None     # proposed extension only; None = not reported
    own_src: int | None = None         # proposed extension only (encoded M17 address)
    gw_ext_version: int | None = None  # GATEWAY_META only: 1; None = not reported
    host_role: int | None = None       # GATEWAY_META only: the role the radio took from this GET_INFO's argument
    host_features: int | None = None   # RX_EVENT only: the features the radio turned on; None = not asked, or older firmware

    def pack(self) -> bytes:
        fw, pr = self.firmware.encode()[:32], self.profile.encode()[:32]
        return (bytes([self.protocol_version]) + self.capabilities.to_bytes(4, "big")
                + self.max_tx_seconds.to_bytes(2, "big") + bytes([len(fw)]) + fw + bytes([len(pr)]) + pr
                + (b"" if self.channel_can is None and self.own_src is None else
                   bytes([1, 0xFF if self.channel_can is None else self.channel_can & 0xF])
                   + (self.own_src or 0).to_bytes(6, "big")
                   + (b"" if self.gw_ext_version is None else bytes([self.gw_ext_version, self.host_role or 0])
                      + (b"" if self.host_features is None else bytes([self.host_features])))))

    @classmethod
    def unpack(cls, b: bytes) -> "TncInfo":
        if len(b) < 9:
            raise ValueError("GET_INFO response too short")
        pv, caps, mx = b[0], int.from_bytes(b[1:5], "big"), int.from_bytes(b[5:7], "big")
        n = b[7]
        fw = b[8:8 + n].decode(errors="replace")
        o = 8 + n
        if o >= len(b) or o + 1 + b[o] > len(b):
            raise ValueError("GET_INFO response truncated")
        pr = b[o + 1:o + 1 + b[o]].decode(errors="replace")
        info = cls(pv, fw, caps, pr, mx)
        e = b[o + 1 + b[o]:]
        # PROPOSED extension (CR-006): info_ext_version, channel_can (0xFF unknown), own source address (6 B)
        if len(e) >= 8 and e[0] >= 1:
            info.channel_can = None if e[1] == 0xFF else e[1] & 0xF
            info.own_src = int.from_bytes(e[2:8], "big") or None
            if len(e) >= 10 and e[8] >= 1:
                info.gw_ext_version, info.host_role = e[8], e[9]
                if len(e) >= 11 and caps & CAP_RX_EVENT:
                    info.host_features = e[10]
        return info


@dataclass
class RoleRecord:
    """ROLE_GET, and what follows the result byte of HOST_ATTACH: the role as contract C5 names it."""
    requested: str
    effective: str
    source: str
    evidence: list[str]
    why: str | None                    # why an automatic role is not gateway; None: nothing is missing
    attached: bool
    ptt_hold: bool                     # the operator pressed PTT since the last attach: host TX is refused (13)
    deferred: bool                     # everything is there, the change waits for the radio to be idle
    attach_result: str | None          # of the latest HOST_ATTACH; None: none yet
    heartbeat_age_s: float | None
    nonce: int                         # of the attach in force, 0 = none
    ptt_events: int
    losses: int                        # times the automatic Gateway role was lost
    ptt_priority: str = "local"

    @classmethod
    def unpack(cls, b: bytes) -> "RoleRecord":
        if len(b) < ROLEREC_LEN or b[0] != ROLEREC_VERSION:      # a longer record of version 1 is read as 1
            raise ValueError("not a role record of version 1")
        def name(table: dict, v: int) -> str:
            return table.get(v, "unknown")
        age = int.from_bytes(b[10:12], "big")
        return cls(name(ROLE_POLICIES, b[1]), name(ROLE_EFFECTIVE, b[2]), name(ROLE_SOURCES, b[3]),
                   [v for k, v in ROLE_EVIDENCE.items() if b[4] & k], name(ROLE_WHY, b[5]), bool(b[6] & 1), bool(b[6] & 2),
                   bool(b[6] & 4), name(ATTACH_RESULTS, b[8]), None if age == 0xFFFF else age / 10,
                   int.from_bytes(b[12:16], "big"), int.from_bytes(b[16:18], "big"), int.from_bytes(b[18:20], "big"),
                   "local" if b[7] == 0 else "unknown")


def attach_args(callsign_addr: int, nonce: int, host_caps: int = HOSTCAP_REQUIRED, role: int = ROLE_GATEWAY) -> bytes:
    """HOST_ATTACH arguments. callsign_addr: the encoded M17 address of the radio the host is configured for (compare
    TncInfo.own_src). nonce: a new number for every attach, never 0; the radio refuses the last one it saw as stale."""
    if not 0 < nonce <= 0xFFFFFFFF:
        raise ValueError("the nonce is 1..2^32-1")
    return bytes([ATTACH_VERSION, role]) + callsign_addr.to_bytes(6, "big") + host_caps.to_bytes(4, "big") + nonce.to_bytes(4, "big")


def parse_attach(b: bytes) -> tuple[str, RoleRecord]:
    """HOST_ATTACH's answer: the result's name and the role record."""
    if len(b) < 1 + ROLEREC_LEN:
        raise ValueError("attach answer too short")
    return ATTACH_RESULTS.get(b[0]) or "unknown", RoleRecord.unpack(b[1:])


@dataclass
class UnitIdent:
    """IDENT: which unit this is. It names the data flash chip on the board, not the processor: see ENABLING.md 3."""
    source: str
    unit_id: str                       # 16 hex digits
    data_flash_jedec: str              # 6 hex digits

    @classmethod
    def unpack(cls, b: bytes) -> "UnitIdent | None":
        if len(b) < IDENT_LEN or b[0] != IDENT_VERSION:
            raise ValueError("not an identity record of version 1")
        if b[1] not in IDENT_SOURCES or not any(b[2:10]):
            return None                # the radio read no identity: unknown, never a made-up one
        return cls(IDENT_SOURCES[b[1]], b[2:10].hex(), b[10:13].hex())


def event_tail(lsf: bytes, pkt_crc: int, event_id: int) -> bytes:
    """What a radio with RX_EVENT appends to a port 1 frame: tag, event id, CRC-16 over both CRCs, the tag and the id."""
    b = bytes([EVENT_TAG]) + event_id.to_bytes(2, "big")
    return b + crc16(bytes(lsf[28:30]) + pkt_crc.to_bytes(2, "big") + b).to_bytes(2, "big")


def split_event(p: bytes) -> tuple[bytes, int | None]:
    """A port 1 payload from the radio -> (LSF + data + CRC, event id or None). A tail counts only when its own CRC and the
    CRC of the packet before it are both right, so an ordinary packet is never cut."""
    if len(p) >= LSF_LEN + 3 + EVENT_LEN and p[-EVENT_LEN] == EVENT_TAG:
        body, eid = bytes(p[:-EVENT_LEN]), int.from_bytes(p[-4:-2], "big")
        if crc16(body[LSF_LEN:]) == 0 and event_tail(body[:LSF_LEN], int.from_bytes(body[-2:], "big"), eid) == p[-EVENT_LEN:]:
            return body, eid
    return bytes(p), None


@dataclass(frozen=True)
class MetaId:
    """RX_META's identity extension: which packet was measured, how, and how long before the frame was sent."""
    event_id: int
    pkt_crc: int
    lsf_crc: int
    basis: int                 # RSSI_*
    age_ms: int | None         # None: unknown


@dataclass
class RxMeta:
    """RX_META (GATEWAY_META): what the radio measured about a reception it just forwarded. Information only: a host
    that misses one shows the signal as unknown."""
    seq: int
    kind: int                  # META_PACKET, META_STREAM_START, META_STREAM_END
    ref: int                   # counts packets (kind 1) or streams (kinds 2, 3) the radio forwarded (u8, wraps)
    rssi_dbm: int | None       # None: unknown
    quality: int | None        # 0..100, None: unknown
    can: int
    crc_ok: bool
    location_vd: bool
    ident: MetaId | None = None        # the identity extension, None: older firmware, or not asked for
    ident_bad: bool = False            # an extension was announced but is damaged or of an unknown version: never used
    rx_at: float | None = field(default=None, compare=False)       # host clock when the frame came in

    def pack(self) -> bytes:
        rssi = META_RSSI_UNKNOWN if self.rssi_dbm is None else self.rssi_dbm & 0xFF
        q = META_QUALITY_UNKNOWN if self.quality is None else self.quality
        flags = (META_CRC_OK if self.crc_ok else 0) | (META_LOCATION_VD if self.location_vd else 0)
        """the control payload (Control.frame() wraps it in KISS)"""
        a = bytes([self.kind, self.ref & 0xFF, rssi, q, self.can & 0xF, flags | (META_EXT_ID if self.ident else 0)])
        if self.ident:
            i = self.ident
            a += bytes([META_EXT_VERSION]) + b"".join(x.to_bytes(2, "big") for x in (i.event_id, i.pkt_crc, i.lsf_crc))
            a += bytes([i.basis]) + (META_AGE_UNKNOWN if i.age_ms is None else i.age_ms).to_bytes(2, "big")
            a += crc16(a).to_bytes(2, "big")
        return Control(OP_RX_META, self.seq, a).payload()


def parse_rx_meta(c: "Control") -> RxMeta | None:
    """RxMeta from an unsolicited control frame, None if it is not one (or is too short)"""
    if c.opcode != OP_RX_META or len(c.args) < 6:
        return None
    a = c.args
    rssi = None if a[2] == META_RSSI_UNKNOWN else (a[2] - 256 if a[2] >= 128 else a[2])
    m = RxMeta(c.seq, a[0], a[1], rssi, None if a[3] == META_QUALITY_UNKNOWN else a[3], a[4] & 0xF,
               bool(a[5] & META_CRC_OK), bool(a[5] & META_LOCATION_VD))
    if a[5] & META_EXT_ID:
        x = a[6:]
        if len(x) >= META_EXT_LEN and x[0] == META_EXT_VERSION and crc16(a[:6 + META_EXT_LEN]) == 0:
            age = int.from_bytes(x[8:10], "big")
            m.ident = MetaId(int.from_bytes(x[1:3], "big"), int.from_bytes(x[3:5], "big"), int.from_bytes(x[5:7], "big"),
                             x[7], None if age == META_AGE_UNKNOWN else age)
        else:
            m.ident_bad = True
    return m


STATUS_COUNTERS = ("tx_bursts", "tx_refused", "underruns", "dropped_host_frames", "dropped_rx_frames",
                   "protocol_violations")


def parse_status(b: bytes) -> dict:
    """GET_STATUS answer -> dict. v1 (27 bytes) always; the proposed extension only when present and of a known
    version. Unknown trailing bytes are ignored (forward compatible)."""
    if len(b) < STATUS_V1_LEN:
        raise ValueError(f"GET_STATUS answer too short ({len(b)} B)")
    d = {"armed": bool(b[0]), "arm_pending": bool(b[1]), "stream_active": bool(b[2])}
    for i, n in enumerate(STATUS_COUNTERS):
        d[n] = int.from_bytes(b[3 + 4 * i:7 + 4 * i], "big")
    e = b[STATUS_V1_LEN:]
    if len(e) >= STATUS_EXT_LEN and e[0] >= STATUS_EXT_VERSION:
        f = e[1]
        zf = int.from_bytes(e[2:6], "big")
        d.update(status_ext=e[0], on_air=bool(f & ST_ON_AIR), tx_inhibit=bool(f & ST_TX_INHIBIT),
                 channel_busy=bool(f & ST_CHANNEL_BUSY), rx_active=bool(f & ST_RX_ACTIVE),
                 zero_fill=None if zf == UNKNOWN32 else zf, tx_completed=int.from_bytes(e[6:10], "big"),
                 channel_can=None if e[10] == UNKNOWN8 else e[10] & 0xF,
                 last_refusal=REFUSAL_REASONS.get(e[11], f"code {e[11]}"), last_refusal_code=e[11])
        if e[0] >= STATUS_EXT_V2 and len(e) >= STATUS_EXT_V2_LEN:
            v = e[16]
            d.update(last_result_code=e[12], last_result=TX_RESULTS.get(e[12], f"code {e[12]}"), result_seq=e[13],
                     queued=e[14] if v & V_QUEUE and e[14] != UNKNOWN8 else None,
                     capacity=e[15] if v & V_QUEUE and e[15] != UNKNOWN8 else None, valid=v,
                     # on_air comes from the TNC itself too (stream open or draining); 0x02 says the radio's end of
                     # the stream is known, so a v2 completion can be "confirmed" rather than "handed off"
                     on_air_radio=bool(v & V_ON_AIR))
            if not v & V_ZERO_FILL:
                d["zero_fill"] = None
            if not v & V_INHIBIT:                       # e.g. no radio service: the flag bit is 0 but means "unknown"
                d["tx_inhibit"] = None
            # refusals the TNC makes itself (not armed, still on air...) are always reported; 0x10 says the radio's
            # own refusal reasons (inhibit, encryption, radio declined) are reported too
            d["radio_refusals"] = bool(v & V_REFUSAL)
            if not v & V_CHANNEL:                       # reserved: no firmware reports channel activity yet
                d["channel_busy"] = d["rx_active"] = None
        if e[0] >= STATUS_EXT_V3 and len(e) >= STATUS_EXT_V3_LEN:
            # one result per transaction: stream_result is NONE (0) while stream `stream_id` is open or draining; a
            # packet or a queue-full frame never changes it (stream_drops counts that stream's refused frames)
            d.update(stream_id=e[17], stream_result_code=e[18], stream_result=TX_RESULTS.get(e[18], f"code {e[18]}"),
                     stream_refusal_code=e[19], stream_refusal=REFUSAL_REASONS.get(e[19], f"code {e[19]}"),
                     stream_drops=e[20], packet_id=e[21], packet_result_code=e[22],
                     packet_result=TX_RESULTS.get(e[22], f"code {e[22]}"), packet_refusal_code=e[23],
                     packet_refusal=REFUSAL_REASONS.get(e[23], f"code {e[23]}"))
    return d


def seq_advanced(old: int | None, new: int | None) -> int:
    """How far result_seq moved (u8, wraps). The host polls far faster than 256 results can happen."""
    if old is None or new is None:
        return 0
    return (new - old) & 0xFF


def pack_status_ext(on_air: bool, tx_inhibit: bool, channel_busy: bool, rx_active: bool, zero_fill: int | None,
                    tx_completed: int, channel_can: int | None, last_refusal: int, *, version: int = STATUS_EXT_VERSION,
                    last_result: int = 0, result_seq: int = 0, queued: int | None = None,
                    capacity: int | None = None, valid: int = 0x1F, stream_id: int = 0, stream_result: int = 0,
                    stream_refusal: int = 0, stream_drops: int = 0, packet_id: int = 0, packet_result: int = 0,
                    packet_refusal: int = 0) -> bytes:
    """The extension bytes GET_STATUS appends, as m17_tnc.c writes them (simulators, conformance vectors). version 1
    is the 12-byte proposed layout; version 2 the firmware's 17 bytes; version 3 the 24 bytes with per-transaction
    results (Phase 9). With version 2 the flags and fields whose
    `valid` bit is clear are written as the firmware writes them (0xFF / 0xFFFFFFFF, flags off)."""
    if version >= STATUS_EXT_V2 and not valid & V_CHANNEL:
        channel_busy = rx_active = False
    if version >= STATUS_EXT_V2 and not valid & V_ZERO_FILL:
        zero_fill = None
    if version >= STATUS_EXT_V2 and not valid & V_INHIBIT:
        tx_inhibit = False
    flags = (ST_ON_AIR * bool(on_air)) | (ST_TX_INHIBIT * bool(tx_inhibit)) | (ST_CHANNEL_BUSY * bool(channel_busy)) \
        | (ST_RX_ACTIVE * bool(rx_active))
    out = bytes([version, flags]) + (UNKNOWN32 if zero_fill is None else zero_fill & 0xFFFFFFFF).to_bytes(4, "big") + \
        (tx_completed & 0xFFFFFFFF).to_bytes(4, "big") + bytes([UNKNOWN8 if channel_can is None else channel_can & 0xF,
                                                                  last_refusal & 0xFF])
    if version >= STATUS_EXT_V2:
        q_ok = valid & V_QUEUE
        out += bytes([last_result & 0xFF, result_seq & 0xFF,
                      queued & 0xFF if q_ok and queued is not None else UNKNOWN8,
                      capacity & 0xFF if q_ok and capacity is not None else UNKNOWN8, valid & 0xFF])
    if version >= STATUS_EXT_V3:
        out += bytes([stream_id & 0xFF, stream_result & 0xFF, stream_refusal & 0xFF, min(stream_drops, 255),
                      packet_id & 0xFF, packet_result & 0xFF, packet_refusal & 0xFF])
    return out
