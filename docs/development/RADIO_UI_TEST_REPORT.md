<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Radio UI test report (Session 3)

Date: 2026-12-13. Compiler: csky-elf-gcc 14.2.0 (firmware), host gcc (simulator and unit tests). RadioFoundry base:
56417e3e with overlays 0001–0008 and 0200–0203. No hardware was used, nothing was flashed, and nothing was
transmitted.

## Results

| # | Test | Command | Result |
|---|---|---|---|
| 1 | Bidi C port, unit | `tests/unit/test_m17h_text.c` (ctest `m17h_text_unit`) | pass at -O0, -O2, -Os, -O3. ASan and UBSan clean. No warnings with -Wall -Wextra -Wshadow |
| 2 | Bidi reference and C port against UAX #9 | `pytest tests/sdk/test_bidi.py tests/sdk/test_m17h_diff.py` | 16 passed (5,000 random lines against `bidi.py`, 5,000 against python-bidi ≥ 0.5) |
| 3 | Navigation rules, DM32 daily build | `m17lMenuAudit --check` | 73 screens: Back goes one level up everywhere, no dead-end Tools row, Hub 8 → M17 messages. Also passes with `M17L_MENU=0` (67 screens) |
| 4 | RadioFoundry's UI flows and crawl (switches off) | `uiFlowTest` | PASSED |
| 5 | RadioFoundry host suite | `make -C tests/host run` | passed (exit 0): every test program reports 0 failures, no compiler warnings |
| 6 | Firmware build, daily | `build_profiles.sh m17link-daily` | 671,088 B flash (74.47 %), 182,256 B RAM (86.19 %). TX guard, 1600 codec and KISS TNC checks OK. Only warning: `m17l_rf_glue.c:306` (Session 2's, S2-7) |
| 7 | Firmware build, experimental | `build_profiles.sh m17link-experimental` | 671,976 B, 182,264 B, the same checks OK |
| 8 | Stack, static worst case | `make stack-check` (daily, experimental) | every task fits. UI task 400 B free, start-up 640 B |
| 9 | Each switch off | daily with `CONFIG_M17LINK_MENU=n`; `M17LINK_UI=` | builds clean: 670,712 B with the menus off. With every Session 3 switch off, 659,616 B flash and 181,616 B RAM, the same size as before Session 3 |
| 10 | Reproducibility | fresh worktree at 56417e3e, `M17LINK_FW_TREE=<fresh> build_profiles.sh` | all 12 overlays apply, sizes identical to the working tree |
| 11 | Notices in the simulator | scripts in RADIO_NOTIFICATIONS.md | SMS toast, "Delivered to" on a receipt only, no duplicate on a refusal |
| 12 | Screenshots | `tools/radio_ui/session3_gallery.sh` | 32 PNGs and `index.html`, reviewed |

## Bugs found and fixed during testing

| Bug | Found by | Fix |
|---|---|---|
| `bidi.py` had no N0 (paired brackets): 1,036 of 3,000 lines differed from UAX #9 | differential test against python-bidi ≥ 0.5 | N0 added. 0 of 20,000 differ |
| `bidi.wrap()` did not break a long word after another word | unit test | fixed, with a test |
| The UI task's stack overflowed in the static check with Hebrew on | `make stack-check` | static work area, 48-character lines, static visual buffer |
| A Hebrew preview in the inbox and Sent list was cut with no "…" (the 36-byte label fills before the row's width) | gallery | the conversion ends a cut text with "…" and converts only into the room left |
| An M17 SMS arrived silently, and Home kept "No new messages" | simulator check for UI-9 | the SMS gets the same notice as a voice+data message |
| Two rows named "Send" on the write screen | menu audit | the route row is "Deliver" |

## Not tested

- On the radio: display speed of Hebrew lines, real RSSI and GPS values, readability in sunlight. A hardware session
  must check this, without transmitting unless the operator allows it.
- Hebrew from other M17 radios and apps (encoding in the wild). The decoder is strict and turns bad bytes into
  U+FFFD, so such text shows "?" and never crashes.
