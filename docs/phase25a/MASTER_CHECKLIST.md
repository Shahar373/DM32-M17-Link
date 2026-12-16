<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: master checklist

Status: DONE, PARTIAL, NOT_DONE, BLOCKED_BY_HARDWARE. Evidence label in brackets.

## Git and ownership

| Item | Status | Evidence |
|---|---|---|
| Branch from `develop` (`9aab6e6`) | DONE | `claude/fervent-newton-brdrgn` (permitted session branch used in place of `feature/home-e3`) |
| No push to main or develop, no force-push | DONE | |
| Focused commits, PR to `develop`, not merged | DONE | PR left open |
| Overlays 1100 to 1109 reserved, only 1100 used | DONE | `firmware/overlays/1100-m17link-home-e3.patch` |
| Messenger V2, audio, storage, build scripts, GitHub Actions, root docs not edited | DONE | one guard in `m17link_ui.c` (IR-25A-01) is the only touch of a messaging file |
| `firmware/upstream.lock` unchanged | DONE | |

## Implementation

| Item | Status | Evidence |
|---|---|---|
| A to E kept | DONE | images byte-identical [BUILD] |
| E.3 as a separate build value (`CONFIG_M17LINK_HOME=6`) | DONE | [HOME_E3_ARCHITECTURE.md](HOME_E3_ARCHITECTURE.md) |
| Default home unchanged in daily, integration, lean (and lean-net, experimental) | DONE | [data/byte_identity.tsv](data/byte_identity.tsv) [BUILD] |
| Evaluation build script | DONE | `tools/home-e3/build_eval.sh` |
| Genuine firmware UI code | DONE | compiled into the firmware images and uiSim |
| Status bar (state, mode, clock only when valid, GPS, USB, battery, unread) | DONE | RadioFoundry strip unchanged; clock only with GPS on and a fix [SIMULATION] |
| Channel and frequency layouts (stored, VFO, long, empty, unknown) | DONE | [SCREEN_LAYOUT.md](SCREEN_LAYOUT.md) |
| Mode information M17 / FM / DMR / AM / host data | DONE | [MODE_INFORMATION.md](MODE_INFORMATION.md) |
| Signal meter: segmented, numeric, invalid and asleep states, no flicker, bounded memory, no S-units, no TX power | DONE | [SIGNAL_METER.md](SIGNAL_METER.md) [HOST, SIMULATION] |
| RSSI stale detection beyond "no reading" and battery save | PARTIAL | needs a view timestamp (IR-25A-02) |
| Last heard: callsign, age, historical average, frames; nothing invented | DONE | |
| Messages: unread, preview, sender, age, outgoing states, empty inbox, Hebrew and English | DONE | [DYNAMIC_STATES.md](DYNAMIC_STATES.md) |
| No new RF or modem function, no encryption, no frequency hopping | DONE | the diff adds display code only; T-03, T-10 |
| Design-only proposals | DONE | [DESIGN_REQUIREMENTS.md](DESIGN_REQUIREMENTS.md) |

## Evidence

| Item | Status | Evidence |
|---|---|---|
| 25 dynamic states | DONE | [DYNAMIC_STATES.md](DYNAMIC_STATES.md) [SIMULATION, SYNTHETIC] |
| ≥ 30 screenshots at 240x320 | DONE | 100 [SIMULATION] |
| D vs E vs E.3, English, Hebrew, light, dark, weak/strong/no signal | DONE | `sheets/` |
| Enlarged previews, side-by-side sheets, offline HTML, PDF, interactive selector | DONE | gallery folder |
| Memory: flash, static RAM, stack, temporary memory | DONE | [MEMORY_REPORT.md](MEMORY_REPORT.md) [BUILD] |
| Render time and redraw work | DONE | [PERFORMANCE.md](PERFORMANCE.md) [HOST, SIMULATION] |
| Budgets and stack thresholds not weakened | DONE | floors file unchanged; UI free 640 B |
| Tests (sim, navigation, Hebrew, messaging, theme, memory, stack, menu audit, builds, layout, transitions, display only) | DONE | [TEST_RESULTS.md](TEST_RESULTS.md) |
| Hardware validation | BLOCKED_BY_HARDWARE | [HANDOFF.md](HANDOFF.md) checklist |
| Comparison with the owner's concept image | NOT_DONE | image not attached (K-01) |

## Documents

| Document | Status |
|---|---|
| MASTER_CHECKLIST, DESIGN_REQUIREMENTS, BASELINE_COMPARISON, HOME_E3_ARCHITECTURE, SCREEN_LAYOUT, SIGNAL_METER, MODE_INFORMATION, DYNAMIC_STATES, HEBREW_SUPPORT, MEMORY_REPORT, PERFORMANCE, TEST_RESULTS, KNOWN_ISSUES, INTEGRATION_REQUESTS, HANDOFF, REPORT_HE | DONE |
