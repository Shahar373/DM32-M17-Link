<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: master checklist

Status: **Done** (with the kind of evidence), **Not tested** (needs hardware), or **Request** (another owner's file).

## Boundaries

| Requirement | Status |
|---|---|
| No radio, hardware or serial port touched; no flashing; no RF transmission; no physical flash writes | Done: nothing in this phase opened a port or a device |
| No arbitrary memory read or write, no raw dump, no debug backdoor | Done: every value is a named counter; no address/length argument anywhere ([DIAGNOSTICS_ARCHITECTURE.md](DIAGNOSTICS_ARCHITECTURE.md)) |
| No credentials, private payloads, cloud telemetry, automatic upload, location history | Done: privacy tests in `test_devdiag.py` and `test_backup_audit.py` |
| No change to encryption, frequency use, regulatory settings or transmit permissions | Done: no such file touched |
| `firmware/upstream.lock` unchanged; safety gates not weakened; no stack floor changed | Done (`git diff develop -- firmware/upstream.lock firmware/stack_floors.json` is empty) |
| Shared menu not changed permanently; registration interface and build flag | Done ([SYSTEM_INFO.md](SYSTEM_INFO.md)) |
| Overlay range 1400 to 1499; dedicated source files | Done (overlay 1400; `m17link_devdiag*`) |
| Central CI, `STATUS.md`, `ROADMAP.md` untouched | Done; changes requested in [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) |
| No private backups fetched; no backup written, erased or modified; no storage area allocated | Done ([BACKUP_ANALYSIS.md](BACKUP_ANALYSIS.md)) |
| No push to develop, no merge | Done: work on `feature/device-diagnostics`, PR not merged |

## Sections of the task

| § | Requirement | Status | Evidence |
|---|---|---|---|
| 4 | Baseline observability audit with the five classes | Done | [OBSERVABILITY_AUDIT.md](OBSERVABILITY_AUDIT.md) |
| 5 | Versioned module, off by default, fixed size, no allocation, on demand | Done, HOST | [DIAGNOSTICS_ARCHITECTURE.md](DIAGNOSTICS_ARCHITECTURE.md), [TELEMETRY_SCHEMA.md](TELEMETRY_SCHEMA.md) |
| 6 | System Info screen 240×320, English and Hebrew | Done, SIMULATION | [SYSTEM_INFO.md](SYSTEM_INFO.md); on a radio: Not tested (C1 to C4) |
| 7 | Memory diagnostics | Done, HOST | [MEMORY_DIAGNOSTICS.md](MEMORY_DIAGNOSTICS.md) |
| 8 | Stack diagnostics (priority) | Done, HOST | [STACK_DIAGNOSTICS.md](STACK_DIAGNOSTICS.md): runtime marks supported, static bound kept |
| 9 | Audio interface with Session 2 | Done, HOST | [AUDIO_INTERFACE.md](AUDIO_INTERFACE.md): PR #17's 22 keys, real-module check |
| 10 | GPS and battery | Done, HOST | [GPS_BATTERY.md](GPS_BATTERY.md); charging unsupported |
| 11 | Bounded volatile error log | Done, HOST | [ERROR_LOG.md](ERROR_LOG.md) |
| 12 | Read-only host collector, Windows launchers, Linux equivalents | Done, HOST | [HOST_COLLECTOR.md](HOST_COLLECTOR.md) |
| 13 | Offline HTML dashboard, EN/HE, RTL, dark/light | Done, HOST | `tools/device-diagnostics/dashboard.html` |
| 14 | Backup analyzer review, Windows guide, never "free" for 0xFF | Done, HOST + SYNTHETIC | [BACKUP_ANALYSIS.md](BACKUP_ANALYSIS.md), [BACKUP_GUIDE_HE.md](BACKUP_GUIDE_HE.md) |
| 15 | Hardware kit A–I, results template, offline form exporting JSON | Done (kit); tests Not tested | [hardware_kit/](hardware_kit/README.md) |
| 16 | Stability ≥ 10,000 cycles, ASan/UBSan | Done, HOST | 20,000 C cycles with sanitizers; 2 × 10,000 collector cycles ([TEST_RESULTS.md](TEST_RESULTS.md)) |
| 17 | Disabled / minimal / full builds; reserves, stack thresholds, zero new warnings | Done, HOST | [MEMORY_REPORT.md](MEMORY_REPORT.md) |
| 18 | The 22 documents plus the hardware kit | Done | [README.md](README.md) |
| 19 | Commit, push, PR to develop, CI, Hebrew report | Done (see [HANDOFF.md](HANDOFF.md)) | [REPORT_HE.md](REPORT_HE.md) |

## Integration priorities from the follow-up instruction

| Item | Status |
|---|---|
| Review PR #17's audio telemetry read-only; verify the 22 `atest.*` fields | Done ([AUDIO_INTERFACE.md](AUDIO_INTERFACE.md)) |
| Review PR #16's Preview profile and menu interface read-only | Done ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) IR-26A-2, IR-26A-3) |
| Exact integration instructions for both | Done (same) |
| Are runtime stack marks genuine, and for which tasks | Done: yes, every task up to 16 and the IRQ stack ([STACK_DIAGNOSTICS.md](STACK_DIAGNOSTICS.md)) |
| Runtime versus static clearly separated | Done (same, side-by-side table) |
| The diagnostics suite in the CI integration requests | Done (IR-26A-1) |
