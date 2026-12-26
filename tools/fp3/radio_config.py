#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""What a radio's stored configuration says, from the bytes the firmware's CODEPLUG command serves (docs/fp31/s3/CPS_AUDIT.md).

Reference for the Studio's reader. READ ONLY by construction: `request()` builds INFO, SUMS and READ and refuses every other operation, and
nothing here opens a port: the caller gives `exchange(frame) -> frame`, or a saved image file on the command line.

    python3 tools/fp3/radio_config.py IMAGE.bin        # an image: offset 0 = the EEPROM image, 0x20000 = the flash image

The output is `m17link.radio_config` version 1. Keys and secrets are counted, never shown."""
from __future__ import annotations

import binascii
import hashlib
import json
import struct
import sys
import zlib

DL_CODEPLUG = 0x1C                       # the debug link's command (RadioFoundry docs/spec/cps-fast.md)
INFO, SUMS, READ = 0, 1, 2               # 3..9 write, or manage a write: never built here
BLOCK, FLASH = 0x1000, 0x20000
POWER = ("500mW", "1W", "2.5W", "5W", "8W")          # level 0..4 as the radio writes them on UHF; the top one is "9W" on VHF
POWER_VHF = POWER[:4] + ("9W",)
# the blocks with channels, zones, contacts, lists, general settings and the keyed settings area. Not the DMR ID database above them
BLOCKS = [*range(0x0000, 0xB000, BLOCK), 0xE000, *range(FLASH + 0x7B000, FLASH + 0x8F000, BLOCK)]


class ReadError(RuntimeError):
    pass


def request(op: int, args: bytes, seq: int) -> bytes:
    if op not in (INFO, SUMS, READ):
        raise PermissionError("only INFO, SUMS and READ")
    body = bytes([DL_CODEPLUG, seq & 0xFF]) + struct.pack("<H", 1 + len(args)) + bytes([op]) + args
    return b"\xA5\x5A" + body + struct.pack("<H", binascii.crc_hqx(body, 0xFFFF))


def answer(frame: bytes, seq: int) -> bytes:
    """The payload after the status byte."""
    if len(frame) < 9 or frame[:2] != b"\xA5\x5A" or struct.unpack("<H", frame[4:6])[0] != len(frame) - 8:
        raise ReadError("not a debug link frame")
    if binascii.crc_hqx(frame[2:-2], 0xFFFF) != struct.unpack("<H", frame[-2:])[0]:
        raise ReadError("frame CRC")
    if frame[2] != DL_CODEPLUG | 0x80 or frame[3] != seq & 0xFF:
        raise ReadError("an answer to something else")
    if frame[6]:
        raise ReadError({1: "unsupported", 3: "busy", 4: "unsupported", 7: f"refused, reason {frame[7]}"}.get(frame[6], f"status {frame[6]}"))
    return frame[7:-2]


def unlz4(src: bytes, size: int = BLOCK) -> bytes:
    out, i = bytearray(), 0
    try:
        while True:
            tok = src[i]
            i += 1

            def run(n):
                nonlocal i
                if n == 15:
                    while True:
                        n += src[i]
                        i += 1
                        if src[i - 1] != 255:
                            break
                return n
            n = run(tok >> 4)
            if i + n > len(src):
                raise ReadError("LZ4 stream")
            out += src[i:i + n]
            i += n
            if i == len(src):
                break
            off = src[i] | src[i + 1] << 8
            i += 2
            n = run(tok & 15) + 4
            if not 0 < off <= len(out) or len(out) + n > size:
                raise ReadError("LZ4 stream")
            for _ in range(n):
                out.append(out[-off])
    except IndexError:
        raise ReadError("LZ4 stream") from None
    if len(out) != size:
        raise ReadError("LZ4 stream")
    return bytes(out)


class Reader:
    """Reads the blocks through `exchange`. One attempt: the caller decides about another."""

    def __init__(self, exchange):
        self.exchange, self.seq, self.requests, self.wire = exchange, 0, 0, 0

    def ask(self, op, args=b""):
        self.seq = self.seq + 1 & 0xFF
        q = request(op, args, self.seq)
        r = self.exchange(q)
        self.requests, self.wire = self.requests + 1, self.wire + len(q) + len(r)
        return answer(r, self.seq)

    def info(self) -> dict:
        b = self.ask(INFO)
        if len(b) < 26 or b[0] != 1:
            raise ReadError("unsupported version")
        block, _sums, _data, _read, ee, fl, end, _base, stage = struct.unpack("<HBBHIIIIH", b[2:26])
        if block != BLOCK or fl != FLASH or ee != 0x10000:
            raise ReadError("another layout")
        return {"staging": bool(b[1] & 1), "writable": bool(b[1] & 2), "image_end": end, "stage_blocks": stage}

    def sums(self, blocks) -> dict:
        out, blocks = {}, sorted(blocks)
        while blocks:
            n = 1
            while n < min(16, len(blocks)) and blocks[n] == blocks[0] + n * BLOCK:
                n += 1
            b = self.ask(SUMS, struct.pack("<IB", blocks[0], n))
            if len(b) != 7 + 4 * n or struct.unpack("<IB", b[:5]) != (blocks[0], n):
                raise ReadError("sums")
            out.update(zip(blocks[:n], struct.unpack(f"<{n}I", b[7:])))
            blocks = blocks[n:]
        return out

    def block(self, addr: int, want: int) -> bytes:
        got, total = b"", None
        while total is None or len(got) < total:
            b = self.ask(READ, struct.pack("<IH", addr, len(got)))
            if len(b) < 13:
                raise ReadError("a short READ answer")
            a, fmt, length, crc, off = struct.unpack("<IBHIH", b[:13])
            if a != addr or off != len(got) or crc != want or total not in (None, length) or (length and len(b) <= 14):
                raise ReadError("the block changed, or the radio's buffer is not intact")
            total, got = length, got + b[14:]
        data = b"\xFF" * BLOCK if fmt == 2 else unlz4(got)
        if zlib.crc32(data) != want:
            raise ReadError("the block changed, or the radio's buffer is not intact")
        return data

    def image(self, known: bytes | None = None) -> bytes:
        """All blocks of one moment: the sums before and after must agree. SUMS reads the flash in small pieces on the task's stack, READ
        through the shared sector buffer (the one ST-02 asks about), so a damaged buffer shows as an error here and not as data."""
        self.info()
        before = self.sums(BLOCKS)
        img = bytearray(b"\xFF" * (BLOCKS[-1] + BLOCK))
        for a in BLOCKS:
            same = known is not None and zlib.crc32(known[a:a + BLOCK]) == before[a]
            img[a:a + BLOCK] = known[a:a + BLOCK] if same else self.block(a, before[a])
        if self.sums(BLOCKS) != before:
            raise ReadError("the configuration changed while it was read")
        return bytes(img)


# ---- the stored records (RadioFoundry core/codeplug/codeplug.c, codeplug_kv.c, codeplug_tag.c, m17_codeplug.c) ----

def le(b, o, n=2):
    return int.from_bytes(b[o:o + n], "little")


def bcd(v: int, digits: int):
    s = f"{v:0{digits}x}"
    return int(s) if len(s) == digits and s.isdigit() else None


def freq(b, o):
    v = bcd(le(b, o, 4), 8)
    return v * 10 if v else None


def field(b: bytes) -> bytes:
    n = next((i for i, c in enumerate(b) if c in (0, 0xFF)), len(b))
    return b[:n]


def name_ok(b: bytes) -> bool:
    """name_field_ok(): what the radio counts as a readable, not empty name."""
    t, i = field(b), 0
    if not t or any(c not in (0, 0xFF) for c in b[len(t):]):
        return False
    while i < len(t):
        c = t[i]
        if c & 0xF0 == 0xE0 and i + 2 < len(t) and t[i + 1] & 0xC0 == 0x80 and t[i + 2] & 0xC0 == 0x80 and (c & 15) << 12 | (t[i + 1] & 63) << 6 >= 0x800:
            i += 3
        elif 0x20 <= c <= 0x7E or 0x80 <= c <= 0x85 or 0xA0 <= c <= 0xFE:
            i += 1
        else:
            return False
    return True


def name(b: bytes) -> str:
    t, out, i = field(b), "", 0
    while i < len(t):
        s = t[i:i + 3]
        if len(s) == 3 and s[0] & 0xF0 == 0xE0 and s[1] & 0xC0 == 0x80 and s[2] & 0xC0 == 0x80:
            try:
                out, i = out + s.decode("utf-8"), i + 3
                continue
            except UnicodeDecodeError:
                pass
        out, i = out + (chr(t[i]) if not 0x7F <= t[i] < 0xA0 else "\N{REPLACEMENT CHARACTER}"), i + 1
    return out


def tone(v: int):
    """None, "123.0" (CTCSS, Hz), "D023N" or "D023I" (DCS, inverted). The radio reads a malformed one as none."""
    if v in (0, 0xFFFF):
        return None
    if v & 0x8000:
        d = f"{v & 0xFFF:03x}"
        return f"D{d}{'I' if v & 0x4000 else 'N'}" if all(c in "01234567" for c in d) else None
    n = None if v & 0x4000 else bcd(v, 4)
    return f"{n / 10:.1f}" if n and 300 <= n <= 3000 else None


def power_level(byte: int):
    """The five levels, 0..4; None: the radio's own setting (its default is level 1, 1 W)."""
    return None if byte == 0 else (min(byte - 1, 9) * 4 + 4) // 9


