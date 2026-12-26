# SPDX-License-Identifier: MIT
"""SYNTHETIC radio memory and a simulated CODEPLUG command, for tests and demo mode. No real radio's data.

The builder lays records out where the reader looks for them; the parity test against Session 3's reader, which
their own tests run on the firmware's storage code, is what ties the layout to the firmware."""
from __future__ import annotations

import struct
import zlib

from . import codeplug_native as N
from .codeplug_wire import (BLOCK, BLOCKS, DL_CODEPLUG, EE_BYTES, FLASH, IMAGE_BYTES, INFO, READ, SETTINGS_BLOCK,
                            SUMS, frame)


def _bcd(v: int) -> int:
    return int(str(v), 16)


def _name(text, size=16) -> bytes:
    raw = text if isinstance(text, bytes) else text.encode("latin-1")
    return raw[:size].ljust(size, b"\xFF")


def _tone(t) -> int:
    if t is None:
        return 0xFFFF
    if t.startswith("D"):
        return 0x8000 | (0x4000 if t.endswith("I") else 0) | int(t[1:4], 16)
    return _bcd(round(float(t) * 10))


def _base40(call: str) -> int:
    v = 0
    for ch in reversed(call):
        v = v * 40 + " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/.".index(ch)
    return v


class Memory:
    def __init__(self, *, legacy_zones: bool = False):
        self.image = bytearray(b"\xFF" * IMAGE_BYTES)
        self.image[N.ZONE_LAYOUT_AT] = 0xFF if legacy_zones else 0
        self.keys: list[tuple[int, bytes]] = []

    @property
    def per_zone(self) -> int:
        return 80 if self.image[N.ZONE_LAYOUT_AT] <= 4 else 16

    def _bit(self, byte: int, bit: int, first: int, size: int) -> None:
        if self.image[first:first + size] == b"\xFF" * size:
            self.image[first:first + size] = bytes(size)
        self.image[byte] |= 1 << bit

    def channel(self, number: int, name, rx_hz: int, tx_hz: int | None = None, *, dmr=False, power=1, wide=False,
                rx_only=False, scan_skip=False, rx_tone=None, tx_tone=None, color_code=1, timeslot=1, contact=0,
                rx_list=0, tot_s=60, extra: dict | None = None) -> bytes:
        byte, bit, at = N.channel_slot(number)
        self._bit(byte, bit, byte - (number - 1) % 128 // 8, 16)
        r = bytearray(N.RECORD)
        r[:16] = _name(name)
        r[0x10:0x18] = struct.pack("<II", _bcd(rx_hz // 10), _bcd((tx_hz or rx_hz) // 10))
        r[0x18], r[0x19], r[0x1B] = int(dmr), power, tot_s // 15
        r[0x20:0x24] = struct.pack("<HH", _tone(rx_tone), _tone(tx_tone))
        r[0x2B], r[0x2C], r[0x31] = rx_list, color_code, 0x40 if timeslot == 2 else 0
        r[0x2E:0x30] = struct.pack("<H", contact)
        r[0x33] = (2 if wide else 0) | (4 if rx_only else 0) | (0x20 if scan_skip else 0)
        for off, value in (extra or {}).items():            # bytes no format names: they must survive
            r[off] = value
        self.image[at:at + N.RECORD] = r
        return bytes(r)

    def tag(self, number: int, name, *, kind=N.M17_KIND, tx=True, can=0, destination="ALL", squelch=True) -> None:
        flags = (can & 15) | (0 if squelch else 16)
        dst = 0 if destination == "ALL" else _base40(destination)
        value = bytes([kind, 0]) + struct.pack("<H", N.name_check(_name(name))) + bytes([2 | int(tx)]) + \
            bytes([flags]) + dst.to_bytes(6, "big")
        self.keys.append((N.TAG_KEY + number - 1, value))

    def m17(self, number: int, name, hz: int, *, power=1, tx=True, can=0, destination="ALL", squelch=True) -> None:
        self.channel(number, name, hz, dmr=True, power=power, rx_only=True)
        self.tag(number, name, tx=tx, can=can, destination=destination, squelch=squelch)

    def zone(self, slot: int, name, numbers: list[int]) -> None:
        self._bit(N.ZONES_BITMAP + slot // 8, slot % 8, N.ZONES_BITMAP, 9)
        size = 16 + 2 * self.per_zone
        r = _name(name) + b"".join(struct.pack("<H", n) for n in numbers[:self.per_zone]).ljust(2 * self.per_zone, b"\0")
        self.image[N.ZONES_AT + slot * size:N.ZONES_AT + (slot + 1) * size] = r

    def contact(self, index: int, name, type_: int, ident: int = 0, address: str = "", timeslot: int = 1) -> None:
        at = N.CONTACTS_AT + 24 * (index - 1)
        r = bytearray(b"\xFF" * 24)
        r[:16] = _name(name)
        r[0x14] = type_
        if type_ == 0x80 | N.M17_KIND:
            a = (0xFFFFFFFFFFFF if address == "ALL" else _base40(address)).to_bytes(6, "big")
            r[0x10:0x14], r[0x15:0x17] = a[:4], a[4:]
        elif type_ < 2:
            r[0x10:0x14] = _bcd(ident).to_bytes(4, "big")
        if type_ <= 2:
            r[0x17] = 2 if timeslot == 2 else 0
        self.image[at:at + 24] = r

    def rx_list(self, index: int, name, contacts: list[int]) -> None:
        self.image[N.LIST_COUNTS_AT + index - 1] = len(contacts) + 1
        at = N.LISTS_AT + 80 * (index - 1)
        self.image[at:at + 80] = _name(name) + b"".join(struct.pack("<H", c) for c in contacts).ljust(64, b"\0")

    def identity(self, *, callsign: str | None = None, radio_name: str = "", dmr_id: int = 0) -> None:
        if callsign:
            self.keys.append((N.CALLSIGN_KEY, callsign.encode("ascii").ljust(10, b"\0")))
        if radio_name:
            self.image[0xE0:0xE8] = _name(radio_name, 8)
        if dmr_id:
            self.image[0xE8:0xEC] = _bcd(dmr_id).to_bytes(4, "big")

    def secret(self, key: int, value: bytes) -> None:
        if not N.secret_key(key):
            raise ValueError("not a secret key")
        self.keys.append((key, value))

    def bytes(self) -> bytes:
        img = bytearray(self.image)
        if self.keys:
            data = b"".join(struct.pack("<HH", k, len(v)) + v for k, v in self.keys)
            head = b"RFKV" + bytes([1, 16]) + struct.pack("<HI", len(data), zlib.crc32(data)) + bytes(4)
            img[SETTINGS_BLOCK:SETTINGS_BLOCK + BLOCK] = (head + data).ljust(BLOCK, b"\xFF")
        return bytes(img)


def _lz4(data: bytes) -> bytes:
    """A valid LZ4 block: literals, and matches at offset 1 for runs."""
    out, lit, i = bytearray(), 0, 0

    def lengths(n):
        b = bytearray()
        if n >= 15:
            n -= 15
            while n >= 255:
                b.append(255)
                n -= 255
            b.append(n)
        return b
    while i < len(data):
        j = i + 1
        while j < len(data) and data[j] == data[i]:
            j += 1
        if j - i > 8 and j < len(data):
            literals, match = data[lit:i + 1], j - i - 1
            out.append(min(len(literals), 15) << 4 | min(match - 4, 15))
            out += lengths(len(literals)) + literals + struct.pack("<H", 1) + lengths(match - 4)
            lit = j
        i = j
    literals = data[lit:]
    out.append(min(len(literals), 15) << 4)
    out += lengths(len(literals)) + literals
    return bytes(out)


class SimulatedCodeplugDevice:
    """Answers the CODEPLUG command from synthetic memory. `ops` records every operation asked; `writes` stays empty
    because there is no write to perform: any other operation is refused. Faults for tests are attributes."""
    CHUNK = 900

    simulated = True

    def __init__(self, memory: bytes):
        self.memory = bytearray(memory)
        self.ops: list[int] = []
        self.on_request = None            # f(device, op, address) before answering
        self.status = 0                   # answer everything with this status
        self.info_version = 1
        self.silent_after: int | None = None

    def __call__(self, req: bytes) -> bytes:
        cmd, seq, body = req[2], req[3], req[6:-2]
        op, args = body[0], body[1:]
        self.ops.append(op)
        if self.silent_after is not None and len(self.ops) > self.silent_after:
            raise TimeoutError("no answer")
        addr = struct.unpack("<I", args[:4])[0] if len(args) >= 4 else 0
        if self.on_request:
            self.on_request(self, op, addr)

        def reply(status, payload=b""):
            return frame(cmd | 0x80, seq, bytes([status]) + payload)
        if cmd != DL_CODEPLUG or op not in (INFO, SUMS, READ) or self.status:
            return reply(self.status or 1)
        if op == INFO:
            return reply(0, bytes([self.info_version, 0]) + struct.pack("<HBBHIIIIH", BLOCK, 16, 0, 1000, EE_BYTES,
                                                                        FLASH, IMAGE_BYTES, 0, 0))
        if op == SUMS:
            n = args[4]
            crcs = [zlib.crc32(self.memory[addr + i * BLOCK:addr + (i + 1) * BLOCK]) for i in range(n)]
            return reply(0, args[:5] + bytes(2) + struct.pack(f"<{n}I", *crcs))
        offset = struct.unpack("<H", args[4:6])[0]
        block = bytes(self.memory[addr:addr + BLOCK])
        erased = block == b"\xFF" * BLOCK
        packed = b"" if erased else _lz4(block)
        head = struct.pack("<IBHIH", addr, 2 if erased else 1, len(packed), zlib.crc32(block), offset)
        return reply(0, head + b"\0" + packed[offset:offset + self.CHUNK])


def demo_memory(callsign: str, *, legacy_zones: bool = False, variant: str = "a") -> bytes:
    """A small configuration that shows what a real one can hold. Every value is invented."""
    m = Memory(legacy_zones=legacy_zones)
    m.identity(callsign=callsign, radio_name=callsign[:8], dmr_id=4250001 if variant == "a" else 4250002)
    m.channel(1, "Local FM", 145_500_000, power=6, wide=True, rx_tone="88.5", tx_tone="88.5")
    m.channel(2, "Repeater", 438_800_000 if variant == "a" else 438_825_000, 431_200_000, power=8, tx_tone="D023N",
              rx_tone="D023I", extra={0x29: 0x5A})
    m.channel(3, "DMR TG 425", 438_500_000, 430_900_000, dmr=True, color_code=1, timeslot=2, contact=1, rx_list=1)
    m.channel(4, "Airband", 121_500_000, rx_only=True, power=0)
    m.channel(5, "Radio 88", 88_000_000, rx_only=True, power=0, wide=True)
    m.channel(6, "Simplex", 433_450_000, power=255)
    m.channel(7, "Simplex", 145_225_000, power=3)
    m.m17(129, "M17 Home", 433_475_000, power=10, can=3, destination="N0CALL")
    m.m17(130, "M17 All", 433_500_000, power=3)
    m.zone(0, "Home", [129, 130, 1, 2])
    m.zone(1, "Listen", [4, 5, 6, 7])
    m.contact(1, "Israel", 0, 425)
    m.contact(2, "Demo Friend", 1, 1234567)
    m.contact(3, "Hub", 0x80 | N.M17_KIND, address="N0CALL")
    m.rx_list(1, "DMR list", [1])
    m.secret(0x0300, b"SYNTHETIC-KEY-00")
    return m.bytes()
