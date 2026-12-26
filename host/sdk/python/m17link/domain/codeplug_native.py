# SPDX-License-Identifier: MIT
"""The radio's stored records -> `m17link.radio_config` version 1 (Session 3's format).

Adapted from Session 3's reference `tools/fp3/radio_config.py` at 94806081; tests/fp31_studio compares the two on
the same synthetic memory. Stored bytes are reported as they are (`name_raw`, `record`, `tag`, `power_stored`);
nothing is corrected. Keys and secrets are counted and removed, never decoded."""
from __future__ import annotations

import hashlib
import json
import zlib

from .codeplug_wire import BLOCK, BLOCKS, FLASH, IMAGE_BYTES, SETTINGS_BLOCK

FORMAT, VERSION = "m17link.radio_config", 1
POWER = ("500mW", "1W", "2.5W", "5W", "8W")
POWER_VHF = POWER[:4] + ("9W",)
POWER_BYTES = (0, 1, 3, 6, 8, 10)           # what the radio itself writes; 11..255 read as full power
CHANNELS_AT = (0x3780, FLASH + 0x7B1B0)     # bank 0, then seven more banks
BANK_BYTES, RECORD = 7184, 56
ZONES_BITMAP, ZONES_AT, ZONE_LAYOUT_AT, ZONES = 0x8010, 0x8030, 0x806F, 68
CONTACTS_AT, CONTACTS, LIST_COUNTS_AT, LISTS_AT, LISTS = FLASH + 0x87620, 1024, FLASH + 0x8D620, FLASH + 0x8D6A0, 76
CALLSIGN_KEY, TAG_KEY = 0x0A06, 0x0400
M17_KIND = 6


def secret_key(k: int) -> bool:
    return 0x300 <= k < 0x400 or 0x1900 <= k < 0x1D00


def image_of(blocks: dict) -> bytes:
    img = bytearray(b"\xFF" * IMAGE_BYTES)
    for addr in BLOCKS:
        img[addr:addr + BLOCK] = blocks[addr]
    return bytes(img)


def le(b, o, n=2):
    return int.from_bytes(b[o:o + n], "little")


def bcd(v: int, digits: int):
    s = f"{v:0{digits}x}"
    return int(s) if len(s) == digits and s.isdigit() else None


def freq(b, o):
    v = bcd(le(b, o, 4), 8)
    return v * 10 if v else None


def field(b: bytes) -> bytes:
    return b[:next((i for i, c in enumerate(b) if c in (0, 0xFF)), len(b))]


def name_ok(b: bytes) -> bool:
    """What the radio counts as a readable, not empty name."""
    t, i = field(b), 0
    if not t or any(c not in (0, 0xFF) for c in b[len(t):]):
        return False
    while i < len(t):
        c = t[i]
        if c & 0xF0 == 0xE0 and i + 2 < len(t) and t[i + 1] & 0xC0 == 0x80 and t[i + 2] & 0xC0 == 0x80 \
                and (c & 15) << 12 | (t[i + 1] & 63) << 6 >= 0x800:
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
    """None, "123.0" (CTCSS, Hz), "D023N" or "D023I" (DCS). The radio reads a malformed one as none."""
    if v in (0, 0xFFFF):
        return None
    if v & 0x8000:
        d = f"{v & 0xFFF:03x}"
        return f"D{d}{'I' if v & 0x4000 else 'N'}" if all(c in "01234567" for c in d) else None
    n = None if v & 0x4000 else bcd(v, 4)
    return f"{n / 10:.1f}" if n and 300 <= n <= 3000 else None


def power_level(byte: int):
    """The five levels, 0..4; None: the radio's own setting."""
    return None if byte == 0 else (min(byte - 1, 9) * 4 + 4) // 9


def name_check(raw: bytes) -> int:
    """FNV-1a of the 16 name octets, NUL padded, the halves XORed: ties a tag to its channel."""
    h = 0x811C9DC5
    for c in field(raw).ljust(16, b"\0"):
        h = (h ^ c) * 0x01000193 & 0xFFFFFFFF
    return h >> 16 ^ h & 0xFFFF


def settings_area(sec: bytes):
    """(state, header length, data length, [(key, offset of the value, length)])."""
    if sec == b"\xFF" * len(sec):
        return "empty", 0, 0, []
    if sec[:4] != b"RFKV" or sec[4] == 0:
        return "bad", 0, 0, []
    if sec[4] > 1:
        return "newer", 0, 0, []
    hdr, n, entries = sec[5], le(sec, 6), []
    data = sec[hdr:hdr + n]
    if hdr < 16 or hdr + n > len(sec) or zlib.crc32(data) != le(sec, 8, 4):
        return "bad", 0, 0, []
    i = 0
    while i < n:
        if i + 4 > n or i + 4 + le(data, i + 2) > n:
            return "bad", 0, 0, []
        entries.append((le(data, i), hdr + i + 4, le(data, i + 2)))
        i += 4 + le(data, i + 2)
    return "valid", hdr, n, entries


