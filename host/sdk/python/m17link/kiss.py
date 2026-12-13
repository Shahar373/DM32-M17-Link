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
OP_ERROR = 0x7F
ERR_NONE, ERR_UNKNOWN_OPCODE, ERR_BAD_LENGTH, ERR_NOT_ALLOWED, ERR_BUSY, ERR_VERSION = range(6)
CAP_RX_STREAM, CAP_RX_PACKET, CAP_TX_STREAM, CAP_TX_PACKET = 1, 2, 4, 8
CAP_BERT, CAP_VOICE_3200, CAP_VOICE_1600 = 16, 32, 64
CAP_SIMULATION = 1 << 15
# PROPOSED (docs/coordination/HOST_FIRMWARE_API_PROPOSAL.md), not in any firmware yet: the radio appends extended
# fields to GET_STATUS and GET_INFO. Hosts key on the appended length, so old firmware and old hosts keep working.
CAP_STATUS_EXT = 1 << 8
STATUS_V1_LEN = 27
STATUS_EXT_VERSION = 1
STATUS_EXT_LEN = 12                # ext_version, flags, zero_fill u32, tx_completed u32, channel_can, last_refusal
ST_ON_AIR, ST_TX_INHIBIT, ST_CHANNEL_BUSY, ST_RX_ACTIVE = 1, 2, 4, 8
REFUSAL_REASONS = {0: "none", 1: "not armed", 2: "TX inhibit", 3: "busy channel", 4: "source callsign mismatch",
                   5: "not an M17 channel", 6: "encryption requested", 7: "previous transmission still on air",
                   8: "TX not supported by this profile", 9: "maximum TX time"}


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

    def pack(self) -> bytes:
        fw, pr = self.firmware.encode()[:32], self.profile.encode()[:32]
        return (bytes([self.protocol_version]) + self.capabilities.to_bytes(4, "big")
                + self.max_tx_seconds.to_bytes(2, "big") + bytes([len(fw)]) + fw + bytes([len(pr)]) + pr
                + (b"" if self.channel_can is None and self.own_src is None else
                   bytes([1, 0xFF if self.channel_can is None else self.channel_can & 0xF])
                   + (self.own_src or 0).to_bytes(6, "big")))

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
        return info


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
        d.update(status_ext=e[0], on_air=bool(f & ST_ON_AIR), tx_inhibit=bool(f & ST_TX_INHIBIT),
                 channel_busy=bool(f & ST_CHANNEL_BUSY), rx_active=bool(f & ST_RX_ACTIVE),
                 zero_fill=int.from_bytes(e[2:6], "big"), tx_completed=int.from_bytes(e[6:10], "big"),
                 channel_can=None if e[10] == 0xFF else e[10] & 0xF,
                 last_refusal=REFUSAL_REASONS.get(e[11], f"code {e[11]}"))
    return d


def pack_status_ext(on_air: bool, tx_inhibit: bool, channel_busy: bool, rx_active: bool, zero_fill: int,
                    tx_completed: int, channel_can: int | None, last_refusal: int) -> bytes:
    """The proposed extension's bytes (for simulators and the firmware reference test vectors)."""
    flags = (ST_ON_AIR * on_air) | (ST_TX_INHIBIT * tx_inhibit) | (ST_CHANNEL_BUSY * channel_busy) | \
        (ST_RX_ACTIVE * rx_active)
    return bytes([STATUS_EXT_VERSION, flags]) + (zero_fill & 0xFFFFFFFF).to_bytes(4, "big") + \
        (tx_completed & 0xFFFFFFFF).to_bytes(4, "big") + bytes([0xFF if channel_can is None else channel_can & 0xF,
                                                                  last_refusal & 0xFF])
