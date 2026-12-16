<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: integration requests

Session 1 (Preview UI) proposes these changes to files it does not own. None of them is made in this branch.

| ID | File | Change | Why |
|---|---|---|---|
| IR-1 | `.github/workflows/ci.yml`, firmware job | Add `m17link-preview` to the RX+TX build list and to the stack-check loop; add it to the UI ≥ 384 B loop | The Preview image is built and checked in CI |
| IR-2 | `firmware/stack_floors.json` | Add `m17link-preview` with the floors measured in [MEMORY_REPORT.md](MEMORY_REPORT.md) (ui 640, radio 736, audio 1,620, host 1,228, start 696 …), or point it at `m17link-lean`'s | The stack gate needs its own entry; until then Preview is checked against Lean's floors, which it meets |
| IR-3 | `.github/workflows/ci.yml`, messenger-ui job | Add `python -m pytest -q -p no:cacheprovider -rs tests/preview` after `tests/home-e3` (`M17LINK_REQUIRE_SIM=1`) | The Preview regression suite runs on every change |
| IR-4 | `firmware/rf_tree/core/m17link/m17link_m17menu.c` | Session 2 adds an Audio test row, Session 3 a Diagnostics row: an enum entry before `MM_N`, a case in `mm_built` (its switch), `mm_item` (its label) and `mm_select` (`ui_push` of its screen) | One place for M17 tools; no row without a function |
| IR-5 | `STATUS.md` | A row for Preview 1: BUILD and SIMULATION verified, hardware NOT VERIFIED | Status register |
| IR-6 | `ROADMAP.md` | Phase 25B delivered: Preview profile, E.3 final, M17 screen, boot screen | Roadmap register |
| IR-7 | RadioFoundry upstream | Report KI-25B-1 and KI-25B-2 (simulator script length, empty zone) | Both are in the simulator every RadioFoundry radio uses |
| IR-8 | Release decision (owner) | Whether Preview replaces Lean as the recommended image, and whether the boot screen stays at concept A | Owner's choice; not taken here |
| IR-9 | `docs/INDEX.md` | Link `docs/phase25b/` and the Phase 25B gallery | Central index |

## Conflicts to expect

| File | Who else may touch it | Note |
|---|---|---|
| `firmware/scripts/build_profiles.sh` | any session adding a profile | One line added before `m17link-lean-net`; merge by keeping both |
| `tests/host/Makefile`, `sim/ui_sim.c` (through overlays) | Sessions 2 and 3 if they add simulator targets | Overlay 1200 touches its own targets and two simulator fixes; a later overlay applies on top |
| `core/ui/ui_menus.c` (overlay 1200) | Session 3 (diagnostics) | 1200 changes only the hub's row 8 under `CONFIG_M17LINK_PREVIEW_MENU` |

Overlay numbering: this session uses 1200 only. The 1200–1299 range is reserved for Session 1.
