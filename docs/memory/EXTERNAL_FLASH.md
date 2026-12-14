<!-- SPDX-License-Identifier: MIT -->
# External flash: design study (Phase 15A, section 10)

**Status: DESIGN ONLY.** Nothing in this phase reads, writes or erases external flash. No region was probed on a radio. The calibration page and the operator's backups are not touched. Every address below comes from documents in the two trees, with the source cited. None of it comes from a dump.

RF = the RadioFoundry tree (PR 1593 at 56417e3e); ML = this repository.

## 1. The device

- 16 MiB SPI NOR. The M17-Link radio reports JEDEC ID Puya 85 20 18 (ML `docs/hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md:83`).
- RadioFoundry erases only in 4 KB sectors (command 0x20, `drivers/flash/spi_nor/spi_nor.c:12,152-155`). The core's unit is `STORAGE_SECTOR` = 4 KB (`core/storage/storage.h:16`). The chip's 32 and 64 KB block erases are never used.
- **Write floor.** Any write or erase below 0x700000 is refused (`platform/hrc7000/flash_spi0.c:5-6,103-118`, `boards/dm32/board.c:266`).

## 2. Map

### Below the write floor (stock firmware; RadioFoundry never writes it)

| Range | Content | Source |
|---|---|---|
| 0x000000-0x000FFF | stock, undocumented | RF `docs/spec/hardware-dm32.md:1319-1327` |
| 0x001000-0x0C8FFF | stock codeplug, 200 × 4 KB pages, block ID in each page's last byte. **The factory calibration is the page whose ID byte is 2.** On the M17-Link radio that page is at **0x0B3000**; another radio has it at 0xB1000 | same; ML `DM32_TRUNKING_KNOWLEDGE_TRANSFER.md:86`; RF `hardware-dm32.md:1171` |
| 0x0C9000-0x149FFF | stock firmware | same |
| 0x150000-0x175FFF | stock boot image | same |
| 0x176000-0x17FFFF | **not documented anywhere** | |
| 0x180000-0x27EFFF | stock firmware ("several regions") | same; this range overlaps the next one, a contradiction in the source |
| 0x278000-0x6DBFFF | stock contact database (50k entries) | same |
| 0x6DC000-0x6FFFFF | stock, purpose unknown ("likely" recordings and extended contacts, unverified) | same |

### RadioFoundry's window (0x700000 and up)

| Range | Owner | Integrity | Source |
|---|---|---|---|
| 0x700000-0x70FFFF | open-firmware "EEPROM" image, 64 KB; codeplug settings "RFKV" at 0x70E000 | RFKV: magic, version, length, CRC-32. The rest uses the journal | RF `boards/dm32/board.c:245-262`; `docs/spec/codeplug-settings.md:17,40-49` |
| 0x710000-0x710FFF | decoded calibration copy (0x175 B), fallback when no factory page is found | protected, header check only | RF `board.toml:62-66`; `baofeng_cal.c:133`; `board.c:296` |
| 0x711000-0x718FFF | settings ring, 8 sectors | "OSET" record, sequence, CRC-32, commit word programmed last | RF `docs/spec/settings-store.md:48-91` |
| 0x719000-0x71AFFF | sector journal J0/J1 | "OJNL"/"OJN2" + CRC + done byte; replayed at boot | `settings-store.md:222-264` |
| 0x71B000-0x71DFFF | satellite TLE store (only with `CONFIG_SATELLITE_TLE`, off in M17Link profiles) | 3 generations, CRC-32, commit marker last | RF `core/satellite/store.c:23-26` |
| 0x71E000-0x71FFFF | write-test range for the stub | test scratch | RF `board.toml:93-95` |
| 0x720000-0xEFFFFF | open-firmware "flash" image: custom data (`OpenGD77`) at 0x720000, DMR ID database area 1 0x750000-0x78FFFF, channel banks 0x79B000, contacts 0x7A7620, voice-prompt header 0x7AF400, ID database area 2 0x7D8000-0xEFFFFF | ID database: header written last by TFTP | RF `docs/spec/open-firmware-cps.md:330,339-343,582-648` |
| 0xF00000-0xFFFFFF | native codeplug, 1 MB, **reserved, not built** | magic `ODRN` | RF `docs/spec/codeplug-native.md:120-131` |

