# Phase 18B hardware validation plan

**Status: nothing on this page has been done.**

This plan describes what must be measured on real parts **before** the store may use a radio's flash. It extends
[../phase18a/HARDWARE_VALIDATION_PLAN.md](../phase18a/HARDWARE_VALIDATION_PLAN.md) (stages 0–3).

**Rules that do not change:**
- No step may run on the owner's radio until the owner and the RadioFoundry maintainers have approved an area
  (IR-18B-2).
- Bench steps use a **loose flash chip on an adapter**, not a radio. The chip has the same part number, bought
  separately.
- **No RF at any stage.** No codeplug, calibration, factory or bootloader data is ever written.
- Backups are opened read-only, and never committed or uploaded.

## Stage 0: paper (no hardware)

| # | Check | Source | Done? |
|---|---|---|---|
| H-18B-0a | Erase/program geometry and timing of the 7 datasheets | FLASH_DATASHEETS | **done** |
| H-18B-0b | Puya multi-program application note | IR-18B-6 | open |
| H-18B-0c | Which part is fitted in the owner's radio: JEDEC id read **from an existing backup's analyzer report** if it records one, otherwise a photo of the chip marking | owner | open |
| H-18B-0d | ID database size on the owner's radio, from an existing backup, read-only, with the analyzer | owner | open |

## Stage 1: bench, loose chip, no radio

| # | Test | Method | Pass |
|---|---|---|---|
| H-18B-1 | Program and erase basics on the fitted part number | page program, 4 KB erase, read-back over 1,000 sectors | 0 mismatches |
| H-18B-2 | **Many programs of one page, each byte once** (NOP) | program one page in 32 programs of 8 bytes each, as M17P does; read the whole page after each program and after 1 h, 24 h, 7 days; repeat on 100 pages and at 85 °C | no disturbed byte; otherwise switch to the single-program record mode (K18B-1) |
| H-18B-3 | **Power cut mid-program and mid-erase** | a relay cuts VCC at a random time inside a program or erase; 10,000 cuts; then read each affected page 10 times | every byte reads the same 10 times, or the record CRC fails; the M17P recovery outcome matches the simulator's (old or new record only); also program again bytes whose program was cut while they still read erased, and check them after 24 h (K18B-14) |
| H-18B-4 | Timing | measure page program and 4 KB erase times, including worst case at temperature | update PERFORMANCE with measured numbers |
| H-18B-5 | Endurance sample | 100,000 erase cycles on 4 sectors | data intact after cycling |

## Stage 2: radio, approved area only, after IR-18B-2

| # | Test | Pass |
|---|---|---|
| H-18B-6 | Full backup **before** anything (owner's existing tool, read-only) | backup saved off the repository |
| H-18B-7 | The store mounts the approved area as FOREIGN or blank, and never writes outside it (a write guard in the driver: address range check before every program and erase) | 0 writes outside the range, logged |
| H-18B-8 | Messenger use for a week; then a second backup, compared with the analyzer v2 `compare` | changes only inside the approved area |

## Stage 3: release

Only after stages 1–2 pass and the owner signs off:
- add the store to the hardware validation matrix (IR-18B-10);
- label results HARDWARE.

## Never

- Writing outside an approved area.
- Writing the codeplug, calibration (0x710000), factory, bootloader or EEPROM-image ranges.
- Formatting a range that mounts as FOREIGN without the owner's explicit confirmation.
- Transmitting as part of a storage test.
