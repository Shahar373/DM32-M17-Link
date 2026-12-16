# Phase 18B.1: the 8.20 MiB of reserved data flash, by origin

**Label: STATIC ANALYSIS.** Read from RadioFoundry at the pinned commit `606f3fe3` (cloned read-only, never built
for a radio) and from the Phase 18A map ([../phase18a/FLASH_OWNERSHIP.md](../phase18a/FLASH_OWNERSHIP.md),
`tools/storage-analysis/ownership.py`). No radio was read.

**Conclusion first:**
- **No byte of the reserved space is free for M17Link today.**
- Every reserved range has a documented owner or a documented future use.
- Where a use depends on the build profile, an M17Link area there would fail silently on another build.
- Each route to an application area needs an upstream change plus the owner's decision (section 4).

## 1. What "reserved" covers

The Phase 18A map classes 8,593,408 bytes (8.20 MiB) as CONFIRMED RESERVED: space with an owner but no data in a
typical image. Looking empty in a backup does **not** make a range free.

| Range | Size | Name in the map | Owner |
|---|---:|---|---|
| 0x70B000–0x70DFFF | 12 KB | EEPROM image growth room | RadioFoundry |
| 0x70F000–0x70FFFF | 4 KB | RFKV continuation reserve | RadioFoundry |
| 0x710000–0x710FFF | 4 KB | Decoded calibration copy left by earlier firmware | protected (`board.toml`) |
| 0x71B000–0x71DFFF | 12 KB | Satellite TLE store | RadioFoundry, profile `CONFIG_SATELLITE_TLE` |
| 0x71E000–0x71FFFF | 8 KB | Stub write-test range | RadioFoundry tools |
| 0x7D8000–0xEFFFFF | 7,503,872 B (7.16 MiB) | DMR ID database area 2, up to `openfw_end` | RadioFoundry |
| 0xF00000–0xFFFFFF | 1 MiB | Native codeplug area | RadioFoundry |

The first five rows total 40 KB. **99.5 % of the reserved space is two ranges: ID database area 2 and the native
codeplug megabyte.**

## 2. Each range by origin

Origin categories:
- **D**: documented feature in use.
- **F**: future upstream development.
- **P**: depends on the build profile.
- **O**: explicit ownership (code or protect list).
- **A**: unresolved assumption.
- **C**: compatibility protection.
- **U**: needs upstream clarification.

### 2.1 0x70B000–0x70DFFF, EEPROM growth room (12 KB)
- **Origin:** F, O.
- **Source:** RF `docs/spec/codeplug-settings.md` 25–26. The open-firmware EEPROM image ends at 0x70AEF0, and the
  layout keeps room to grow.
- **Evidence:** the flash map's `openfw_eeprom` = 0x700000; the RFKV area starts at 0x70E000.
- **Confidence:** HIGH.
- **Uncertainty:** none on ownership. The Phase 16.1 candidate R1 pointed here and was withdrawn (IR-18A-11).
- **Validation needed:** none. This range is not a candidate.

### 2.2 0x70F000–0x70FFFF, RFKV continuation (4 KB)
- **Origin:** F, O.
- **Source:** `codeplug-settings.md` section 2. The RFKV area may continue into the next sector.
- **Confidence:** HIGH. **Validation needed:** none. Not a candidate.

### 2.3 0x710000–0x710FFF, calibration copy (4 KB)
- **Origin:** C, O.
- **Source:** `boards/dm32/board.toml` protect range 0x710000–0x711000; `hardware-dm32.md` 10.1.
- **Evidence:** the decoded calibration header `00 40 00 47 FF FF FF FF` is checked by the analyzer marker.
- **Confidence:** HIGH.
- **Note:** it is protected even when the radio's copy is erased. It must never be written. Not a candidate.

### 2.4 0x71B000–0x71DFFF, satellite store (12 KB)
- **Origin:** P, F.
- **Source:** `boards/dm32/board.c:254`: `satellite_addr = CONFIG_SATELLITE_TLE ? 0x71B000 : 0`.
  `docs/spec/satellite.md`: the feature "reduces TFTP/CPS-fast staging by 12 KB" on boards that have staging.
- **Confidence:** HIGH that it is profile-dependent.
- **Uncertainty:** whether upstream would ever give it to applications in builds without the feature (U, IR-18A-4c).
- **Risk:** a build with the feature reuses the range. M17Link data there would then be read as satellite data, or
  the other way round. The store's FOREIGN check protects M17Link, not the satellite reader.
