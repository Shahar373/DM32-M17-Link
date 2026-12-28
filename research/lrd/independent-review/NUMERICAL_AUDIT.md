# Numerical audit

SYNTHETIC. Levels are C/N0 in dB-Hz. **Result: no error was found in S1's or S2's level conventions, noise normalisation or energy accounting. No hidden 3 dB.**

## Conventions

| Item | S1 | S2 | Checked how |
|---|---|---|---|
| Noise of a complex sample | variance `N0·fs` | `units.py`, the same | own simulator with its own noise; both give the closed-form error rate |
| `C/N0` to SNR in 12.5 kHz | -41 dB | -40.97 dB | `10·log10(12500)` |
| `C/N0` to dBm at NF 6 dB | +168 | +168 | -174 + 6 = -168 dBm/Hz; -143 dBm is 25 dB-Hz. Correct |
| Es/N0, Eb/N0 | `C·T/N0`; per information bit, check bits and known tones charged to the burst | same | recomputed from the burst plans below |
| Finite-length bound | - | Polyanskiy, Poor, Verdú converse | own implementation agrees; goes to -1.59 dB for long messages (tested) |
| Two-sided or one-sided noise | complex baseband throughout | same | no factor of 2 mixed |

Energy accounting of the 60 ms text burst: 350 data tones of 60 ms = 21 s of 25.32 s. At 20.3 dB-Hz: Es/N0 = 8.1 dB, 448 bits (424 of message, 24 of check), Eb/N0 over the data 7.0 dB, over
the whole burst 7.8 dB (without the check bits: 8.1 dB). S2's code needs 5.9 dB on ideal IQ; with the 1.2 dB of the DM32 path that is 7.1. Consistent, and not below any bound.

## Independent bounds against the reported sensitivity

Own code (`scripts/bounds.py`, `scripts/exp_information.py`): the information that S2's own burst layouts can carry, 10 % loss, time and frequency given for nothing. A blind receiver must lie above.

| Burst | Coherent bound, any modulation | IQ, non-coherent 4-FSK | **DM32 path, sound detector** | S2 reports (90 %) | Distance |
|---|---|---|---|---|---|
| Text, 60 ms | 11 to 13 | 18.45 | **19.7** | 20.3 | 0.6 dB |
| Text, 30 ms | | 18.1 | **19.4** | 20.8 | 1.4 dB |
| Position, 60 ms | | 13.8 | **15.0** | 16.9 | 1.9 dB |
| Position, 30 ms | | 14.1 | **15.5** | 19.8 | 4.3 dB |

* The order is right in all four. Nothing is impossible.
* 0.6 dB for the 60 ms text is tight. It is credible because the bound uses the normal approximation at 10 % loss and a tail-biting code at this length loses about that; three separate runs (S2's, and ours at
  20.0, 20.5 and 20.5 with other seeds) agree. It leaves nothing to gain by a better decoder.
* The 30 ms position burst is limited by finding it and by its answer, not by the code. There is room for improvement.

## Reproduction with fresh seeds

| | Level | Published | Ours [95 %] | Runs |
|---|---|---|---|---|
| Text, LRD-M 60 ms, whole confirmed exchange | 20.0 | 75.0 % | 83 % [75, 89] | 100 |
| | 20.5 | 92.0 % | 92 % [85, 96]; 94 % [86, 97] | 100; 80 |
| Text, LRD-M 30 ms | 20.5 | - (between 35.5 % at 20 and 94.5 % at 21) | 72 % [63, 80] | 100 |
| | 21.0 | 94.5 % | 91 % [84, 95]; 93 % [85, 97] | 100; 80 |
| Position, LRD-M 60 ms | 17.0 | 90.5 % | 88 % [80, 93] | 100 |
| Text, LRD-L | 30.0 | between 29.7 (50 %) and 30.3 (90 %) | 73 % [57, 84] | 40 |
| | 31.0 | 100 % | 100 % [91, 100] | 40 |

These runs use S2's code, so they test luck and seed choice, not the code. The bounds above and the next table do not use it.

**FP3.1 reference, own code from end to end** (own pulse, channel, discriminator, K = 7 decoder checked against the union bound, own repeat protocol): `scripts/exp_fp31.py`.

| 90 % confirmed | Ours | S2 |
|---|---|---|
| Text, 178 bytes, three tries | **45.4** | 45.4 |
| Text, repeating for 30 s | 43.8 | 43.9 |
| Text compressed, repeating for 30 s | 43.6 | 43.7 |
| Position, three tries / 30 s of repeats | 45.0 / 43.6 | 45.0 / 43.5 |

## The discriminator claim

The claim that carries everything: 8 kHz samples of a discriminator, added up to a phase, behave like limited IQ about 1 dB behind true IQ, 20 dB below the FM threshold.
**Confirmed independently, for a detector that takes the phase step modulo one turn.** Own simulator, 60 ms at 22 dB-Hz and 30 ms at 25 dB-Hz: 1.1 to 1.2 dB behind IQ, the same at 24 and at 384 kHz.

Why it is true: the sum of the steps differs from the phase of the limited signal only by whole turns, and `exp(j·phase)` does not see whole turns. The 1.1 to 1.2 dB are the limiter (about 1.0 dB at low
SNR, `π/4`) and noise folded at 8 kHz. Averaging frequency instead loses 2 dB per dB of level, which is the usual "FM threshold" argument; it does not apply to the rebuilt phase.

**A sweep of the internal rate proves nothing about the radio.** Both authors show that 24 to 768 kHz give the same result. That is an identity of the arctangent model, not evidence. See
[PHYSICAL_MODEL_AUDIT.md](PHYSICAL_MODEL_AUDIT.md).

## Checked and found harmless

* S1's 80 tones/s with D = 300 Hz has tones 2.5/T apart, not a multiple of 1/T. Suspected as a loss; costs 0.1 to 0.2 dB at most (`scripts/exp_s1_spacing.py`).
* An apparent 0.27 dB error of our own IQ reference was a shared noise draw: 114 errors against 115 predicted and 59 against 57 with more tones.
* S2's stand-in for FP3.1 uses ideal timing, which flatters FP3.1, not LRD.
* Noise is drawn separately for each try and each direction in S2's exchange. Not reused.

## Expectations that were wrong

Normal FP3.1 was expected at 48 to 51 dB-Hz; it reaches 45.4 with three tries because its data frames carry a rate 1/2 code. The gain was expected at up to 25 to 30 dB; the figure against FP3.1 *as it is* is 25.