### Not in data flash

- Crash log: 256 B at modem SRAM 0x18007F00, magic "CRSH", CRC-32. Restart-cause words at 0x18007EF0.
- Program flash (1 MiB, XIP at 0x03000000): bootloader 0x03000000-0x0300BFFF (never written), application 0x0300C000-0x030E7FFF (880 KB), codec slot 0x030E8000-0x030FFFFF (96 KB, header "DDRC" v2, CRC-32).

## 3. Free space

**No range is documented as free.** The ML storage review checked every 4 KB-aligned window of three sectors and found none free (`docs/architecture/STORAGE.md:12-28`). Erased-looking bytes are not proof of free space: the stock firmware may use 0x6DC000 and up for recordings, and whether it uses 0x700000 and up is an open question (RF `docs/spec/dm32-migration.md:147`). The only spare bytes on record are inside RadioFoundry's own images:

- EEPROM image offsets 0xB000-0xDFFF and 0xF000-0xFFFF (physical 0x70B000-0x70DFFF and 0x70F000-0x70FFFF), "reserved for growth" (`codeplug-settings.md:25-26`). These are 3 + 1 sectors that RadioFoundry owns and journals.
- Flash-image bytes 0x79B000-0x79B1AF, "unused, keep as read". Too small to use.

## 4. What could move out of RAM (candidates, NOT implemented)

| Data | RAM today | Proposed home | Integrity needed | Risk |
|---|---|---|---|---|
| Messenger store (`m17l_msgr` image, magic "M17M") | 2,160 B (4,163 B in msg-long), part of `m17l_apps_t` | RFKV keys in the settings area, or two sectors of the EEPROM growth area via `m17l_store` (A/B, "M17S" header, CRC-32, header last) | A/B with sequence and CRC; never erase the live copy | wear: one sector erase per save, so batch saves (2 s idle like `settings_poll`) |
| Quick replies | inside the messenger image | same | same | low |
| `m17l_settings` (31 B TLV, CRC-32) | small | RFKV keys | CRC | low |
| Message log `m17l_log` (sector ring) | none today (adapter disabled, `M17L_PERSIST_ADDR` = 0) | 2-16 sectors | per-record CRC + commit word last | needs an owned area: none is free |
| Voice-message pool `m17l_vmsg` | 6,352 B if built | none proposed: voice messages are transient | | |
| DMR ID database / contacts | already in flash | | | |
| Fonts and Hebrew glyph tables | in program flash (`.rodata`) | data flash, read through a cache | glyph table CRC | every glyph draw would need SPI reads under the flash lock that radio and UI tasks share. Rejected for timing |

**RAM gain** is small. The messenger store is already a fixed RAM block that has to exist while the radio runs. Persisting it to flash gives *persistence*, not RAM. Only a design that pages conversations in and out of a smaller RAM window would save RAM, at the cost of SPI traffic in the UI path.

**Flash gain.** Moving read-only tables (fonts, Hebrew glyphs, help text) to data flash could free program flash. But the data flash has no free documented range below the RadioFoundry window. Above it, the only spare RadioFoundry-owned space is 16 KB of EEPROM growth area. That is too small for fonts.

## 5. Required before any write

1. Owner approval of a specific range, written into `board.toml` so the board's protection list knows it.
2. A read-only HIL check that the range is erased **on the operator's radio**, with a CRC of the whole range recorded before and after a power cycle of the stock firmware, if dual use is possible.
3. A backup of the range taken through the existing CPS read path. Never overwrite the operator's backups.
4. Power-cut tests on the host (the RadioFoundry store tests are host-only today, `settings-store.md:346-347`), then on hardware.
5. A wear budget. The settings ring takes one erase per 64 saves. A messenger store saved once per received message needs batching.

## 6. Recommendation

Do not use external flash for RAM relief. For persistence of messages and quick replies, extend the RadioFoundry settings store (RFKV keys, journaled, CRC-checked) rather than adding a second store mechanism (AGENTS.md, "one way to do a thing"). That needs maintainers' agreement upstream ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) U5).