def power_byte(level) -> int:
    """What the radio stores for a level: 1, 3, 6, 8, 10."""
    return 0 if level is None else (level * 9 + 2) // 4 + 1


def name_check(raw: bytes) -> int:
    """FNV-1a of the 16 name octets, NUL padded, the halves XORed: ties a tag to its channel."""
    h = 0x811C9DC5
    for c in field(raw).ljust(16, b"\0"):
        h = (h ^ c) * 0x01000193 & 0xFFFFFFFF
    return h >> 16 ^ h & 0xFFFF


def settings_area(sec: bytes):
    """(state, {key: value}): the keyed settings area."""
    if sec == b"\xFF" * len(sec):
        return "empty", {}
    if sec[:4] != b"RFKV" or sec[4] == 0:
        return "bad", {}
    if sec[4] > 1:
        return "newer", {}
    hdr, n, keys = sec[5], le(sec, 6), {}
    data = sec[hdr:hdr + n]
    if hdr < 16 or hdr + n > len(sec) or zlib.crc32(data) != le(sec, 8, 4):
        return "bad", {}
    i = 0
    while i < n:
        if i + 4 > n or i + 4 + le(data, i + 2) > n:
            return "bad", {}
        keys.setdefault(le(data, i), data[i + 4:i + 4 + le(data, i + 2)])
        i += 4 + le(data, i + 2)
    return "valid", keys


