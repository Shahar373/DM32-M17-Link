# Persistent settings audit (read only) and approval proposal

Label: **STATIC ANALYSIS** (source, documents and the existing flash ownership map). No radio was read, no flash range was selected or written, calibration and codeplug data were not touched. Nothing in `firmware/` persists a setting today: Device Role, display preferences, GPS preferences and the boot sound are all RAM only and return to their defaults at power-up.

Sources: `research/storage/ownership_map.json` (schema `m17link-flash-ownership/1`, flash map of RadioFoundry `56417e3e`), `docs/memory/EXTERNAL_FLASH.md`, RadioFoundry `docs/spec/settings-store.md`, `docs/spec/codeplug-settings.md`, `core/settings/settings.h`, `core/codeplug/codeplug_kv.h`.

## 1. Inventory

### Internal flash (program memory, XIP)

| Range | Use | Writable by settings? |
|---|---|---|
| first 48 KB | Baofeng bootloader | No |
| next 880 KB | Application | No: the image itself |
| next 96 KB | Codec slot (`DDRC` v2) | No: it has its own header, not for settings |

No internal flash range is free. Writing the application region at run time is not a settings mechanism.

### External flash (16 MiB SPI NOR)

Geometry: erase unit 4 KB (command 0x20), page 256 B, 3-byte addresses. Erase takes about 400 ms worst case, a page program at most 3 ms. Endurance is about 100,000 cycles per sector, a datasheet-class planning figure that was not measured on this radio. Writes and erases below **0x700000** are refused by the driver (the write floor). The number of partial programs allowed per page for the fitted part is not documented.

| Range | Class | Owner and content |
|---|---|---|
| 0x000000-0x6FFFFF | CONFIRMED USED or POTENTIALLY USED | Stock firmware: its data, the codeplug translation layer with the factory calibration page (about 0x0B3000 on the observed radio), the boot image, the 50,000-entry contact database. **Never written by RadioFoundry; a return to stock rewrites it.** Two gaps (0x14A000-0x14FFFF, 0x176000-0x17FFFF) are UNKNOWN |
| 0x700000-0x70AFFF | CONFIRMED USED | Open-firmware EEPROM image (device info, settings, DTMF, APRS, channel banks) |
| 0x70B000-0x70DFFF | CONFIRMED RESERVED | Growth room of that image (12 KB) |
| 0x70E000-0x70EFFF | CONFIRMED USED | **RFKV** keyed settings (one 4 KB sector, journaled rewrite) |
| 0x70F000-0x70FFFF | CONFIRMED RESERVED | RFKV continuation reserve |
| 0x710000-0x710FFF | CONFIRMED RESERVED | Decoded calibration copy: protected, no tool writes it |
| 0x711000-0x718FFF | CONFIRMED USED | **RadioFoundry settings ring**: 8 sectors, 16 slots of 256 B each (`OSET`) |
| 0x719000-0x71AFFF | CONFIRMED USED | Sector journal J0/J1 |
| 0x71B000-0x71DFFF | CONFIRMED RESERVED | Satellite TLE store (3 sectors) when built in |
| 0x71E000-0x71FFFF | CONFIRMED RESERVED | Stub write-test range |
| 0x720000-0x7AEFFF | USED or POTENTIALLY USED | Open-firmware custom data, ID database area 1, flash codeplug |
| 0x7AF000-0x7D7FFF | POTENTIALLY USED | Voice prompts, if loaded |
| 0x7D8000-0xEFFFFF | CONFIRMED RESERVED | ID database room |
| 0xF00000-0xFFFFFF | CONFIRMED RESERVED | Native codeplug area (not built) |

**Verified unused ranges: none.** `free_documented_bytes` is 0 in the ownership map. Every candidate range needs a decision by its owner (section 6).

### Other storage

| Place | Property |
|---|---|
| Modem SRAM crash log (0x18007EF0-0x18007FFF) | Survives a reset, not a power-off. Not a settings store |
| RAM | Everything M17Link keeps today: role, authorization state, inbox |

## 2. Existing settings APIs

| API | What it stores | Safety properties | Fit for M17Link preferences |
|---|---|---|---|
| `core/settings` (`settings_begin` / `settings_end`) | The radio's own state and user preferences, as versioned records appended to the settings ring (`SETTINGS_LAYOUT 1`) | A commit word per record: a power cut leaves the previous record in force. Sectors are erased in turn (wear spread over 8 sectors of 16 slots, so 128 saves per erase cycle). Saves are debounced (`SETTINGS_SAVE_DELAY_MS` 2 s). Fields are append-only: an older firmware keeps the defaults of fields it does not know | Mechanically the best fit, but the record is **RadioFoundry's**: a new field is an upstream change |
| RFKV (`codeplug_kv_get` / `codeplug_kv_set`) | Keyed values in the EEPROM image, types UINT, BOOL, ENUM, RECORD, grown by appending | One journaled whole-sector rewrite. An area of a newer version is read as empty and never written. **A key's meaning never changes; a new meaning gets a new key**, and RadioFoundry numbers keys in order | Designed for settings the layout has no field for. Needs **a key number from the RadioFoundry maintainers**. It shares one 4 KB sector with RadioFoundry's own keys, so every save rewrites that sector (about 400 ms of erase) |
| M17Link research store (`m17s`, `m17a`) | Messages, conversations, drafts | Tested on a synthetic NOR flash in RAM only. **No radio range is approved** | Not for settings, and not usable on the radio |

