<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: limiter study

Full study: [research/audio-lab/phase22c/LIMITER_RESULTS.md](../../research/audio-lab/phase22c/LIMITER_RESULTS.md)
(HOST, SYNTHETIC, bit-exact port of hpf1 + miclimit checked against RadioFoundry's C; ceilings 28000, 24000, 20000,
16000 and 12000; both radio codecs; 73.8 s run, no subsampling). **The production limiter is not changed.**

## Measured

- Before the encoder no sample reaches 32000 at any ceiling, because the limiter caps at 28000 (-1.37 dBFS). **Every
  full-scale sample comes from the Codec 2 decoders overshooting.**
- Shouted speech at step 10 (mean of two voices, 28000 / 24000 / 20000 / 16000 / 12000):
  - 3200 STOI: 0.779 / 0.812 / 0.848 / 0.875 / 0.890.
  - 3200 decoded samples at full scale: 0.273 / 0.189 / 0.067 / 0 / 0 %.
  - 1600 STOI: 0.773 / 0.801 / 0.836 / 0.863 / 0.875.
  - 1600 decoded samples at full scale: 0.206 / 0.154 / 0.064 / 0.0024 / 0 %.
  - Level cost: 0 / -0.25 / -0.72 / -1.76 / -3.46 dB RMS.
- Quiet and normal speech at the default step: identical at every ceiling down to 16000.
- Male voices clip far more than female ones (step 10 shout at 28000: 195 against 26 clipped samples at 3200).
- The Audio Test's own synthetic comparison agrees: male normal voice, 93 (3200) and 88 (1600) clipped output samples
  in 2.5 s; female, 21 and 0 ([audio comparison](../development/ui-previews/phase22c/AUDIO_COMPARISON.html)).

## Recommendation (separate; nothing was changed)

Keep 28000 until real microphone captures (H-22C-5) and a listening test exist. If a change is pursued, 16000 is the
measured candidate (removes 98 to 100 % of decoded clipping on shouts, costs 0.7 to 2.2 dB on shouts only), and 20000
is the conservative middle. The Audio Test is the tool to collect that evidence on the radio: its statistics count
clipped input and output samples per take.
