<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 3 (Phase 26A, device diagnostics and hardware readiness)

- **Branch and last commit:** `feature/device-diagnostics`, from `develop` 3112850. PR [Shahar373/DM32-M17-Link#18](https://github.com/Shahar373/DM32-M17-Link/pull/18) to `develop`, not merged; the last commit is the head of that PR.
- **Done (with evidence label):**
  - Diagnostics module, overlay 1400, levels 0/1/2, sections 50 to 53 (HOST; level 0 byte-identical).
  - Device info screen, EN/HE, with a menu registration interface (SIMULATION).
  - Bounded RAM error log (HOST, SYNTHETIC).
  - Section 53 for PR #17's 22 `atest.*` keys, checked against PR #17's real module (HOST).
  - Host collector, dashboard, Windows and Linux launchers (HOST, SYNTHETIC).
  - Backup analyzer review, its tests and a Hebrew Windows guide (HOST, SYNTHETIC).
  - Hardware kit A–I with an offline results form (kit HOST; tests NOT TESTED).
  - Combined trial with PR #16 and PR #17 (HOST).
  - 24 documents and an index.
- **Not done / blocked (and why):**
  - Every hardware test: no hardware access in this phase (task boundary).
  - The Preview menu row: it is PR #16's file (IR-26A-2).
  - The CI step: the central CI is not this session's file (IR-26A-1).
- **Tests run and results:** [TEST_RESULTS.md](TEST_RESULTS.md).
  - `python -m pytest -q -p no:cacheprovider tests/device_diagnostics`: 80 passed.
  - `tests/device_diagnostics/c/run.sh`: 160 + 13 checks, 0 failures; with `M17L_ATEST_SRC`, 41 checks.
  - `tools/device-diagnostics/build_variants.py --identity`: 9 of 9 OK.
  - Regression: firmware_validation 28, storage 40, gateway 105, home_station 145, station_map 157, system 50, tools 150,
    all passed.
- **Contracts changed:**
  - New: debug-link sections 50 to 53 (schema 1); snapshot JSON `m17link.devdiag.v1`; results JSON
    `m17link.hwkit.results.v1`.
  - Existing contracts unchanged: section 49 and the Audio Test's telemetry are only read.
- **Integration requests for other owners:** [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md).
  - IR-26A-1: CI.
  - IR-26A-2: Preview menu row.
  - IR-26A-3: Preview build switch.
  - IR-26A-4: Preview stack floors.
  - IR-26A-5: overlay order.
  - IR-26A-6: edge line, only if needed.
  - IR-26A-7 to 9: STATUS, ROADMAP, INDEX.
- **Hot files touched** (through overlay 1400 only):
  - `config/features.mk`, `core/config.h`;
  - `core/debuglink/debuglink.h`, `debuglink_view.c`;
  - `core/ui/ui_menus.c` (screen table only), `core/ui/ui_nav.h` (screen number only), `core/ui/lang/he.po`;
  - `tests/host/Makefile`, `tests/host/sim/ui_sim.c`, `tools/rfoundry_debug.py`.

  Not touched: `firmware/upstream.lock`, `firmware/stack_floors.json`, `.github/`, `STATUS.md`, `ROADMAP.md`, any
  menu's rows.
- **Hardware checks needed before this can be called validated:**
  - B2 to B6: sections answer; runtime stack and heap; no transmission.
  - C1 to C4: the screen on the real display.
  - D1: voltage.
  - E2, E3: GPS, and no coordinates in any file.
  - F1 to F4: section 53 and the audio counters.
  - H1 to H4: 8-hour trends.
  - I2: storage unchanged.
- **Next step:**
  - Integration (Preview 1): merge PR #16, PR #17, then this PR; apply IR-26A-1 to 6.
  - Then the owner's hardware run with the kit.
  - Phase 27A is not started here.
