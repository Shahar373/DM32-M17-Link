<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: performance

## What is known

| Item | Value | Evidence |
|---|---|---|
| Audio block | 160 samples, 20 ms, the voice path's own block | design |
| Work per block while recording a codec take | one encoder call (3200: one frame; 1600: one half) | design, the same calls as M17 TX |
| Work per block while playing a codec take | one decoder call | design, the same calls as M17 RX |
| Work per block, meter and original | levels; A-law or a copy | design |
| Processing after a stop | the encoder look-ahead: 2 frames (3200) or 3 halves (1600) | HOST tests |
| Host codec time (x86-64, uiSim) | about 37 us per call | SIMULATION, says nothing about the radio |

The Audio Test never runs a codec call that a normal M17 call does not also run in the same block, and it never runs
encode and decode in the same block. The CPU load during a take is therefore at most that of a call. TX and RX do not
run at the same time as the test, because the test excludes them.

## What is not known

The time per call on the CK803S. The test measures it itself on the radio: `atest.codec_last_us`, `codec_max_us` and
`codec_avg_us` (statistics screen "Codec time"), with `atest.underruns` and `atest.overruns` from the stream's
counters. H-22C-8 asks for these after 10 s takes. KI-22C-2.

## UI

The run screen redraws every 100 ms while it is on top. The audio task does not draw, and the view is copied under a
seqlock, so a slow redraw cannot delay a block.
