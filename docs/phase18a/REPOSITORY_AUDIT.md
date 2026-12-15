# Phase 18A: repository audit (storage)

**Label: STATIC ANALYSIS** of this repository at develop `237bc1c` and of RadioFoundry at the pinned commit.

## 1. Starting point

| Item | State |
|---|---|
| Base | `develop` @ `237bc1c` |
| PR #5 (Phase 16.1) | merged (`e417448`) |
| PR #4 (Phase 16.2) | merged (`ce90d3f`) |
| PR #6 (Phase 17A) | merged (`237bc1c`) |
| RadioFoundry pin | `firmware/upstream.lock`: main `606f3fe3`; PR 1593 head `56417e3e`; both read only, flash map identical |
| Branch | `claude/eager-fermat-viiazy` (the session's assigned branch; the brief's `feature/persistent-storage-research` was not created because the environment allows only this branch) |

## 2. Storage code already in the repository

| File | What | Uses real flash? |
|---|---|---|
| `firmware/apps/m17l_store.{h,c}` | A/B two-sector image store with header-last commit | no: simulated only (`m17l_simflash`) |
| `firmware/apps/m17l_log.{h,c}` | ring log of whole images, `M17G` sector / `M17R` record, schema migration, foreign-data refusal, `m17l_area_check` | no |
| `firmware/apps/m17l_settings.{h,c}` | messenger settings TLV image, magic `M17S`, never-kept tags (sharing, receipts) | no |
| `firmware/apps/m17l_msgr.c` | messenger in RAM; `M17L_APPS_NO_PERSIST=1` in the firmware build | no |
| `docs/architecture/STORAGE.md`, `MESSENGER.md` 4 | rules: nothing below 0x700000, calibration never, "reads blank" is not "unused" | – |
| `docs/memory/EXTERNAL_FLASH.md` | flash map and endurance planning | – |
| `docs/phase16-1/EXTERNAL_FLASH_AUDIT.md` | R1 named 0x70B000–0x70DFFF as the default candidate | **superseded here** (see 4) |

Today messages are lost at power-off. Nothing in this phase changes that: the new store is research code under
`research/storage/` and is not linked into firmware.

## 3. RadioFoundry storage (read only)

| Area | Range | Source |
|---|---|---|
| Open-firmware EEPROM image | 0x700000–0x70AFFF (+ growth to 0x70DFFF) | `board.c:256`; `codeplug-settings.md` 25–26 |
| RFKV keyed settings | 0x70E000 (+ continuation 0x70F000) | `codeplug-settings.md` 2 |
| Settings ring `OSET` | 0x711000–0x718FFF | `board.c:251`; `settings-store.md` 2 |
| Journal `OJNL`/`OJN2` | 0x719000–0x71AFFF | `settings-store.md` 4 |
| Satellite TLE | 0x71B000–0x71DFFF (when built) | `board.c:254`; `features.mk` |
| Stub write test | 0x71E000–0x71FFFF | `board.toml:93` |
| Open-firmware flash image, ID database | 0x720000–0xEFFFFF | `board.c:257-258`; `open-firmware-cps.md` 7 |
| Native codeplug | 0xF00000–0xFFFFFF | `board.c:262` |

The driver refuses writes below 0x700000 (`flash_spi0.c:98-118`). The CPS shim accepts writes in 0x720000–0xF00000.

## 4. Findings

1. **Correction:** 0x70B000–0x70DFFF is RadioFoundry's reserve for the EEPROM image's growth (a longer zone table).
   Phase 16.1's R1 candidate is withdrawn (IR-18A-11).
2. **No documented free range** in 16 MiB. Erased-looking ranges belong to someone or are undocumented.
3. **New gaps** in the stock table: 0x14A000–0x14FFFF (24 KB) and 0x176000–0x17FFFF (40 KB): UNKNOWN.
4. **Contradiction:** stock rows overlap at 0x278000–0x27EFFF.
5. **Stock "may overwrite" range** 0x6DC000–0xFFFFFF covers the whole RadioFoundry window: a return to stock firmware
   may destroy anything M17Link stores there.
6. **Stale trap:** `hardware-dm32.md` 16 item 11 (Puya rejected) contradicts the pinned driver.
7. **Crash log** is in modem SRAM (0x18007EF0), not flash.
8. **Magic numbers in use:** `M17S` (settings), `M17G`/`M17R` (log). The new container uses `M17P`.
9. **CONFIG_SATELLITE_TLE:** upstream default y with the debug link; M17Link's profile sets n. The range is still
   mapped by upstream builds, so it is not free.
