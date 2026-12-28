<!-- SPDX-License-Identifier: MIT -->
# Results of phase 2

**All of this is simulation.** No table here is a measurement of a radio. Levels are C/N0 in dB-Hz; in 12.5 kHz the signal-to-noise ratio is 41 dB less. Tables are filled from `results/*.csv` by `experiments/tables.py`; the tests compare them.

## 1. What does the discriminator cost? (`x1_phase.py`)

Four receivers hear the same signal and noise, 10 % of the tones wrong. A radio that has only the assumed ±3.75 kHz filter, 8 kHz samples and no fault:

<!-- table receivers -->

| Loss at the threshold, dB | 15 ms | 30 ms | 60 ms | 120 ms |
|---|---|---|---|---|
| A averaging the frequency samples (ordinary receiver) | fails: 75% of the tones wrong | fails: 75% of the tones wrong | fails: 75% of the tones wrong | fails: 75% of the tones wrong |
| **B phase rebuilt from the samples** | **1.0** | **1.1** | **0.9** | **1.2** |
| C ideal limiter | 0.7 | 0.7 | 0.6 | 0.8 |
| D IQ, as an SDR has it | 0.0 | -0.0 | 0.1 | 0.3 |

<!-- end -->

**If the radio is as assumed, rebuilding the phase costs about 1 dB against IQ.** Averaging frequency samples, as an ordinary receiver does, does not work at these levels at all. The rebuilt phase does not get worse from 15 to 120 ms, so long tones really add up.

### The internal rate matters where the detector stops

Clicks are steps of one turn within microseconds. A simulation that is too slow never makes them fast enough, and a detector that stops then looks harmless. Total loss against IQ, dB:

<!-- table converge -->

| Detector | Tones | 24 kHz | 96 kHz | 384 kHz | 768 kHz | 1536 kHz | 3072 kHz | 6144 kHz |
|---|---|---|---|---|---|---|---|---|
| stops at never | 30 ms | 1.6 | 1.5 | 1.5 | 1.5 | 1.5 | - | - |
| stops at never | 60 ms | 1.0 | 1.0 | 1.1 | 1.1 | 1.1 | - | - |
| stops at 300 kHz | 30 ms | - | - | - | 1.5 | 2.2 | 2.9 | 3.1 |
| stops at 300 kHz | 60 ms | - | - | - | 1.4 | 3.1 | 3.7 | 3.9 |
| stops at 100 kHz | 30 ms | - | - | 2.8 | 4.4 | 4.8 | 5.1 | 5.1 |
| stops at 100 kHz | 60 ms | - | - | 4.1 | 6.0 | 6.8 | 6.9 | 6.9 |
| stops at 50 kHz | 30 ms | - | - | 6.7 | 7.4 | 7.5 | - | - |
| stops at 50 kHz | 60 ms | - | - | 8.6 | 9.5 | 9.7 | - | - |
| stops at 20 kHz | 30 ms | - | 9.1 | 11.7 | 11.7 | 11.6 | - | - |
| stops at 20 kHz | 60 ms | - | 10.6 | 14.5 | 15.1 | 15.0 | - | - |

<!-- end -->

24 kHz is enough without a stop. With one it takes 1.5 to 6 MHz until the figure settles. **Phase 1 used 768 kHz and was too kind at ±300 kHz** (1.1 dB); see [HARDWARE_UNCERTAINTY](HARDWARE_UNCERTAINTY.md).

### Whole messages through a detector that stops

<!-- table stop -->

| Mode | Detector stops at | Decoded 90 % at, dB-Hz | 95 % range |
|---|---|---|---|
| LRD-M 30 ms | ±300 kHz | 21.9 | 21.9 to 22.6 |
| LRD-M 60 ms | ±300 kHz | 22.6 | 22.5 to 23.4 |
| LRD-M 30 ms | ±100 kHz | 24.0 | 23.7 to 24.8 |
| LRD-M 60 ms | ±100 kHz | 27.8 | 27.5 to 28.5 |
| LRD-L | ±100 kHz | 30.2 | 29.8 to 30.8 |

<!-- end -->

### Other faults

Total loss against IQ in dB, nobody undoing the fault:

<!-- table impair -->

