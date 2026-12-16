<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: memory report (D vs E vs E.3)

All figures are **BUILD** results: firmware images built with `csky-elf-gcc` 14.2.0 for the DM-32UV, not run.
Command: `tools/home-e3/build_eval.sh` (raw data: [data/build_eval.tsv](data/build_eval.tsv)). Each variant is a
standard profile with only `CONFIG_M17LINK_HOME` changed. Zero warnings in every build.

## Images

| Variant | Profile | Home | Flash (B) | RAM (B) | UI stack free (B) |
|---|---|---|---:|---:|---:|
| lean-d (shipped) | m17link-lean | D | 643 596 | 164 584 | 640 |
| lean-e | m17link-lean | E | 644 128 | 164 584 | 628 |
| **lean-e3** | m17link-lean | **E.3** | **647 200** | **164 584** | **640** |
| int-d (shipped) | m17link-integration | D | 759 784 | 184 448 | 640 |
| **int-e3** | m17link-integration | **E.3** | **763 380** | **184 448** | **640** |
| exp-e (shipped) | m17link-experimental | E | 780 708 | 185 168 | 628 |
| **exp-e3** | m17link-experimental | **E.3** | **783 764** | **185 168** | **640** |

The lean-d row equals the historical Lean baseline (flash 643 596, RAM 164 584, UI stack margin 640): this branch
does not change the shipped image.

## Differences

| Comparison | Flash | RAM | UI stack free |
|---|---:|---:|---:|
| E.3 vs D, lean | +3 604 B (+0.56 %) | 0 | 0 |
| E.3 vs E, lean | +3 072 B | 0 | +12 (E.3 is shallower than E) |
| E.3 vs D, integration | +3 596 B | 0 | 0 |
| E.3 vs E, experimental | +3 056 B | 0 | +12 |

## Where the bytes are (lean, object sizes)

| Object | D | E | E.3 |
|---|---:|---:|---:|
| `core/ui/m17l_home.o` text | 1 595 | 2 096 | 0 (excluded) |
| `core/ui/m17l_home_e3.o` text | 0 | 0 | 5 324 |
| `core/ui/m17l_home_e3.o` data | 0 | 0 | 1 (`meter_prev`) |
| `core/m17link/m17link_ui.o` text | 16 944 | 16 952 | 16 952 (`ui_m17a_msg_status` in E and E.3) |

The 1-byte static falls in existing alignment padding, so total RAM does not change. No translation key was added,
so no translated image grows (a new key would reserve a slot in every image).

## Stack

From GCC's `-fcallgraph-info` (`.ci` files of the lean-e3 build), per-function frames:

| Function | Frame (B) |
|---|---:|
| `m17l_home_draw` (E.3) | 16 |
| `draw_e3` (all row functions inlined) | 364 |
| `at_start` | 92 |
| `disp_fit` | 88 |
| `is_rtl` | 52 |
| `item` | 36 |
| `at_end` | 32 |
| `m17l_home_e3_rx` | 20 |
| `m17l_home_draw` (D / E, for comparison) | 344 / 340 |

`make stack-check` reports the UI task's free stack as 640 B for E.3, the same as D, and above the floors
(`firmware/stack_floors.json`: lean and integration 608, experimental 596) and CI's 384 minimum. The UI task's deepest
path is elsewhere (dual watch), not the home. No floor or threshold was changed.

## Temporary and heap memory

| Kind | E.3 |
|---|---|
| Heap allocations | none (`malloc` family not used; checked by `tests/home-e3/test_home_e3.py`) |
| Per-draw buffers | on the stack in `draw_e3`, released when the draw returns |
| Recurring growth | none: one static byte, no history, no lists |

## Standard profiles unchanged

Built in this branch's tree and in a `develop` tree (`9aab6e6`) with develop's build identity: every image is
byte-identical ([data/byte_identity.tsv](data/byte_identity.tsv)).

| Profile | SHA-256 (first 16) | Identical |
|---|---|---|
| m17link-daily | 4ba1fc843183cbfa | yes |
| m17link-lean | 55f990651529a210 | yes |
| m17link-lean-net | 42f567887804c891 | yes |
| m17link-integration | eedd26cbafbb5d2b | yes |
| m17link-experimental | 8f686271cbd647f7 | yes |