- **Validation needed:** an upstream decision. Candidate rank 4 (section 4).

### 2.5 0x71E000–0x71FFFF, stub write test (8 KB)
- **Origin:** O.
- **Source:** `board.toml` `[hil] write_test = 0x71E000/0x2000`. RadioFoundry's hardware-in-the-loop tool erases
  and writes it.
- **Confidence:** HIGH. Not a candidate: a test tool overwrites it by design.

### 2.6 0x7D8000–0xEFFFFF, ID database area 2 (7.16 MiB)
- **Origin:** D, F, O.
- **Source:** `docs/spec/open-firmware-cps.md` 7.5 and `docs/spec/iddb-compact.md`.
  - Area 1 is at `openfw_flash` + 0x30000 (256 KB at 0x750000).
  - Area 2 is at `openfw_flash` + 0xB8000 = 0x7D8000 and runs to `openfw_end` = 0xF00000.
- **Room for the database:** 256 KB + (0xF00000 − 0x7D8000) = **7,766,016 bytes**.
  - Format N: about 100,000 users fill about 4 MB, so roughly 42 B per user.
  - Format C: 133,148 records fill about 1.45 MB.
  - A worldwide database therefore uses about half the room. The upper half is unused by **today's** database
    sizes, but it is the room the format was designed to grow into.
- **Detail:** the old voice-prompt address 0x800000 lies inside area 2. Voice prompts now load at 0x7AF400
  (format 'n' offset +0x8F400). The old address is a compatibility leftover (C).
- **Key fact for any carve-out:**
  - The database's room ends at `openfw_end`.
  - An M17Link area at the top of area 2 is safe only if upstream **lowers `openfw_end`**.
  - If the area is merely placed below `openfw_end`, a large `iddb.bin` upload (CPS or TFTP) will overwrite it.
- **Confidence:** HIGH on the layout. MEDIUM on bytes per user (derived from the documented totals).
- **Validation needed:**
  - An upstream change, `apps_addr`/`apps_size` in `hal_flash_map_t` plus a lower `openfw_end`.
  - The owner's own database size, measured offline from a backup with the analyzer's ID-database marker (record
    count only).
- **Candidate rank 1** for messages and voice (section 4).

### 2.7 0xF00000–0xFFFFFF, native codeplug megabyte (1 MiB)
- **Origin:** F, O, U.
- **Source:** `docs/spec/codeplug-native.md` 4 (magic 'ODRN'); RF `core/storage/storage.h:97`.
  - The format is a **draft** ("not built").
  - Factory reset erases the area when the magic is present.
- **New in 18B: a second future use.**
  - `hal_flash_map_t` has `staging_addr`/`staging_size`. The CPS-fast path and TFTP codeplug upload use them to
    stage a whole codeplug before the journaled commit (`docs/spec/tftp.md` 76–78).
  - DM32 sets **no** staging area, so TFTP codeplug writes are refused there (`tftp.md` 71).
  - Every other board that has one puts a 256 KB staging area at 0xF00000, "256 KB of the unused top megabyte"
    (`boards/md380/flash_md380.c:27`, `boards/md9600/store_md9600.c:24`, `boards/uv380_family/flash_uvf.c:24`).
    On those boards, 0x3D000 is used when the satellite store is built.
  - DM32's top megabyte is the native-codeplug megabyte. **If DM32 gains TFTP or CPS-fast codeplug writes, the
    obvious place for its staging area is this megabyte.**
- **Open decision:** whether 1 MiB is the right size for the native codeplug (upstream; IR-18B-3).
- **Confidence:** HIGH that two upstream features point at this range. LOW on when or whether either will ship.
- **Candidate rank 2 only if upstream explicitly splits the megabyte.** Without that split it is rank 3, which is not
  acceptable.

## 3. Documentation conflicts and gaps (18B review)

