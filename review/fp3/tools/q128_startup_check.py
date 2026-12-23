#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""What FP3's start-up checks would decide from a DM-32UV's data flash dump (q128.bin). Offline and read only: it opens the file
for reading, writes nothing, talks to no radio, and prints verdicts, counts and addresses, never the radio's contents.

    py q128_startup_check.py C:\\...\\backup\\read1\\q128.bin [more dumps]

It mirrors, for integration a04250e, core/storage/storage.c scan_region(), core/codeplug/codeplug.c codeplug_foreign() and the
header of core/codeplug/codeplug_kv.c. It predicts the decision about the dump; it is no test of a boot on hardware."""
import hashlib
import sys
import zlib

SIZE, SEC, BLANK = 0x1000000, 0x1000, 0xFF
EE, FL = 0x700000, 0x720000
RING, RING_LEN, J0, J1 = 0x711000, 0x8000, 0x719000, 0x71A000
KV = EE + 0xE000


def le32(b, at=0):
    return int.from_bytes(b[at:at + 4], "little")


def blank(b):
    return b.count(BLANK) == len(b)


def slot(r):
    """storage_slot_check: free, valid, torn or other"""
    if blank(r):
        return "free"
    if le32(r) != 0x5445534F:
        i = 0
        while i < 4 and r[i] == b"OSET"[i]:
            i += 1
        return "torn" if i < 4 and r[i] & b"OSET"[i] == b"OSET"[i] and blank(r[i + 1:]) else "other"
    n = r[10] | r[11] << 8
    return "valid" if le32(r, 252) == 0 and n <= 236 and le32(r, 12 + n) == zlib.crc32(r[:12 + n]) else "torn"


def region(d):
    """scan_region: (foreign, valid records of ours, things that are neither blank nor ours)"""
    ours = other = 0
    for a in range(RING, RING + RING_LEN, 256):
        s = slot(d[a:a + 256])
        ours += s == "valid"
        other += s == "other"
    j = d[J0:J0 + SEC]
    if not blank(j):
        header, valid, used = le32(j) == 0x4C4E4A4F, False, 17
        valid = header and le32(j, 12) == zlib.crc32(j[:12])
        if not header and le32(j) == 0x324E4A4F:
            n = le32(j, 8)
            valid = 0 < n <= SEC - 24 and zlib.crc32(j[24:24 + n], zlib.crc32(j[:12])) == le32(j, 12)
            header, used = True, 24 + n if valid else SEC
        ours += valid
        other += not header or not blank(j[used:])
    elif not blank(d[J1:J1 + SEC]):
        other += 1
    return other != 0 and ours == 0, ours, other


def name_ok(p):
    """name_field_ok and not empty"""
    n = 0
    while n < len(p) and p[n] not in (0, BLANK):
        n += 1
    if n == 0 or any(c not in (0, BLANK) for c in p[n:]):
        return False
    i = 0
    while i < n:
        c = p[i]
        if c & 0xF0 == 0xE0 and i + 2 < n and p[i + 1] & 0xC0 == 0x80 and p[i + 2] & 0xC0 == 0x80:
            if ((c & 0x0F) << 12 | (p[i + 1] & 0x3F) << 6 | p[i + 2] & 0x3F) >= 0x800:
                i += 3
                continue
        if not (0x20 <= c <= 0x7E or 0x80 <= c <= 0x85 or 0xA0 <= c <= 0xFE):
            return False
        i += 1
    return True


def freq_ok(p):
    digits = f"{le32(p):08x}"
    return digits.isdigit() and int(digits) != 0


def codeplug(d):
    """index_channels and index_evidence: (foreign, good records, bad records, sectors consulted)"""
    good = bad = 0
    seen = set()

    def read(a, n):
        seen.update(range(a // SEC * SEC, (a + n - 1) // SEC * SEC + 1, SEC))
        return d[a:a + n]

    def named(p):
        nonlocal good, bad
        if name_ok(p):
            good += 1
        else:
            bad += 1

    for bank in range(8):
        base = EE + 0x3780 if bank == 0 else FL + 0x7B1B0 + (bank - 1) * (16 + 128 * 56)
        bits = read(base, 16)
        for k in range(128):
            if not bits[k // 8] >> (k % 8) & 1:
                continue
            r = read(base + 16 + k * 56, 56)
            if freq_ok(r[0x10:]) and freq_ok(r[0x14:]):
                named(r[:16])
            else:
                bad += not blank(r)
    layout, bits = read(EE + 0x806F, 1)[0], read(EE + 0x8010, 9)
    size = 16 + 2 * (80 if layout <= 4 else 16)
    for z in range(68):
        if bits[z // 8] >> (z % 8) & 1:
            r = read(EE + 0x8030 + z * size, size)
            if not blank(r):
                named(r[:16])
    for i in range(76):
        n = read(FL + 0x8D620 + i, 1)[0]
        if n not in (0, BLANK):
            if n > 33:
                bad += 1
            else:
                named(read(FL + 0x8D6A0 + i * 80, 16))
    return bad != 0 and bad * 4 > good, good, bad, sorted(seen)


def keys_area(d):
    """the header of the kept-preference area: empty, valid, or anything else (then preferences are not saved)"""
    h = d[KV:KV + 16]
    if le32(h) != 0x564B4652:
        return "empty" if blank(h) else "not ours"
    hdr, n = h[5], h[6] | h[7] << 8
    if h[4] != 1 or hdr < 16 or hdr + n > SEC:
        return "not ours"
    body = d[KV + hdr:KV + hdr + n]
    if zlib.crc32(body) != le32(h, 8):
        return "not ours"
    at = 0
    while at < n:
        if n - at < 4 or (body[at + 2] | body[at + 3] << 8) > n - at - 4:
            return "not ours"
        at += 4 + (body[at + 2] | body[at + 3] << 8)
    return "valid"


def check(d):
    rf, ours, other = region(d)
    cf, good, bad, seen = codeplug(d)
    return {"region_foreign": rf, "ours": ours, "other": other, "codeplug_foreign": cf, "good": good, "bad": bad,
            "keys": keys_area(d), "codeplug_sectors": seen}


def report(path):
    with open(path, "rb") as f:
        d = f.read()
    print(f"\n{path}")
    if len(d) != SIZE:
        print(f"  NOT CHECKED: {len(d):,} bytes, a whole data flash dump is {SIZE:,}")
        return 2
    r = check(d)
    used = [f"0x{a:06X}" for a in r["codeplug_sectors"] if not blank(d[a:a + SEC])]
    print(f"  SHA-256 {hashlib.sha256(d).hexdigest()}")
    print(f"  1. settings ring and journal 0x711000-0x71AFFF: {'FOREIGN: nothing saved until claimed' if r['region_foreign'] else 'usable'}"
          f" ({r['ours']} valid records of ours, {r['other']} items that are neither blank nor ours)")
    print(f"  2. codeplug: {'FOREIGN: left alone, channels and preferences not kept' if r['codeplug_foreign'] else 'not judged foreign'}"
          f" ({r['good']} good records, {r['bad']} bad)")
    print(f"     sectors consulted: {len(r['codeplug_sectors'])}, of them not erased: {len(used)}" + (f" ({', '.join(used)})" if used else ""))
    keys = r["keys"] if not r["codeplug_foreign"] else "not looked at (the codeplug is foreign)"
    print(f"  3. kept preferences 0x{KV:06X}: {keys}")
    fine = not r["region_foreign"] and not r["codeplug_foreign"] and r["keys"] in ("empty", "valid")
    print("  PREDICTION: " + ("a first start would save settings, channels and preferences" if fine else "at least one of them would NOT be saved"))
    return 0 if fine else 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(max(report(p) for p in sys.argv[1:]))
