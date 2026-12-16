<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: memory report

Kind: **HOST** (firmware built with the pinned C-SKY toolchain, `-Os`, LTO, `--gc-sections`; checked statically).
Nothing was flashed or run on a radio. Data: [data/build_variants.json](data/build_variants.json) (RadioFoundry
56417e3e) and [data/integration_trial.json](data/integration_trial.json).

Limits (`boards/dm32/memory.ld`): flash 901,120 B, RAM 211,456 B. Mandatory reserves: 32 KiB flash (32,768 B), 8 KiB
RAM (8,192 B).

## The three variants on the existing profiles

| Profile | Level | Flash used | Δ flash | Flash free | RAM used | Δ RAM | RAM free | UI free | Host free | Gate | Warnings |
|---|---|---|---|---|---|---|---|---|---|---|---|
| lean | 0 disabled | 643,880 | 0 | 257,240 | 164,584 | 0 | 46,872 | 640 | 1228 | PASS | 0 |
| lean | 1 minimal | 651,460 | +7,580 | 249,660 | 165,784 | +1,200 | 45,672 | 640 | 1228 | PASS | 0 |
| lean | 2 full | 652,984 | +9,104 | 248,136 | 166,000 | +1,416 | 45,456 | 640 | 1228 | PASS | 0 |
| lean-net | 0 | 671,440 | 0 | 229,680 | 172,648 | 0 | 38,808 | 640 | 912 | PASS | 0 |
| lean-net | 1 | 679,024 | +7,584 | 222,096 | 173,848 | +1,200 | 37,608 | 640 | 912 | PASS | 0 |
| lean-net | 2 | 680,548 | +9,108 | 220,572 | 174,064 | +1,416 | 37,392 | 640 | 912 | PASS | 0 |
| experimental | 0 | 783,028 | 0 | 118,092 | 185,184 | 0 | 26,272 | 628 | 904 | PASS | 0 |
| experimental | 1 | 790,624 | +7,596 | 110,496 | 186,392 | +1,208 | 25,064 | 628 | 904 | PASS | 0 |
| experimental | 2 | 792,148 | +9,120 | 108,972 | 186,600 | +1,416 | 24,856 | 628 | 904 | PASS | 0 |

"UI free" and "Host free" are the static stack check's free bytes for those tasks (`make stack-check`), unchanged by
the diagnostics at every level. Every variant keeps both reserves with a wide margin, and every task fits.

- **Level 0 is byte for byte the image without overlay 1400** for all three profiles (SHA-256 lean `fb9b16bf…`,
  lean-net `4dbcb8c2…`, experimental `8dc60297…`).
- The RAM added is all `.bss` (`.data` unchanged): the snapshot, the error log, the collector state, the screen's
  copy and the task snapshot buffer.
- The flash added at level 1 includes the Device info screen and its Hebrew strings.
- Symbol checks pass at every level: at 0 nothing of the module is linked; at 1 and 2 the collector, the debug-link
  view and the screen (`m17l_devdiag_screen`) are; level 2 alone links the audio and error-log views and
  `vPortGetHeapStats`.

## The Preview profile with PR #16 and PR #17 (combined trial)

Scratch tree: develop 3112850 + PR #16 141a2e6 (overlay 1200) + PR #17 b97f769 (overlay 1300) + this branch (overlay
1400). Floors: `m17link-lean` (the Preview profile has none yet).

| Build | Flash used | Δ flash | Flash free | RAM used | Δ RAM | RAM free | UI free | Gate | Warnings | Screen linked | Section 53 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Preview as shipped (diagnostics 0) | 671,276 | +0 | 229,844 | 165,320 | +0 | 46,136 | 640 | PASS | 0 | no | no |
| Preview + diagnostics 2 | 680,392 | +9,116 | 220,728 | 166,736 | +1,416 | 44,720 | 640 | PASS | 0 | yes | no |
| Preview + Audio Test 2 | 686,944 | +0 | 214,176 | 174,456 | +0 | 37,000 | 640 | PASS | 0 | no | no |
| Preview + Audio Test 2 + diagnostics 2 | 697,236 | +10,292 | 203,884 | 175,888 | +1,432 | 35,568 | 640 | PASS | 0 | yes | yes |
| Preview + Audio Test 3 + diagnostics 1 | 694,608 | +7,664 | 206,512 | 175,664 | +1,208 | 35,792 | 640 | PASS | 0 | yes | no |

Δ is against the same build without diagnostics (Audio Test 3 is compared with Audio Test 2, so its Δ also holds the
Audio Test's own level-3 growth). Every build keeps both reserves; every task fits. The Preview build as shipped has
no diagnostics and links nothing of them. Section 53 costs about 1.2 KB of flash on top of level 2 (the filter and the
view).

## Thresholds kept

32 KiB flash and 8 KiB RAM reserves: kept everywhere. Stack floors and the UI minimum (384 B): unchanged and kept. No
stack size, floor, margin or threshold was changed by this phase.
