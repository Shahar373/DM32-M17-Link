<!-- SPDX-License-Identifier: MIT -->
# Phase 19B: memory, stack and time

All builds in this session: csky-elf-gcc 14.2.0, RadioFoundry PR 1593 tree, overlays 0001–0900 plus 0910.
"Before" is develop @ `9aab6e6` (Phase 19A), rebuilt here; its figures equal the historical ones. **HOST**
measurements of the images; nothing ran on a radio, and no image was flashed or published.

## Images (`firmware/scripts/build_profiles.sh`, linker regions)

| Profile | V2 | Flash before | Flash after | Δ | RAM before | RAM after | Δ | UI stack free |
|---|---|---|---|---|---|---|---|---|
| m17link-lean | off | 643,596 | 643,784 | **+188** | 164,584 | 164,584 | **0** | 640 → 640 |
| m17link-integration | off | 759,784 | 759,968 | +184 | 184,448 | 184,448 | 0 | 640 → 640 |
| m17link-experimental | **on** | 780,708 | 782,932 | +2,224 | 185,168 | 185,184 | +16 | 628 → 628 |

Every image check of `build_profiles.sh` passed (TX guard linked, no RAM-stub entry, the lean set, no simulator code,
no voice prototype, no settings-record prototype). Daily and lean-net were not rebuilt in this phase; their change is
the same as lean's (the shared messenger code and the text tables), by construction.

## Where the bytes are (symbol diff, `nm -S`)

**Lean (+188 B flash, 0 RAM)**

| Item | Bytes | Why |
|---|---|---|
| `inbox_add` +82, `handle` +30, `m17l_msgr_rx_sms` +12, `ml_body` +4 | 128 | the destination class of each received message (`dst_class`, inlined) |
| `lang_he_text` +24, `lang_en_text` +24, `lang_he_off` +6, `lang_en_off` +6 | 60 | the 24 new `M17A_B_*` keys get a slot each, used or not |

The new `dst` byte sits in struct padding: `sizeof(m17l_msg_t)` and the RAM are unchanged.

**Experimental (+2,224 B flash, +16 B RAM)**

| Item | Bytes |
|---|---|
| Search folding (`cp_next`, `m17l_conv_contains`, `cp_fold`, `cp_ignored`, `fold_next`) | 636 |
| Quick reply duplicate and move (`m17l_conv_quick_dup`, `_move_down`, `qp_*`) | about 460 |
| Translations of the 24 new strings (`lang_*_text`) | 472 |
| Screens (sender in Everyone, To: classes, Reply to the sender, characters: `chats_draw`, `chat_draw`, `mi_draw`, `ca_*`) | about 390 |
| A compiler switch table and other small changes | about 60 |
| Destination class in the messenger | 128 |
| Grouping (`m17l_conv_peer`, `v2_who`) | 68 |
| RAM: a static reason table moved from the stack frame to `.bss` by the compiler (`why_t` 112, `t` −12) and alignment | +16 |

## The text-table overhead in images without V2 (investigated)

`tools/i18n.py` (RadioFoundry, upstream) gives every key in `he.po` a slot in the language and offset tables. Strings
of unused keys are left out, but their slots are not. Measured: **2.5 B per key** (both languages). Phase 19A's keys
cost 292 B in lean; Phase 19B's 24 keys add 60 B. So the V2-off images carry **about 352 B** for Messenger V2 text
slots. **Not zero.** Removing it needs the tool to drop slots of keys no source uses (IR-19B-2); it is not changed
here because `tools/i18n.py` is upstream code.

## Stack (`make stack-check`, static)

| Image | UI task deepest / free | Least free (any task) | Stack gate (`firmware/stack_floors.json`) |
|---|---|---|---|
| lean | 1452 / 640 | 120 (idle task) | PASS |
| lean + V2 (evaluation) | 1452 / 640 | 120 | PASS (held to the lean floors) |
| experimental | 1464 / 628 | 120 | PASS |
| integration | 1452 / 640 | 120 | PASS |

No stack size, margin or floor was changed. The Chats' deepest UI path is unchanged from Phase 19A; the new search
code uses no buffer.

## Temporary memory

No heap. The new code uses only automatic variables: search folding a few words, the storage adapter (host only)
one `m17m_msg_t` (about 300 B) on the caller's stack, which never runs on the radio.

## Time (HOST x86, `make -C tests/messenger-ui bench`)

| Work | Phase 19A | Phase 19B |
|---|---|---|
| Chats redraw work at the store maximum (20 conversations, list + 6 summaries) | 6.6 µs | 6.1 µs |
| One chat's thread | 0.08 µs | 0.14 µs |
| Search over 20 messages | 2.5 µs | 11.9 µs (code-point folding) |

The CK803S time is **not measured** (no hardware in this phase). Even at 100x the host time the search stays near
1 ms, once per query.

## Reserve (budgets.json item L: 32 KiB flash, 8 KiB RAM)

| Image | Flash free of 901,120 | RAM free of 211,456 | Reserve kept |
|---|---|---|---|
| lean | 257,336 | 46,872 | yes |
| lean + V2 | 234,908 | 46,136 | yes |
| experimental | 118,188 | 26,272 | yes |
| integration | 141,152 | 27,008 | yes |
