<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: review of the backup analyzer (read only)

Kind: **HOST** review of existing code, plus **SYNTHETIC** tests. No owner backup was read, fetched or copied. No
analyzer code was changed in this phase.

Hebrew guide for Windows: [BACKUP_GUIDE_HE.md](BACKUP_GUIDE_HE.md).

## 1. What was reviewed

The Phase 18A/18B storage tools in `tools/storage-analysis/`:

| File | Role |
|---|---|
| `storage_tools.py` | The command line and the small Tk window: `analyze`, `compare`, `open`, `gui`, `selftest` |
| `analyze_backup.py` | Size checks, SHA-256, the sector map, the privacy scan (counts only) |
| `ownership.py` | The region ownership map and its classes |
| `ANALYZE_BACKUP.bat`, `COMPARE_BACKUPS.bat`, `OPEN_STORAGE_REPORT.bat`, `TEST_STORAGE_TOOLS.bat` | Windows launchers |

## 2. Findings

| # | Property | Result | Evidence |
|---|---|---|---|
| 1 | Inputs are only read | **Holds** | `test_analyze_is_read_only_and_private` (SHA-256 and modification time before and after) |
| 2 | No network code | **Holds** | `test_tools_have_no_write_or_network_path`: no `socket`, `urllib.request`, `requests`, `http.client` or `serial` use |
| 3 | No delete, rename or replace | **Holds** | Same test: no `os.remove`, `os.unlink`, `os.rename`, `os.replace`, `shutil.rmtree` in the tool sources |
| 4 | Private markers never reach a report or the console | **Holds** | Planted call signs and message text in synthetic images; `test_analyze_is_read_only_and_private` searches every output file and the captured console |
| 5 | A region that reads `0xFF` is never called free | **Holds** | `ownership.py` has five classes (CONFIRMED USED, CONFIRMED RESERVED, POTENTIALLY USED, UNKNOWN, CANDIDATE FOR FUTURE REVIEW) and none means free; data in the uncertain ones is listed under `data_in_unknown_or_potentially_used`; the same test checks that no report says "free region" or "is free" |
| 6 | Size checks | **Holds** | A truncated image and an oversized image are reported, not guessed at; an unknown file is analyzed as raw (`test_size_checks`, `test_unknown_file_is_raw`) |
| 7 | Compare by sector | **Holds** | Two images that differ in known sectors show those sectors; identical files compare identical (`test_compare_two_reads`, `test_identical_reads`) |
| 8 | Program memory | **Holds** | `progmem.bin` analysis runs on the synthetic program image (`test_program_flash`) |
| 9 | Privacy scan reports counts only | **Holds** | Report text lists how many printable runs, call-sign-like strings and so on were found, never the strings |
| 10 | A backup inside a git working tree is warned about | **Holds** (by reading) | `storage_tools.py` `in_git_tree()` adds a warning ("Move it out so it is never committed") |
| 11 | Reports go to one known folder | **Holds** (by reading) | The Windows launchers write `...\m17link-storage-report\` beside the first backup; the command line defaults to `~/M17Link-storage-reports`, outside any git tree; nothing else is written |

Test file: [`tests/device_diagnostics/test_backup_audit.py`](../../tests/device_diagnostics/test_backup_audit.py), 8 tests, all
passing (HOST, SYNTHETIC). The Phase 18 suite `tests/storage` (40 tests) also passes unchanged.

## 3. What the analyzer cannot tell (evidence still required)

- **Real ownership of the radio's external flash.** The ownership map is built from the documented layout and the
  synthetic images. Which regions the stock firmware, RadioFoundry and the codeplug really use on the owner's radio is
  only known from the owner's own reads (`q128.bin`, `progmem.bin`) taken with the owner's usual read-only tool.
- **Whether an erased region is unused.** Reading `0xFF` means erased, not unused: a module may erase a sector and
  write it later, or keep a journal there. The analyzer therefore never classes such a region as free.
  This phase reserves no storage area (the task forbids it).
- **Whether two reads differ because of the diagnostics.** The diagnostics module keeps everything in RAM and writes
  no flash by design (see [DIAGNOSTICS_ARCHITECTURE.md](DIAGNOSTICS_ARCHITECTURE.md)). Hardware test I2
  ([hardware kit](hardware_kit/CHECKLIST.md)) is where the owner confirms that with two reads.

## 4. How to use it with the diagnostics

1. Before the hardware tests, the owner makes a read-only backup with their usual tool (this repository has no tool
   that reads or writes the radio's flash, and this phase adds none).
2. Run the analyzer on it (guide section 3). Keep the report.
3. After the tests, make a second read and compare the two (guide section 4). Expected differences: message storage
   and settings the owner changed by hand. The diagnostics add none.

## 5. Recommendations (not done in this phase)

- Teach `ownership.py` the region map once the owner's reads confirm it (Phase 18 follow-up).
- Keep the analyzer separate from the diagnostics collector: the collector talks to a radio (read only, allowlisted);
  the analyzer only reads files. Neither should gain the other's capability.
