<!-- SPDX-License-Identifier: MIT -->
# Results, criteria and failure cases

Phase A, unchanged. Later evidence, and what it changes: [PHASE_B.md](PHASE_B.md).

All SIMULATION. Tables: [TABLES.md](../results/TABLES.md). Verdicts: [acceptance.csv](../results/acceptance.csv).

## How it was simulated

1. **Frames** through the FP3 image's own soft modem and framer, compiled for the host: noise, Rayleigh fading, offset, clock error.
2. **A fast model** calibrated on the noise results only: C/N0 every 5 ms, mean channel error over the frame, chance of a right frame, lock and late entry.
   Against the real modem in fading: within 0.09 up to 10 Hz and 0.045 rms overall. At 40 Hz it flatters the four-level formats by up to 0.15, so no
   scenario uses 40 Hz.
3. **Conversations** of 10 minutes, turns of 3 to 12 s, 25 scenarios, 40 seeds. Channel, turns and one random number per frame are drawn first and shared by all
   algorithms. Controller settings were swept on other seeds than those reported.

## Acceptance criteria

| | A | B | C | Note |
|---|---|---|---|---|
| AR-2, at most 5 % below the best fixed | FAIL | FAIL | FAIL | against every fixed mode: worst −99 % (43.5 dB-Hz, where only Codec2 1600 works). Leaving Codec2 1600 out: A −3.8 %, C −4.0 % pass, B −8.4 % fails |
| AR-3, two scenarios at +10 % | FAIL | FAIL | FAIL | none in usable time; with word weighting B and C have one, the 6 dB asymmetry |
| AR-4, mode recognised | pass | pass | pass | 0 of 30,000, bound 0.999e-4. No room to spare: it is the smallest number of trials that can pass |
| AR-5, speech within 1 s | pass | pass | pass | each mode at or above its own threshold |
| AR-6, no feedback | pass | pass | pass | stays in long range |
| AR-7, right mode within 10 s | FAIL | FAIL | FAIL | down 11 to 19 s, up 44 s on average. Half-duplex turns alone take longer than 10 s |
| AR-8, stability | pass | pass | pass | at most 0.2 changes a minute in steady scenarios, 1.8 anywhere |
| AR-9, cost | open | open | open | estimates only |
| AR-10, text and position | simulated | simulated | simulated | delivery, not the hand-over |
| AR-11, never keys | by design | by design | by design | |

![System](img/system.png)

## Does quality pay for the controller?

B against the better of fixed HD and fixed long range, for any worth of long-range speech relative to HD:

![Value](img/codec_value.png)

At 0.66 (machine word accuracy) B is 6 % better in gradual separation and after long silence, 32 % in the 6 dB asymmetry, and more than 5 % worse in most
others. At 0.8 two scenarios reach +10 %, but six are more than 5 % worse.

## Even a perfect choice wins little

An oracle that picks the best mode for every turn after the fact gains at most half a point of usable time over the most robust fixed mode. The limit is not our controller.

## Sensitivity

* Usable limit of 5 or 20 % loss instead of 10 % ([usable_limit.csv](../results/usable_limit.csv)): the values move, and the most robust mode still leads in usable time.
* Controller settings ([controller_sweep.csv](../results/controller_sweep.csv)): one clean turn instead of two gives 5 % more word-weighted and 2 % less usable time, and 3 instead of 0.1 changes
  a minute at the threshold. Dwell time hardly matters, because turns are longer. Never expiring evidence costs 8 points of usable time after long silence.

## Failure cases

| Case | What happens |
|---|---|
| Evidence is one or two turns old | in "simultaneous changes" B sends HD into a weak channel in 14 % of the turns: 72.0 % usable against 78.6 % fixed |
| Bursts and interference | taken for a weak link; B stays in long range although HD does as well |
| One direction dead | the good direction never gets a report and stays in long range. Safe, not optimal |
| FP3 peer | one turn is lost before its header is heard |
| Damaged report | CRC-3 lets one damaged word in eight through; 20 % damage costs little because a report is replaced each turn |
| Follow on decodes | a slipped lock is held for up to 12 bad frames, half a second; seen in 1 of 150 strong calls. A better rule should let a stronger sync take over |
| Own signal as evidence | works while the link is symmetric; at 6 dB asymmetry the weak direction gets **0 %** and nobody is told |
| Two frames agreeing on the mode only | false calls on other M17 traffic, 24 of 10,000 |

## Confidence

| Claim | Confidence | Main doubt |
|---|---|---|
| Order of the formats in noise | high | none known |
| Size of the gains, 1.8 and 3.0 dB | medium | 24 calls a point, about ±0.3 dB; front end, filter and real symbols are ideal here |
| Outer-symbol formats | medium to low | that emission was never measured on a DM32 |
| Adaptation does not pay | high for usable time, medium for quality | nobody has listened |
| Text at 41 dB-Hz | low to medium | the simulation tells the receiver where a frame may start; at 41 dB-Hz a sync is seen on about one frame in six |
| Any distance | **none claimed** | terrain, antenna and noise decide it |

## Other limits

* A frame counts only if exactly right. HD and Standard have no CRC and accept wrong frames near their limit, which may still be partly understood: at 45 dB-Hz HD has
  61 % right frames and STOI 0.64, MBE 2400 93 % and 0.78. This rule is a little hard on HD.
* Channels are flat fading. Real interference is not a drop in C/N0. Turns ignore that people repeat themselves.
* Eight clips from the repository's own listening pages. No corpus could be fetched.
* The interleaving result lets a call open by a hint, which flatters interleaving; it lost anyway for MBE.
