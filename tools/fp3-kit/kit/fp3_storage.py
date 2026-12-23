# SPDX-License-Identifier: MIT
"""What the firmware will find in a DM-32UV's data flash, from a backup of it. Reads bytes, changes nothing.

A port, rule for rule, of what RadioFoundry 56417e3e decides at a start (M17Link's overlays do not change these functions):
  core/storage/storage.c      storage_slot_check, scan_region    the settings ring and the journal: ours, or foreign (nothing is written)
  core/codeplug/codeplug.c    index_channels, index_evidence, codeplug_foreign, name_field_ok      the channels, zones and lists
  core/codeplug/codeplug_kv.c the codeplug's settings area (M17Link keeps its own preferences there)
  boards/dm32/board.c         the addresses
tests/fp3_kit/test_storage.py compares it with that C code, compiled, on the same flash images.
"""
import struct
import zlib

SIZE, SECTOR = 16 << 20, 4096
SETTINGS, SETTINGS_SIZE, JOURNAL = 0x711000, 0x8000, 0x719000
EE, FL = 0x700000, 0x720000                     # the open-firmware "EEPROM" and "flash" images
KV = EE + 0xE000
SLOT, HDR, COMMIT = 256, 12, 252
P_DATA, P_MARK_ALL, J_DONE = 24, 20, 16
OURS, FOREIGN = "OURS", "FOREIGN"


def le16(b, o=0):
    return struct.unpack_from("<H", b, o)[0]


def le32(b, o=0):
    return struct.unpack_from("<I", b, o)[0]


def crc(b):
    return zlib.crc32(b) & 0xFFFFFFFF


def blank(b):
    return not b.strip(b"\xff")


def slot_check(r):
    """FREE, VALID, TORN (ours, a save that was cut) or OTHER"""
    if blank(r):
        return "FREE"
    if r[:4] != b"OSET":
        i = 0
        while i < 4 and r[i] == b"OSET"[i]:
            i += 1
        if r[i] & b"OSET"[i] != b"OSET"[i]:
            return "OTHER"
        return "TORN" if blank(r[i + 1:]) else "OTHER"
    n = le16(r, 10)
    if le32(r, COMMIT) != 0 or n > COMMIT - HDR - 4 or le32(r, HDR + n) != crc(r[:HDR + n]):
        return "TORN"
    return "VALID"


def scan_region(q):
    """scan_region: {'verdict', slot counts, journal state, what a first start would write}"""
    slots = [slot_check(q[a:a + SLOT]) for a in range(SETTINGS, SETTINGS + SETTINGS_SIZE, SLOT)]
    n = {k.lower(): slots.count(k) for k in ("FREE", "VALID", "TORN", "OTHER")}
    j0, j1 = q[JOURNAL:JOURNAL + SECTOR], q[JOURNAL + SECTOR:JOURNAL + 2 * SECTOR]
    ours, other, journal = n["valid"] > 0, n["other"], "blank"
    if not blank(j0):
        hdr = j0[:4] == b"OJNL"
        valid = hdr and le32(j0, 12) == crc(j0[:12])
        used = J_DONE + 1
        if not hdr and j0[:4] == b"OJN2":
            length = le32(j0, 8)
            good = 0 < length <= SECTOR - P_DATA and crc(j0[:12] + j0[P_DATA:P_DATA + length]) == le32(j0, 12)
            used = P_DATA + length if good else SECTOR
            hdr, valid = True, good
        ours = ours or valid
        journal = "ours" if valid else "ours, cut short" if hdr else "not ours"
        if not hdr or not blank(j0[used:]):
            other += 1
            journal = "not ours" if not hdr else journal + ", with other bytes after it"
        pending = valid and (j0[P_MARK_ALL] == 0xFF if j0[:4] == b"OJN2" else j0[J_DONE] == 0xFF)
        if pending:
            journal += ", a write not finished"
    else:
        pending = False
        if not blank(j1):
            other += 1
            journal = "header blank, but the copy sector is not"
    verdict = FOREIGN if other and not ours else OURS
    return dict(n, verdict=verdict, foreign=other, journal=journal, records=ours,
                marks=verdict == OURS and not ours and n["free"] > 0, replays=verdict == OURS and pending)


