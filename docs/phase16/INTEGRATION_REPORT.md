# Phase 16 — integration report

Phase 16 joined the four parallel development sessions into one line (`integration/phase-16`). It then connected the
applications around one location format, and added tests, measurements, CI and documentation for the combined
system.

**Validation level of everything new in this phase: HOST / SIMULATION / SYNTHETIC.** No radio was flashed, nothing
transmitted, no SDR or Raspberry Pi was connected, and no real Telegram API was used. The last hardware-validated
state is still Phase 12.1 (`main` = `develop` = `5be7a85`).

## 1. What was integrated

| Source | Phase | Content | Merge |
|---|---|---|---|
| pre-squash line (`3177899`) | 0–8 | joined with strategy `ours` after a containment check; the one unique ROADMAP line was ported | `01bc838`, `afca13d` |
| Session 1 (`f1aae5d`) | 12.2–12.4 | CSMA diagnostics, messenger reasons, SDR fixes, Studio SDR monitor, GPS design | `e31072c` |
| Session 4 (`d8a325e`) | 15A | lean / lean-net profiles, memory tools | `c42798a` |
| Session 2 (`059ca04`) | 13A | Station Map | `0e11aac` |
| Session 3 (`bc7aba7`) | 14A | Home Station, IR-1…IR-9 requests | `0946db6` |

- All four merges were conflict-free.
- Each session tip is still an ancestor of the integration branch. No branch was rewritten or deleted.
- Details: [MERGE_REPORT.md](MERGE_REPORT.md) and the [branch audit](../development/repository/BRANCH_AUDIT.md).

## 2. How the parts fit now

```
DM32 (firmware, M17 VD/SMS/location)  ──RF──>  RSP1A + m17link_sdr (RX only)  ──>  Home Station  ──>  Telegram (mock in tests)
        │ USB/TCP (KISS)                                     │ m17link.location.v1          │ link (not iframe)
        ▼                                                    ▼                              ▼
    Gateway (Pi) ── contacts.location_v1 ──>  Home Station ──────────────>  Station Map  <── Studio adapter
```

Full description: [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md) and
[DATA_FLOW.md](../architecture/DATA_FLOW.md).

**One location format.** `m17link.location.v1` is produced by:
- the SDR decoder,
- the Gateway (a new `location_v1` in each contact, dated by the report, schema v4),
- the Studio adapter.

It is consumed by the Home Station and the Station Map ([GPS_INTEGRATION.md](GPS_INTEGRATION.md)).

**Firmware fixes for location sharing:**
- sharing is off after every restart;
- the sign is correct for −1…0;
- a typed-in position is never sent as GPS;
- a missing fix is never shown as fresh;
- no position is derived from signal strength;
- export needs confirmation.

**One demo.** `tools/demo/launch_demo.py` starts Gateway, Station Map and Home Station offline. The apps link to each
other with consistent names, Hebrew and English, and right-to-left layout.

## 3. Results by section

| Section | Result | Evidence |
|---|---|---|
| 16.0 audit | DONE | [BRANCH_AUDIT.md](../development/repository/BRANCH_AUDIT.md) |
| 16A merges | DONE; default branch and protection **refused by the API** | [MERGE_REPORT.md](MERGE_REPORT.md), [CI_REPORT.md](CI_REPORT.md) §4 |
| 16B build matrix | 20/20 profiles, 0 warnings; reproducible twice | [BUILD_REPORT.md](BUILD_REPORT.md) |
| 16C memory and stack | lean-net now 1 TCP connection (−1,480 B RAM); every task fits; floors from measurements | [MEMORY_REPORT.md](MEMORY_REPORT.md), [STACK_REPORT.md](STACK_REPORT.md) |
| 16D location | v1 across all components; firmware fixes; Format B host-only | [GPS_INTEGRATION.md](GPS_INTEGRATION.md) |
| 16E Home Station IR-1…9 | DONE | [HOME_STATION_INTEGRATION.md](HOME_STATION_INTEGRATION.md) |
| 16F app integration | DONE | launcher, gallery below |
| 16G 35 scenarios | 37 tests pass | [END_TO_END_TESTS.md](END_TO_END_TESTS.md) |
| 16H performance | 1…1000 stations; memory growth explained (no leak); WebSocket latency; 60-min endurance | [PERFORMANCE.md](PERFORMANCE.md), [ENDURANCE.md](ENDURANCE.md) |
| 16I CI | consolidated; long runs weekly/manual | [CI_REPORT.md](CI_REPORT.md) |
| 16J repository | root docs, index, architecture/development/release docs, templates, `.gitignore`, superseded banners | [docs/INDEX.md](../INDEX.md), [REPOSITORY_CLEANUP.md](REPOSITORY_CLEANUP.md) |

Screenshots (simulated data): [ui-previews/phase16](../development/ui-previews/phase16/index.html).

## 4. What is not done

- Hardware validation of anything new ([HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md)). In particular, the lean profile on a DM32 (K2) and a Pi endurance run (K15).
- Default branch and branch protection: the owner must apply them in Settings (K8).
- Closing PRs #1 and #2 and deleting merged branches: a plan only, awaiting the owner ([REPOSITORY_CLEANUP.md](REPOSITORY_CLEANUP.md)).
- Encryption and the security review: Phase 17 ([design](../planning/PHASE17_SECURITY_DESIGN.md)).

All open items: [KNOWN_ISSUES.md](KNOWN_ISSUES.md).