| Fault | 15 ms | 30 ms | 60 ms | 120 ms |
|---|---|---|---|---|
| nothing | 0.8 | 1.5 | 1.1 | 1.0 |
| gain +1 % | 0.9 | 1.7 | 1.2 | 1.0 |
| gain +2 % | 1.1 | 1.8 | 1.7 | 1.8 |
| gain +5 % | 2.5 | 3.6 | 5.2 | 6.1 |
| gain -5 % | 2.9 | 4.0 | 5.5 | 6.8 |
| high-pass 0.03 Hz | 0.9 | 3.0 | 5.4 | 7.2 |
| high-pass 0.1 Hz | 2.1 | 5.1 | 8.3 | 9.5 |
| high-pass 0.3 Hz | 4.9 | 7.5 | 10.5 | 11.2 |
| high-pass 1 Hz | 8.9 | 11.6 | 14.4 | 13.4 |
| AFC 0.1 Hz | 2.1 | 5.1 | 8.2 | 9.5 |
| AFC 0.3 Hz | 4.9 | 7.5 | 10.6 | 11.3 |
| AFC 1 Hz | 8.9 | 11.4 | 13.7 | 13.4 |
| 60 Hz rms after the detector | 1.1 | 1.7 | 1.8 | 2.2 |
| samples clip at 2.8 kHz | 10.1 | 11.5 | 13.8 | 17.9 |
| samples clip at 1.4 kHz | lost | lost | lost | lost |
| detector 1 us slow | 0.8 | 1.5 | 1.1 | 1.0 |
| detector 10 us slow | 0.7 | 1.5 | 1.1 | 0.9 |
| bends at 100 kHz | 4.1 | 5.1 | 7.1 | 8.3 |
| 1 us slow, then stops at 100 kHz | 2.1 | 2.6 | 3.8 | 4.6 |
| phase differences modulo a turn at 48 kHz | 0.7 | 1.6 | 1.1 | 0.8 |
| the same, 192 kHz | 0.7 | 1.5 | 1.1 | 0.9 |
| filter 1.7 kHz | 0.7 | 0.9 | 0.7 | 0.3 |
| soft filter 3.75 kHz | 1.0 | 1.7 | 1.4 | 1.1 |
| clock 20 ppm | 0.8 | 1.4 | 1.2 | 0.7 |

<!-- end -->

A gain error and a first-order high-pass can be undone once measured; clipped samples cannot. LRD-L does not care about any of these (phase 1, `stress_fallback.csv`), except clocks 30 ppm apart and the ±1.7 kHz filter.

## 2. What can a recording show? (`x2` to `x5`)

**Noise alone does not show whether clicks survive.** Chance to tell an intact radio from one that stops, 50 % is guessing:

<!-- table noise -->

| Detector stops at | Rest of the radio unknown, as today | Rest known exactly |
|---|---|---|
| ±300 kHz | 51% | 88% |
| ±100 kHz | 57% | 100% |
| ±50 kHz | 59% | 100% |
| ±20 kHz | 88% | 100% |

<!-- end -->

**Noise does show a dip at zero frequency:**

<!-- table corner -->

