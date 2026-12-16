<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: executive summary

**The Audio Test is integrated into the firmware behind a compile-time switch (default off) and works in the
simulator. It has never run on a radio.** Evidence: HOST, SIMULATION, SYNTHETIC, C-SKY BUILD.

| Question | Answer |
|---|---|
| Integrated into the firmware? | Yes. Overlay 1300 adds `CONFIG_M17LINK_AUDIO_TEST` (0..3), a local route in the M17 voice path, a HAL mic hook, the menu row and three screens. It applies to the pinned tree, builds with zero warnings at every level, and passes the stack gate. |
| On by default? | No. Every profile keeps 0. With 0 the code and RAM are unchanged, and the image is +200 B of language tables. |
| Modes working in simulation | Level meter, Original (A-law; PCM16 with a 16 KB pool), Codec 2 3200, Codec 2 1600, playback, statistics, clear, test signal, the 1600 click fix |
| Longest recording, default 8 KB pool | A-law 1.0 s; 3200 10 s; 1600 10 s; PCM16 not offered (needs 16 KB for 1 s) |
| Cost (Lean, level 3) | +15,980 B flash, +9,136 B RAM (73.2 % / 82.2 %). Level 1: +10,708 B / +512 B. |
| Stack | Radio task deepest +20 B (716 B free, floor 704). UI and audio unchanged. |
| Safety | No RF, no packets, no automatic action, RAM only (wiped on leave), never recording and playback at once, refused unless codec, stream and mic route are all granted, PTT always wins |
| Production behavior | Unchanged: codec, limiter, golden vectors, upstream.lock, profiles |

## Findings

1. **1600 start-up click.** The encoder's all-zero frame 0 makes a 60 ms click at -30.7 dBFS. The Audio Test can play
   frame 0 as the encoder's silence frame, which brings it to -51.1 dBFS. 3200 has no click.
2. **Decoder overshoot.** With the production limiter, every full-scale sample after the codec comes from the Codec 2
   decoders, worst on low male voices. Keep the ceiling at 28000 for now; the Audio Test's clip counters are the
   tool to collect radio evidence for 16000 or 20000.
3. **Built-in test signal.** The first version peaked at -0.8 dBFS and set off its own warning. It is now -20 dBFS RMS
   with peaks at -6 dBFS at most.

## Phase 22B audit

The Phase 22B engine (`m17l_adiag`) was reused, not rewritten. Additions:
- a PCM16 kind;
- 1600 play options (skip frame 0, neutral frame 0);
- host ABI 3.

Its 408-byte context is unchanged, and every Phase 22B test still passes. Re-measured in the firmware image (Lean,
level 2, LTO): the engine's symbols take 2,446 B, against Phase 22B's 2,864 B estimate for the object alone at -Os.
Level 2 as a whole adds 5,128 B over level 1, because the glue's and screens' recording paths and strings come with it.

## Blocked on hardware

The DM32 mic route (H-22C-2), no-TX confirmation (H-22C-1), CK803S codec timing (H-22C-8), real microphone levels
(H-22C-5), and whether 1600 frame 0 goes on the air (H-22C-6).

See [HANDOFF.md](HANDOFF.md) and [REPORT_HE.md](REPORT_HE.md).
