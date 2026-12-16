<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: integration requests

Session 3 did not edit shared files (the central CI, `STATUS.md`, `ROADMAP.md`, the Preview menu, the Audio Test). Each
change below is for the owner of that file, at the Preview 1 integration.

| ID | File | Change | Why |
|---|---|---|---|
| IR-26A-1 | `.github/workflows/ci.yml` | Add the diagnostics suite (below) | The new tests run on every push |
| IR-26A-2 | `firmware/rf_tree/core/m17link/m17link_m17menu.c` (PR #16) | A "Device info" row (below) | No menu reaches the screen yet |
| IR-26A-3 | `firmware/scripts/build_profiles.sh` (PR #16) | Pass the diagnostics level and profile name through `M17LINK_PREVIEW_EXTRA` | Turn it on for Preview builds only |
| IR-26A-4 | `firmware/stack_floors.json` | Add `m17link-preview` floors once the Preview profile is merged | The trial had to use the lean floors |
| IR-26A-5 | Overlay order | 1200, 1300, 1400 (as numbered); conflicts below | Verified in a combined tree |
| IR-26A-6 | `tools/stack_check_edges.txt` (PR #17) | Only if a later change leaves the Audio Test's `kv` callback unresolved | Not needed today |
| IR-26A-7 | `STATUS.md` | Device diagnostics: HOST and SIMULATION verified; hardware NOT TESTED | Status register |
| IR-26A-8 | `ROADMAP.md` | Phase 26A delivered: diagnostics levels 0 to 2, Device info, collector, hardware kit | Roadmap register |
| IR-26A-9 | `docs/INDEX.md` | Link `docs/phase26a/` | Central index |

## IR-26A-1: central CI

In the job that runs the other Python suites (each suite in its own pytest process, as `AGENTS.md` asks):

```yaml
      - name: Device diagnostics (Phase 26A; synthetic, no radio)
        run: |
          python -m pytest -q -p no:cacheprovider tests/device_diagnostics
          tests/device_diagnostics/c/run.sh
          python tools/device-diagnostics/make_dashboard.py --check
          python tools/device-diagnostics/make_kit.py --check
```

- `tests/device_diagnostics` holds `test_devdiag.py` (65), `test_backup_audit.py` (8) and `test_hwkit.py` (7). It needs
  only Python 3.10+; `test_hwkit.py`'s browser round trip is skipped where Playwright for Node is absent. About 40 s.
- `c/run.sh` needs `cc`; it uses ASan and UBSan when the compiler supports them and says so otherwise. About 10 s.
- Optional, once PR #17 is merged: `M17L_ATEST_SRC=firmware/apps tests/device_diagnostics/c/run.sh` adds the check
  against the real Audio Test module.
- In the firmware job, the existing host test target picks up `m17lDevDiagTest` and the `uiSimDevDiag` scripts from
  overlay 1400 (`tests/host/Makefile`, `run:` target) with no workflow change.

## IR-26A-2: the Preview menu row (PR #16, IR-4)

PR #16's own IR-4 asks for this. In `m17link_m17menu.c`:

```c
#include "m17link/m17link_devdiag_ui.h"                       // with the other includes

enum { MM_CHATS, MM_MODE, MM_QUICK, MM_STATIONS, MM_LINKQ, MM_MSGS, MM_APPS, MM_DIAG, MM_N };

// mm_built()
	case MM_DIAG: return M17L_DEVDIAG_MENU_ROW;

// mm_item()
#if M17L_DEVDIAG_MENU_ROW
	case MM_DIAG: str_copy(it->label, sizeof it->label, TR(M17D_TITLE, "Device info")); break;
#endif

// mm_select()
#if M17L_DEVDIAG_MENU_ROW
	case MM_DIAG: m17l_devdiag_open(); return;
#endif
```

`M17D_TITLE` already has its Hebrew string ("מידע על המכשיר") in overlay 1400. If Session 2's Audio Test row is added
too, put `MM_DIAG` after it. After the change: rerun the stack gate (the row adds one call from the UI task) and the
simulator script that opens the M17 screen.

## IR-26A-3: turning it on for Preview builds

```bash
M17LINK_PREVIEW_EXTRA="CONFIG_M17LINK_DEVDIAG=1 M17LINK_PROFILE=m17link-preview" firmware/scripts/build_profiles.sh m17link-preview
```

Use `CONFIG_M17LINK_DEVDIAG=2` for the full level, and add `CONFIG_M17LINK_AUDIO_TEST=2` (Session 2's setting) to get
section 53. Recommended for Preview 1: level 1 by default (smallest), level 2 for the hardware validation build. A small
improvement for later: `build_profiles.sh` could set `M17LINK_PROFILE` to the profile's own name for every profile.

## IR-26A-5: overlay order and conflicts

Verified in a scratch tree (develop 3112850 + PR #16 at 141a2e6 + PR #17 at b97f769 + this branch; never pushed):

- All three apply in order with `build_profiles.sh --prepare`.
- 1400 first collided with 1200 and 1300 where all three appended to the same place (`he.po`'s end, the end of the
  screen enum in `ui_nav.h`, the simulator's include list in `ui_sim.c`). 1400 now inserts at anchors the other two do
  not touch, so it applies both alone on `develop` and after 1200 + 1300.
- Results of the five Preview builds in that tree: [MEMORY_REPORT.md](MEMORY_REPORT.md) and
  `data/integration_trial.json`.
- If either PR changes those files again before merging, regenerate 1400 on top (`firmware/_work/dev`, `git diff`
  without `core/m17link` and the two host test files) and rerun `--prepare`.

## IR-26A-6: stack check edge (only if needed)

```
call m17l_atest_kv core/m17link/m17link_devdiag.c:m17l_diag_atest_kv
```

Today the check resolves the callback by its signature; see [AUDIO_INTERFACE.md](AUDIO_INTERFACE.md).