| Recordings | What takes DC away | True corner, Hz | Found (12) | Hint (6) | Estimate, 10 to 90 % |
|---|---|---|---|---|---|
| 1 of 300 s | nothing | none | 0% | 4% | 0.00 to 0.01 |
| 1 of 300 s | capacitor | 0.03 | 92% | 100% | 0.02 to 0.03 |
| 1 of 300 s | capacitor | 0.1 | 100% | 100% | 0.07 to 0.12 |
| 1 of 300 s | capacitor | 0.3 | 100% | 100% | 0.22 to 0.31 |
| 1 of 300 s | capacitor | 1 | 100% | 100% | 0.77 to 1.01 |
| 1 of 5 s | nothing | none | 0% | 0% | 0.04 to 0.50 |
| 1 of 5 s | capacitor | 0.03 | 0% | 4% | 0.04 to 0.49 |
| 1 of 5 s | capacitor | 0.1 | 0% | 0% | 0.04 to 0.45 |
| 1 of 5 s | capacitor | 0.3 | 0% | 4% | 0.11 to 0.63 |
| 1 of 5 s | capacitor | 1 | 17% | 75% | 0.59 to 1.75 |
| 1 of 60 s | nothing | none | 0% | 0% | 0.00 to 0.03 |
| 1 of 60 s | capacitor | 0.03 | 0% | 25% | 0.01 to 0.07 |
| 1 of 60 s | capacitor | 0.1 | 54% | 92% | 0.07 to 0.14 |
| 1 of 60 s | AFC | 0.1 | 29% | 96% | 0.07 to 0.14 |
| 1 of 60 s | capacitor | 0.3 | 100% | 100% | 0.24 to 0.33 |
| 1 of 60 s | capacitor | 1 | 100% | 100% | 0.65 to 1.02 |
| 1 of 60 s | AFC | 1 | 100% | 100% | 0.68 to 1.00 |
| 20 of 5 s | nothing | none | 0% | 0% | 0.04 to 0.12 |
| 20 of 5 s | capacitor | 0.03 | 0% | 0% | 0.04 to 0.10 |
| 20 of 5 s | capacitor | 0.1 | 4% | 12% | 0.04 to 0.18 |
| 20 of 5 s | AFC | 0.1 | 0% | 17% | 0.04 to 0.19 |
| 20 of 5 s | capacitor | 0.3 | 88% | 100% | 0.23 to 0.33 |
| 20 of 5 s | capacitor | 1 | 100% | 100% | 0.77 to 0.96 |
| 20 of 5 s | AFC | 1 | 100% | 100% | 0.73 to 0.97 |

<!-- end -->

**A weak steady carrier of 5 s does show whether clicks survive.** Shortfall of the growth from 15 to 120 ms, 12 runs each:

<!-- table carrier -->

| Radio | dB-Hz | Found | Shortfall | Scatter |
|---|---|---|---|---|
| intact | 22 | 12 of 12 | -0.4 | 0.2 |
| intact | 24 | 12 of 12 | -0.3 | 0.1 |
| intact | 26 | 12 of 12 | -0.1 | 0.1 |
| intact | 30 | 12 of 12 | -0.2 | 0.1 |
| intact | 38 | 12 of 12 | -0.1 | 0.1 |
| stops at 300 kHz | 22 | 12 of 12 | 2.1 | 0.4 |
| stops at 300 kHz | 24 | 12 of 12 | 2.5 | 0.4 |
| stops at 300 kHz | 26 | 12 of 12 | 2.6 | 0.5 |
| stops at 300 kHz | 30 | 12 of 12 | 2.6 | 0.4 |
| stops at 300 kHz | 38 | 12 of 12 | 2.8 | 0.4 |
| stops at 100 kHz | 22 | 0 of 12 | - | - |
| stops at 100 kHz | 24 | 10 of 12 | 5.2 | 0.4 |
| stops at 100 kHz | 26 | 10 of 12 | 5.1 | 0.5 |
| stops at 100 kHz | 30 | 12 of 12 | 5.8 | 0.7 |
| stops at 100 kHz | 38 | 12 of 12 | 6.5 | 0.6 |

<!-- end -->

**Pairs with an SDR on another antenna**, own oscillators, clocks, start and gain, 32 s:

<!-- table pairs -->

| DM32, dB-Hz | SDR better by, dB | Matched | Start wrong by, ms | Clocks wrong by, ppm | Phase judged | Shortfall, intact radio |
|---|---|---|---|---|---|---|
| 50 | +8 | 6 of 6 | 0.04 | 0.3 | 6 | 0.5 |
| 40 | +8 | 6 of 6 | 0.05 | 0.9 | 6 | 0.3 |
| 36 | +8 | 6 of 6 | 0.05 | 2.5 | 6 | 0.2 |
| 30 | +8 | 6 of 6 | 0.08 | 6.0 | 6 | 0.1 |
| 26 | +8 | 6 of 6 | 0.15 | 8.3 | 6 | 0.1 |
| 24 | +8 | 6 of 6 | 0.39 | 21.3 | 6 | 0.1 |
| 22 | +8 | 6 of 6 | 0.32 | 15.2 | 6 | 0.1 |
| 20 | +8 | 6 of 6 | 0.68 | 20.0 | 0 | - |
| 24 | +0 | 6 of 6 | 0.62 | 30.4 | 0 | - |
| 24 | +16 | 6 of 6 | 0.27 | 13.7 | 6 | -0.2 |

