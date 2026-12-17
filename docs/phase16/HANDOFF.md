# Hand-off: Phase 16 (integration, consolidation, stabilization)

> **Latest (2026-12-17):** Preview 1 RC1 runs on the operator's DM-32UV. Its first over-the-air messages went both
> ways through Telegram (operator-reported). PR #21 is merged as `2e0f68a`. Real-device stage B of the offline kit is
> **pending**. New bug KI-14 (Hebrew in the notification). Current state:
> [docs/phase27a/HANDOFF.md](../phase27a/HANDOFF.md). The rest of this file is the Phase 16 hand-off.

This document replaces the earlier `CHATGPT_HANDOFF` and `CLAUDE_STATUS` documents as the starting point for the
next session. Template: [PARALLEL_SESSIONS.md](../development/PARALLEL_SESSIONS.md).

- **Branch and last commit:** `integration/phase-16` (the same commits are on `claude/friendly-edison-wx0i1p`). The
  pull request to `develop` is named in [MASTER_CHECKLIST.md](MASTER_CHECKLIST.md) and in the final report.
  `main` and `develop` are still `5be7a85`.
- **Done** (HOST / SIMULATION / SYNTHETIC; nothing HARDWARE):
  - **Merges.** Four sessions plus the pre-squash line, with no conflicts ([MERGE_REPORT.md](MERGE_REPORT.md)).
  - **Firmware.**
    - The location fixes.
    - lean-net now uses one TCP connection.
    - 20/20 profiles build; the main profiles are reproducible ([BUILD_REPORT.md](BUILD_REPORT.md)).
    - Stack floors are set from measurements.
  - **Location.** `m17link.location.v1` end to end; Gateway schema v4 ([GPS_INTEGRATION.md](GPS_INTEGRATION.md)).
  - **Home Station.** IR-1…IR-9.
  - **Applications.** Unified demo launcher; navigation by link; Hebrew and English.
  - **End-to-end tests.** 35 scenarios (37 tests).
  - **Performance.** Scale runs up to 1000 stations; memory-growth investigation; WebSocket latency; 60-minute endurance run ([PERFORMANCE.md](PERFORMANCE.md), [ENDURANCE.md](ENDURANCE.md)).
  - **CI.** `ci.yml` is consolidated, and `long.yml` was added ([CI_REPORT.md](CI_REPORT.md)).
  - **Documentation.**
    - Full set of root files and `docs/INDEX.md`.
    - Architecture, development and release documents.
    - PR and issue templates.
    - Phase 17 design.
    - Screenshot gallery.
- **Not done / blocked:**
  - **GitHub settings (owner).** Default branch → `main`, and branch protection. The API refused both with HTTP 403 ([CI_REPORT.md](CI_REPORT.md) §4).
  - **Cleanup (owner).** Closing PRs #1 and #2, and archiving and deleting branches: a plan only ([REPOSITORY_CLEANUP.md](REPOSITORY_CLEANUP.md)).
  - **Hardware validation.** Not done for anything new ([HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md)).
- **Tests run:** see [TESTING.md](../development/TESTING.md) for the commands.
  - `tests/gateway`: 99 passed.
  - `tests/home_station`: 143 passed.
  - `tests/station_map`: 145 passed.
  - `tests/system`: 37 passed.
  - SDK, integration and tools: 562 passed, 3 skipped.
  - The CI jobs listed in [CI_REPORT.md](CI_REPORT.md).
- **Contracts changed:**
  - **Gateway DB schema 3 → 4.** Adds the column `contacts.loc_at`. The migration is automatic; a newer schema is refused.
  - **Gateway `GET /api/v1/contacts`.** Gains `location_v1`; it is an additive change.
  - **`m17link.location.v1`.** Unchanged.
  - **Home Station schema.** Stays at v2.
  - **lean-net.** `TCP_CONNS` goes from 2 to 1. Only one client can connect at a time (K5).
- **Integration requests open:**
  - **Studio:** start `EmbeddedStationMap` (K11).
  - **Station Map:** optional age-based eviction (K18).
  - **Tests:** rename the three `conftest` packages so the suites can share one pytest process (K13).
- **Hot files touched:**
  - `firmware/scripts/build_profiles.sh`
  - `gateway/m17link_gateway/{db,core}.py`
  - `host/sdk/python/m17link/messenger.py`
  - `.github/workflows/*`
  - `STATUS.md`, `ROADMAP.md`, `README.md`
- **Hardware checks needed before anything here is "validated":**
  - HW-F3: lean on a DM32.
  - HW-F5…F9: the must-keep functions in lean.
  - HW-F4: lean-net with two clients.
  - Stack high-water readings.
  - The location fixes on a radio: off after restart, the sign, manual entry not shown as GPS.
  - A two-radio position report reaching the map.
  - HW-P4: a 24 h run on a Pi.
- **Next step:**
  1. The owner applies the GitHub settings and merges the PR to `develop` when CI is green.
  2. The hardware session follows [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md).
  3. Phase 17 follows [PHASE17_SECURITY_DESIGN.md](../planning/PHASE17_SECURITY_DESIGN.md).

## Rules that still apply

Read [AGENTS.md](../../AGENTS.md).
- Never flash, transmit, or connect to a real radio, SDR or Telegram from an automated session.
- Never force-push, and never change `firmware/upstream.lock` unless that is the task.
- Label results HOST, SIMULATION, SYNTHETIC or HARDWARE.
