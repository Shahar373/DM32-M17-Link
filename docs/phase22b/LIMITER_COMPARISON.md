<!-- SPDX-License-Identifier: MIT -->
# Phase 22B.4: limiter comparison and recommendation

Evidence: **HOST**, inputs **SYNTHETIC** (two synthetic voices × four speaking levels × gain steps 0/5/10, plus
silence). Production mic processing was **not** modified: every chain runs in the lab. Data:
[results/limiter.json](../../research/audio-lab/phase22b/results/limiter.json) (all rows) / `limiter.md`.

## 1. The radio's chain, reproduced bit-exactly

RadioFoundry PR 1593 @ 56417e3e, `core/m17/m17Voice.c` `tx_block()`: `hpf1` (120 Hz) → `miclimit_block` (block peak
limiter, ceiling 28000 = −1.37 dBFS, instant attack per 20 ms block, release ×271/256 per block) with
gain = board `MIC_PCM_DB` 24 + (step − 5) × 2 dB + M17 codec gain 9 dB → **+33 dB at the default step 5**.
`audiolab/rfdsp.py` ports `hpf1.h` and `miclimit.h` with C integer semantics; it equals the C (built from the pinned
headers) on 30 cases × hash and on the dB table (`test_mic_chain_port_is_bit_exact`; golden file
`tests/audio-lab/phase22b_rfdsp_golden.json` so CI checks it without the RadioFoundry tree).

Synthetic raw mic: speech at an active RMS of −68 / −58 / −48 / −42 dBFS (quiet / normal / loud / shout), the
DM-32UV's standing DC offset 2750 and a −84 dBFS floor.

## 2. Results (radio fixed-point codec, STOI against the clean voice; steps 5 and 10, 16 runs per chain)

| Chain | STOI 3200 mean / min | STOI 1600 mean / min | Runs with decoder-output clipping (3200 / 1600) | Max output clip % | Codec-input clip % |
|---|---|---|---|---|---|
| none (raw mic to codec) | 0.687 / 0.481 | 0.686 / 0.502 | 0 / 0 | 0 | 0 |
| **existing** (HPF + miclimit 28000) | 0.847 / 0.729 | 0.831 / 0.722 | **6 / 3** | **0.48** | 0 |
| HPF only, gain, int16 clip | 0.817 / 0.572 | 0.807 / 0.603 | 5 / 3 | 0.43 | 18.1 |
| hard clip (reference) | 0.286 / 0.267 | 0.334 / 0.320 | 0 / 16 | 0.05 | 100 |
| miclimit 24000 (−2.7 dBFS) | 0.858 / 0.780 | 0.840 / 0.762 | 6 / 3 | 0.32 | 0 |
| miclimit 20000 (−4.3 dBFS) | 0.870 / 0.795 | 0.853 / 0.779 | 6 / 3 | 0.14 | 0 |
| **miclimit 16000 (−6.2 dBFS)** | **0.879 / 0.795** | **0.863 / 0.779** | **0 / 3** | **0.005** | 0 |
| existing + soft knee (26000) | 0.847 / 0.733 | 0.831 / 0.724 | 6 / 5 | 0.48 | 0 |
| HPF + soft knee only | 0.813 / 0.553 | 0.803 / 0.580 | 4 / 4 | 0.45 | 0 |
| HPF + 2 ms look-ahead (26000) | 0.835 / 0.673 | 0.819 / 0.676 | 6 / 4 | 0.52 | 0 |

By level (existing → miclimit 16000, 3200 STOI): quiet 0.848 → 0.848, normal 0.902 → 0.902 (the limiter is idle at
normal level: identical output), loud 0.845 → 0.891, shout 0.794 → 0.877; the gain only appears where the
existing ceiling lets the fixed-point decoder saturate (see CODEC2_1600_REVIEW.md §1 #3: saturation starts at an
input peak of −4 dBFS).

Gain variants: the "none" row shows why the gain is essential (quiet speech: STOI 0.49 without the +33 dB); the
gain steps 0/5/10 are all in `limiter.json`. Step 10 (+43 dB) raises the silence floor from −51 to −41 dBFS at the
codec input (silence table in `limiter.md`), with or without any limiter.

Cost (estimates, see `limiter.md`): every miclimit variant is the existing code with a different constant: same
14 ops/sample, 16 B state, 0 ms latency. Look-ahead adds 2 ms latency and 80 B; soft knee adds a table.

Before/after listening examples (genuine, radio fixed-point decoders through the diagnostic engine):
`docs/development/ui-previews/phase22b/audio/` — shouted voice, existing chain: **119 (3200) / 127 (1600)**
full-scale samples in 4 s; ceiling 16000: **0 / 2**. Normal voice: identical files, as expected.

## 3. Recommendation (measured, HOST; to be confirmed by listening on hardware)

1. **Lower the M17 voice limiter ceiling from 28000 to 16000** (−6.2 dBFS). One constant; no added CPU, RAM or
   latency; no change at normal speaking level; removes almost all decoder overshoot on shouted speech; best STOI
   of the candidates. Cost: shouted speech is about 1.8 dB quieter after decoding (−16.7 vs −14.95 dBFS RMS), which
   is the headroom the decoder needs.
2. Keep the 120 Hz HPF (it removes the 2750 DC offset; "none" and "hard clip" show what happens without it).
3. Do not add a soft knee or a look-ahead limiter: neither beat a lower ceiling here, and both cost more.
4. Do not add noise reduction or a gate (unchanged from 22A).

Where to change it: RadioFoundry's `m17Voice.c` passes the ceiling through `miclimit_block`; the change belongs in a
firmware overlay owned by the firmware audio session (IR-22B-2), never in this phase. Hardware confirmation: H-22B-5.

## 4. Limits

STOI is an intelligibility index, not a quality score, and these are synthetic voices; the listening test
([HEBREW_LISTENING_TEST.md](HEBREW_LISTENING_TEST.md)) is the decisive step. The DM-32UV's mic level per gain
step is provisional upstream (`MIC_PCM_DB` 24 is marked provisional in `boards/dm32/radio_dm32.c`).
