# Phase 18B master checklist

**Labels:** HOST, SIMULATION, SYNTHETIC, BUILD, STATIC ANALYSIS, DATASHEET, CALCULATION. **HARDWARE: nothing in this
phase.**

## Git and process
- [x] develop fetched; baseline `9aab6e6`
- [x] Work on `feature/storage-integration`
- [x] Only owned paths written: `research/storage/`, `tests/storage/`, `tools/storage-analysis/`, `docs/phase18b/`,
  `docs/development/ui-previews/phase18b/`
- [x] Logical checkpoints committed and pushed; no force-push, no history rewrite, no branch deleted; nothing pushed
  to main or develop
- [x] PR to develop opened and left open (HANDOFF)

## Safety
- [x] No radio, serial device, SDR, RF, flashing, or physical flash write or erase
- [x] No change to codeplug, factory, calibration or bootloader data
- [x] No production firmware or storage driver changed; Phase 19A sources compiled read-only
- [x] No encryption, no key storage, no frequency hopping, no transmission of audio recordings
- [x] Write and recovery tests only on synthetic images; no real backup used; none committed
- [x] No unused-looking range classified as approved storage
- [x] Synthetic results never presented as physical compatibility
- [x] `firmware/upstream.lock` unchanged

## 18B.1 reserved space and datasheets
- [x] The 8.20 MiB by origin: documented feature, future development, profile, ownership, compatibility, needs
  clarification (RESERVED_SPACE_AUDIT 2)
- [x] Documentation conflicts G1–G6 (RESERVED_SPACE_AUDIT 3)
- [x] Datasheets: erase geometry, page program, partial-program limits, endurance, power interruption, chip
  differences (FLASH_DATASHEETS)
- [x] Every finding with source, evidence, confidence, uncertainty and validation (OWNERSHIP_CONFIDENCE)
- [x] Ranked allocation strategies (RESERVED_SPACE_AUDIT 4)

## 18B.2 backup analyzer v2
- [x] read1/read2 comparison, SHA-256, size checks, sector-level diff, utilization, ownership overlay, repeated
  structures, map comparison, unknown regions, missing and truncated files, privacy warnings
- [x] HTML, JSON, CSV, SVG; Hebrew and English; tkinter window
- [x] The six required Windows launchers plus Linux equivalents; synthetic fixtures; exact Hebrew Windows steps
- [ ] Run on Windows (K18B-7): owner

## 18B.3 contract
- [x] `m17a@1.0`: types, safety rules S1–S5, ids never reused, errors, versioning (STORAGE_CONTRACT)

## 18B.4 messenger integration
- [x] 14 steps, plus the Phase 19A messenger through `m17l_conv_store_t`; power-cut sweeps; Windows demo launcher
  (MESSENGER_INTEGRATION)

## 18B.5 voice
- [x] 5/10/15/30/60 s × Codec 2 1600/3200: overhead, capacity at 64 KiB–1 MiB, interrupted recording, cancel,
  deletion, retention, fragmentation (VOICE_STORAGE)

## 18B.6 memory and performance
- [x] Stack reduction 1.7 KB → 1.22 KB; C-SKY cross-compile; comparison with 18A (MEMORY_BUDGET)
- [x] Measurements at 64 KiB, 128 KiB, 256 KiB, 512 KiB and 1 MiB (PERFORMANCE)

## 18B.7 endurance and recovery
- [x] 20k+ interrupted operations (43,050 cuts), 10k restarts, full-storage cycles (quota-full events), v0 → v1
  migrations, Hebrew/Unicode texts, sanitizers, corrupt indexes, partial-program counts (ENDURANCE, RECOVERY_TESTS)
- [ ] 500k mixed operations: **not completed**; stopped at 200,000 operations by the 2-hour job limit, no result (ENDURANCE 4; command there)

## Deliverables
- [x] All 18 documents in `docs/phase18b/`
- [x] Offline dashboard (`STORAGE_DASHBOARD_18B.html`)
- [x] Hebrew report with the remaining decisions and the Windows steps (REPORT_HE)
- [x] Integration requests for other sessions and upstream (INTEGRATION_REQUESTS)