# Passwords outside the settings area (image offsets; upstream docs/spec at the pinned 56417e3e, read by Session 7):
# the programming password, 8 bytes at EE 0x0100, and the boot PIN, 3 BCD bytes at EE 0x751C.
PASSWORD_WINDOWS = ((0x0100, 0x0108), (0x751C, 0x751F))
SERIAL_AT = (0x0098, 0x00A8)        # the radio's serial number: not a secret, but private; it stays and is said


def redact_passwords(blocks: dict) -> tuple[dict, int]:
    """(the blocks that changed, with the windows erased; how many windows held something)."""
    out, held = {}, 0
    for start, end in PASSWORD_WINDOWS:
        base = start & ~0xFFF
        block = out.get(base, blocks[base])
        a, b = start - base, end - base
        if block[a:b] != b"\xFF" * (b - a):
            held += 1
            out[base] = block[:a] + b"\xFF" * (b - a) + block[b:]
    return out, held


def redact_settings(sec: bytes) -> tuple[bytes, dict]:
    """The settings block without its secrets: secret values become zeros (the area's CRC follows), and so does
    anything left over behind the last entry. A block that cannot be parsed (damaged, newer) is not kept at all."""
    state, hdr, n, entries = settings_area(sec)
    if state == "empty":
        return sec, {"secrets": 0, "leftover": False, "dropped": False}
    if state != "valid":
        marker = b"RFKV\x02" if state == "newer" else b"\x00" * 5        # still reads as `newer` or `bad`
        return marker.ljust(len(sec), b"\xFF"), {"secrets": None, "leftover": False, "dropped": True}
    out, secrets = bytearray(sec), set()                # distinct keys, as Session 3 counts
    for key, off, length in entries:
        if secret_key(key):
            secrets.add(key)
            out[off:off + length] = bytes(length)
    tail = bytes(out[hdr + n:])
    leftover = tail != b"\xFF" * len(tail)
    out[hdr + n:] = b"\xFF" * len(tail)
    if secrets:
        out[8:12] = zlib.crc32(out[hdr:hdr + n]).to_bytes(4, "little")
    return bytes(out), {"secrets": len(secrets), "leftover": leftover, "dropped": False}


def contact_record(img: bytes, index: int) -> bytes:
    return img[CONTACTS_AT + 24 * (index - 1):CONTACTS_AT + 24 * index]


def contact_timeslot(record: bytes) -> int | None:
    """Byte 0x17 of a DMR contact (S8-10): bit 0 set is no timeslot, else bit 1 is slot 2 and clear is slot 1, as
    the firmware's own code reads it (test_codeplug_real_firmware.py). Kept outside `decode`, whose output is Session
    3's frozen `radio_config` 1. None: no timeslot, or not a DMR contact."""
    if record[0x14] > 2 or record[0x17] & 1:
        return None
    return 2 if record[0x17] & 2 else 1


def m17_address(v: int) -> str:
    if v == 0 or v >= 0xEE6B28000000:
        return "ALL"
    out = ""
    while v:
        v, d = divmod(v, 40)
        out += " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/."[d]
    return out.rstrip()


def channel_slot(number: int) -> tuple[int, int, int]:
    """(bitmap byte, bit, record offset) of channel `number` (1..1024)."""
    bank, k = divmod(number - 1, 128)
    base = CHANNELS_AT[0] if bank == 0 else CHANNELS_AT[1] + (bank - 1) * BANK_BYTES
    return base + k // 8, k % 8, base + 16 + RECORD * k


