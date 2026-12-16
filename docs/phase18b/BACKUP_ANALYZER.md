# Phase 18B.2: backup analyzer v2

**Label: SYNTHETIC.**
- Tested on synthetic 16 MiB images only (`tests/storage/synth_images.py`, `tests/storage/test_storage_tools.py`,
  18 tests).
- No real backup was available in this session (KNOWN_ISSUES K18B-8).
- The tool is **read-only and offline**:
  - It opens files for reading only, and refuses an output folder that would contain an input.
  - The self-test checks that the inputs' modification times did not change.
  - It never opens a serial port, never contacts a radio, and uploads nothing.
- The Hebrew step-by-step guide is in [BACKUP_ANALYZER_GUIDE_HE.md](BACKUP_ANALYZER_GUIDE_HE.md).

## 1. What it does

`tools/storage-analysis/storage_tools.py` extends the Phase 18A `analyze_backup.py`, which is reused unchanged.

| Feature | Detail |
|---|---|
| Input checks | missing, empty, truncated (< 16 MiB), oversized, a size that is not a whole number of sectors, an unknown name and size (analysed as raw bytes, without the map); a warning if the file is inside a git working tree (risk of committing it) |
| Identity | size and **SHA-256** of each file |
| Two reads | finds `read1\q128.bin` and `read2\q128.bin` in a folder (case-insensitive), or takes two paths |
| Sector-level diff | per 4 KB sector: bytes differing, bits 1→0 and 0→1, classified as *programmed only* (log or append; no erase between the reads), *erased*, *rewritten* (erase + program), or *size differs* |
| Utilization | per sector class (erased, zero, one repeated byte, mostly erased, data, dense) and per MiB |
| Ownership overlay | every range of the Phase 18A ownership map ([../phase18a/FLASH_OWNERSHIP.md](../phase18a/FLASH_OWNERSHIP.md)) next to what the file shows |
| Repeated structures | groups of identical sectors; fixed-size records found by the most common 4-byte header at 16-byte steps (stride = gcd of the distances) |
| Map comparison | data where ownership is UNKNOWN or POTENTIALLY USED; regions the firmware uses but that are erased in this file (which does **not** make them free) |
| Unknown regions | listed separately; never presented as free |
| Structure markers | documented structures only (stock codeplug pages, calibration, RFKV, settings ring, journal, custom data, ID database, voice prompts, native codeplug, zones, channels, M17P and M17G sectors): counts and offsets, never text |
| Privacy | counts of text runs, Hebrew runs, callsign-like strings and 7-digit numbers; **no text, callsign, name or number is ever written to a report**; one warning per file |

## 2. Outputs

Written to `%USERPROFILE%\M17Link-storage-reports\<time>-<name>\` (Linux: `~/M17Link-storage-reports/…`), unless `--out DIR` is
given. `ANALYZE_BACKUP.bat FILE` keeps the 18A behaviour and passes `--out`: the report goes to
`m17link-storage-report\` next to the backup. The backup itself is only read.
`LATEST.txt` points at the newest folder.

| File | Content |
|---|---|
| `report.html` | the full report, **Hebrew and English** (buttons at the top; Hebrew right-to-left; the memory map stays left-to-right) |
| `summary.json` | everything in machine-readable form |
| `regions.csv` | ownership regions with the observed sector classes |
| `sectors.csv` | one row per sector per file |
| `changes.csv` | comparison only: one row per changed range |
| `memory_map.svg` | ownership bar and observed bar per file |

Screenshots (synthetic pair):
- `docs/development/ui-previews/phase18b/analyzer_report_top_{he,en}.png`
- `docs/development/ui-previews/phase18b/analyzer_comparison_{he,en}.png`

## 3. Commands

| Windows (double-click or drag files onto it) | Linux | Python |
|---|---|---|
| `INSTALL_STORAGE_TOOLS.bat`: checks Python, tkinter and an optional C compiler, then runs the self-test. **Installs nothing** | `install_storage_tools.sh` | `storage_tools.py selftest` |
| `ANALYZE_BACKUP.bat [file] [file2]`: no file opens a small window (exits 2 when `M17_NOPAUSE` is set); two files compare; failure exits 1. Replaces the 18A `analyze_backup.bat` (K18B-15) | `analyze_backup_v2.sh FILE` | `storage_tools.py analyze FILE [--out DIR]` |
| `COMPARE_BACKUPS.bat FOLDER` or `COMPARE_BACKUPS.bat FILE1 FILE2` | `compare_backups.sh …` | `storage_tools.py compare --folder DIR` / `compare A B` |
| `OPEN_STORAGE_REPORT.bat`: opens the latest report | `open_storage_report.sh` | `storage_tools.py open [--print-only]` |
| `TEST_STORAGE_TOOLS.bat`: self-test on synthetic images, then the messenger demo if a compiler exists | `test_storage_tools.sh` | – |
| `RUN_MESSENGER_DEMO.bat` | `run_messenger_demo.sh` | `run_messenger_demo.py` |
| – | – | `storage_tools.py gui`: tkinter window, Hebrew/English |

Exit codes:
- 0: ok.
- 1: the analysis failed (the message says why).
- 2: input or usage problem (for example, an output folder that would contain an input).
- 9: Python missing.

`M17_NOPAUSE=1` and `M17_NO_OPEN=1` make the BAT files scriptable.

## 4. How to read a comparison

Two reads of the same radio taken minutes apart should differ **only** in the settings ring (0x711000) and the
journal (0x719000): the radio saves settings while it is used.
- **Programmed only** (bits 1→0 only): a log or an append, which is expected there.
- **Changes anywhere else:** read the radio again with the owner's usual tool. If the change repeats, keep both
  reports and send them, **not the backups**, to the developers.
- **"Erased" or "rewritten" in a calibration, codeplug or factory range:** stop and report.

## 5. What it is not

- **Not an ownership oracle.** An erased-looking range stays UNKNOWN or RESERVED in the report.
- **Not a writer.** No mode writes a backup or a radio.
- **Not verified on Windows itself** (K18B-7). The BAT text is tested: CRLF, `chcp 65001`, quoting, no `\"`.
