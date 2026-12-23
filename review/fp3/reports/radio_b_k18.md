# K18 (a radio with factory firmware may save nothing): assessment with the owner's dump evidence

Integration `a04250e`. **No boot and no persistence is hardware verified.** What is hardware evidence here is the content of two
data flash dumps, read by the owner; what follows from it is read from the source and tried in simulation.

## Evidence (owner's offline inspection, 2026-12-23; not seen by this review)

Both original `q128.bin` dumps (16,777,216 bytes): the sectors `0x700000` and `0x711000`-`0x71B000` (12 sectors, 49,152 bytes) are
entirely `0xFF` on radio A (factory backup from before FP2) and on radio B (stock DM32.NRF.01.049).

## What the twelve sectors cover

| Start-up check | Sectors | Covered by the twelve |
|---|---|---|
| Foreign region guard: settings ring and journal (`core/storage/storage.c` `scan_region`) | `0x711000`-`0x71AFFF` | **yes, completely** |
| Foreign codeplug (`core/codeplug/codeplug.c` `codeplug_foreign`) | channel bitmaps and records, zones, RX lists: `0x703000`-`0x705000`, `0x708000`-`0x70A000`, `0x79B000`-`0x7A7000`, `0x7AD000`, plus `0x70E000` in part | **no** |
| Kept preferences (`core/codeplug/codeplug_kv.c`) | `0x70E000` | **no** |

`0x700000` and `0x71B000` are not read by any of the three. Which channel records are read depends on the bitmaps' bytes, so the
sector list is that of blank bitmaps (every record marked); the script below follows the dump's own.

Simulation: the eleven listed sectors that matter erased and random bytes elsewhere give a usable settings region (settings saved) and a
**foreign codeplug** (channels and preferences not kept). Random bytes are not a claim about what these radios hold.

## Assessment

* Settings region, TX inhibit among the settings: the dumps show that the guard will not trigger on either radio as dumped. The part of
  K18 about `0x711000`-`0x71B000` does not apply to them. `storage claim` is not expected to be needed.
* Channels and preferences: **not yet known**. It takes the remaining sectors: run the script.
* Radio A runs FP2 now, so its flash differs from that dump; the backup taken before the install is the one to check.
* A foreign codeplug is **not** cured by `storage claim` (it covers ring and journal only). The radio asks on an edit; starting a new
  codeplug erases parts of the area (callsign block, boot text, quick keys, contacts, kept preferences), which only the backup holds.
* Not verified on hardware: that FP3 boots, saves, and keeps what it saved across a restart. Workbook row: change a setting and a
  channel, switch off and on, both are still there.

## The inspection

    py review\fp3\tools\q128_startup_check.py <radio A>\backup\read1\q128.bin <radio B>\backup\read1\q128.bin

Read only and offline; it prints verdicts, counts, sector addresses and the dump's SHA-256, nothing of the contents. It mirrors the
three checks above; `tests/storage_safety/test_fp3_st_q128.py` compares it with the firmware's own C on 400 seeded synthetic images (and
fails if one rule is altered). Exit code 0: a first start would save settings, channels and preferences.

## The backup kit's `KeyError: 'merged'` (found on hardware by the owner)

Reproduced on kit `74db206` in simulation: `prereq` on radio A crashes only when `fw\app_from_dump.bin` exists (`Radio.ns()` read a
release key that the backup kit does not have). Fixed in kit `a772f42` (one line): the same reproduction passes. The new test runs every
command of the backup kit on both radios.
