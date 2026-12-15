# Phase 19A: memory, stack and latency (19A.9)

All numbers below come from builds in this session: csky-elf-gcc 14.2.0, RadioFoundry PR 1593 tree, overlays
0001-0601, then 0900. "Before" is develop @ `237bc1c`; "after" is this branch. **HOST** measurements of the firmware
image; nothing ran on a radio.

## Image size (`firmware/scripts/build_profiles.sh`)

**Where V2 is on.** `CONFIG_M17LINK_MSG_V2` is on in **m17link-experimental only**. A first version of this branch added it
to `UI3_EXP`, which integration, lean and lean-net take too, so the Chats were on in those images as well. The
integration review before the merge moved it to the experimental line (`$MSG_V2`; `M17LINK_MSG_V2=` builds without
it). The figures are from the corrected branch.

| Profile | V2 | Flash before | Flash after | Δ | RAM before | RAM after | Δ |
|---|---|---|---|---|---|---|---|
| m17link-experimental | **on** | 760,032 | 780,708 | **+20,676** | 184,448 | 185,168 | **+720** |
| m17link-integration | off | 759,500 | 759,784 | +284 | 184,448 | 184,448 | 0 |
| m17link-lean | off | 643,304 | 643,596 | +292 | 164,584 | 164,584 | 0 |
| m17link-lean-net | off | 670,864 | 671,156 | +292 | 172,648 | 172,648 | 0 |
| m17link-daily | off | 684,104 | 684,104 | 0 | 183,640 | 183,640 | 0 |

**The +284 to +292 B in the images without V2 is only text tables.** `tools/i18n.py` gives every key in `he.po` a slot
in the language and offset tables, whether a build uses its string or not. The strings themselves are left out:
the two editor search strings are behind `#if CONFIG_M17LINK_MSG_V2` too. There is no code and no RAM.

**Cost if V2 is turned on in lean later** (measured with the first version of the branch, V2 on in lean):
**+20,684 B flash and +712 B RAM**, with the UI stack unchanged at 640 B free. That is the figure for a future
decision. **V2 is not on in lean.**

Every image check of `build_profiles.sh` passed:

- the TX guard is linked, and there is no RAM-stub entry;
- the lean set is checked;
- the image contains no simulator code, no voice-message prototype and no settings-record prototype.

Images are built and sized only. They are not published, and none was flashed.

## Reserves (budgets.json item L: 32 KiB flash, 8 KiB RAM)

| Profile | Flash free (of 901,120) | RAM free (of 211,456) | Reserve kept |
|---|---|---|---|
| lean | 257,524 | 46,872 | yes |
| lean-net | 229,964 | 38,808 | yes |
| integration | 141,336 | 27,008 | yes |
| experimental (V2 on) | 120,412 | 26,288 | yes |
| lean with V2 (the measured cost above) | 237,132 | 46,160 | yes |

Every scenario in `firmware/memory/budgets.json` still fits on lean with item L reserved. The tightest is FULL FEATURE
on integration: its RAM items total about 17.3 KB plus item E, against 27.0 KB free (26.3 KB in experimental, with V2). Phase 19A's own cost should be
added to budgets.json as a measured item (INTEGRATION_REQUESTS.md IR-19A-5).

## Where it went (the V2 cost, measured on lean with V2 on; symbol sizes from the linked image, after minus before)

| Part | Flash | RAM |
|---|---|---|
| Screen code: `chats_draw` 1,682; `mi_draw` 1,644; `chat_draw` 916; the actions, confirmation, search and quick reply screens | about 13.5 KB | — |
| `m17l_conv` view model (`m17l_conv_list` 556, `_summary` 294, `_search` 224, `_ds` 172, …) | about 2 KB | — |
| Strings: `lang_he_text` +3,125, `lang_en_text` +2,138, plus the key tables | about 5.3 KB | — |
| Local state `cs` (favorites 8+8+8, filter) | — | 106 |
| Row arrays (list, thread, search, quick order), focus and peer | — | about 90 |
| Static text buffers `v2_disp` (81), `v2_line` (64), `v2_name` (17), `sq` (25), header (40) | — | about 230 |
| Contact-name cache (8 x 25) | — | 200 |
| Editor search flag, other statics | — | under 90 |
| **Total** | **+20,684** | **+712** |

Possible savings, not done because the budget holds: drawing the information page through the framework's text page
(about -1 KB), and sharing `v2_disp` with `body_text` (-81 B RAM).

## Stack (`make stack-check`, the build's call graph and frames)

| Profile | UI task: deepest / free, before | after |
|---|---|---|
| lean (V2 off) | 1452 / **640** | 1452 / **640** |
| lean with V2 on (first version) | 1452 / 640 | 1452 / 640 |
| lean-net (V2 off) | 1452 / 640 | 1452 / 640 |
| integration (V2 off) | 1452 / 640 | 1452 / 640 |
| experimental (V2 on) | 1464 / 628 | 1464 / 628 |
| daily (V2 off) | 1452 / 640 | 1452 / 640 |

- **Every task fits in every profile.** The least free is the idle task at 120 B, unchanged.
- **The new screens are in the checker's graph.** It resolves the screens' function pointers from the sources'
  `.draw = ...` initializers (tools/stack_check.py, the indirect-call resolution).
- **None of them is deeper than the existing worst path** (Home's draw). Every buffer is static.
- **The target margin (about 640 B) is kept.** No stack size was changed.

## Heap

Phase 19A allocates nothing: no `malloc` or `pvPortMalloc`, and no FreeRTOS object.

## Worst case and latency

| Measurement | Value | Label |
|---|---|---|
| Work behind one Chats redraw at the store maximum (20 conversations): `m17l_conv_list` plus 6 row summaries | 3.4 µs | HOST x86, `make -C tests/messenger-ui bench` |
| One chat's thread | 0.06 µs | HOST x86 |
| Search over 20 messages | 1.4 µs | HOST x86 |
| Contact-name lookups per redraw | at most 6 misses after a codeplug change, then 0 (8-entry cache) | by construction |
| The same on the radio's CK803S | **not measured**. Even 50 times the HOST time is about 0.2 ms, against a frame of tens of ms. Drawing pixels dominates, as on every other screen. | ESTIMATE |

The list work is O(rows²) in the store size, which is fixed at 20. It cannot grow beyond the measured worst case.
