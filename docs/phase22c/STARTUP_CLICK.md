<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: Codec 2 start-up click

Full study: [research/audio-lab/phase22c/CLICK_RESULTS.md](../../research/audio-lab/phase22c/CLICK_RESULTS.md) (HOST,
SYNTHETIC; 10 inputs, both radio codecs compiled unchanged, seeded).

## Cause

| Mode | Frame 0 | Click |
|---|---|---|
| 1600 | `0000000000000000` (all zero) | 60 ms at -30.7 dBFS on silence, on all 10 inputs |
| 3200 | `000009439ce42108` (the normal silence frame) | none (worst -51.8 dBFS) |

The 1600 click comes from frame 0's LSP indices alone. Replacing only those with the silence frame's indices removes it.

## Remedies (1600, playback only)

| Remedy | Silence: click | Inputs with a click (of 10) | First 80 ms vs warm decoder, SNR min / median |
|---|---|---|---|
| as received | 60 ms, -30.7 dBFS | 10 | 6.9 / 17.3 dB |
| skip frame 0 (40 ms silence) | none | 1 (-37.5 dBFS) | 16.9 / 28.6 dB |
| **frame 0 as the silence frame** | **none** | **0** | **27.8 / 40.7 dB** |
| prime the decoder | 50 ms, -29.1 dBFS | 10 | 6.8 / 17.3 dB |
| fade in 80 ms | 50 ms, -37.8 dBFS | 10 | 9.1 / 19.4 dB |

The Audio Test offers the third row as "1600 start-up click fix" (default off). The engine also implements the second
row (`M17L_ADIAG_PF_SKIP_FIRST`); the menu does not offer it.

## Recommendation (separate from the measurements)

For the diagnostic playback, use the silence frame. The upstream fix, where the encoder emits a valid silence frame,
changes the 1600 golden vectors and belongs to the codec owner (IR-22C-4).
