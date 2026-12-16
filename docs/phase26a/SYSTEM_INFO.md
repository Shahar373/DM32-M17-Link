<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: the Device info screen

A read-only screen at 240×320, English and Hebrew, built at `CONFIG_M17LINK_DEVDIAG` 1 and 2. Kind of the screenshots:
**SIMULATION** (the RadioFoundry host simulator with synthetic diagnostics; `tests/host/sim/m17l_devdiag_sim.c`).

| English | Hebrew | Values unknown | Low battery |
|---|---|---|---|
| ![English](screens/en.png) | ![Hebrew](screens/he.png) | ![Unknown](screens/unknown.png) | ![Low battery](screens/lowbatt.png) |

End of the list: [English](screens/en_end.png), [Hebrew](screens/he_end.png). After Back: [back.png](screens/back.png).

## Rows

Product, Firmware, Commit, Build profile, Build time, Hardware, Uptime, Last reset, Crash record, Diagnostics (module
version, schema, level, `SIM` for synthetic data), Heap free, Heap lowest, Stack lowest (with the task's name), Battery,
Battery level, Battery warning, Charging, GPS, GPS fix, Satellites, Fix age, Messages in/sent, Voice codec,
Audio under/over, Errors logged, Errors dropped.

All labels are `TR(M17D_…)` keys with Hebrew in `core/ui/lang/he.po` (overlay 1400). A row whose value the radio does not
measure shows `-`, and the footer explains that: "Read only. A dash means this radio does not measure the value."

## Behavior

- Opening the screen takes one snapshot; the list scrolls like every other list; Back returns. It refreshes at most
  once a second while open (when it redraws), and stops when closed. It has no actions and changes nothing.
- If the debug link is taking a snapshot at that moment, the screen keeps the values it already shows.
- Numbers and units stay left to right inside the right-aligned Hebrew rows.

## Registration (the menu belongs to Session 1)

Overlay 1400 adds the screen and its number `SCR_M17L_DEVDIAG`, but **no menu row**, so the shared menus stay as they
are. The menu's owner adds the row with the interface in `m17link_devdiag_ui.h`:

```c
#include "m17link/m17link_devdiag_ui.h"
#if M17L_DEVDIAG_MENU_ROW
case MY_ROW_DEVICE_INFO: m17l_devdiag_open(); return;   // label: TR(M17D_TITLE, "Device info")
#endif
```

`M17L_DEVDIAG_MENU_ROW` is 1 only when the build has the screen. For the Preview menu of PR #16 the exact change is in
[INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md). In the simulator the script word `devdiag` opens it.

## Fixed in this phase

The screen table entry was first placed inside `#if CONFIG_THERMAL`. The M17Link profiles build with
`CONFIG_THERMAL=0`, so on the radio the screen would not have been linked at all (the simulator, which has THERMAL,
hid it). The entry now sits outside that block, and `build_variants.py` checks that `m17l_devdiag_screen` is linked
into every level 1 and 2 image.