def m17_address(v: int) -> str:
    if v == 0 or v >= 0xEE6B28000000:
        return "ALL"
    out = ""
    while v:
        v, d = divmod(v, 40)
        out += " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/."[d]
    return out.rstrip()


def decode(img: bytes) -> dict:
    good = bad = 0

    def count(raw):
        nonlocal good, bad
        good, bad = good + name_ok(raw), bad + (not name_ok(raw))
    state, keys = settings_area(img[0xE000:0xF000])
    channels = []
    for bank in range(8):
        base = 0x3780 if bank == 0 else FLASH + 0x7B1B0 + (bank - 1) * 7184
        for k in range(128):
            if not img[base + k // 8] >> k % 8 & 1:
                continue
            r, number = img[base + 16 + 56 * k:base + 72 + 56 * k], bank * 128 + k + 1
            rx, tx = freq(r, 0x10), freq(r, 0x14)
            if rx is None or tx is None:
                bad += r != b"\xFF" * 56
                continue
            count(r[:16])
            c = {"number": number, "name": name(r[:16]), "name_raw": field(r[:16]).hex(), "rx_hz": rx, "tx_hz": tx,
                 "mode": "dmr" if r[0x18] == 1 else "fm", "rx_only": bool(r[0x33] & 4), "bandwidth_khz": 25 if r[0x33] & 2 else 12.5,
                 "rx_tone": tone(le(r, 0x20)), "tx_tone": tone(le(r, 0x22)), "record": r.hex(),
                 "power_level": power_level(r[0x19]), "power_stored": r[0x19], "scan_skip": bool(r[0x33] & 0x20), "tot_s": r[0x1B] * 15}
            lvl = c["power_level"]
            c["power_name"] = None if lvl is None else (POWER_VHF if tx < 280_000_000 else POWER)[lvl]
            if c["mode"] == "dmr":
                c.update(color_code=r[0x2C] & 15, timeslot=2 if r[0x31] & 0x40 else 1, contact=le(r, 0x2E), rx_list=r[0x2B])
            tag = keys.get(0x0400 + number - 1)
            if tag and len(tag) >= (9 if tag[4:5] and tag[4] & 4 else 5) and tag[0] not in (0, 0xFF) and le(tag, 2) == name_check(r[:16]) and (tag[4] & 2 or (c["mode"] == "dmr" and c["rx_only"])):
                par = tag[9 if tag[4] & 4 else 5:]
                c.update(rx_only=not tag[4] & 1, kind=tag[0])
                if tag[0] == 6:
                    for k2 in ("color_code", "timeslot", "contact", "rx_list"):
                        c.pop(k2, None)
                    flags = par[0] if par else 0
                    c.update(mode="m17", tag=tag.hex(), bandwidth_khz=12.5, can=flags & 15, can_squelch=not flags & 16,
                             destination=m17_address(int.from_bytes(par[1:7], "big") if len(par) >= 7 else 0))
                else:
                    c["mode"] = "other"      # a kind these images do not run; `kind` says which
            elif tag:
                c["stale_tag"] = True
            channels.append(c)
    per = 80 if img[0x806F] <= 4 else 16
    zones, used = [], {c["number"] for c in channels}
    for s in range(68):
        r = img[0x8030 + s * (16 + 2 * per):0x8030 + (s + 1) * (16 + 2 * per)]
        if not img[0x8010 + s // 8] >> s % 8 & 1 or r == b"\xFF" * len(r):
            continue
        count(r[:16])
        if r[0] in (0, 0xFF):
            continue
        refs = []
        for i in range(per):
            if le(r, 16 + 2 * i) == 0:
                break
            refs.append(le(r, 16 + 2 * i))
        zones.append({"slot": s, "name": name(r[:16]), "name_raw": field(r[:16]).hex(), "channels": [n for n in refs if n in used],
                      "missing": [n for n in refs if n not in used]})
    contacts, base = [], FLASH + 0x87620
    for i in range(1024):
        r = img[base + 24 * i:base + 24 * i + 24]
        t = r[0x14]
        if r[0] == 0xFF or not (t <= 2 or (t & 0x80 and t & 0x7F not in (0, 0x7F))):
            continue
        c = {"index": i + 1, "name": name(r[:16]), "name_raw": field(r[:16]).hex()}
        if t & 0x80:
            c.update(kind=t & 0x7F)
            if t & 0x7F == 6:
                c.update(type="m17", address=m17_address(int.from_bytes(r[0x10:0x14] + r[0x15:0x17], "big")))
        else:
            ident = 0xFFFFFF if t == 2 else bcd(int.from_bytes(r[0x10:0x14], "big"), 8)
            if not ident or ident > 0xFFFFFF:
                continue
            c.update(type=("group", "private", "all_call")[t], id=ident)
        contacts.append(c)
    lists = []
    for i in range(76):
        n, r = img[FLASH + 0x8D620 + i], img[FLASH + 0x8D6A0 + 80 * i:FLASH + 0x8D6A0 + 80 * i + 80]
        if n in (0, 0xFF):
            continue
        if n > 33:
            bad += 1
        else:
            count(r[:16])
            lists.append({"index": i + 1, "name": name(r[:16]), "contacts": [le(r, 16 + 2 * k) for k in range(n - 1)]})
    call = field(keys.get(0x0A06, b"")[:10]).decode("ascii", "replace").rstrip()
    dmr = bcd(int.from_bytes(img[0xE8:0xEC], "big"), 8)
    # what the editor shows and could write back; not the settings area's other entries, nor the live VFO, which change in normal use
    content = [channels, per, zones, contacts, lists, call, img[0xE0:0xEC].hex()]
    digest = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"format": "m17link.radio_config", "version": 1, "source": "stored bytes; host-decoded", "digest": digest,
            # the radio shows nothing of it, and refuses edits, when bad records are more than a quarter of the good ones
            "shown_by_radio": bool(channels) and not (bad and bad * 4 > good), "records": {"good": good, "bad": bad},
            "zone_channels_max": per, "settings_area": {"state": state, "bytes": sum(4 + len(v) for v in keys.values()), "max": 4080,
                                                        "secrets": sum(0x300 <= k < 0x400 or 0x1900 <= k < 0x1D00 for k in keys)},
            "callsign": call or None, "radio_name": name(img[0xE0:0xE8]) or None, "dmr_id": dmr or None,
            "channels": channels, "zones": zones, "contacts": contacts, "rx_lists": lists}


def main(argv) -> int:
    if len(argv) != 2 or argv[1].startswith("-"):
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[1], "rb") as f:
        img = f.read()
    json.dump(decode(img.ljust(BLOCKS[-1] + BLOCK, b"\xFF")), sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
