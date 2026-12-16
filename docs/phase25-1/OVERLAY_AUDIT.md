# Phase 25.1: overlay audit

**Labels:** SOURCE REVIEW, BUILD. Nothing was applied to a radio.

## Pin

`firmware/upstream.lock` is unchanged: RadioFoundry PR 1593 head `56417e3ea1660122d5911e94bd4f761efbc46b74`
(merge base `3326a29b`), main `606f3fe3`, toolchain csky-elf-gcc 14.2.0 from
`ghcr.io/radiofoundry/rfoundry-csky-gcc14:20261011b`.

## Overlays added by the four PRs

| Overlay | PR | Upstream files touched |
|---|---|---|
| `0910-m17link-messenger-19b.patch` | #13 (19B) | `core/ui/lang/he.po`, `core/ui/ui_menus.c`, `core/ui/ui_nav.h`, `tests/host/sim/m17l_apps_sim.c` |
| `1100-m17link-home-e3.patch` | #11 (25A) | `core/ui/ui_screens.c`, `tests/host/Makefile`, `tests/host/sim/ui_sim.c` |

PR #14 (18B storage) and PR #12 (22B audio) add no overlay. Storage stays in `research/` (host only); the audio
diagnostics module stays in `tools/audio-lab/native/adiag/` and is not linked into any image.

The two new overlays touch **disjoint upstream files**, so their order in the stack does not matter for
correctness. Each file they touch is also touched by earlier overlays (0900 touches every one of them); the new
overlays were generated against the tree with 0001…0900 applied, and they apply with zero fuzz.

## Repository sources touched by two PRs

Only `firmware/rf_tree/core/m17link/m17link_ui.c` (synced into the tree by `sync_tree.sh`, not an overlay):

| PR | Hunk |
|---|---|
| #13 | develop lines 2265–3864 (the Chats block) replaced with `#include "m17link_chats.h"` |
| #11 | guard near line 4502 widened to `CONFIG_M17LINK_HOME == 5 \|\| CONFIG_M17LINK_HOME == 6` |

The hunks are about 640 lines apart; git merged them without conflict in the rehearsal and in the real merges.

## Rehearsal on a pristine tree

1. A fresh worktree of the pinned PR tree (`git worktree add … 56417e3`), no previous build output.
2. `firmware/scripts/build_profiles.sh --prepare` with the rehearsal branch (develop + #14 + #13 + #12 + #11 +
   Phase 25.1 fixes): every overlay from `0001` to `1100` (39 files) applied in filename order; stamp
   `.m17link-overlays` recorded.
3. All five profiles built from that tree, with every proof in `build_profiles.sh` passing (TX guard, c2x1600,
   KISS, CSMA, stack view, no simulator code, no vmsg, no settings prototype).
4. The same tree built the six Phase 25.1 combinations A–F ([BUILD_MATRIX.md](BUILD_MATRIX.md)).
5. The uiSim host simulator built from the same tree with `M17L_HOME` 4, 5, 6 and `M17L_MSG_V2` 0 and 1.

The develop baseline was prepared the same way from a separate pristine worktree for comparison
([BASELINE.md](BASELINE.md)).

## Findings

| # | Finding | Severity | Status |
|---|---|---|---|
| O1 | No overlay conflict, no fuzz, no rejected hunk | – | – |
| O2 | 0910 and 1100 both extend `tests/host` sim sources but different files; no merged-state check existed for the two together | low | covered by the combined gallery (`M17L_HOME=6 M17L_MSG_V2=1`) and the CI `eval_matrix --only D` step |
| O3 | `m17link_chats.h` header claimed to be byte-identical to the removed block | low | **fixed**: the header now says it is not identical and names the Phase 19B changes |
| O4 | Overlays are applied by filename order; nothing checks that a new overlay's prefix is unique | info | not changed (no duplicate today) |
