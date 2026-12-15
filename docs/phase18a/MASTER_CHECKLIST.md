# Phase 18A master checklist

Labels: HOST, SIMULATION, SYNTHETIC, BUILD, STATIC ANALYSIS. HARDWARE: nothing in this phase.

## Git and process
- [x] develop fetched; base `237bc1c` verified; PR #5, #4, #6 merged (REPOSITORY_AUDIT.md)
- [x] Work on `claude/eager-fermat-viiazy` (environment-assigned; see KNOWN_ISSUES K17)
- [x] Session-start record (SESSION_START.md)
- [x] Only owned folders written: `research/storage/`, `tests/storage/`, `docs/phase18a/`, `tools/storage-analysis/`
- [x] Logical checkpoints committed and pushed; no force-push, no history rewrite, no branch deleted
- [x] PR to develop opened and left open for review (see HANDOFF.md)

## Safety
- [x] No radio, serial device, SDR, flashing, SPI flash writes, codeplug/calibration/bootloader changes, RF
- [x] No encryption, no frequency hopping, no production storage paths changed, no firmware binaries published
- [x] Destructive tests only on synthetic images created by the tests
- [x] No undocumented range treated as free; no real backup requested or used
- [x] `firmware/upstream.lock` unchanged

## 18A.1 ownership audit
- [x] 26 regions cover 0–16 MiB with no gap (checked in code); five classes; evidence, sources, confidence, compatibility, validation per region (FLASH_OWNERSHIP.md, generated)
- [x] Geometry (FLASH_GEOMETRY.md); corrections and contradictions (REPOSITORY_AUDIT.md 4)

## 18A.2 backup analyzer
- [x] Read-only, explicit input, SHA-256, identical detection, comparison with ranges
- [x] Coarse utilisation, source-backed structure markers, visual map, observation separate from ownership
- [x] No private contents in reports (tested with planted fake strings); no network
- [x] Windows launcher, Linux launcher, Python CLI, HTML report, JSON summary
- [x] Synthetic images only; Hebrew and spaces in paths (Linux launcher and CLI run; Windows launcher not run: K12)
- [x] Hebrew Windows guide (BACKUP_ANALYZER_GUIDE_HE.md)

## 18A.3 architecture
- [x] Comparison of A/B, append-only, circular, journal, filesystem, fixed vs variable; recommendation (STORAGE_ARCHITECTURE.md)
- [x] Portable host implementation, synthetic backend, logical API separate from physical access

## 18A.4 data model
- [x] All record types; safety rules enforced and tested; versioning, stable ids, unknown time, optional fields, UTF-8/Hebrew, integrity, deletion, quotas, retention, migration (DATA_MODEL.md)
- [x] Phase 19A interface proposal (MESSAGING_INTERFACE.md)

## 18A.5 capacity
- [x] 16 KiB–4 MiB, messages max/typical/Hebrew, small categories, overhead, reserve, voice 5–60 s; cross-checked against the C fill (CAPACITY_MODEL.md)

## 18A.6 simulator
- [x] All listed situations; deterministic seeds; recovery guarantees stated (STORAGE_SIMULATOR.md)

## 18A.7 stress
- [x] 100k ops ×3 sizes, 10k restarts, 10k interrupted writes, full cycles, mixed sizes, random deletion, long Hebrew, invalid Unicode, repeated migrations; metrics; sanitizers (STRESS_TESTS.md, RECOVERY_TESTS.md)

## 18A.8 embedded
- [x] C-SKY cross-compile; text/rodata/data/bss, stack, state, heap 0; lean-budget comparison; risks; not linked into production (MEMORY_BUDGET.md)

## Dashboard and docs
- [x] STORAGE_DASHBOARD.html from JSON, offline, en/he, calculator, never shows unknown as free
- [x] All documents in docs/phase18a; REPORT_HE.md; HANDOFF.md
