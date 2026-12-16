# Phase 18B.1: ownership and datasheet findings, with confidence

Every finding of 18B.1 in one place. For each:
- **Source:** where it comes from.
- **Evidence:** what was read.
- **Confidence:** HIGH, MEDIUM or LOW.
- **Uncertainty:** what could make it wrong.
- **Validation:** how to settle it.

Sources:
- RadioFoundry is read at the pinned commit `606f3fe3` (`firmware/upstream.lock`), read-only.
- Datasheets are public PDFs (section 3).
- **No radio was read.**

## 1. Flash ownership (data flash, 16 MiB)

| # | Finding | Source | Evidence | Conf. | Uncertainty | Validation |
|---|---|---|---|---|---|---|
| O1 | No byte of the 8.20 MiB "reserved" space is free | RF specs + board files | every reserved range has an owner or a documented future use (RESERVED_SPACE_AUDIT 2) | HIGH | an undocumented upstream intention could free a range, but it cannot add a free one | upstream statement (IR-18B-2) |
| O2 | 0x70B000–0x70DFFF is EEPROM growth room | `codeplug-settings.md` 25–26 | image ends at 0x70AEF0; RFKV at 0x70E000 | HIGH | – | – |
| O3 | 0x70F000 is RFKV continuation | `codeplug-settings.md` 2 | "may continue into the next sector" | HIGH | – | – |
| O4 | 0x710000–0x710FFF is a protected calibration copy | `board.toml` protect list; `hardware-dm32.md` 10.1 | explicit protect range | HIGH | – | – |
| O5 | 0x71B000–0x71DFFF is the satellite store, **only** with `CONFIG_SATELLITE_TLE` | `boards/dm32/board.c:254` | conditional address | HIGH | whether non-TLE builds may use it | upstream (IR-18A-4c) |
| O6 | 0x71E000–0x71FFFF is the HIL write-test range | `board.toml [hil] write_test` | explicit | HIGH | – | – |
| O7 | ID database room is 7,766,016 B and ends at `openfw_end` 0xF00000 | `open-firmware-cps.md` 7.5, `iddb-compact.md` | addresses + format sizes | HIGH | – | – |
| O8 | A worldwide database fills about half that room (format N about 4 MB per 100k users; format C 1.45 MB per 133,148) | `iddb-compact.md` | documented totals | MEDIUM | per-user size derived; the owner's database size unknown | analyzer on the owner's backup (H-18B-0d) |
| O9 | A carve-out is safe only if `openfw_end` is lowered | `open-firmware-cps.md` 7.5 (uploads write up to `openfw_end`) | upload size is bounded by `openfw_end` only | HIGH | – | upstream change (IR-18B-2) |
| O10 | 0xF00000–0xFFFFFF is the native codeplug (draft, "not built"); factory reset erases it when 'ODRN' is present | `codeplug-native.md` 4; `core/storage/storage.h:97` | spec text | HIGH | the draft may change size | upstream (IR-18B-3) |
| O11 | Other boards put a 256 KB TFTP/CPS-fast staging area at 0xF00000; DM32 has none, so DM32 refuses TFTP codeplug writes | `boards/md380/flash_md380.c:27`, `boards/md9600/store_md9600.c:24`, `boards/uv380_family/flash_uvf.c:24`; `docs/spec/tftp.md` 71, 76–78 | code + spec | HIGH | – | – |
| O12 | DM32 is likely to get staging in its top megabyte if it gains TFTP codeplug writes | inference from O10, O11 | pattern on every other board | LOW | upstream may choose another place | upstream (IR-18B-3) |
| O13 | Ranges classed UNKNOWN or POTENTIALLY USED (0x14A000, 0x176000, 0x278000–0x27EFFF, 0x6DC000–0x6FFFFF, 0x730000–0x74FFFF, 0x790000–0x79AFFF) are not usable | 18A FLASH_OWNERSHIP; stock firmware unknown | erased-looking ≠ free | HIGH (that they must not be used) | their real owners | upstream / vendor; never by observation alone |
| O14 | Return to stock firmware may overwrite 0x6DC000 and above | 18A K9 | stock layout | MEDIUM | stock internals unknown | – (the store detects FOREIGN data and re-formats only with consent) |

## 2. Datasheet findings

Details: [FLASH_DATASHEETS.md](FLASH_DATASHEETS.md).

| # | Finding | Source | Conf. | Uncertainty | Validation |
|---|---|---|---|---|---|
| F1 | All accepted parts: 4 KB sector erase, 256 B page program, 32/64 KB block erase | all 7 datasheets | HIGH | – | – |
| F2 | Worst-case 4 KB erase 400 ms (GD25Q128E 500 ms hot); page program max 3 ms | datasheets, max columns | HIGH | the fitted part's real times | H-18B-4 |
| F3 | **No datasheet gives a partial-program (NOP) limit.** Puya recommends one program per page and points to an application note that was not found | all 7; PY25Q128HA | HIGH that nothing is stated; LOW on what the parts tolerate | real behaviour | IR-18B-6, H-18B-2 |
| F4 | M17P never programs a byte it knows it has programmed; after a power cut it can re-program bytes a cut program left reading erased (292 B in 15 programs over 43,050 cuts) | simulator counters in every 18B run | HIGH (SIMULATION) | whether such bytes are weak on a real chip | H-18B-3 |
| F5 | Endurance 100k cycles (BoyaMicro BY25Q128ES gives "typical" only); retention 20 years | datasheets | MEDIUM for BY-ES | typical-only figure | H-18B-5 |
| F6 | No datasheet describes power loss during program or erase | all 7 | HIGH | real behaviour | H-18B-3 |
| F7 | BY25Q128ES has no program suspend; the store uses no suspend at all | datasheet | HIGH | – | – |
| F8 | W25Q128JV-IM/JM report JEDEC EF 70 18, not accepted by `board.toml` | Winbond JV datasheet | HIGH | whether that variant is fitted in any DM32 | IR-18B-5 |

## 3. Datasheet sources (public, read in this session)

| Part | Document | URL |
|---|---|---|
| Winbond W25Q128JV | Rev M | https://mm.digikey.com/Volume0/opasdata/d220001/medias/docus/7161/256_W25Q128JV.pdf |
| Winbond W25Q128JV | Rev F | https://www.winbond.com/resource-files/w25q128jv%20revf%2003272018%20plus.pdf |
| Winbond W25Q128FV | Rev M | https://www.winbond.com/resource-files/w25q128fv%20rev.m%2005132016%20kms.pdf |
| GigaDevice GD25Q128E | | https://atta.szlcsc.com/upload/public/pdf/source/20260812/FF17F39AEB36D924F62B7DEEF4BA9508.pdf |
| GigaDevice GD25Q128C | Rev 2.5 | https://files.pine64.org/doc/datasheet/pine64/GD25Q128C-Rev2.5.pdf |
| Puya PY25Q128HA | | https://atta.szlcsc.com/upload/public/pdf/source/20250117/E5397163A091235CFF3CDB19865BC1CE.pdf |
| BoyaMicro BY25Q128ES | | https://datasheet.lcsc.com/datasheet/pdf/bc030e60576ded12c89e53fa26559f3e.pdf |
| BoyaMicro BY25Q128AS | | https://datasheet.lcsc.com/datasheet/pdf/cc9cf251f65054160d01943a6e84d776.pdf |

## 4. How confidence was assigned

| Level | Rule |
|---|---|
| HIGH | Stated in code or a spec at the pinned commit, or in a datasheet table |
| MEDIUM | Derived from stated numbers, or typical-only figures |
| LOW | Inferred from a pattern; no statement |
