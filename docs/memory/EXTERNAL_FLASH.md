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

## 6. Storage proposal (design only, for later phases)

Nothing here is implemented, and no range is claimed. Every quota below needs the steps in section 5 before
a single write. Two pools are assumed:

- **Pool S (small)**: RFKV keys in RadioFoundry's settings store. Journaled, CRC-32, already written by the
  firmware. Space comes from the EEPROM image's growth area, 3 + 1 sectors (16 KB) that RadioFoundry owns
  (section 3).
- **Pool R (record rings)**: a range the operator approves and writes into `board.toml`. The quotas below are
  sized so the whole of pool R fits in one 128 KB range (32 sectors). If no range is approved, everything
  in pool R stays RAM-only, as today.

### 6.1 Per data type

| Data | Pool | Record | Quota | Write rate | Notes |
|---|---|---|---|---|---|
| Persistent quick replies | S | one RFKV key, the existing QR_GET/QR_SET record (≤ 216 B) | 256 B | when the operator edits; rare | same format as host sync, so CPS and host tools read it |
| UI settings | S | `m17l_settings` TLV (31 B today) with CRC-32, one RFKV key | 128 B | debounced 2 s after the last change, like `settings_poll` | unknown tags are skipped, so it can grow |
| Message history | R | `m17l_log` sector ring: per record a header, sequence, length, CRC-32, commit word last | 8 sectors (32 KB): 22 records of 184 B (160 B text + 24 B header) per sector, 176 messages | one record per sent or received message | the newest replaces the oldest; the RAM store stays the working copy |
| Recorded voice messages | R | header (version, codec mode, length, CRC-32) + frames, sector-aligned | 16 sectors (64 KB): 8 messages. Each is 6,000 B of codec data (15 s at 3200 or 30 s at 1600, the same size as the RAM pool's slot), rounded up to 2 sectors | one message at a time, operator-initiated | codec bytes stored as received; no codec material in the repository |
| Location history | R | fixed 32 B record: time, lat, lon, alt, fix quality, CRC | 2 sectors (8 KB), 256 fixes | **only after explicit opt-in**; off by default; at most one per minute; erased when consent is withdrawn | the consent flag lives in pool S, and turning it off erases the ring |
| Diagnostic records | R | fixed 64 B: restart cause, crash summary (copied from the modem-SRAM crash log), heap and stack low-water marks | 2 sectors (8 KB), 128 records | at boot and on a crash commit | never replaces the modem-SRAM crash log; only copies it |
| Reserve | R | | 4 sectors | | new types without moving the others |

Total pool R: 8 + 16 + 2 + 2 + 4 = 32 sectors = 128 KB.

### 6.2 Wear

- Puya's datasheet rates the P25Q family at 100,000 erase cycles per sector (ESTIMATED: datasheet typical,
  not measured on this radio).
- A ring of N sectors erases one sector per N × (records per sector) writes. Message history, at 22 records
  per sector over 8 sectors, erases each sector once per 176 messages. At 100 messages a day that is one
  erase per sector every 1.76 days, about 480 years of rated life. Voice messages, at 20 recordings a day,
  erase each sector about 2.5 times a day: about 110 years.
- Pool S is RadioFoundry's journal, at one erase per 64 saves. Settings and quick-reply saves are debounced
  so that typing does not cost one erase per key.

### 6.3 Power loss and integrity

- Records are programmed with the payload first and the commit word last, the pattern already used by the
  settings ring and the TLE store. A record without a commit word, or with a bad CRC-32, is ignored on read.
- A ring is never erased ahead of the write that needs the space. The sector being erased never holds the
  only copy of the newest record.
- Large records (voice) are written as a whole and marked valid only after the last frame. A cut leaves an
  invalid entry, never a half-played message.
- Boot-time scan: one header read per sector. No full-range read in the radio or UI task.

### 6.4 Versioned records and migration

- Each ring has a sector header with a magic, a format version and a record size. Each RFKV key carries its
  own version byte.
- A newer firmware reads the old version and writes the new one: lazy migration, record by record.
- An older firmware that finds a newer version treats the ring as empty and does not erase it. A downgrade
  loses the view of the data, not the data.
- Format changes go with a host test that reads the previous version's vectors, like the existing
  `m17l_vd_vectors` test.

### 6.5 Backup and restore

- Pool S travels with the RadioFoundry settings through the existing CPS read path.
- Pool R is read back over DebugLink, read-only, sector by sector, with a CRC per sector. Restore is a
  separate, operator-confirmed action that writes only inside the approved range.
- Restore never writes outside pool R and never writes the calibration page, the stock codeplug or anything
  below the write floor. It does not depend on, or modify, the operator's existing backups.

### 6.6 External flash capacity is not working RAM

- External flash adds *persistence*, not RAM. Anything stored there that the radio uses must be read into a
  RAM buffer first. The 16 MiB of NOR flash does not change the 206.5 KB RAM budget in
  [RAM_ANALYSIS.md](RAM_ANALYSIS.md).
- Reads share the SPI bus and the flash lock with the radio and UI tasks, so they cannot sit in timing paths
  (audio, DMR bursts, glyph drawing).
- The only RAM relief external flash could give is paging: for example, keeping a smaller window of message
  history in RAM and fetching older pages on demand. That trades RAM for SPI traffic in the UI path. It is
  not proposed until a feature needs more message RAM than the budget allows
  ([FUTURE_FEATURE_BUDGET.md](FUTURE_FEATURE_BUDGET.md)).

## 7. Recommendation

Do not use external flash for RAM relief. For persistence of messages and quick replies, extend the RadioFoundry settings store (RFKV keys, journaled, CRC-checked) rather than adding a second store mechanism (AGENTS.md, "one way to do a thing"). That needs maintainers' agreement upstream ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) U5).