<!-- end -->

<!-- table pairfaults -->

| Fault | DM32, dB-Hz | Matched | Phase judged | Shortfall | Gain found |
|---|---|---|---|---|---|
| none | 30 | 6 of 6 | 6 | -0.0 | 0.998 |
| stops at 300 kHz | 30 | 6 of 6 | 6 | 2.6 | 0.996 |
| stops at 100 kHz | 30 | 6 of 6 | 3 | 5.8 | - |
| stops at 50 kHz | 30 | 1 of 6 | 0 | - | - |
| gain +6 % | 30 | 6 of 6 | 4 | 0.0 | - |
| high-pass 0.1 Hz | 30 | 6 of 6 | 0 | - | - |
| high-pass 1 Hz | 30 | 2 of 6 | 0 | - | - |
| stops at 300 kHz | 26 | 6 of 6 | 6 | 2.4 | 0.996 |
| stops at 100 kHz | 26 | 6 of 6 | 2 | 4.7 | - |

<!-- end -->

Pairs that should be refused or are hard:

<!-- table refuse -->

| Pair | Fits in time | Phase judged |
|---|---|---|
| samples upside down | 6 of 6 | 6 |
| the SDR fades on its own, 0.7 Hz | 6 of 6 | 6 |
| clocks 60 ppm apart, carrier 850 Hz off | 6 of 6 | 0 |
| clocks 60 ppm apart, started 0.7 s later | 6 of 6 | 6 |
| a bare carrier | 0 of 6 | 0 |
| **two different messages**, same mode, same moment | 5 of 6 | 0 |

<!-- end -->

At 50 dB-Hz an intact radio seems to fall short by 6 dB: the SDR's own errors are then the larger ones. The laboratory draws no conclusion from pairs over 38 dB-Hz.

"Not judged" is an answer too: the laboratory then says inconclusive. Two different messages of one mode share their sync tones, so they can fit in time; the laboratory then says that nothing shows one transmission, and concludes nothing.

## 3. How long may a message take? (`x6_deadline.py`)

The clock starts when the user presses send and stops when the sender knows. Turn-round, decoding and the answer are inside. The best split of burst and answer was searched for each cell.

<!-- table deadline -->

**100 Hebrew characters**

| C/N0 in dB-Hz for 90 % | 20 s | 25 s | 27 s | 30 s |
|---|---|---|---|---|
| LRD-M 60 ms | does not fit | 21.8 | 21.2 | 20.3 |
| LRD-M 30 ms | 22.2 | 21.3 | 21.1 | 20.8 |
| LRD-M 20 ms | 22.8 | 22.0 | 21.9 | 21.5 |
| LRD-M 15 ms | 23.5 | 23.0 | 22.6 | 22.4 |
| LRD-L | 31.5 | 30.8 | 30.3 | 30.4 |

**Position**

| C/N0 in dB-Hz for 90 % | 20 s | 25 s | 27 s | 30 s |
|---|---|---|---|---|
| LRD-M 60 ms | 18.4 | 17.1 | 16.9 | 16.9 |
| LRD-M 30 ms | 19.3 | 19.6 | 19.3 | 19.8 |
| LRD-L | 28.0 | 28.1 | 28.3 | 28.2 |

<!-- end -->

* **For text with tones of 30 ms or less, 27 s cost 0.2 to 0.4 dB, 25 s 0.5 to 0.6 dB and 20 s 1.0 to 1.4 dB.** 60 ms tones lose their small lead as soon as the time is shorter than 30 s, and do not fit 20 s at all.
* **A first try with today's FP3.1 fits.** It ends after about 1 s: with a confirmation when the signal is strong (over 45 dB-Hz), otherwise 29 s are left for LRD-M, which costs 0.1 to 0.3 dB. So a strong link stays as quick as it is.
* The try tells nothing in between: from 21 to 45 dB-Hz every message then takes the full time, unless the sender learns the level from the answer.

## 4. The candidates side by side (`x7_compare.py`)

