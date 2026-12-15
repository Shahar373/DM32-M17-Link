<!-- SPDX-License-Identifier: MIT -->
# External flash audit (Phase 16.1H)

**Kind: STATIC ANALYSIS.** In this phase nothing read, wrote or erased external flash on a radio. No radio was
connected. The map was checked against the source and the linked images of the five main profiles. It was not
checked against a dump. Persistent message storage was designed and not implemented (it is Phase 18).

The detailed map, with sources, is in [docs/memory/EXTERNAL_FLASH.md](../memory/EXTERNAL_FLASH.md) (Phase 15A). This
audit re-checks what that map relies on, using the RadioFoundry tree pinned in `firmware/upstream.lock` (main
`606f3fe`, PR 1593 `56417e3e`) plus the overlays of this branch, and adds a confidence for each claim.

## 1. What was checked, and how

| Claim | Evidence (this phase) | Confidence |
|---|---|---|
| Writes and erases below 0x700000 are refused in the driver | `platform/hrc7000/flash_spi0.c`: `wr()` and `er()` return false when `addr < cfg->write_floor`; the floor is set by the board, not the caller | **High** (source read) |
| The DM32 board sets the floor to 0x700000 | `boards/dm32/board.c:266` `.write_floor = 0x700000u` | **High** (source read) |
| Settings ring at 0x711000 (8 sectors), journal at 0x719000 (2 sectors) | `boards/dm32/board.c:251,253` | **High** (source read) |
| Calibration copy at 0x710000-0x711000 is protected | `boards/dm32/board.toml:64-65` (protected range), read by `bf_cal_load(…, 0x710000u)` | **High** (source read) |
| No M17Link code writes data flash in the shipped profiles | `m17l_rf_store` / `m17l_store` / `m17l_area_check` / `m17l_log_*` are **not linked** in lean, integration, daily or experimental (`csky-elf-nm`, 0 symbols each). `M17L_PERSIST_ADDR` is 0 in `firmware/rf_tree/m17link_apps/m17l_rf_store.c:26` | **High** (linked-symbol check) |
| The Phase 16.1 overlays add no flash writer | 0600 changes stack and heap sizes; 0601 adds a read-only view section. Neither calls `hal_flash_t` write or erase | **High** (diff read) |
| Factory calibration page at 0x0B3000 on the M17-Link radio | Earlier operator notes (`docs/hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md`). Not re-measured | **Medium** (documented, not re-measured) |
| Layout below 0x700000 (stock codeplug, firmware, contacts) | RadioFoundry `docs/spec/hardware-dm32.md`; one overlap in the source (0x180000-0x27EFFF vs 0x278000) | **Medium** (documented, with one contradiction) |
| 0x176000-0x17FFFF and 0x6DC000-0x6FFFFF | Purpose unknown | **Low** (undocumented) |
| Free space above 0x700000 outside RadioFoundry's own images | None documented | **High** that none is *documented*; unknown on a real radio |
| JEDEC ID 85 20 18 (Puya, 16 MiB) | Earlier operator notes | **Medium** |

## 2. Risk summary

- **Category A (safe now):** the shipped profiles cannot write below 0x700000, and no M17Link code that can write data
  flash is linked in them. The new diagnostics (`m17_stack`) only read RAM.
- **Category B (risk, unchanged):** RadioFoundry's own settings, journal and CPS write paths write above 0x700000. They
  are upstream code with CRC, commit-last records and journal replay. Phase 16.1 did not change them.
- **Category D (owner decision):** whether the stock firmware also uses 0x700000 and up on this radio is an open question
  upstream (`docs/spec/dm32-migration.md`). Only a read-only check on the owner's radio, after a backup, can settle it.

## 3. Requirements for Phase 18 persistent messages (design only)

Nothing below is implemented. Every item must be met before M17Link code writes data flash.

| # | Requirement | Why |
|---|---|---|
| R1 | The owner approves one named range, and it is written into `boards/dm32/board.toml` as owned by M17Link. The default candidate is RadioFoundry's EEPROM growth area at 0x70B000-0x70DFFF (3 sectors), which RadioFoundry owns and journals. Any range outside RadioFoundry's images needs R2 first | No free range is documented |
| R2 | Before first use, a read-only check on the owner's radio: CRC-32 of the whole range, saved, then compared again after a power cycle under the stock firmware (if the radio dual-boots) | Erased-looking bytes are not proof of free space |
| R3 | A backup of the range through the existing CPS read path, kept by the owner | Recovery |
| R4 | The record format: A/B copies, "M17S" header, sequence number, length, CRC-32, commit word programmed last; the reader takes the newer valid copy and never erases the live copy | Power-cut safety |
| R5 | `m17l_area_check()` must refuse the range unless it is above `write_floor`, sector aligned, inside the owned range, and not overlapping the settings ring, journal or calibration copy (the function already exists in `m17l_rf_store.c`; it is not linked today) | Defense in depth beside the driver floor |
| R6 | A wear budget. Batch saves (at most one sector erase per 2 s of idle, as `settings_poll` does). Estimate erases per day at the expected message rate; 100k cycles per sector is the planning figure | NOR wear |
| R7 | Host power-cut tests: cut after every program step and check the reader recovers the previous message set. Then a supervised hardware test | Integrity |
| R8 | A build switch (`CONFIG_M17LINK_PERSIST`, off by default) and a `build_profiles.sh` link check that the writer is absent when the switch is off | AGENTS.md rule 5 and the existing link-check pattern |
| R9 | A read-only debug link view of the store (sequence, CRC state, last write result) for the HIL checks | Observability without writing |
| R10 | The messenger keeps working in RAM when the store is missing, corrupt or refused | No regression of messaging |

## 4. Not verified

- Nothing here ran on a radio. **NOT HARDWARE VERIFIED.**
- The physical flash contents of the owner's radio were not read.
