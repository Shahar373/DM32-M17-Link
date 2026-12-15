#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""DM-32UV external (data) flash ownership map, Phase 18A. STATIC ANALYSIS of source and documents only.

One source of truth for docs/phase18a/FLASH_OWNERSHIP.md, the offline backup analyzer and the dashboard. Nothing in
it was measured on a radio. Run it to write research/storage/ownership_map.json.

Sources (pinned in firmware/upstream.lock):
  RF  = RadioFoundry main 606f3fe3a963dd30a3a56be5a435a959af53a0da
  PR  = RadioFoundry PR 1593 head 56417e3ea1660122d5911e94bd4f761efbc46b74 (identical flash map in board.c)
  ML  = this repository at the Phase 18A base (develop 237bc1c)

Classifications (the brief's five):
  CONFIRMED USED             a documented owner and content
  CONFIRMED RESERVED         a documented owner that keeps it for a purpose or forbids use, content optional
  POTENTIALLY USED           documents say something may live there, or two documents disagree
  UNKNOWN                    no document says anything
  CANDIDATE FOR FUTURE REVIEW  could host M17Link storage only after the listed upstream and owner steps; NOT free
An erased-looking range is never classified free. No range in this map is free.
"""
import json
import os
import sys

CU, CR, PU, UK, CF = ("CONFIRMED USED", "CONFIRMED RESERVED", "POTENTIALLY USED", "UNKNOWN",
                      "CANDIDATE FOR FUTURE REVIEW")
HIGH, MED, LOW = "HIGH", "MEDIUM", "LOW"

HW = "RF docs/spec/hardware-dm32.md"
OFW = "RF docs/spec/open-firmware-cps.md"

CHIP = {
    "capacity_bytes": 0x1000000,
    "evidence": [
        {"claim": "16 MiB SPI NOR, 24-bit addressing; any part whose JEDEC capacity code the driver knows (0x18)",
         "source": "RF platform/hrc7000/flash_spi0.c:3,71-74; RF drivers/flash/spi_nor/spi_nor.c:98-100; "
                   "spi_nor.h:21 (SPI_NOR_MAX_SIZE 0x1000000)", "confidence": HIGH},
        {"claim": "Accepted JEDEC IDs: GD25Q128 C8 40 18, Puya PY25Q128HA 85 20 18, Winbond W25Q128 EF 40 18, "
                  "Boya 68 40 18", "source": "RF boards/dm32/board.toml:119-121 ([hil] flash_jedec)",
         "confidence": HIGH},
        {"claim": "The M17-Link radio reported 85 20 18 (Puya)", "source":
         "ML docs/hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md (operator note, earlier phase); RF hardware-dm32.md "
         "10 still marks the Puya ID 'unverified'", "confidence": MED},
        {"claim": "Contradiction: hardware-dm32.md 16 item 11 says the driver accepts only JEDEC part 0x4018 so "
                  "Puya radios fail flash init; the pinned driver accepts any known capacity code. The trap table "
                  "is stale", "source": HW + " section 16 row 11 vs RF platform/hrc7000/flash_spi0.c:71-79",
         "confidence": HIGH},
    ],
}

GEOMETRY = {
    "erase_unit_bytes": 4096, "page_bytes": 256, "program": "any length, split at 256-byte pages by the driver",
    "address_bytes": 3,
    "evidence": [
        {"claim": "RadioFoundry erases only 4 KB sectors (command 0x20); 32/64 KB block erases are never used",
         "source": "RF drivers/flash/spi_nor/spi_nor.c:12,155; spi_nor.h:20; RF core/storage/storage.h:16 "
                   "(STORAGE_SECTOR 4096)", "confidence": HIGH},
        {"claim": "Page program 0x02 up to 256 bytes within one page; the driver splits at page boundaries",
         "source": "RF drivers/flash/spi_nor/spi_nor.c:11,138-141; spi_nor.h:19", "confidence": HIGH},
        {"claim": "Timing: page program <= 3 ms (driver waits 10 ms); 4 KB erase about 400 ms worst (driver waits "
                  "600 ms). Endurance 100k cycles per sector is a datasheet-class planning figure, not measured",
         "source": HW + " section 10 table; ML docs/memory/EXTERNAL_FLASH.md 6.2", "confidence": MED},
        {"claim": "Writes and erases below 0x700000 are refused in the driver (write floor set by the board)",
         "source": "RF platform/hrc7000/flash_spi0.c:98-118; RF boards/dm32/board.c:266", "confidence": HIGH},
        {"claim": "Security registers: three 256-byte registers (0x48); no DM-32 data known there",
         "source": HW + " section 10", "confidence": MED},
        {"claim": "Number of partial programs allowed per page (NOP) for the fitted part: not documented in the "
                  "trees", "source": "none", "confidence": LOW},
    ],
}

# (start, end exclusive, name, class, owner, evidence, sources, confidence, compatibility, validation)
R = []


def region(start, end, name, cls, owner, evidence, sources, conf, compat, validate):
    R.append({"start": start, "end": end, "name": name, "class": cls, "owner": owner, "evidence": evidence,
              "sources": sources, "confidence": conf, "compatibility": compat, "validation": validate})


STOCK_RULE = ("Below the write floor: RadioFoundry's driver refuses writes; the stock firmware and its CPS own it. "
              "A return to stock firmware rewrites it freely")

region(0x000000, 0x001000, "Stock firmware data (undocumented contents)", CU, "stock firmware",
       "Listed as 'the radio's own data, never write'", [HW + " 10.1 row 1"], MED, STOCK_RULE,
       "Contents of a stock backup can be compared across two backups (changes between them) offline")
region(0x001000, 0x0C9000, "Stock codeplug translation layer, 200 x 4 KB pages; factory calibration is the page "
       "whose last byte is 2", CU, "stock firmware (factory calibration)",
       "Pages carry a logical block ID in their last byte; calibration page found by scanning; protected range in "
       "board.toml; ML notes put the calibration page at 0x0B3000 on the M17-Link radio",
       [HW + " 10.1, 11.1", "RF boards/dm32/board.toml:56-60 ([[flash.protect]])",
        "ML docs/hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md (0x0B3000)"], HIGH,
       "Never written by anyone but the stock CPS. Losing the calibration page loses the radio's factory tuning",
       "Offline: the analyzer locates the page tagged 2 in a backup (offset only, no contents)")
region(0x0C9000, 0x14A000, "Stock firmware data", CU, "stock firmware", "'the radio's own data'",
       [HW + " 10.1"], MED, STOCK_RULE, "Offline comparison of two stock backups")
region(0x14A000, 0x150000, "Gap between stock data and the boot image (24 KB)", UK, "not documented",
       "hardware-dm32.md lists 0x0C9000-0x149FFF and then 0x150000; the 6 sectors between are in no table "
       "(earlier ML maps did not list this gap)", [HW + " 10.1"], LOW, STOCK_RULE + ". Treat as stock-owned",
       "Offline: observe in backups only; contents do not prove ownership")
region(0x150000, 0x176000, "Stock boot image", CU, "stock firmware", "'boot image, never write'", [HW + " 10.1"],
       MED, STOCK_RULE, "Offline: compare against a second backup")
region(0x176000, 0x180000, "Gap after the boot image (40 KB)", UK, "not documented",
       "No row covers 0x176000-0x17FFFF", [HW + " 10.1", "ML docs/memory/EXTERNAL_FLASH.md 2"], LOW,
       STOCK_RULE + ". Treat as stock-owned", "Offline observation only")
region(0x180000, 0x278000, "Stock firmware data, several regions", CU, "stock firmware", "'several regions'",
       [HW + " 10.1"], MED, STOCK_RULE, "Offline comparison of two stock backups")
region(0x278000, 0x27F000, "Overlap: 'radio's own data' (to 0x27EFFF) vs contact database (from 0x278000)", PU,
       "stock firmware (which structure is unclear)",
       "Two rows of the same table overlap by 28 KB: a contradiction in the source",
       [HW + " 10.1 rows 5 and 6"], LOW, STOCK_RULE, "Offline: look for contact records in a stock backup")
region(0x27F000, 0x6DC000, "Stock contact database (50,000 entries)", CU, "stock firmware",
       "'contact database (50 000 entries)'", [HW + " 10.1"], MED, STOCK_RULE + ". Holds personal data",
       "Offline only, and never displayed by the analyzer")
region(0x6DC000, 0x700000, "Stock firmware, purpose undocumented (likely recordings / extended contacts)", PU,
       "stock firmware", "'the radio's own, purpose undocumented ... the original firmware may overwrite anything "
       "here' (the row runs to 0xFFFFFF)", [HW + " 10.1 row 7", OFW + " 7.4 'Collision with the radio's own "
       "firmware'"], LOW, STOCK_RULE + ". Below the floor: unusable without changing the driver",
       "Offline: stock backups before and after a stock recording (owner's choice)")
region(0x700000, 0x70B000, "Open-firmware EEPROM image: device info, settings, DTMF, APRS, channels 1-128, LUCZ, "
       "radio settings block, boot PIN block, VFOs, zones (to 0xAEF0)", CU, "RadioFoundry (open-firmware CPS)",
       "EEPROM image map; HR_C7000 physical offset +0x700000; board.c openfw_eeprom",
       [OFW + " 7.1, 7.2, 7.4", "RF boards/dm32/board.c:256"], HIGH,
       "qdmr and the Codeplug Editor read and write it. Also inside the stock firmware's 'may overwrite' range",
       "Offline: zone table and records parse; boot PIN bytes are never displayed")
region(0x70B000, 0x70E000, "EEPROM image growth room for the open-firmware layout (12 KB)", CR, "RadioFoundry",
       "'0xB000-0xDFFF (12 KB) is left for that [a longer zone table]'. The Phase 16.1 audit named this range the "
       "default M17Link candidate: that is withdrawn here (it is RadioFoundry's reserve)",
       ["RF docs/spec/codeplug-settings.md:25-26", "ML docs/phase16-1/EXTERNAL_FLASH_AUDIT.md R1 (superseded)"],
       HIGH, "A longer open-firmware zone table would grow into it", "None needed to reject it")
region(0x70E000, 0x70F000, "RFKV codeplug settings area (keyed settings)", CU, "RadioFoundry",
       "Magic 'RFKV', version, data length, CRC-32; one journaled sector",
       ["RF docs/spec/codeplug-settings.md:17,40-49", OFW + " 7.2 row 0xE000"], HIGH,
       "Unknown keys are kept by every reader: the natural home of small M17Link settings, by upstream agreement",
       "Offline: the analyzer checks the RFKV magic and CRC")
region(0x70F000, 0x710000, "RFKV continuation reserve", CR, "RadioFoundry",
       "'0xF000-0xFFFF is left for the area's first continuation'", ["RF docs/spec/codeplug-settings.md:26"], HIGH,
       "Used when the key area outgrows one sector", "None")
region(0x710000, 0x711000, "Decoded calibration copy (0x175 bytes) left by earlier firmware", CR,
       "protected: no tool writes it", "Read only as a fallback when no factory page is found; protected range",
       ["RF boards/dm32/board.toml:62-66", "RF boards/dm32/board.c:296", HW + " 10.1 last row"], HIGH,
       "Never written", "Offline: header 00 40 00 47 FF FF FF FF presence only")
region(0x711000, 0x719000, "RadioFoundry settings ring (8 sectors, 16 x 256-byte 'OSET' slots each)", CU,
       "RadioFoundry", "Records with sequence, layout, CRC-32, commit word last; foreign-region guard",
       ["RF boards/dm32/board.c:251-252", "RF docs/spec/settings-store.md 2, 5", "RF core/storage/storage.h:55-59"],
       HIGH, "Layout owned upstream: M17Link must not add fields without the maintainers",
       "Offline: count valid OSET records and the sequence range")
region(0x719000, 0x71B000, "RadioFoundry sector journal J0/J1", CU, "RadioFoundry",
       "'OJNL'/'OJN2' header, replayed at boot", ["RF boards/dm32/board.c:253", "RF docs/spec/settings-store.md 4"],
       HIGH, "A pending journal entry rewrites a codeplug sector at the next boot", "Offline: journal state")
region(0x71B000, 0x71E000, "Satellite TLE store (3 sectors) when CONFIG_SATELLITE_TLE=y", CR, "RadioFoundry",
       "Mapped only when the feature is built; upstream default is y with the debug link; M17Link's profile line "
       "sets it n", ["RF boards/dm32/board.c:254-255", "RF config/features.mk:370", "RF core/satellite/store.c:3",
                     "ML firmware/scripts/build_profiles.sh:16"], HIGH,
       "An upstream build or another profile uses it; data written there earlier stays",
       "Offline: look for the store's records; upstream decision required for any other use")
region(0x71E000, 0x720000, "Stub data-flash write-test range (8 KB)", CR, "RadioFoundry tools (stub)",
       "board.toml write_test 0x71E000, 0x2000; 'it looks free, it is not'",
       ["RF boards/dm32/board.toml:93-95", "ML docs/architecture/STORAGE.md 1"], HIGH,
       "The stub's write test erases and writes it", "None")
region(0x720000, 0x730000, "Open-firmware custom data (OpenGD77 magic: boot image, melody, satellites, themes)", CU,
       "RadioFoundry (open-firmware CPS)", "Flash image 0x0 at +0x20000 +0x700000; block walk stops by 0x10000",
       [OFW + " 7.1, 7.4", "RF boards/dm32/board.c:257"], HIGH, "qdmr writes 0x11A0 bytes; more by other tools",
       "Offline: OpenGD77 magic")
region(0x730000, 0x750000, "Open-firmware flash image 0x10000-0x2FFFF (no documented content on this board)", PU,
       "RadioFoundry (open-firmware CPS window)",
       "Inside the window the CPS shim accepts writes to (0x720000..0xF00000); no structure documented for the "
       "HR_C7000 mapping (the STM32 calibration window is not used: calibration_addr 0)",
       [OFW + " 7.1, 7.4", "RF boards/dm32/board.c:260-261", "RF docs/spec/dm32-migration.md 7"], LOW,
       "A CPS may write anywhere in the window", "Upstream answer needed")
region(0x750000, 0x790000, "DMR ID database area 1 (256 KB; header 'Id' / format C)", CU,
       "RadioFoundry (ID database)", "Area 1 at flash image 0x30000 (+0x20000 +0x700000)", [OFW + " 7.5"], HIGH,
       "Written by qdmr / TFTP when the user loads an ID database", "Offline: header and record count only")
region(0x790000, 0x79B000, "Open-firmware flash image gap before the flash codeplug", PU, "RadioFoundry (CPS window)",
       "Not described; inside the CPS write window", [OFW + " 7.1"], LOW, "A CPS may write it",
       "Upstream answer needed")
region(0x79B000, 0x7AF000, "Open-firmware flash codeplug: channel banks 129-1024, contacts (0x7A7620), lists", CU,
       "RadioFoundry (open-firmware CPS)", "qdmr flash codeplug region wire 0x9B000 size 0x13E60",
       [OFW + " 7.1, 7.3.3, 7.3.5"], HIGH, "Holds the user's channels and contacts",
       "Offline: in-use bitmaps parse; contact names never displayed")
region(0x7AF000, 0x7D8000, "Voice prompts file (header at 0x7AF400, 'VP' magic, AMBE data)", PU,
       "RadioFoundry (voice prompts, if loaded)", "Header address 0x8F400 (+0x20000); whether RadioFoundry reads it "
       "is a product decision", [OFW + " 7.6"], MED, "A prompts file may be loaded by a CPS",
       "Offline: 'VP' magic")
region(0x7D8000, 0xF00000, "DMR ID database area 2 (to openfw_end) and the old voice-prompt address 0x800000", CR,
       "RadioFoundry (ID database room)", "Area 2 at flash image 0xD8000; qdmr allows up to the 14 MB mark; "
       "RadioFoundry reads records ending before openfw_end", [OFW + " 7.5, 7.6", "RF boards/dm32/board.c:247-249,258"],
       HIGH, "A large ID database fills it; the iddb-compact format changes few 4 KB blocks per refresh",
       "Offline: ID database header record count tells how far it reaches on a given radio")
region(0xF00000, 0x1000000, "Native codeplug area (1 MB, magic 'ODRN'; not built; factory reset erases it when the "
       "magic is present)", CR, "RadioFoundry", "native_addr/native_size; CPS shim refuses writes there",
       ["RF boards/dm32/board.c:262-263", "RF docs/spec/codeplug-native.md 4", "RF core/storage/storage.h:97"], HIGH,
       "Reserved for a future native codeplug", "None")

CANDIDATES = [
    {"name": "RFKV keys in the codeplug settings area (0x70E000)", "class": CF, "bytes": "a few hundred",
     "fits": "settings, quick replies, language/audio/codec preferences",
     "needs": "Upstream key numbers from the RadioFoundry maintainers; no new physical range",
     "risk": "Shares one journaled 4 KB sector with RadioFoundry's own keys; every save is a sector rewrite"},
    {"name": "A dedicated application area carved from the top of ID database area 2 (e.g. 0xEC0000-0xEFFFFF, "
             "256 KB)", "class": CF, "bytes": "64 KB-1 MB (owner and upstream decision)",
     "fits": "messages, voice recordings, location history",
     "needs": "RadioFoundry adds hal_flash_map_t apps_addr/apps_size and lowers openfw_end; board.toml protect "
              "list; owner approval; offline check of the owner's ID database size in a backup; hardware check",
     "risk": "Shrinks the room for very large ID databases; stock firmware may still overwrite it after a return "
             "to stock (0x6DC000-0xFFFFFF)"},
    {"name": "Satellite store range (0x71B000-0x71DFFF, 12 KB) in builds without CONFIG_SATELLITE_TLE",
     "class": CF, "bytes": "12 KB", "fits": "settings and a small message history",
     "needs": "An upstream decision that this range may be shared or given to applications",
     "risk": "An upstream build with the feature reuses it; earlier satellite data would be foreign"},
]

PROGRAM_FLASH = [
    {"start": 0x000000, "end": 0x00C000, "name": "Baofeng bootloader (0x03000000)", "class": CU,
     "sources": [HW + " 17", "RF boards/dm32/memory.ld"], "confidence": HIGH},
    {"start": 0x00C000, "end": 0x0E8000, "name": "Application (880 KB, XIP)", "class": CU,
     "sources": [HW + " 17", "RF boards/dm32/memory.ld"], "confidence": HIGH},
    {"start": 0x0E8000, "end": 0x100000, "name": "Codec slot (96 KB, header 'DDRC' v2)", "class": CU,
     "sources": [HW + " 17", "ML docs/memory/EXTERNAL_FLASH.md 2"], "confidence": HIGH},
]

NOT_IN_FLASH = [
    {"name": "Crash log", "where": "modem SRAM 0x18007EF0-0x18007FFF (magic 'CRSH', CRC-32)",
     "sources": ["RF docs/spec/crash-log.md", HW + " 17 (Modem SRAM row)"], "confidence": HIGH,
     "note": "Survives a reset, not a power-off. Not in data flash"},
]


def regions():
    return list(R)


def classify(addr):
    for r in R:
        if r["start"] <= addr < r["end"]:
            return r
    return None


def check():
    """The map covers 0..16 MiB with no gap and no overlap, every boundary on a 4 KB sector."""
    pos = 0
    for r in sorted(R, key=lambda x: x["start"]):
        assert r["start"] == pos, "gap or overlap at 0x%06X" % pos
        assert r["start"] % 4096 == 0 and r["end"] % 4096 == 0, r["name"]
        pos = r["end"]
    assert pos == CHIP["capacity_bytes"]
    return True


def as_json():
    check()
    totals = {}
    for r in R:
        totals[r["class"]] = totals.get(r["class"], 0) + r["end"] - r["start"]
    return {"schema": "m17link-flash-ownership/1", "label": "STATIC ANALYSIS (source and documents; no radio read)",
            "sources": {"RF": "RadioFoundry main 606f3fe3a963dd30a3a56be5a435a959af53a0da",
                        "PR": "RadioFoundry PR 1593 56417e3ea1660122d5911e94bd4f761efbc46b74 (same flash map)",
                        "ML": "DM32-M17-Link develop 237bc1c"},
            "chip": CHIP, "geometry": GEOMETRY, "write_floor": 0x700000,
            "regions": [dict(r, start_hex="0x%06X" % r["start"], end_hex="0x%06X" % (r["end"] - 1)) for r in R],
            "bytes_by_class": totals, "free_documented_bytes": 0, "candidates": CANDIDATES,
            "program_flash": PROGRAM_FLASH, "not_in_data_flash": NOT_IN_FLASH}


def as_markdown():
    """Body of docs/phase18a/FLASH_OWNERSHIP.md (generated; edit this file, not the document)."""
    check()
    j = as_json()
    out = ["# Phase 18A: DM-32UV data flash ownership", "",
           "**Label: STATIC ANALYSIS.** Built from source and documents only; nothing was read from a radio. "
           "Generated by `tools/storage-analysis/ownership.py --md` (the same data as "
           "`research/storage/ownership_map.json`, the backup analyzer and the dashboard). Do not edit by hand.", "",
           "Sources: RF = RadioFoundry main `606f3fe3`, PR = RadioFoundry PR 1593 `56417e3e` (same flash map), "
           "ML = this repository at develop `237bc1c`.", "",
           "## Summary", "",
           "**No range of the 16 MiB data flash is documented as free.** An erased-looking range is not free: the "
           "stock firmware, the RadioFoundry layout or a user's ID database may own it.", "",
           "| Class | Bytes | MiB |", "|---|---:|---:|"]
    for k in (CU, CR, PU, UK, CF):
        v = j["bytes_by_class"].get(k, 0)
        out.append("| %s | %d | %.2f |" % (k, v, v / 1048576))
    out += ["| documented free | 0 | 0 |", "",
            "Classes: CONFIRMED USED (documented owner and content), CONFIRMED RESERVED (documented owner keeps it), "
            "POTENTIALLY USED (documents say something may live there, or disagree), UNKNOWN (no document says "
            "anything; treat as owned), CANDIDATE FOR FUTURE REVIEW (could host M17Link storage only after the "
            "listed steps; not a physical region in this map, see Candidates).", "",
            "## Map", "", "| Range | Region | Class | Conf. | Owner |", "|---|---|---|---|---|"]
    for r in R:
        out.append("| `0x%06X-0x%06X` | %s | %s | %s | %s |" % (r["start"], r["end"] - 1, r["name"], r["class"],
                                                               r["confidence"], r["owner"]))
    out += ["", "## Evidence per region", ""]
    for r in R:
        out += ["### 0x%06X-0x%06X: %s" % (r["start"], r["end"] - 1, r["name"]), "",
                "- **Class:** %s; **confidence:** %s; **owner:** %s" % (r["class"], r["confidence"], r["owner"]),
                "- **Evidence:** %s" % r["evidence"],
                "- **Sources:** %s" % "; ".join(r["sources"]),
                "- **Compatibility:** %s" % r["compatibility"],
                "- **Validation needed:** %s" % r["validation"], ""]
    out += ["## Candidates for future review (none is free)", "", "| Candidate | Size | Fits | Needs | Risk |",
            "|---|---|---|---|---|"]
    for c in CANDIDATES:
        out.append("| %s | %s | %s | %s | %s |" % (c["name"], c["bytes"], c["fits"], c["needs"], c["risk"]))
    out += ["", "## Chip evidence", ""]
    for e in CHIP["evidence"]:
        out.append("- %s (%s; %s)" % (e["claim"], e["source"], e["confidence"]))
    out += ["", "## Program flash (internal, 1 MiB; for the analyzer's progmem.bin mode)", "",
            "| Range | Region | Class | Conf. |", "|---|---|---|---|"]
    for r in PROGRAM_FLASH:
        out.append("| `0x%06X-0x%06X` | %s | %s | %s |" % (r["start"], r["end"] - 1, r["name"], r["class"],
                                                         r["confidence"]))
    out += ["", "## Not in data flash", ""]
    for r in NOT_IN_FLASH:
        out.append("- **%s:** %s. %s (%s)" % (r["name"], r["where"], r["note"], "; ".join(r["sources"])))
    return "\n".join(out) + "\n"


if __name__ == "__main__" and "--md" in sys.argv:
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "docs", "phase18a", "FLASH_OWNERSHIP.md")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(as_markdown())
    print("wrote", os.path.abspath(p))
    sys.exit(0)

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "..", "research",
                                                             "storage", "ownership_map.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(as_json(), fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    j = as_json()
    for k, v in sorted(j["bytes_by_class"].items()):
        print("%-28s %9d bytes (%5.2f MiB)" % (k, v, v / 1048576))
    print("documented free: 0 bytes")