| # | Finding | Sources | Effect | Request |
|---|---|---|---|---|
| G1 | DM32 has no staging area, but other boards' comments call the top megabyte "unused". On DM32 it is the native codeplug | `board.c`, board files above, `codeplug-native.md` | A reader can take "unused top megabyte" as applying to DM32 | IR-18B-3 |
| G2 | The ID database room ends at `openfw_end`; no document says an application area must lower it | `iddb-compact.md`, `open-firmware-cps.md` 7.5 | A carve-out below `openfw_end` would be overwritten by a large upload | IR-18A-2 (restated in IR-18B-2) |
| G3 | The native codeplug is a draft but already has an erase rule (factory reset erases it when 'ODRN' is present) | `codeplug-native.md` 4 | Any M17Link data there is lost on factory reset once the magic exists | IR-18B-3 |
| G4 | The satellite store shrinks staging by 12 KB on other boards; on DM32 it sits in the low settings block instead | `satellite.md`, `board.c:254` | Profile-dependent ranges differ per board; no cross-board rule | IR-18A-4c |
| G5 | Stale trap in `hardware-dm32.md` 16 item 11 (Puya rejected), and the 0x14A000 / 0x176000 gaps and 0x278000 overlap missing from the stock table | 18A IR-18A-5 | Still open | IR-18A-5 |
| G6 | W25Q128JV-IM/JM report JEDEC EF 70 18, which `board.toml` does not accept | [FLASH_DATASHEETS.md](FLASH_DATASHEETS.md) 6 | A radio with that variant would fail the HIL identity check | IR-18B-5 |

## 4. Ranked allocation strategies

Ranked by how little they take from anyone else and how few upstream changes they need. **None may be used
before its "needs" column is done.**

| Rank | Strategy | Size | Fits | Needs | Main risk |
|---|---|---|---|---|---|
| 1 (settings) | **RFKV keys** in the codeplug settings area (0x70E000) | a few hundred bytes | language, display, audio and codec preferences; quick replies | Upstream key numbers (IR-18A-3); no new physical range | Shares one journaled 4 KB sector with RadioFoundry's keys; each save rewrites the sector |
| 1 (messages, voice) | **Dedicated area at the top of ID database area 2**, with `openfw_end` lowered | 64 KB–1 MiB; 256 KB suggested | messages, drafts, voice clips | `apps_addr`/`apps_size` in `hal_flash_map_t`; lower `openfw_end`; add to `board.toml` protect lists; owner approval; offline check of the owner's ID database size; hardware validation (H-18B-*) | Shrinks the ID database room by the carve-out: 256 KB ≈ 6,000 format-N users of about 185,000 total. Stock firmware may overwrite 0x6DC000 and up after a return to stock (K9) |
| 2 | Split the native megabyte explicitly: native codeplug + staging + applications | to be agreed | messages | Upstream decision on the native codeplug size (draft) and the DM32 staging area | Competes with two upstream features; factory reset rule (G3) |
| 3 | Part of the native megabyte without an upstream split | – | – | – | **Not acceptable:** conflicts with staging and the native codeplug |
| 4 | Satellite range in builds without `CONFIG_SATELLITE_TLE` | 12 KB | settings and a small message history | Upstream agreement; build-time check | Silent conflict when a build turns the feature on |
| never | Gaps and "erased-looking" ranges: 0x14A000, 0x176000, 0x6DC000–0x6FFFFF, 0x730000–0x74FFFF, 0x790000–0x79AFFF | – | – | – | Stock firmware or unknown owners; looking erased is not ownership |

**Recommendation:**
- **Rank 1 for both kinds of data.** Settings go to RFKV keys. Messages and voice go to a **256 KB** area at
  0xEC0000–0xEFFFFF, after upstream lowers `openfw_end` to 0xEC0000.
- **Why 256 KB:**
  - It holds about 1,000 typical messages within the 45 % message quota ([PERFORMANCE.md](PERFORMANCE.md)).
  - It holds 7 clips of 60 s, or 14 of 30 s, at Codec 2 1600 within the voice quota
    ([VOICE_STORAGE.md](VOICE_STORAGE.md)).
  - Its mount is about 0.3 s, and its index RAM is 1.1 KB.
- **Above 256 KB:** lookup latency (linear scans) and mount time grow linearly. Above 512 KiB they are
  user-visible without a RAM index (PERFORMANCE.md).

## 5. What would change these conclusions

- **Upstream publishes an application area:** rank 1 becomes real. The store mounts there with
  `M17S_ERR_FOREIGN` protection against anything left behind.
- **Upstream gives DM32 a staging area elsewhere:** rank 2 becomes easier.
- **A real backup shows the owner's ID database near the top of area 2:** shrink the carve-out, or use rank 2.
