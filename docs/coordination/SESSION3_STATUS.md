<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Session 3 status: radio UI, Hebrew and UX

Branch: `claude/radio-ui-hebrew` (the same commits are on `claude/gifted-dirac-wcmwbj`), based on `codex/c1a-timing`
at 8d7c583. Nothing is merged into the main branch, and nothing was flashed or transmitted.

| Phase | State | Result |
|---|---|---|
| Review of Session 1's Hebrew research | done | `bidi.py` cherry-picked (3a5c449) and two bugs fixed: N0 brackets and `wrap()`. Differential tests against python-bidi ≥ 0.5 |
| UI-1 menu audit | done | [RADIO_MENU_AUDIT.md](../development/RADIO_MENU_AUDIT.md), from a simulator walk of the DM32 daily build (67 → 73 screens) |
| UI-2 menu redesign | done (overlay 0202) | M17 messages on Hub 8 (4 → 2 presses), 3 dead-end Tools rows hidden, 3 labels clarified, Back checked on every screen |
| UI-3 home designs | done (overlay 0201) | A, B, C in the simulator. C recommended, on in experimental |
| UI-4 Hebrew | done (overlay 0200) | messages, quick replies, read, inbox, Sent. UAX #9 subset in C, OFL font, 2 test suites, +11 KB flash. Menus stay English, and contacts are blocked by the codeplug format |
| UI-5 quick replies | done | 10 Hebrew defaults, through the existing compose path. Stored Hebrew replies wait for S2-2 |
| UI-6 comm mode | partly | "M17 mode: Voice 3200 / Voice + data 1600". Data only waits for S2-5 |
| UI-7 message states | done | the messenger's five states, "delivered" only on a receipt |
| UI-8 link quality | documented, blocked | no metric exists yet (S2-6). Nothing is estimated |
| UI-9 notifications | done (0202) | SMS notice (was silent), "Delivered to", "Not sent to". [RADIO_NOTIFICATIONS.md](../architecture/RADIO_NOTIFICATIONS.md) |
| UI-10 boot logo | done (overlay 0203) | M17LINK start-up screen, placeholder logo, converter `tools/radio_ui/boot_logo.py`. Bootloader untouched. Experimental only |
| UI-11 buttons | done | key map audit in RADIO_MENU_AUDIT.md. A side-key action for messages is proposed (RF-1) |
| Gallery and visual regression | done | `tools/radio_ui/session3_gallery.sh`, [index.html](../development/ui-previews/session3/index.html) |
| Reproducibility | done | fresh RadioFoundry tree at 56417e3e: overlays 0001–0008 and 0200–0203 apply, both profiles build to the same sizes |

## Cycle 2

| Item | State | Result |
|---|---|---|
| P1 visual review package | done | [RADIO_UI_REVIEW.html](../development/ui-previews/session3/RADIO_UI_REVIEW.html), self-contained. 58 simulator screenshots, PNGs, a home comparison sheet, a PDF and each shot's build in `review/manifest.json`. Made by `tools/radio_ui/session3_review.py` |
| P2 Hebrew keypad input | done (overlay 0204) | multi-tap Hebrew and English, two Hebrew key maps (A alphabetical, B phone keypad), finals, cursor, logical UTF-8, byte budget that never cuts a character (80 or 160 B). [HEBREW_INPUT.md](../architecture/HEBREW_INPUT.md), [KEYPAD_INPUT_TESTS.md](../development/KEYPAD_INPUT_TESTS.md) |
| P3 Hebrew menus | done (overlay 0206) | optional, English stays default. 299 of 1,505 strings translated (every screen on the daily path), right-to-left lists. +31 KB flash. [RADIO_LOCALIZATION.md](../architecture/RADIO_LOCALIZATION.md) |
| P4 home design D | done (0205) | A/B/C/D with the same radio state side by side. [HOME_SCREEN_COMPARISON.md](../development/HOME_SCREEN_COMPARISON.md). The daily home is unchanged |
| P5 notification center | done (0205) | last 8 events, 10 s de-duplication, quiet mode, "Delivered" only on a receipt |
| P6 link quality | UI done, data blocked | validity flags, "not reported" for missing values, no distance. Fixtures in the simulator only. Data waits for S2-11 |
| P7 quick reply editing | done (0205) | edit, delete, move, restore, in the messenger's own list. 24 B today, 48 B after S2-2 with no UI change |
| P8 messages navigation | done (0205) | both kept: separate inboxes plus an optional "All messages" view with All/M17/DMR filters. Side key: proposal only (RF-1) |

Tests: m17lInputTest 129 checks (layouts A and B, English and Hebrew UI), m17lMenuAudit 76 screens in English and
Hebrew, unit tests 9/9 (ctest). Overlays 0001–0008, 0101, 0200–0206 apply to a fresh RadioFoundry tree at 56417e3e.

Current sizes (m17link-daily): 671,200 B flash (74.49 %), 182,256 B RAM (86.19 %), UI task stack 400 B free.
Experimental: 712,872 B (79.11 %), 182,768 B (86.43 %), UI stack 400 B free. Cost of each switch:
[RADIO_UI_REDESIGN.md](../architecture/RADIO_UI_REDESIGN.md#cost-of-each-cycle-2-switch).

Open items are in [SESSION3_REQUESTS.md](SESSION3_REQUESTS.md). Decisions for Shahar are in
[SESSION3_HANDOFF.md](SESSION3_HANDOFF.md).
