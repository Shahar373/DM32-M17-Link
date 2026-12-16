<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: memory and stack report

Evidence: **C-SKY BUILD**. Linked images from csky-elf-gcc of the pinned RadioFoundry tree (56417e3e) with overlays
0001..1300, DM32 board. The stack figures come from `make stack-check`, a static worst case per task. Not measured on a
radio. Limits: flash 880 KB (901,120 B), RAM 211,456 B. Zero warnings in every build.

## Lean profile (`m17link-lean`)

| Configuration | `CONFIG_M17LINK_AUDIO_TEST` | Flash B | vs base | RAM B | vs base | Flash % | RAM % |
|---|---|---|---|---|---|---|---|
| base (same tree without overlay 1300) | - | 643,768 | - | 164,584 | - | 71.4 | 77.8 |
| disabled | 0 | 643,968 | +200 | 164,584 | 0 | 71.5 | 77.8 |
| level meter only | 1 | 654,476 | +10,708 | 165,096 | +512 | 72.6 | 78.1 |
| recording only | 2 | 659,604 | +15,836 | 173,720 | +9,136 | 73.2 | 82.2 |
| full | 3 | 659,748 | +15,980 | 173,720 | +9,136 | 73.2 | 82.2 |

## Experimental profile (`m17link-experimental`)

| Level | Flash B | RAM B | Flash % | RAM % |
|---|---|---|---|---|
| 0 | 783,120 | 185,184 | 86.9 | 87.6 |
| 1 | 793,664 | 185,704 | 88.1 | 87.8 |
| 2 | 798,796 | 194,328 | 88.6 | 91.9 |
| 3 | 798,864 | 194,328 | 88.7 | 91.9 |

## Where it goes

- **Disabled (+200 B flash, 0 RAM):** no code. The language tables have an entry per key, used or not (1,802 to 1,878
  keys), and the build stamp says "-dirty". Linked symbols are otherwise identical.
- **Level 1 (+10.5 KB, +512 B RAM):** the three screens (largest `run_draw`, 942 B), English and Hebrew strings (about
  2.9 KB), the glue's meter and state machine, the voice-path hook, and `cb_diag_pcm` (320 B) plus small statics.
- **Level 2 (+5,128 B, +8,624 B RAM):** the engine (`m17l_adiag_*` symbols: 2,446 B in the linked image, LTO), the
  recording and playback paths of the glue and the screens, and their strings. RAM: the 8,192-byte pool and the
  408-byte engine context.
- **Level 3 (+144 B):** the codec calls. The codecs and their workspace are already in every voice build (static
  codec), and the test borrows them, so 3200 and 1600 cost almost nothing more than level 2. Level 2 is therefore
  rarely worth choosing: use 1 (meter) or 3 (full).
- The pool scales 1:1: `CONFIG_M17LINK_AUDIO_TEST_POOL=16384` adds 8 KB of RAM and enables 1 s of 16-bit PCM.

## Stack (static worst case, bytes free)

| Profile | Level | radio | ui | audio | Floor (radio / ui) | Result |
|---|---|---|---|---|---|---|
| lean | 0 | 736 | 640 | 1,620 | 704 / 608 | pass |
| lean | 1, 2, 3 | 716 | 640 | 1,620 | 704 / 608 | pass |
| experimental | 0 | 680 | 628 | 1,620 | 648 / 596 | pass |
| experimental | 1, 2, 3 | 660 | 628 | 1,620 | 648 / 596 | pass |

The radio task's deepest path grows 20 B at levels 1 to 3 (most likely the diagnostic poll inside `m17VoicePoll`;
the tool reports the depth, not the cause). The UI and audio tasks
do not change, because their deepest paths are elsewhere (the audio task's is the AMBE path). The `left` function
pointer of the new screens is declared in `tools/stack_check_edges.txt`, so the analysis follows it. No floor
or gate was changed.

## Recommendation for the Preview profile

Level 3 with the default 8 KB pool: +16.0 KB flash and +9.1 KB RAM on Lean (73.2 % / 82.2 %). Level 1 alone is
+10.7 KB flash and +0.5 KB RAM. On Experimental, level 3 leaves 8.3 % RAM (17,128 B).
