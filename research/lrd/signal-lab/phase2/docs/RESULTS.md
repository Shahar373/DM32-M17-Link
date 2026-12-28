<!-- SPDX-License-Identifier: MIT -->
# Results of phase 2

**All of this is simulation.** No table here is a measurement of a radio. Levels are C/N0 in dB-Hz; in 12.5 kHz the signal-to-noise ratio is 41 dB less. Tables are filled from `results/*.csv` by `experiments/tables.py`; the tests compare them.

## 1. What does the discriminator cost? (`x1_phase.py`)

Four receivers hear the same signal and noise, 10 % of the tones wrong. A radio that has only the assumed ±3.75 kHz filter, 8 kHz samples and no fault:

<!-- table receivers -->
<!-- end -->

**If the radio is as assumed, rebuilding the phase costs about 1 dB against IQ.** Averaging frequency samples, as an ordinary receiver does, does not work at these levels at all. The rebuilt phase does not get worse from 15 to 120 ms, so long tones really add up.

### The internal rate matters where the detector stops

Clicks are steps of one turn within microseconds. A simulation that is too slow never makes them fast enough, and a detector that stops then looks harmless. Total loss against IQ, dB:

<!-- table converge -->
<!-- end -->

24 kHz is enough without a stop. With one it takes 1.5 to 6 MHz until the figure settles. **Phase 1 used 768 kHz and was too kind at ±300 kHz** (1.1 dB); see [HARDWARE_UNCERTAINTY](HARDWARE_UNCERTAINTY.md).

### Whole messages through a detector that stops

<!-- table stop -->
<!-- end -->

### Other faults

Total loss against IQ in dB, nobody undoing the fault:

<!-- table impair -->
<!-- end -->

A gain error and a first-order high-pass can be undone once measured; clipped samples cannot. LRD-L does not care about any of these (phase 1, `stress_fallback.csv`), except clocks 30 ppm apart and the ±1.7 kHz filter.

## 2. What can a recording show? (`x2` to `x5`)

**Noise alone does not show whether clicks survive.** Chance to tell an intact radio from one that stops, 50 % is guessing:

<!-- table noise -->
<!-- end -->

**Noise does show a dip at zero frequency:**

<!-- table corner -->
<!-- end -->

**A weak steady carrier of 5 s does show whether clicks survive.** Shortfall of the growth from 15 to 120 ms, 12 runs each:

<!-- table carrier -->
<!-- end -->

**Pairs with an SDR on another antenna**, own oscillators, clocks, start and gain, 32 s:

<!-- table pairs -->
<!-- end -->

<!-- table pairfaults -->
<!-- end -->

Pairs that should be refused or are hard:

<!-- table refuse -->
<!-- end -->

At 50 dB-Hz an intact radio seems to fall short by 6 dB: the SDR's own errors are then the larger ones. The laboratory draws no conclusion from pairs over 38 dB-Hz.

"Not judged" is an answer too: the laboratory then says inconclusive. Two different messages of one mode share their sync tones, so they can fit in time; the laboratory then says that nothing shows one transmission, and concludes nothing.

## 3. How long may a message take? (`x6_deadline.py`)

The clock starts when the user presses send and stops when the sender knows. Turn-round, decoding and the answer are inside. The best split of burst and answer was searched for each cell.

<!-- table deadline -->
<!-- end -->

* **For text with tones of 30 ms or less, 27 s cost 0.2 to 0.4 dB, 25 s 0.5 to 0.6 dB and 20 s 1.0 to 1.4 dB.** 60 ms tones lose their small lead as soon as the time is shorter than 30 s, and do not fit 20 s at all.
* **A first try with today's FP3.1 fits.** It ends after about 1 s: with a confirmation when the signal is strong (over 45 dB-Hz), otherwise 29 s are left for LRD-M, which costs 0.1 to 0.3 dB. So a strong link stays as quick as it is.
* The try tells nothing in between: from 21 to 45 dB-Hz every message then takes the full time, unless the sender learns the level from the answer.

## 4. The candidates side by side (`x7_compare.py`)

One channel, one radio model, the same 100 Hebrew characters (compressed to 448 bits), the same 30 s, 80 runs a level. Thresholds for 90 %, so ±0.3 dB.

<!-- table compare -->
<!-- end -->

* **Finding, decoding and knowing are three thresholds.** Whole modes are limited by the weakest of the three.
* **S1's two modes and S2's are one family.** S1's 80/s in a 26 s frame comes within 2.4 dB of LRD-M, at 50/s within 1 dB. What earns the reach is the time on the air; the tone length matters little.
* S1 80/s as sketched is a middle mode: the sender knows after 8 s, at 29 dB-Hz, 16 dB better than FP3.1 as it is.
* S1's modes were rebuilt here from S1's documents. S1 has not checked this rebuild.

<!-- table fading -->
<!-- end -->

* **In a fast car on UHF LRD-M's tones of 30 and 60 ms fail at any level;** the Doppler spreads each tone over its neighbours (phase 1 had found that). S1's 50/s, tones of 20 ms, in the long frame hold, for 1 dB standing still. That is the best single waveform seen so far:

<!-- table fast -->
<!-- end -->

### Two wishes of the firmware side (`x11_options.py`)

The FP3.1 integration points out that the DM32 reads no new press of PTT while it transmits, so a burst of 26 s blocks the operator. A carrier that pauses for 90 ms now and then would let the radio look at the key. And the firmware already has a K = 7 decoder. What both cost, text, 30 s, 48 runs a level (±0.4 dB):

<!-- table options -->
<!-- end -->

The receiver is not told of the pauses; it just hears nothing there. That a pause of 90 ms is long enough for the key, and what the carrier does when it comes back, are open questions about the radio.

## 5. Strong signals (`x8_strong.py`)

30 runs each. A slow mode must not fail where the signal is good, or changes:

<!-- table strong -->
<!-- end -->

Weak spot: 60 ms tones when the signal vanishes twice for a second inside the burst. FP3.1 itself is not changed by any of this; its strong-signal behaviour in the radio is as tested by the project. What a real front end does over 100 dB-Hz is not modelled.

## Recommendation, revised

1. **LRD-M with 30 ms tones, 27 s in all, after one quick FP3.1 try.** It fits the memory ([MEMORY](MEMORY.md)), is 0.5 dB from the best, and is the sounder one against every fault above.
2. **S1's 80/s first on the bench** if the carrier test comes out unclear: the same receiver, shorter tones, less to lose.
3. **LRD-L** if the test says the phase does not survive. It needs none of LRD-M's assumptions.
4. 60 ms tones only for positions, and only after the gain and the low end were measured.

The carrier test (A7) decides between 1 and 3. Nothing in this page does.
