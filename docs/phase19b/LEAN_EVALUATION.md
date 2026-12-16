<!-- SPDX-License-Identifier: MIT -->
# Phase 19B.7: Lean evaluation of Messenger V2

**Decision for this phase: V2 stays off in Lean, Integration and Daily.** This is an evaluation only; no profile's
default changed (`firmware/scripts/build_profiles.sh` is untouched in this phase).

## Method

`tools/messenger-simulator/lean_eval.sh [OUT]` (owned by this phase) builds four images in the prepared tree and
measures each. Lean+V2 is `m17link-lean`'s variables plus `CONFIG_M17LINK_MSG_V2=y`, built in its own directory
(`build/m17link-eval-lean-v2`), never as a profile.

| Measure | How |
|---|---|
| Flash, static RAM | the linker's region report |
| Stack | `make stack-check` (static, every task must fit with the 128 B margin) |
| Stack gate | `tools/fwmatrix/stack_gate.py --floors firmware/stack_floors.json`; Lean+V2 is held to the **lean** floors |
| Warnings | the script fails if the build prints a warning (it found one, a `-Wshadow` in the Chats, fixed) |
| Linked Chats code | symbols diffed against lean (`nm -S`) |
| Menus | `tools/memory/menu_audit.sh` (OK and `#`, with its navigation checks) |
| Rendering | `make -C tests/messenger-ui bench` (HOST) and the simulator flows and gallery (SIMULATION) |

## Results (HOST build measurements)

| Image | Flash | RAM | UI stack free | Least free (any task) | Stack gate |
|---|---|---|---|---|---|
| lean (shipped) | 643,784 | 164,584 | 640 | 120 | PASS |
| **lean + V2** | **666,212** | **165,320** | **640** | 120 | **PASS** |
| experimental | 782,932 | 185,184 | 628 | 120 | PASS |
| integration | 759,968 | 184,448 | 640 | 120 | PASS |

**Turning V2 on in Lean costs +22,428 B flash and +736 B RAM**, with the UI stack unchanged (640 B free). Phase
19A measured +20,684 / +712 for its first version; the difference is this phase's search folding, quick-reply
operations, detail fields and strings.

| Lean+V2 part | Flash |
|---|---|
| Screen code (`chats_draw`, `mi_draw`, `chat_draw`, actions, confirmation, search, quick replies) | about 13.5 KB |
| Text tables (`lang_he_text` +3,257, `lang_en_text` +2,194) | 5,451 |
| View model (`m17l_conv_*`, search folding) | about 3 KB |

| Lean+V2 RAM | Bytes |
|---|---|
| Name cache (`v2_names`) | 224 |
| Reason table moved out of a stack frame (`why_t`) | 112 |
| Display and line buffers (`v2_disp`, `v2_line`, `v2_name`) | 162 |
| Rows, focus, small state, alignment | about 238 |

## Thresholds (unchanged)

| Threshold | Lean+V2 | Kept? |
|---|---|---|
| Reserve flash 32 KiB (budgets.json item L) | 234,908 B free | yes |
| Reserve RAM 8 KiB | 46,136 B free | yes |
| UI stack about 640 B free (Phase 16/19A target) | 640 | yes |
| Every task fits with the 128 B margin; stack floors | PASS | yes |
| Zero warnings | yes (after the fix) | yes |

## Menus (`tools/memory/menu_audit.sh`, SIMULATION)

| Set | Phase 19A | Phase 19B | Navigation checks |
|---|---|---|---|
| integration | 81 screens (2 through #) | 81 (2) | passed |
| lean | 75 (2) | 75 (2) | passed |
| lean-net | 76 (2) | 76 (2) | passed |
| experimental (V2) | 83 (4) | 83 (4) | passed |

No screen was added or lost in a firmware feature set. The voice concept screen exists only in the messenger
simulator build.

## Overhead with V2 off

Not zero: **about 352 B** of text-table slots in every image without V2 (292 B from Phase 19A, 60 B from this phase),
plus 128 B of messenger code for the destination class, which every image carries because the messenger is shared.
See [MEMORY_REPORT.md](MEMORY_REPORT.md). IR-19B-2 asks for the slots to go.

## Recommendation

Lean+V2 fits every threshold with wide reserves and the same stack margin. Before it is turned on in Lean:

1. hardware checks of the Chats on a DM32 (rendering time on the CK803S, Hebrew text on the panel, key feel);
2. the Phase 18B store, so favorites, drafts and quick-reply order survive a restart (today they do not on a radio);
3. an owner decision, since Lean is the conservative image.
