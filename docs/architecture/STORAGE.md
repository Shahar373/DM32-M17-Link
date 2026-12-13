# Persistent storage (Phase 7)

**Status: host-tested on simulated flash only. The real flash backend is disabled.** The firmware keeps messages in
RAM (`M17L_APPS_NO_PERSIST=1`). Nothing in this phase writes to the DM-32UV's flash.

## 1. Where it could go on the DM-32UV

The flash review covers RadioFoundry's map (`boards/dm32/board.c`), the DM32-Trunking hardware facts
([DM32_TRUNKING_KNOWLEDGE_TRANSFER.md](../hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md) F-CAL-1) and
[MESSENGER.md §4](MESSENGER.md#4-storage-and-the-dm-32uvs-flash).

| Data flash range | Owner | Store may use it? |
|---|---|---|
| 0x000000–0x000FFF | vendor | no (below the write floor) |
| 0x001000–0x0C8FFF | factory calibration (the page at **0x0B3000** on this radio) | **never** |
| 0x0C9000–0x6FFFFF | vendor / stock firmware / unknown | no: below RadioFoundry's write floor (0x700000), and "reads blank" is not "unused" |
| 0x700000–0x70FFFF | RadioFoundry: open-firmware EEPROM image | no |
| 0x710000–0x710FFF | calibration copy | **never** |
| 0x711000–0x718FFF | RadioFoundry settings ring | only through RadioFoundry's settings API |
| 0x719000–0x71AFFF | RadioFoundry sector journal | no |
| 0x71B000–0x71DFFF | satellite snapshots (when built in) | no |
| 0x71E000–0x71FFFF | RadioFoundry stub write test | no: it looks free, it is not |
| 0x720000–0xEFFFFF | open-firmware flash image, DMR ID database room | no |
| 0xF00000–0xFFFFFF | native codeplug | no |
| Program flash (bootloader, image, stock codec slot 0x0E8000+) | XIP code | **never** |

The unit test runs `m17l_area_check` on every 4 KB-aligned three-sector window of the 16 MB chip against this map,
and **none is free**. So a real store needs RadioFoundry to allocate an area. Two ways would work:

1. A new `hal_flash_map_t` field, for example `apps_addr` / `apps_size`. RadioFoundry would have to give up space
   for it, for example by shrinking the DMR ID database room above the open-firmware flash image. That is
   RadioFoundry's decision, so it belongs upstream.
2. A record type in RadioFoundry's settings ring. The ring's slots hold 256 B, so this fits a few quick messages
   and settings, but not an inbox.

Before the first write on a real radio, three more things are needed:

- a check of the operator's NRF-049 backup that the chosen area is unused there;
- a hardware power-cut test;
- operator approval.

## 2. The store: `firmware/apps/m17l_log.[ch]`

A log-structured store for one image (the messenger's `m17l_msgr_save` image) over a ring of 2–16 erase sectors.

| Property | How |
|---|---|
| Records | `{"M17R", sequence, schema<<16 \| length, CRC-32}` + payload + commit word written **last** |
| Sectors | `{"M17G", generation, erase count, CRC}` written right after the erase |
| Power cut | a record counts only with its commit word and CRC. A torn record or header closes the sector, and the next save moves on. The sector with the newest record is never the one erased |
| Wear levelling | appends fill a sector before the next one is erased, in ring order; erase counts are kept in the sector headers (`m17l_log_wear`); an unchanged image writes nothing; a blank sector is used without an erase |
| Schema migration | each record carries its schema; `m17l_log_migrate` runs upgrade steps k→k+1; a store of a **newer** schema (a firmware downgrade) is reported and never written over |
| Foreign data | an area with no sector of ours and bytes that aren't blank is someone else's: nothing is erased until `m17l_log_claim` (after a backup) |
| Area guard | `m17l_area_check(addr, size, erase, floor, keep[])`: alignment, 2–16 units, write floor, and the protected ranges |
| Stack | 32-byte read chunks; no image-sized buffer of its own |

The old A/B store (`m17l_store`) stays as it was. Its RAM flash model now takes N sectors and can tear an erase,
leaving half the sector erased.

### Test results (host, `tests/unit/test_m17l_apps.c`, also under ASan/UBSan, 0 warnings with `-Wconversion`)

- 600 saves of images of varying length on 4 × 512 B sectors: the newest image comes back each time, including
  after reopening. Unchanged images were skipped 12 times.
- Wear: every sector was erased 63–64 times, a spread of 1 at most. The counts in the sector headers match the
  flash model.
- Power cuts: a cut at every byte and in every erase of one save, after 0–9 earlier saves (so cuts also land in a
  sector change), with 2 and 3 sectors: **2,487 cuts**. In 2,467 the old image survived and in 20 the new one did.
  **None lost both**, and the next save always worked.
- Migration:
  - schema 1 → 2 through steps;
  - a missing step or a step without room fails and leaves the stored copy unchanged;
  - a schema-2 store opened by schema-1 firmware is read-only, and 0 flash operations happen.
- Foreign area:
  - random bytes: 0 erases and 0 programs until claimed;
  - our header cut short on a blank sector does not count as foreign;
  - one stray byte does.
- Area guard: calibration, the settings ring, the stub write-test area, misalignment and too few units are each
  rejected by name.

## 3. RadioFoundry adapter: `firmware/rf_tree/m17link_apps/m17l_rf_store.c`

This file is compiled only with `CONFIG_M17LINK_PERSIST=1`, which **no profile sets**, and `M17L_PERSIST_ADDR` /
`M17L_PERSIST_SIZE` default to 0, which means no area. Even when enabled, it opens the store only when all of these
hold:

- RadioFoundry's storage is ready and its region is ours;
- the area passes `m17l_area_check`, with protected ranges built from the board's `hal_flash_map_t` plus the vendor
  calibration area;
- the area is not foreign.

Every flash operation runs inside `storage_lock()`. `m17l_rf_store_load` and `m17l_rf_store_save` match
`m17l_apps_ops_t.load` and `.save`, and `m17l_rf_store_why()` gives the reason the store is closed. The file was
syntax-checked against RadioFoundry's headers with the option on, both with an area and without one. It has not
run on a radio.

## 4. Host side: the Studio history file

`m17link.messenger` keeps the host client's history in one JSON file (`~/.m17link/messages.json` in Studio).

- **Schema 2** adds a SHA-256 over the content. A schema-1 file is upgraded on load. A file from a newer program is
  read but never written over.
- **Saving:** write a temporary file, fsync it, rename the old file to `.bak`, rename the new file in, then fsync the
  folder. A power cut leaves the old file, the new one, or the `.bak`, which the next load reads.
- **Damage:** a damaged file (bad JSON or a wrong checksum) is moved aside to `<name>.damaged-<time>` and never
  overwritten, and the `.bak` is tried.
- **Tests** (`tests/sdk/test_messenger.py`):
  - a byte flip caught by the checksum, then restored from the `.bak`;
  - a cut between the two renames;
  - a stray temporary file;
  - v1 → v2 migration;
  - refusal to overwrite a newer file.
