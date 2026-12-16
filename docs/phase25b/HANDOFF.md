<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Phase 25B, Session 1 (Preview UI)

- **Branch and last commit:** `feature/preview-ui` (from `develop` 3112850). The measured image is from commit
  9d5e996; later commits change only the simulator, documents and tools. PR → `develop`: see the PR on GitHub for this
  branch.
- **Done:**
  - `m17link-preview` profile, overlay 1200 (BUILD, HOST)
  - Home E.3 Last heard fix KI-25.1-1, KI-25.1-2 (SIMULATION, HOST)
  - M17 screen with mode, chats, quick replies, stations, link quality, messages, apps (SIMULATION)
  - Messenger V2 KI-25.1-4, KI-25.1-5 (SIMULATION)
  - Boot screen A (default), B, C, owner art (BUILD, SIMULATION)
  - Hebrew audit (SIMULATION)
  - `tests/preview`, 40,000-action stress campaign (HOST, SIMULATION)
  - Memory matrix, reproducibility (BUILD)
  - Gallery and dashboard (SIMULATION, SYNTHETIC data)
- **Not done / blocked:**
  - Everything on a radio: NOT VERIFIED (no hardware in this session, by rule)
  - Preview is not in CI: IR-1, IR-3
  - Preview has no stack-floor entry of its own: IR-2
- **Tests run:**
  - `M17LINK_REQUIRE_SIM=1 python -m pytest -q tests/preview`: 71 passed
  - `tests/home-e3`, `tests/messenger-ui`, `tests/memory`, `tests/firmware_validation`, `tests/tools`,
    `tests/gateway`, `tests/home_station`, `tests/station_map`, `tests/system`: all pass, each in its own process
  - `make -C firmware/_work/pr/tests/host` and `run-ui`: exit 0
  - `ctest`: 15/15
  - `tools/phase25b/preview_matrix.py`: 11 configurations, 0 warnings, all gates pass
  - `tools/phase25b/repro_check.sh <sha> m17link-preview`: identical
  - `tools/phase25b/stress_nav.py` ×4: 0 failures
- **Contracts changed:** none. No storage, protocol, host API or on-air change. New build switches default to off.
- **Integration requests:** [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md):
  - IR-1 to IR-3: CI and stack floors
  - IR-4: Audio test and Diagnostics rows
  - IR-5, IR-6: registers
  - IR-7: upstream report
  - IR-8: owner decisions
- **Hot files touched:**
  - `firmware/scripts/build_profiles.sh` (one profile line)
  - `firmware/rf_tree/core/m17link/m17link_chats.h` (shared Messenger V2: two presentation fixes and one function)
  - `firmware/apps/m17l_vd.c` (one guard)
  - Overlay 1200 touches `ui_menus.c`, `ui_nav.h`, `config.h`, `features.mk`, `tests/host/Makefile`, `sim/ui_sim.c`
- **Hardware checks needed:** [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md) H1–H15.
- **Next step:**
  1. The integration session applies IR-1 to IR-4.
  2. The owner runs H1–H12 (no transmission), then H13–H15.

## Reproduce

```bash
firmware/scripts/fetch_radiofoundry.sh && firmware/scripts/fetch_toolchain.sh && firmware/scripts/build_profiles.sh --prepare
```

```bash
python tools/phase25b/preview_matrix.py --out /tmp/preview_matrix.json
```

```bash
python tools/phase25b/render_preview_gallery.py
```

```bash
python tools/phase25b/make_dashboard.py
```
