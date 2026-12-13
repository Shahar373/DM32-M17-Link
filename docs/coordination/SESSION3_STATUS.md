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

Current sizes (m17link-daily): 671,088 B flash (74.47 %), 182,256 B RAM (86.19 %), UI task stack 400 B free.
Experimental: 671,976 B, 182,264 B.

Open items are in [SESSION3_REQUESTS.md](SESSION3_REQUESTS.md). Decisions for Shahar are in
[SESSION3_HANDOFF.md](SESSION3_HANDOFF.md).