One channel, one radio model, the same 100 Hebrew characters (compressed to 448 bits), the same 30 s, 80 runs a level. Thresholds for 90 %, so ±0.3 dB.

<!-- table compare -->

|  | Mean airtime at the threshold, s | Burst found | Decoded, time and carrier given | **Sender knows** | Energy: C/N0 x airtime, dB |
|---|---|---|---|---|---|
| FP3.1, one try (phase 1) | 0.88 | 45.4 | 45.7 | 45.4 | 44.8 |
| FP3.1, repeats until 30 s (phase 1) | up to 30 s in all | 45.4 | 45.7 | 43.9 | - |
| S1 80/s, D = 300, as sketched | 6.0 | 28.8 | 26.2 | 29.1 | 36.9 |
| the same, 3 tries | 11.2 | - | - | 27.5 | 38.0 |
| S1 50/s, D = 300, as sketched | 9.6 | 25.7 | 24.1 | 26.0 | 35.8 |
| the same, 2 tries | 12.9 | - | - | 25.2 | 36.3 |
| S1's 80/s in S2's long frame | 26.4 | 22.2 | 22.0 | 23.0 | 37.3 |
| S1's 50/s in S2's long frame | 26.4 | 20.2 | 21.1 | 21.6 | 35.8 |
| **LRD-M 30 ms** | 26.3 | 20.1 | 20.5 | 20.6 | 34.8 |
| **LRD-M 60 ms** | 25.3 | 17.7 | 20.2 | 20.4 | 34.4 |
| **LRD-L** | 24.5 | 28.1 | 30.4 | 30.3 | 44.2 |

<!-- end -->

* **Finding, decoding and knowing are three thresholds.** Whole modes are limited by the weakest of the three.
* **S1's two modes and S2's are one family.** S1's 80/s in a 26 s frame comes within 2.4 dB of LRD-M, at 50/s within 1 dB. What earns the reach is the time on the air; the tone length matters little.
* S1 80/s as sketched is a middle mode: the sender knows after 8 s, at 29 dB-Hz, 16 dB better than FP3.1 as it is.
* S1's modes were rebuilt here from S1's documents. S1 has not checked this rebuild.

<!-- table fading -->

| Rayleigh fading, C/N0 for 90 % confirmed | 1 Hz | 10 Hz | 36 Hz (90 km/h, UHF) |
|---|---|---|---|
| S1 80/s, as sketched | 37.3 | 34.4 | 34.3 |
| the same, 3 tries | 30.5 | 30.5 | 32.0 |
| S1 50/s, as sketched | 33.2 | 31.2 | 31.8 |
| the same, 2 tries | 29.3 | 28.9 | 30.1 |
| S1's 80/s in S2's long frame | 30.2 | 26.2 | 25.6 |
| S1's 50/s in S2's long frame | 26.3 | 23.6 | 26.0 |
| LRD-M 30 ms | 25.0 | 23.3 | not reached (best 86%) |
| LRD-M 60 ms | 24.9 | 26.0 | not reached (best 7%) |
| LRD-L | 32.8 | 31.9 | 31.7 |

<!-- end -->

* **In a fast car on UHF LRD-M's tones of 30 and 60 ms fail at any level;** the Doppler spreads each tone over its neighbours (phase 1 had found that). S1's modulation holds in S2's long frame, at every level tried. Its tones are shorter (20 or 12.5 ms) and stand 200 Hz apart instead of 67. Phase 1's 15 ms tones, 67 Hz apart, still failed on strong signals, so the wide spacing seems to be what helps; the two were not tested apart. Standing still the spacing costs nothing (21.6 against 21.5 dB-Hz with 20 ms tones), the shorter tone 1 dB:

<!-- table fast -->

| Confirmed at 36 Hz Doppler; C/N0 in dB-Hz: | 28 | 32 | 36 | 45 | 55 | 70 |
|---|---|---|---|---|---|---|
| S1's 80/s in S2's long frame | 99% | 100% | 100% | 100% | 100% | 100% |
| S1's 50/s in S2's long frame | 100% | 100% | 100% | 100% | 100% | 100% |
| LRD-M 30 ms | 31% | 57% | 65% | 78% | 69% | 53% |
| LRD-M 60 ms | 0% | 3% | 4% | 1% | 5% | 0% |
| LRD-L | 0% | 97% | 100% | 100% | 100% | 100% |

