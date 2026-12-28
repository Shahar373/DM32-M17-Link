# Evidence matrix

Classes: CONFIRMED (independently, own code), ASSUMPTIONS (supported under stated assumptions), PARTIAL, UNSUPPORTED, CONTRADICTED, HARDWARE (needs a measurement). A dash: not done.

| # | Claim | By | Class | Basis here |
|---|---|---|---|---|
| 1 | Units, noise and energy conventions are right | both | **CONFIRMED** | own simulator against closed forms; bounds |
| 2 | Summed frequency samples behave like limited IQ about 1 dB behind IQ, far below the FM threshold | both | **CONFIRMED** for an ideal phase-step detector | own simulator, 1.1 to 1.2 dB |
| 3 | The DM-32UV's receiver does this | both, as a condition | **HARDWARE** | no document names the detector |
| 4 | A saturating discriminator destroys it | S2 | **CONFIRMED** | ±100 kHz: 3.4 to 4.7 dB, S2 5.8 to 6 at 768 kHz |
| 5 | Saturation is *the* risk | S2 | **PARTIAL** | folding detectors too, F-02 |
| 6 | Result does not depend on the internal rate | both | **CONFIRMED** for the model, no evidence for the radio | F-18 |
| 7 | FP3.1 text 90 % confirmed at 45.4, 43.9 with 30 s of repeats | S2 | **CONFIRMED** | own link: 45.4, 43.8 |
| 8 | LRD-M text at 20.3 (60 ms) and 20.8 (30 ms) | S2 | **ASSUMPTIONS** | fresh seeds agree; above own bound; needs 3, exact tones, unlimited memory |
| 9 | LRD-M position at 16.9 and 19.8 | S2 | **ASSUMPTIONS** | 60 ms rerun; 30 ms only against the bound |
| 10 | LRD-L text at 30.3, position at 28.1 | S2 | **ASSUMPTIONS**, much weaker ones | text rerun: 73 % at 30, 100 % at 31; holds behind sine and loop detectors |
| 11 | Gain of 25 dB against FP3.1 as it is, 23 at equal time | S2 | **ASSUMPTIONS** | follows from 7 and 8 |
| 12 | Gain of 16 to 19 dB against M17 | S1 | **UNSUPPORTED** as a gain | unlike criteria, F-09 |
| 13 | Raw-error levels 28.8 and 25.3 dB-Hz | S1 | **CONFIRMED** within 1 dB | own simulator, ideal timing |
| 14 | A whole confirmed exchange in 30 s | S2 | **CONTRADICTED** from "send" by 0.1 to 0.5 s; repairable at no cost | F-06 |
| 15 | ±100 Hz tones are what the radio sends | S2 | **CONTRADICTED** by upstream's measurement | F-03 |
| 16 | RAM 8.7 of 9.0 KB | S2 | **UNSUPPORTED** for the simulated receiver; phase 2's receiver fits and costs 0.5 to 0.75 dB | F-04 |
| 17 | Flash 47 of 77 KB | S2 | supported by reading | not built |
| 18 | Processor load small | both | supported by reading | not measured |
| 19 | 100 characters fit | S2 | **PARTIAL** | F-05 |
| 20 | 100 Hebrew characters in 325 bits on average | S2 | **PARTIAL** | own ordinary messages 341 to 428 |
| 21 | Position 72 bits, 1.2 m | S2 | **CONFIRMED** | 5,042 places |
| 22 | No false text or confirmation | S2 | design bound sound; runs too few to say | own 2 h of noise: none |
| 23 | Finder opens about 4 times an hour on noise | S2 | reproduced, S2's code | 4.5 an hour [2.1, 8.5] |
| 24 | Blind reception without hidden help | S2 | **CONFIRMED** by reading; forward-only finder costs nothing | |
| 25 | Fading figures, LRD-L better in vehicles | S2 | not reproduced | - |
| 26 | Voice stays as it is | both | supported: separate mode, nothing changed yet | must be shown on an image |
| 27 | Noise records can validate the path | S1 plan, in part | **CONTRADICTED**: they can only reject | `exp_noise_test.py` |
| 28 | S1's phase 2 image cannot transmit | S1 phase 2 | supported by reading, tests pass; image not built here | annex |