## 3. Upgrade and rollback compatibility

| Case | RFKV key | Settings ring field |
|---|---|---|
| Newer firmware, older data | The key is absent, so the default applies | The field keeps its default |
| Older firmware, newer data | An unknown key is skipped and kept by a rewrite | The older record is read; unknown fields are ignored |
| Return to RC1 or to stock | RC1 never reads the key. Stock firmware ignores the EEPROM area, and a CPS write that erases it must read as defaults | Same |
| A bad or foreign area | Reads as empty; the first write starts a new area | Reset to defaults |

Rule for M17Link: **a missing, invalid or unrecognized value always means the safe default** (section 4). Nothing is ever required to exist.

## 4. Proposed settings (a versioned record, not stored yet)

One RFKV record under one key, `M17L_SETTINGS`, type RECORD, grown only by appending. Fixed width, little endian, 16 bytes in version 1:

| Offset | Size | Field | Default (absent, invalid or out of range) |
|---|---|---|---|
| 0 | 1 | `rec_version` (1) | An unknown version: the whole record is ignored, defaults apply |
| 1 | 1 | `device_role` (0 HANDHELD, 1 GATEWAY, 2 PC) | 0 HANDHELD; any other value reads as 0 |
| 2 | 1 | `display_flags` (bit 0 Hebrew home-screen layout, bit 1 compact status) | 0 |
| 3 | 1 | `gps_report_mode` (0 off, 1 manual, 2 automatic) | 0 off. **Location sharing is never enabled automatically** |
| 4 | 1 | `boot_sound` (0 off, 1 melody D) | Per profile (RC2: 1) |
| 5 | 1 | `gw_monitor` (0 local audio muted while a host owns the channel, 1 monitor) | 1 |
| 6 | 2 | `crc16` over bytes 0-5 and 8-15 | A mismatch: the whole record is ignored |
| 8 | 8 | reserved, 0 | Kept as found by a rewrite |

**Never persisted:** active TX authorization (armed, asked, the operator's yes), host session state, the ownership of receipts, any counter. A restored `device_role` is a label only: the existing gates, the 30 s host timeout and the operator's confirmation apply exactly as after a power-up in that role, so **restoring GATEWAY after a restart arms nothing**. If "always start as HANDHELD" is preferred, `device_role` is simply not stored and the other fields are unaffected.

## 5. Validation, recovery and power-loss safety

1. **Read:** the record is used only if the RFKV state is VALID, the key is present, `rec_version` is known, the CRC matches and every field is in range. Otherwise the defaults of section 4 apply and nothing is written.
2. **Write:** only when the operator changes a persisted preference (never periodically, never from the host link), debounced like `core/settings`, through `codeplug_kv_set`, a journaled whole-sector rewrite, so a power cut leaves the previous sector content. A failed write leaves the RAM state in force and reports an error; it is not retried in a loop.
3. **Corruption:** an invalid record reads as defaults. The next explicit change starts a new valid record.
4. **Wear:** at most one rewrite per operator change. A user who changes a preference 10 times a day causes about 3,650 rewrites a year of a sector that RadioFoundry's own keys also use. This is well inside the 100,000-cycle planning figure, which remains unmeasured on this radio.
5. **Hardware validation before any enablement**, with the owner present, one radio and a backup first: write, power cut during a write at several points, read back, return to RC1, and a CPS write that erases the EEPROM area. These are HARDWARE items; none was run.

## 6. Approval proposal

Request, for the owner and the RadioFoundry maintainers:

1. **Approve RFKV as the storage.** No new physical range, no write outside 0x70E000-0x70EFFF, and calibration (0x001000-0x0C8FFF and the copy at 0x710000) and codeplug data stay untouched.
2. **Ask the maintainers for one key number** for `M17L_SETTINGS`, outside the families in `codeplug_kv.h`, and record it in `codeplug-settings.md` as that contract says.
3. **Approve the 16-byte record of section 4**, or say which fields to drop (in particular `device_role`).
4. **Approve a hardware check plan** (section 5, item 5) before any image that writes is built. Until then every field stays RAM only, as in Preview today.

Evidence: ownership map regions 0x70E000-0x70FFFF and 0x711000-0x71AFFF (CONFIRMED), the RFKV rules in `codeplug-settings.md` sections 2.1 and 3, and the `codeplug_kv_set` documentation (one journaled sector rewrite). Open risks: the sector is shared with RadioFoundry's own keys (a save costs about 400 ms of erase in whichever task calls it), part-specific program-count limits are undocumented, and endurance is a planning figure.

**Not requested and not done:** a new flash range, a write to any region, a change to the Preview rule "no new persistent storage". This document changes no behavior.
