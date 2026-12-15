> **Superseded (Phase 16).** Phase 9 record. Current: [docs/phase16/KNOWN_ISSUES.md](../phase16/KNOWN_ISSUES.md).

<!-- SPDX-License-Identifier: MIT -->
# Known issues and open items (Phase 9)

| # | Issue | Impact | State | What closes it |
|---|---|---|---|---|
| K1 | **Codec 2 1600 timing on the radio is unresolved.** Physical runs: peak 24.04 ms and 18.37 ms, mean about 14.4 ms; target below 16 ms, deadline 20 ms | 1600 voice can miss its half-frame deadline | BLOCKED on hardware evidence | The fef59f1 A/B diagnostic (part B of the Windows kit), then a decision from its numbers. No RTOS priority was changed and RAM FFT stays diagnostic-only |
| K2 | c2fx Codec 2 tables: the licence grant is unanswered | No firmware image that links c2fx may be published | BLOCKED (licensing) | A written grant, or the no-voice profile for anything distributed |
| K3 | Nothing in Phase 9 ran on the radio | Every firmware result is BUILD_VERIFIED, HOST_VERIFIED or SIMULATION_VERIFIED only | Open | HARDWARE_READINESS.md parts A, B, C |
| K4 | S2-C channel activity (`valid` 0x20) is not reported | Hosts treat channel activity as unknown | Deferred by decision | A hardware measurement of squelch and RSSI behavior on the DM32's M17 path (API_COMPATIBILITY.md) |
| K5 | Quick replies written over QR_SET are volatile | A power cycle restores the defaults | By design | A verified flash area for the messenger store; none exists on the DM-32UV map today, and none is assumed |
| K6 | The Link quality screen shows counts after a halving (`M17L_LQ_F_SCALED`) without marking them as scaled | After 44 minutes of one transmission the frame counts are halved; ratios stay correct (within 0.02 %) | Open, cosmetic | A "scaled" mark on the station screen; the debug link already reports `lq.scaled` |
| K7 | `tasks cpu` is answered only by images with `CONFIG_TASK_CPU` (the c1a pair) | In part C, `hw_collect` records that request as failed on daily or integration images; the other files stand | By design | Use the c1a pair for CPU figures |
| K8 | The Hebrew scratch buffers (`gfx.c` `vis`, `m17h_text.c` `w`) are single-owner | Safe today: only the UI task draws | Constraint | A caller outside the UI task must bring its own buffer |
| K9 | The FreeRTOS heap size has no runtime measurement | Cannot shrink `ucHeap` safely | Open | A heap minimum reading on the radio (MEMORY_REPORT.md, candidate 3) |
| K10 | UI stack: 392 B free (332 B in msg-long), 8 B less than before | Within the 128 B margin of the static check | Watch | Runtime high-water marks (debug link `view --section tasks`) in part C |
| K11 | `m17link-msg-long` and the integration profile are experimental | Not daily candidates | By design | Review of the screenshots and a hardware run |
| K12 | The radio's image hash is assumed to equal the SHA-256 of `rfoundry_dm32.bin` | `fw_identify` relies on it (the image span is the `.bin` size, 586,992 B for rx-only) | To confirm | The first part A reading on an image whose file hash is known |
| K13 | Arabic-Indic digits in the bidi code do not match UAX #9 (S3-C) | None for Hebrew (European digits) | Documented limitation | Only if Arabic is added |

## Not regressions, recorded for the record

- The Session 1 campaign discrepancy (556/173 against 558/186 at `cb52305`) came from an uncommitted working tree,
  not from the code, the clock, scheduling or shared state (REGRESSION_REPORT.md).
- The S2-B misattribution is fixed in the firmware itself (extension v3), not only by Studio's TX lock.
