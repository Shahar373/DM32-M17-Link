# Phase 18A.2: offline backup analyzer

`tools/storage-analysis/analyze_backup.py` (Python 3.8+, standard library only), with `analyze_backup.bat` (Windows)
and `analyze_backup.sh` (Linux/macOS). Hebrew guide for Windows: [BACKUP_ANALYZER_GUIDE_HE.md](BACKUP_ANALYZER_GUIDE_HE.md).

**Tested only on SYNTHETIC images** (`tests/storage/synth_images.py`, `tests/storage/test_backup_analyzer.py`). It
was never run on a real backup in this phase, and no real backup was requested.

## What it does

```
analyze_backup.py BACKUP [OTHER_BACKUP] [--out DIR] [--kind auto|data|program|raw] [--no-html]
```

| Feature | Detail |
|---|---|
| Input | an explicit file path the owner chooses; read once, read-only; size and modification time checked before and after; SHA-256 checked again at the end |
| Output | `DIR/report.html` (self-contained, English + Hebrew labels) and `DIR/summary.json`; it refuses to write over an input |
| Identity | size, SHA-256; two identical files are reported as identical |
| Comparison | changed byte ranges (merged across gaps < 16 B), changed sectors, bits programmed (1→0) and erased (0→1), changed bytes per ownership region |
| Utilization | each 4 KB sector classified as erased, zero, one repeated byte, mostly erased, data, or dense (entropy ≥ 7.2 bits/byte) |
| Ownership beside observation | for a 16 MiB data image, every region of the source-based map with its class, confidence and observed sector counts; two sector maps (observed vs owned) |
| Structure markers | only structures documented in the pinned sources: stock page block ids and the calibration page (offset only), the decoded calibration copy header, RFKV (magic, version, CRC), OSET slots (valid/free/other, sequence range), journal J0 state, `OpenGD77`, ID database header (format, record count), `VP`, `ODRN`, zone/channel in-use counts, M17Link `M17P`/`M17G` sectors; for a 1 MiB program image: bootloader, application sectors, `DDRC` codec slot |
| Kinds | `data` (16 MiB), `program` (1 MiB), `raw` (any size: sector classes and M17Link markers only) |

## What it never does

- No network access (no network modules are imported; a test checks this), no upload, no telemetry.
- No writes to an input (no write modes are used on inputs; a test checks the hash, size, mode and mtime).
- No stored text in a report: no callsigns, names, contacts, DMR IDs, PINs, messages, calibration values. Only
  counts, offsets, sizes and hashes. A test plants fake callsign, Hebrew name and PIN strings in a synthetic image
  and checks that none appears in either output.
- It never calls a sector free. "Erased" is an observation; the report says so at the top and shows the
  source-based ownership next to it.

## Privacy note for the owner

A data-flash backup contains the owner's contacts, channels and calibration. The report is designed to be shareable,
but the backup itself is not: keep it private. The SHA-256 identifies the exact file and can be shared.
