<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Session 3 handoff

## Where things are

| What | Where |
|---|---|
| Overlays (RadioFoundry changes) | `firmware/overlays/0200`–`0203` |
| New radio sources (copied into the tree by `sync_tree.sh`) | `firmware/rf_tree/core/ui/m17h_*` (Hebrew), `m17l_home.*`, `m17l_splash.*`, `m17l_logo_data.inc`, `firmware/rf_tree/tests/host/m17lMenuAudit.c` |
| M17 apps UI (shared with Session 2) | `firmware/rf_tree/core/m17link/m17link_ui.c`: Hebrew conversion macros, quick replies, previews, notices, the "Deliver" row |
| Profiles | `firmware/scripts/build_profiles.sh`: `UI3` (daily and experimental), `UI3_EXP` (experimental). `M17LINK_UI=` and `M17LINK_UI_EXP=` turn them off |
| Tools | `tools/radio_ui/hebfont.py` (font), `boot_logo.py` (logo), `session3_gallery.sh` (screenshots) |
| Python reference and tests | `host/sdk/python/m17link/bidi.py`, `tests/sdk/test_bidi.py`, `tests/sdk/test_m17h_diff.py`, `tests/unit/test_m17h_text.c` |
| Docs | `docs/architecture/RADIO_UI_REDESIGN.md`, `HEBREW_SUPPORT.md`, `RADIO_NOTIFICATIONS.md`, `BOOT_LOGO.md`; `docs/development/RADIO_MENU_AUDIT.md`, `RADIO_UI_TEST_REPORT.md` |

## How to check the work

```bash
firmware/scripts/build_profiles.sh m17link-daily m17link-experimental
```

```bash
make -C firmware/_work/pr/tests/host uiFlowTest m17lMenuAudit && firmware/_work/pr/tests/host/m17lMenuAudit --check
```

```bash
python3 -m pytest tests/sdk/test_bidi.py tests/sdk/test_m17h_diff.py
```

```bash
tools/radio_ui/session3_gallery.sh
```

## Things to know

- Overlays apply in order, and 0202 and 0203 assume 0200 and 0201. A new overlay that touches `ui_menus.c`,
  `ui_screens.c`, `config.h`, `features.mk` or `tests/host/Makefile` must be made against a tree with 0203 applied.
- The pr worktree has local commits (not pushed anywhere) that serve as bases for diffing overlays: 9c349849 (0001–0008
  and synced sources), 35096ae2 (0200), 4f85617a (0201), 73c1967e and 0d28dcca (0202), e678602d (0203).
- `m17h_visual` uses a static work area. Call it only from the UI task.
- Simulator screenshots carry simulated values: GPS fix, RSSI, stations, messages. The simulator has no RF and no
  M17-capable modem flag, so "M17 callsign" says "M17: not on this radio" there.
- Hardware has not been tested. Nothing here was flashed, and no RF was transmitted.

## Decisions for Shahar

1. **Home layout:** C (recommended), A, B, or RadioFoundry's own for daily. Today: C in experimental, RadioFoundry's
   in daily.
2. **Start-up screen and logo:** keep the placeholder until a real logo exists? Turn it on in daily? Today:
   experimental only.
3. **Hub "Messages" naming:** "DMR messages" beside "M17 messages", or one merged inbox later? A merge needs Session 2.
4. **Tools > APRS** in a build without APRS: rename it "Position beacons"?
5. **Settings rows that only say "not in this build"** (Voice prompts, four languages): hide them (RF-2)?
6. **Hebrew menus:** worth a full RTL layout of every screen, or keep Hebrew to message content?
7. **A side-key action for M17 messages** (RF-1): ask RadioFoundry?
8. **Message size** (S2-1, S2-2): approve the larger buffers. They cost RAM: 80 B more for each of the 20 stored messages (12 inbox, 8 sent), about 1.6 KB.