def name_ok(p):
    """name_field_ok: (valid, empty)"""
    n = 0
    while n < len(p) and p[n] not in (0, 0xFF):
        n += 1
    if any(c not in (0, 0xFF) for c in p[n:]):
        return False, n == 0
    i = 0
    while i < n:
        c = p[i]
        if c & 0xF0 == 0xE0 and i + 2 < n and p[i + 1] & 0xC0 == 0x80 and p[i + 2] & 0xC0 == 0x80:
            if ((c & 0x0F) << 12 | (p[i + 1] & 0x3F) << 6 | p[i + 2] & 0x3F) >= 0x800:
                i += 3
                continue
        if not (0x20 <= c <= 0x7E or 0x80 <= c <= 0x85 or 0xA0 <= c <= 0xFE):
            return False, False
        i += 1
    return True, n == 0


def frequency(p):
    s = "%08x" % le32(p)
    return s.isdigit() and int(s) != 0


def evidence(q):
    """index_channels and index_evidence: {'channels', 'good', 'bad', 'foreign'}"""
    good = bad = channels = 0

    def named(p):
        nonlocal good, bad
        ok, empty = name_ok(p)
        if ok and not empty:
            good += 1
        else:
            bad += 1

    for bank in range(8):
        at = EE + 0x3780 if bank == 0 else FL + 0x7B1B0 + (bank - 1) * (16 + 128 * 56)
        for k in range(128):
            if not q[at + k // 8] >> (k % 8) & 1:
                continue
            r = q[at + 16 + k * 56:at + 16 + (k + 1) * 56]
            if frequency(r[0x10:0x14]) and frequency(r[0x14:0x18]):
                channels += 1
                named(r[:16])
            elif not blank(r):
                bad += 1
    rec = 16 + 2 * (80 if q[EE + 0x806F] <= 4 else 16)
    for slot in range(68):
        a = EE + 0x8030 + slot * rec
        if q[EE + 0x8010 + slot // 8] >> (slot % 8) & 1 and not blank(q[a:a + rec]):
            named(q[a:a + 16])
    for i in range(76):
        n = q[FL + 0x8D620 + i]
        if n in (0, 0xFF):
            continue
        if n > 33:
            bad += 1
        else:
            named(q[FL + 0x8D6A0 + i * 80:FL + 0x8D6A0 + i * 80 + 16])
    return {"channels": channels, "good": good, "bad": bad, "foreign": bad != 0 and bad * 4 > good}


def kv_state(q):
    """the codeplug's settings area: EMPTY, VALID, NEWER or BAD"""
    h = q[KV:KV + 16]
    if h[:4] != b"RFKV":
        return "EMPTY" if blank(h) else "BAD"
    if h[4] != 1:
        return "NEWER" if h[4] > 1 else "BAD"
    hdr, n = h[5], le16(h, 6)
    if hdr < 16 or hdr + n > SECTOR:
        return "BAD"
    data = q[KV + hdr:KV + hdr + n]
    if crc(data) != le32(h, 8):
        return "BAD"
    at = 0
    while at < n:
        if n - at < 4 or le16(data, at + 2) > n - at - 4:
            return "BAD"
        at += 4 + le16(data, at + 2)
    return "VALID"


def used_sectors(q, first, end):
    return sum(1 for a in range(first, end, SECTOR) if not blank(q[a:a + SECTOR]))


def analyse(q):
    """one data flash (16 MiB). 'kind' of each area: BLANK, RADIOFOUNDRY, FOREIGN or AMBIGUOUS (corrupted, or not clearly anybody's)"""
    if len(q) != SIZE:
        raise ValueError(f"a whole data flash is {SIZE} bytes, this is {len(q)}")
    s, e, k = scan_region(q), evidence(q), kv_state(q)
    if s["verdict"] == FOREIGN:
        sk = "FOREIGN"
    elif s["foreign"] or s["torn"] or "cut short" in s["journal"]:
        sk = "AMBIGUOUS"
    else:
        sk = "RADIOFOUNDRY" if s["records"] else "BLANK"
    images = used_sectors(q, EE, EE + 0x10000) + used_sectors(q, FL, 0xF00000)
    if e["foreign"]:
        ck = "FOREIGN"
    elif e["good"] and not e["bad"]:
        ck = "RADIOFOUNDRY"
    elif e["good"] or e["bad"] or images:
        ck = "AMBIGUOUS"
    else:
        ck = "BLANK"
    # the firmware does not read the settings area of a foreign codeplug
    pk = {"EMPTY": "BLANK", "VALID": "RADIOFOUNDRY"}.get(k, "AMBIGUOUS")
    return {"settings": dict(s, kind=sk), "codeplug": dict(e, kind=ck, used_sectors=images), "preferences": {"state": k, "kind": pk},
            "claim_required": s["verdict"] == FOREIGN,
            "other": {"calibration copy 0x710000": used_sectors(q, 0x710000, 0x711000), "0x71B000-0x71FFFF": used_sectors(q, 0x71B000, FL),
                      "native codeplug 0xF00000": used_sectors(q, 0xF00000, SIZE)}}


def report(x):
    """the lines the kit prints: what the areas hold, then what follows from it"""
    s, c, p = x["settings"], x["codeplug"], x["preferences"]
    out = ["What is in the data flash:",
           f"  settings ring and journal 0x711000-0x71AFFF: {s['kind']}  (records {s['valid']} ours, {s['torn']} cut short, {s['other']} not ours; journal: {s['journal']})",
           f"  channels, zones, lists 0x700000 and 0x720000: {c['kind']}  ({c['channels']} channels; {c['good']} records that fit, {c['bad']} that do not; {c['used_sectors']} sectors not blank)",
           f"  M17Link preferences 0x70E000: {p['kind']}  (area {p['state']})"]
    out += [f"  {name}: {'blank' if not n else f'{n} sectors not blank'}" for name, n in x["other"].items()]
    out.append("")
    out.append("What the firmware will do:")
    if x["claim_required"]:
        out += ["  STORAGE CLAIM REQUIRED to save anything. The firmware sees another firmware's data where it keeps its settings.",
                "  - first start: built-in defaults; nothing is erased or written",
                "  - settings: NOT saved; every change is lost at power-off",
                "  - channels, contacts, CPS writes: NOT saved (they go through the same journal)",
                "  - TX inhibit: a choice is NOT kept; every start takes the firmware's default again. Check it after every start, use a dummy load",
                "  - a claim erases 0x711000-0x71AFFF and needs the owner's separate approval. This kit does not do it"]
    else:
        out += ["  No storage claim is needed: the firmware takes this region as its own.",
                "  - first start: " + ("writes a 16-byte ownership mark into the settings ring; " if s["marks"] else "") +
                ("FINISHES an unfinished write found in the journal; " if s["replays"] else "") + ("settings from the stored records" if s["valid"] else "built-in defaults"),
                "  - settings: saved",
                "  - TX inhibit: " + ("as the newest stored record has it (not read here); check it in the menu before connecting an antenna" if s["valid"] else
                                      "nothing is stored yet, so the firmware's default. Check it in the menu after the first start; use a dummy load until you have seen it on after a restart")]
        if c["foreign"]:
            out += ["  - channels: the built-in set is shown. The first channel or contact write is held and the radio asks what to do with the other",
                    "    firmware's codeplug. Either answer writes over parts of it ('start new' clears it). Preferences of M17Link are not saved until then"]
        elif c["channels"]:
            out += [f"  - channels: the {c['channels']} stored channels are shown; changes are saved"]
        else:
            out += ["  - channels: the built-in set is shown; the first edit stores it, clearing the channel, zone and list tables"
                    + (" - over data that is there now, WITHOUT asking" if c["used_sectors"] else "")]
        if p["kind"] == "AMBIGUOUS":
            out.append("  - M17Link preferences: NOT saved (the area holds something else; the firmware leaves it alone)")
        elif not c["foreign"]:
            out.append("  - M17Link preferences: saved")
    if s["kind"] == "AMBIGUOUS":
        out.append("  Note: cut or foreign bytes beside our records. The firmware still takes the region; keep the backup")
    out.append("  A rollback writes the program flash only. What the firmware wrote to the data flash stays; this kit cannot write the data flash back.")
    out.append("  How the maker's firmware reads it after such a write is not verified.")
    return out
