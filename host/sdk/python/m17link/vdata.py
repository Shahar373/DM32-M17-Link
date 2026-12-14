# SPDX-License-Identifier: MIT
"""M17Link VD protocol (docs/protocol/M17LINK_VD.md): the Python mirror of firmware/apps/m17l_vd.c.

The compact application messages that the radio's Messenger and Link Tester carry, either whole in an M17 packet
(type 0x00) or cut into the 8-byte data half of Codec 2 1600 voice frames. Wire-compatible with the firmware: the
test vectors in tests/vectors/m17l_vd_vectors.json are written by the C code and checked here.

    msg = Message.text("CQ CQ", id=1)
    raw = msg.encode()                     # bytes for a packet
    slots = list(slot_stream([raw]))       # 8-byte slots for a 1600 stream
    rx = SlotReceiver(); [rx.push(src, s, now) for s in slots]
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Iterable, Iterator, List, Optional, Tuple

MAGIC = 0xD1
MSG_MAX = 112
HDR_MIN = 6
BODY_MAX = MSG_MAX - HDR_MIN - 6 - 2
SLOT = 8
SLOT_DATA = 7
TEXT_MAX = 80
DEDUP = 16
DEDUP_MS = 600_000

TEXT, LOCATION, BATTERY, STATUS, TELEMETRY, ACK, LINKTEST, ECHO = range(1, 9)
TYPE_MAX = ECHO
TYPE_NAMES = {TEXT: "text", LOCATION: "location", BATTERY: "battery", STATUS: "status", TELEMETRY: "telemetry",
              ACK: "ack", LINKTEST: "linktest", ECHO: "echo"}
F_ACKREQ, F_DST = 0x01, 0x02
F_KNOWN = 0x03
ACK_OK, ACK_DUP, ACK_REJECT = 0, 1, 2
BROADCAST = 0xFFFFFFFFFFFF


class VDError(ValueError):
    pass


def crc16(data: bytes) -> int:
    """CRC-16, polynomial 0x5935, init 0xFFFF, no reflection (the M17 CRC)."""
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x5935) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def _utf8_ok(b: bytes) -> bool:
    if b"\x00" in b:
        return False
    try:
        b.decode("utf-8", errors="strict")       # rejects overlong forms and surrogates, as the C code
    except UnicodeDecodeError:
        return False
    return True


def body_ok(t: int, b: bytes, loc_v2: bool = False) -> bool:
    """As the firmware's body_ok. ``loc_v2`` also accepts the 16-byte location format B (Phase 16; host and
    simulation only, as the firmware's M17L_VD_LOC_V2); its source/quality byte is checked by m17link.location."""
    n = len(b)
    if t == TEXT:
        return 1 <= n <= TEXT_MAX and _utf8_ok(b)
    if t == LOCATION:
        if n != 11 and not (loc_v2 and n == 16):
            return False
        lat, lon = struct.unpack(">ii", b[:8])
        return -900000000 <= lat <= 900000000 and -1800000000 <= lon <= 1800000000
    if t == BATTERY:
        return n == 4 and (b[2] <= 100 or b[2] == 255) and b[3] <= 1
    if t == STATUS:
        return 1 <= n <= 1 + TEXT_MAX and (n == 1 or _utf8_ok(b[1:]))
    if t == TELEMETRY:
        return n >= 5 and n % 5 == 0
    if t == ACK:
        return n == 3 and b[2] <= ACK_REJECT
    if t == LINKTEST:
        return n >= 9
    if t == ECHO:
        return n == 12
    return False