<!-- end -->

### Two wishes of the firmware side (`x11_options.py`)

The FP3.1 integration points out that the DM32 reads no new press of PTT while it transmits, so a burst of 26 s blocks the operator. A carrier that pauses for 90 ms now and then would let the radio look at the key. And the firmware already has a K = 7 decoder. What both cost, text, 30 s, 48 runs a level (±0.4 dB):

<!-- table options -->

| Code | Pauses | 30 ms | 60 ms |
|---|---|---|---|
| K = 9, rate 1/3 | none | 20.8 (+0.0) | 20.6 (+0.0) |
| K = 7, rate 1/2 (in the firmware) | none | 21.3 (+0.4) | 20.5 (-0.1) |
| K = 7, rate 1/3 | none | 21.0 (+0.2) | 20.6 (+0.1) |
| K = 9, rate 1/3 | 90 ms every 5 s | 20.9 (+0.1) | 20.9 (+0.3) |
| K = 9, rate 1/3 | 90 ms every 2.5 s | 21.0 (+0.2) | 20.9 (+0.4) |
| K = 9, rate 1/3 | 90 ms every 2.5 s, carrier back up to 5 Hz elsewhere | 21.0 (+0.2) | 21.0 (+0.4) |
| K = 7, rate 1/2 (in the firmware) | 90 ms every 2.5 s, carrier back up to 5 Hz elsewhere | 21.5 (+0.6) | 21.2 (+0.7) |

<!-- end -->

**Neither is expensive: half a dB for the firmware's own code, a quarter to half a dB for a pause every 2.5 s.** The differences are hardly larger than the uncertainty. The receiver is not told of the pauses; it just hears nothing there. That a pause of 90 ms is long enough for the key, and what the carrier does when it comes back, are open questions about the radio.

## 5. Strong signals (`x8_strong.py`)

30 runs each. A slow mode must not fail where the signal is good, or changes:

<!-- table strong -->

| Mode | 30 to 100 dB-Hz: worst level | Level jumps inside the burst: worst profile | A 40 dB stronger signal just before: worst case | Wrong texts accepted |
|---|---|---|---|---|
| LRD-M 30 ms, 27 s | 100% | 100% | 100% | 0 |
| LRD-M 60 ms, 27 s | 100% | 83% (gone for 1 s, twice) | 100% | 0 |
| LRD-M 30 ms, 30 s | 100% | 100% | 100% | 0 |
| LRD-M 60 ms, 30 s | 100% | 87% (gone for 1 s, twice) | 100% | 0 |
| LRD-M 60 ms position, 30 s | 100% | 100% | 100% | 0 |
| LRD-M 20 ms, 20 s | 100% | 97% (gone for 1 s, twice) | 100% | 0 |
| LRD-L, 30 s | 100% | 100% | 100% | 0 |
| LRD-L, 27 s | 100% | 100% | 100% | 0 |

<!-- end -->

Weak spot: 60 ms tones when the signal vanishes twice for a second inside the burst. FP3.1 itself is not changed by any of this; its strong-signal behaviour in the radio is as tested by the project. What a real front end does over 100 dB-Hz is not modelled.

## Recommendation, revised

1. **For one waveform that serves everywhere: S1's 50/s modulation in S2's long frame.** 27 to 30 s in all, after one quick FP3.1 try. It is 1 dB behind the best standing still, works at 90 km/h where the others of its kind fail, and brings S1 and S2 together. Its receiver exists only in Python so far; the C one of [MEMORY](MEMORY.md) takes tones that are whole at 2667 samples/s, so 18 or 24 ms, not 20.
2. **LRD-M with 30 ms tones** when only standing and walking count: the most reach that surely fits the memory.
3. **LRD-L** if the carrier test says the phase does not survive. It needs none of the others' assumptions, and also works at 90 km/h.
4. 60 ms tones only for positions, and only after the gain and the low end were measured.

The carrier test (A7) decides between 1 or 2 and 3. Nothing in this page does.
