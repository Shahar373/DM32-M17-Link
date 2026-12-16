<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: known issues and limits

| ID | Issue | Impact | Status / next step |
|---|---|---|---|
| KI-26A-1 | Nothing has run on a radio | Every runtime value is SYNTHETIC or SIMULATION so far | Hardware kit, groups A to I (owner) |
| KI-26A-2 | No menu row opens Device info | The screen exists and is linked at levels 1 and 2, but only the simulator opens it | IR-26A-2 (Preview menu, PR #16) |
| KI-26A-3 | Charging state is not reported | `dd.charging` is always `-` | Hardware limit: `hal_power_t` has no charge state. Stays unsupported |
| KI-26A-4 | Codec timing only in 1600 builds | `da.enc_us_*`, `da.dec_us_*`, `da.late` are `-` in lean and lean-net (no `CONFIG_M17LINK_C2_1600`) | By design: the counters exist only there. The Audio Test (section 53) has its own timing |
| KI-26A-5 | Runtime stack marks are "seen so far" | A path not yet run is not in the mark | Static `make stack-check` stays the bound; hardware test H3 over 8 hours |
| KI-26A-6 | No allocation failure counter | `memory.allocation_failures` is `null` | FreeRTOS heap_4 has none; adding a malloc hook was rejected (it changes every allocation). Crash records still show out-of-heap |
| KI-26A-7 | `m17link-preview` has no stack floors | The combined trial used the lean floors | IR-26A-4 after PR #16 merges |
| KI-26A-8 | Overlay 1400 anchors depend on 1200 and 1300 as they are now | If either PR changes `he.po`, `ui_nav.h` or `ui_sim.c` again, 1400 may need regenerating | Verified at PR #16 141a2e6 and PR #17 b97f769; IR-26A-5 says how |
| KI-26A-9 | The error log sees conditions only at snapshot time | A heap dip that recovers between two snapshots is not logged (the lowest-ever value still shows it) | By design: no background task. Other modules may call `m17l_devdiag_error()` |
| KI-26A-10 | Uptime wraps are counted only if a snapshot is taken at least once per 49.7 days | A radio left on longer without a snapshot reports uptime modulo 49.7 days | Documented; `dd.wraps` shows the wraps seen |
| KI-26A-11 | Snapshot timing on the radio not measured | Host: about 14 µs per snapshot and three formats; the radio's CPU is slower | Hardware (add to B tests when a timer is available) |
| KI-26A-12 | The debug client path on Windows | `collect` needs RadioFoundry's `rfoundry_debug.py` from the prepared tree, or `--client` | `devdiag.py check` and the launcher ask for it |

## Fixed during this phase

| Issue | Fix |
|---|---|
| The stack gate failed (UI −288 B) because of function-pointer providers | Providers are called directly on the radio |
| The screen's table entry was inside `#if CONFIG_THERMAL` (0 in every M17Link profile), so the screen was not linked on the radio | Moved outside; a build check now proves the screen is linked |
| Overlay 1400 did not apply after 1200 and 1300 | Re-anchored; verified both ways |
| The C test script hid a sanitizer build failure | `run.sh` probes sanitizer support separately and never hides a real build error |