@dataclass
class Message:
    type: int
    body: bytes = b""
    id: int = 0
    flags: int = 0
    dst: int = 0

    # ---- builders ----
    @classmethod
    def text(cls, s: str, id: int = 0, dst: int = 0, ack: bool = False) -> "Message":
        return cls._addr(cls(TEXT, s.encode("utf-8"), id), dst, ack)

    @classmethod
    def location(cls, lat: float, lon: float, alt_m: Optional[int] = None, id: int = 0) -> "Message":
        body = struct.pack(">iihB", round(lat * 1e7), round(lon * 1e7), alt_m or 0, 1 if alt_m is not None else 0)
        return cls(LOCATION, body, id)

    @classmethod
    def battery(cls, mv: int, percent: int = 255, charging: bool = False, id: int = 0) -> "Message":
        return cls(BATTERY, struct.pack(">HBB", mv, percent, 1 if charging else 0), id)

    @classmethod
    def status(cls, code: int, s: str = "", id: int = 0, dst: int = 0, ack: bool = False) -> "Message":
        if not 1 <= code <= 255:
            raise VDError("status code 1..255")
        return cls._addr(cls(STATUS, bytes([code]) + s.encode("utf-8"), id), dst, ack)

    @classmethod
    def telemetry(cls, values: Iterable[Tuple[int, int]], id: int = 0) -> "Message":
        body = b"".join(struct.pack(">Bi", ch, v) for ch, v in values)
        if not body or len(body) > BODY_MAX - 6:
            raise VDError("telemetry: 1..18 channels")
        return cls(TELEMETRY, body, id)

    @classmethod
    def ack(cls, acked: int, result: int = ACK_OK, id: int = 0, dst: int = 0) -> "Message":
        return cls._addr(cls(ACK, struct.pack(">HB", acked, result), id), dst, False)

    @staticmethod
    def _addr(m: "Message", dst: int, ack: bool) -> "Message":
        if dst and dst != BROADCAST:
            m.flags |= F_DST
            m.dst = dst
        if ack:
            m.flags |= F_ACKREQ
        return m

    # ---- accessors ----
    def as_text(self) -> Optional[str]:
        if self.type == TEXT:
            return self.body.decode("utf-8")
        if self.type == STATUS:
            return self.body[1:].decode("utf-8")
        return None

    def as_location(self) -> Tuple[float, float, Optional[int]]:
        lat, lon, alt, fl = struct.unpack(">iihB", self.body)
        return lat / 1e7, lon / 1e7, alt if fl & 1 else None

    def as_battery(self) -> Tuple[int, int, bool]:
        mv, pct, ch = struct.unpack(">HBB", self.body)
        return mv, pct, bool(ch)

    def as_ack(self) -> Tuple[int, int]:
        return struct.unpack(">HB", self.body)

    def as_telemetry(self) -> List[Tuple[int, int]]:
        return [struct.unpack(">Bi", self.body[i:i + 5]) for i in range(0, len(self.body), 5)]

    def to_dict(self) -> dict:
        d = {"type": TYPE_NAMES.get(self.type, self.type), "id": self.id, "ackreq": bool(self.flags & F_ACKREQ)}
        if self.flags & F_DST:
            d["dst"] = self.dst
        if self.type in (TEXT, STATUS):
            d["text"] = self.as_text()
        if self.type == STATUS:
            d["code"] = self.body[0]
        if self.type == LOCATION:
            d["lat"], d["lon"], d["alt_m"] = self.as_location()
        if self.type == BATTERY:
            d["mv"], d["percent"], d["charging"] = self.as_battery()
        if self.type == ACK:
            d["acked"], d["result"] = self.as_ack()
        if self.type == TELEMETRY:
            d["values"] = self.as_telemetry()
        return d

    # ---- wire ----
    def encode(self, loc_v2: bool = False) -> bytes:
        if not 1 <= self.type <= TYPE_MAX or self.flags & ~F_KNOWN or len(self.body) > BODY_MAX:
            raise VDError("bad type, flags or length")
        if not body_ok(self.type, self.body, loc_v2):
            raise VDError("body does not fit its type")
        flags = self.flags & ~F_ACKREQ if self.type == ACK else self.flags
        out = bytearray([MAGIC, self.type, flags]) + struct.pack(">H", self.id & 0xFFFF)
        if flags & F_DST:
            if not 0 < self.dst <= BROADCAST:
                raise VDError("bad destination")
            out += self.dst.to_bytes(6, "big")
        out.append(len(self.body))
        out += self.body
        out += struct.pack(">H", crc16(bytes(out)))
        return bytes(out)


def peek_len(b: bytes) -> int:
    """Total length of the message starting at b[0]: >0 known, 0 need more, <0 not a VD message."""
    if len(b) >= 1 and b[0] != MAGIC:
        return -1
    if len(b) < 3:
        return 0
    if b[2] & ~F_KNOWN:
        return -2
    at = 11 if b[2] & F_DST else 5
    if len(b) <= at:
        return 0
    if b[at] > BODY_MAX:
        return -3
    return at + 1 + b[at] + 2


def decode(b: bytes, loc_v2: bool = False) -> Message:
    total = peek_len(b)
    if total < 0:
        raise VDError("not a VD message")
    if total == 0 or total > len(b):
        raise VDError("short")
    if struct.unpack(">H", b[total - 2:total])[0] != crc16(b[:total - 2]):
        raise VDError("crc")
    if not 1 <= b[1] <= TYPE_MAX:
        raise VDError("type")
    m = Message(b[1], flags=b[2], id=struct.unpack(">H", b[3:5])[0])
    at = 5
    if m.flags & F_DST:
        m.dst = int.from_bytes(b[5:11], "big")
        at = 11
        if m.dst == 0:
            raise VDError("destination 0")
    n = b[at]
    m.body = bytes(b[at + 1:at + 1 + n])
    if not body_ok(m.type, m.body, loc_v2):
        raise VDError("body")
    return m


# ---- 1600 stream slots ----