def decode(img: bytes) -> dict:
    good = bad = 0

    def count(raw):
        nonlocal good, bad
        good, bad = good + name_ok(raw), bad + (not name_ok(raw))
    sec = img[SETTINGS_BLOCK:SETTINGS_BLOCK + BLOCK]
    state, _hdr, _n, entries = settings_area(sec)
    keys: dict[int, bytes] = {}
    for key, off, length in entries:
        keys.setdefault(key, sec[off:off + length])
    channels = []
    for number in range(1, 1025):
        byte, bit, at = channel_slot(number)
        if not img[byte] >> bit & 1:
            continue
        r = img[at:at + RECORD]
        rx, tx = freq(r, 0x10), freq(r, 0x14)
        if rx is None or tx is None:
            bad += r != b"\xFF" * RECORD
            continue
        count(r[:16])
        c = {"number": number, "name": name(r[:16]), "name_raw": field(r[:16]).hex(), "rx_hz": rx, "tx_hz": tx,
             "mode": "dmr" if r[0x18] == 1 else "fm", "rx_only": bool(r[0x33] & 4),
             "bandwidth_khz": 25 if r[0x33] & 2 else 12.5, "rx_tone": tone(le(r, 0x20)), "tx_tone": tone(le(r, 0x22)),
             "record": r.hex(), "power_level": power_level(r[0x19]), "power_stored": r[0x19],
             "scan_skip": bool(r[0x33] & 0x20), "tot_s": r[0x1B] * 15}
        lvl = c["power_level"]
        c["power_name"] = None if lvl is None else (POWER_VHF if tx < 280_000_000 else POWER)[lvl]
        if c["mode"] == "dmr":
            c.update(color_code=r[0x2C] & 15, timeslot=2 if r[0x31] & 0x40 else 1, contact=le(r, 0x2E), rx_list=r[0x2B])
        tag = keys.get(TAG_KEY + number - 1)
        # codeplug_tag.c parse(): a tag that announces a fallback channel and is cut before it ends is no tag at all
        if tag and len(tag) >= (9 if tag[4:5] and tag[4] & 4 else 5) and tag[0] not in (0, 0xFF) and le(tag, 2) == name_check(r[:16]) \
                and (tag[4] & 2 or (c["mode"] == "dmr" and c["rx_only"])):
            par = tag[9 if tag[4] & 4 else 5:]
            c.update(rx_only=not tag[4] & 1, kind=tag[0])
            if tag[0] == M17_KIND:
                for k in ("color_code", "timeslot", "contact", "rx_list"):
                    c.pop(k, None)
                flags = par[0] if par else 0
                c.update(mode="m17", tag=tag.hex(), bandwidth_khz=12.5, can=flags & 15, can_squelch=not flags & 16,
                         destination=m17_address(int.from_bytes(par[1:7], "big") if len(par) >= 7 else 0))
            else:
                c["mode"] = "other"          # a kind these images do not run; `kind` says which
        elif tag:
            c["stale_tag"] = True
        channels.append(c)
    per = 80 if img[ZONE_LAYOUT_AT] <= 4 else 16
    zones, used = [], {c["number"] for c in channels}
    for s in range(ZONES):
        size = 16 + 2 * per
        r = img[ZONES_AT + s * size:ZONES_AT + (s + 1) * size]
        if not img[ZONES_BITMAP + s // 8] >> s % 8 & 1 or r == b"\xFF" * len(r):
            continue
        count(r[:16])
        if r[0] in (0, 0xFF):
            continue
        refs = []
        for i in range(per):
            if le(r, 16 + 2 * i) == 0:
                break
            refs.append(le(r, 16 + 2 * i))
        zones.append({"slot": s, "name": name(r[:16]), "name_raw": field(r[:16]).hex(),
                      "channels": [n for n in refs if n in used], "missing": [n for n in refs if n not in used]})
    contacts = []
    for i in range(CONTACTS):
        r = img[CONTACTS_AT + 24 * i:CONTACTS_AT + 24 * i + 24]
        t = r[0x14]
        if r[0] == 0xFF or not (t <= 2 or (t & 0x80 and t & 0x7F not in (0, 0x7F))):
            continue
        c = {"index": i + 1, "name": name(r[:16]), "name_raw": field(r[:16]).hex()}
        if t & 0x80:
            c.update(kind=t & 0x7F)
            if t & 0x7F == M17_KIND:
                c.update(type="m17", address=m17_address(int.from_bytes(r[0x10:0x14] + r[0x15:0x17], "big")))
        else:
            ident = 0xFFFFFF if t == 2 else bcd(int.from_bytes(r[0x10:0x14], "big"), 8)
            if not ident or ident > 0xFFFFFF:
                continue
            c.update(type=("group", "private", "all_call")[t], id=ident)
        contacts.append(c)
    lists = []
    for i in range(LISTS):
        n, r = img[LIST_COUNTS_AT + i], img[LISTS_AT + 80 * i:LISTS_AT + 80 * i + 80]
        if n in (0, 0xFF):
            continue
        if n > 33:
            bad += 1
        else:
            count(r[:16])
            lists.append({"index": i + 1, "name": name(r[:16]),
                          "contacts": [le(r, 16 + 2 * k) for k in range(n - 1)]})
    call = field(keys.get(CALLSIGN_KEY, b"")[:10]).decode("ascii", "replace").rstrip()
    dmr = bcd(int.from_bytes(img[0xE8:0xEC], "big"), 8)
    content = [channels, per, zones, contacts, lists, call, img[0xE0:0xEC].hex()]
    digest = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"format": FORMAT, "version": VERSION, "source": "stored bytes; host-decoded", "digest": digest,
            "shown_by_radio": bool(channels) and not (bad and bad * 4 > good), "records": {"good": good, "bad": bad},
            "zone_channels_max": per,
            "settings_area": {"state": state, "bytes": sum(4 + len(v) for v in keys.values()), "max": 4080,
                              "secrets": sum(secret_key(k) for k in keys)},
            "callsign": call or None, "radio_name": name(img[0xE0:0xE8]) or None, "dmr_id": dmr or None,
            "channels": channels, "zones": zones, "contacts": contacts, "rx_lists": lists}