def slots_for(raw: bytes) -> List[bytes]:
    """The 8-byte slots of one encoded message: control byte 0x80 | SOM 0x40 | (n-1)<<3 | seq, then n data bytes."""
    out, off, seq = [], 0, 0
    while off < len(raw):
        n = min(SLOT_DATA, len(raw) - off)
        ctl = 0x80 | (0x40 if off == 0 else 0) | ((n - 1) << 3) | (seq & 7)
        out.append(bytes([ctl]) + raw[off:off + n] + bytes(SLOT_DATA - n))
        off += n
        seq += 1
    return out


def slot_stream(messages: Iterable[bytes], repeats: int = 1) -> Iterator[bytes]:
    for raw in messages:
        for _ in range(repeats):
            yield from slots_for(raw)


IDLE_SLOT = bytes(SLOT)


@dataclass
class SlotReceiver:
    """Reassembly and duplicate filter, as m17l_vd_rx_t."""
    buf: bytearray = field(default_factory=bytearray)
    active: bool = False
    next_seq: int = 0
    seen: list = field(default_factory=list)
    loc_v2: bool = False                # Phase 16: accept location format B (host and simulation only)
    counts: dict = field(default_factory=lambda: dict(slots=0, idle=0, msgs=0, dups=0, crc_fail=0, seq_breaks=0,
                                                      lost_breaks=0, bad_header=0))

    def end(self) -> None:
        self.active = False
        self.buf = bytearray()

    def message(self, src: int, raw: bytes, now_ms: int) -> Tuple[Optional[Message], bool]:
        """A whole message (from a packet). Returns (message or None, duplicate)."""
        try:
            m = decode(raw, self.loc_v2)
        except VDError as e:
            self.counts["crc_fail" if str(e) == "crc" else "bad_header"] += 1
            return None, False
        if len(raw) != peek_len(raw):
            self.counts["bad_header"] += 1
            return None, False
        if src != 0:
            for s in self.seen:
                if s[0] == src and s[1] == m.id and s[2] == m.type and (now_ms - s[3]) % (1 << 32) < DEDUP_MS:
                    s[3] = now_ms
                    self.counts["dups"] += 1
                    return m, True
            self.seen.append([src, m.id, m.type, now_ms])
            del self.seen[:-DEDUP]
        self.counts["msgs"] += 1
        return m, False

    def push(self, src: int, slot: bytes, now_ms: int, lost: bool = False) -> Tuple[Optional[Message], bool]:
        c = self.counts
        c["slots"] += 1
        if lost:
            if self.active:
                c["lost_breaks"] += 1
            self.end()
            return None, False
        ctl = slot[0]
        if not ctl & 0x80:
            c["idle"] += 1
            return None, False
        n, seq = ((ctl >> 3) & 7) + 1, ctl & 7
        if n > SLOT_DATA:
            c["bad_header"] += 1
            self.end()
            return None, False
        if ctl & 0x40:
            if self.active:
                c["seq_breaks"] += 1
            self.active, self.buf = True, bytearray()
            if seq:
                c["bad_header"] += 1
                self.end()
                return None, False
        elif not self.active:
            return None, False
        elif seq != self.next_seq:
            c["seq_breaks"] += 1
            self.end()
            return None, False
        if len(self.buf) + n > MSG_MAX:
            c["bad_header"] += 1
            self.end()
            return None, False
        self.buf += slot[1:1 + n]
        self.next_seq = (seq + 1) & 7
        total = peek_len(bytes(self.buf))
        if total < 0 or 0 < total < len(self.buf):
            c["bad_header"] += 1
            self.end()
            return None, False
        if total == 0 or len(self.buf) < total:
            return None, False
        raw = bytes(self.buf)
        self.end()
        return self.message(src, raw, now_ms)


# ---- link test ----

def prbs9(seed: int, n: int) -> bytes:
    s = (seed & 0xFF) | 0x100
    out = bytearray()
    for _ in range(n):
        b = 0
        for _ in range(8):
            bit = ((s >> 8) ^ (s >> 4)) & 1
            s = ((s << 1) | bit) & 0x1FF
            b = (b << 1) | bit
        out.append(b)
    return bytes(out)


def linktest(seq: int, tx_ms: int, payload: int = 16) -> Message:
    if not 0 <= payload <= 80:
        raise VDError("payload 0..80")
    body = struct.pack(">II", seq & 0xFFFFFFFF, tx_ms & 0xFFFFFFFF) + bytes([seq & 0xFF]) + prbs9(seq, payload)
    return Message(LINKTEST, body, seq & 0xFFFF)


def linktest_errors(m: Message) -> Tuple[int, int]:
    """(bit errors, bits compared) of a LINKTEST message's pattern."""
    pat = m.body[9:]
    ref = prbs9(m.body[8], len(pat))
    return sum(bin(a ^ b).count("1") for a, b in zip(pat, ref)), 8 * len(pat)
