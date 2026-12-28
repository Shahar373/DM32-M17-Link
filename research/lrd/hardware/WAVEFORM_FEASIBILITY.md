<!-- SPDX-License-Identifier: MIT -->
# Waveform feasibility

Classes, as asked: SUPPORTED_BY_EVIDENCE (S), PLAUSIBLE_REQUIRES_BENCH_TEST (P), REQUIRES_MAJOR_REDESIGN (R), INCOMPATIBLE_WITH_CURRENT_SIGNAL_PATH (I), UNKNOWN (U). Sensitivities are SYNTHETIC.

## The result that matters

C/N0 in dB-Hz for 5 % raw bit errors, 4-FSK. M17 needs about 45 for half its frames in the same model. (`results/threshold.json`)

| Symbols/s | A. average the discriminator | B. rebuild the phase, then tone filters | C. ideal: real IQ | Textbook, orthogonal tones |
|---|---|---|---|---|
| 1200 (3.75 kHz filter) | 43.3 | 39.8 | 38.0 | 38.2 |
| 600 | 39.8 | 35.5 | 34.9 | 35.2 |
| 300 | 40.2 | 32.6 | 32.1 | 32.2 |
| 150 | 40.8 | 29.8 | 29.1 | 29.1 |
| 75 | 39.1 | 26.7 | 26.2 | 26.1 |
| 50 | 38.7 | 24.7 | 24.2 | 24.4 |
| 25 | 38.0 | 21.7 | 21.1 | 21.4 |
| 12.5 | 36.9 | 19.0 | 18.5 | 18.4 |

Channel filter 1.7 kHz, D = 1.5 x rate but at least 300 Hz, best-calibrated gain.

* **Column A is what slowing down the present kind of receiver gives: nearly nothing.** Below the FM threshold the noise is clicks, and averaging clicks does not help. This is the FM threshold trap.
* **Column B needs no new hardware.** S2's separate simulator agrees: about 1 dB lost against IQ for 15 to 60 ms symbols. Adding up the frequency samples gives back the phase; a click is one whole turn and vanishes. What is left is a hard-limited copy of the IQ, and the loss against real IQ is about 0.5 to 1 dB.
  This is genuine pre-detection narrowing done by arithmetic. It halves the needed power for each halving of rate, as it should.
* A very wide 2-FSK improves column A (50/s, D = 1 kHz: 30.8). It is the fallback if B fails on the bench, 6 dB worse than B.

**The whole chain at once** (chip pulse, unknown time and carrier up to ±900 Hz, clock 10 ppm off, gain 2 % off, uncorrected low-end rise, 16-bit detector; `results/link.json`):

| | 5 % bit errors | 1 % | sync found 9 of 10 |
|---|---|---|---|
| 80/s, 1.7 kHz filter | 28.8 | 31.0 | 27.4 |
| 50/s, 1.7 kHz filter | 25.3 | 27.4 | 26.4 |
| 80/s, 3.75 kHz filter | 29.4 | 33.2 | 31.2 |
| 50/s, 3.75 kHz filter | 26.4 | 28.3 | 29.5 |

Each point is 50 messages, so about ±1 dB. Against M17's 45 dB-Hz that is **about 16 dB at 80/s and 19 dB at 50/s**, before coding gain, and it compares raw bit errors with whole frames, so it is no gain for messages (LRD-S3, F-09; LRD-S2's phase 2 has those), in steady noise, with no fading, no receiver interference and an unproven low end.
None of it has been measured on a DM-32UV.

### What breaks it

| Fault | Effect (`results/impairments.json`) |
|---|---|
| High-pass or slow AFC, 0.1 Hz | 50/s loses 1.4 dB, 25/s fails |
| 0.3 Hz | 75/s loses 1.5 dB, 50/s loses 5 |
| 1 Hz | 150/s loses 1 dB, 75/s and slower fail |
| 6 Hz | 300/s loses 3 dB, slower fail |
| **A 1 Hz high-pass, undone with its corner known to 10 %** (S2's model: 5 Hz too) | **no loss at 50/s and faster** |
| Gain wrong by 5 % | under 1 dB down to 50/s here; S2's model says about 2 dB for a 30 ms symbol. Calibrate to 2 % |
| 60 Hz rms of noise after the discriminator | none down to 50/s |
| Channel filter 3.75 instead of 1.7 kHz | about 1 dB |

A linear, stable high-pass can be measured and undone. An AFC loop is neither, so it must be switched off.

## By family

| Family | Send | Receive | Class |
|---|---|---|---|
| 1. The 4-FSK we have, 4800/s | yes | yes | S |
| 2. **Slower 4-FSK, by repetition** | 2400/s used on air; slower is more of the same | 2400 to 800: today's modem takes it, without gain. Below: new receiver | 2400: S. **2400 down to 25: P**. 12.5: U |
| 3. **2-FSK** (only ±3 used) | same | same; under 1 dB better at equal symbol rate, 2 to 3 dB worse at equal bit rate | same as 2 |
| 4. CPFSK | the slow modes *are* CPFSK: phase never jumps. A chosen index: any, in steps of 25 Hz | multi-symbol detection may add about 1 dB | P |
| 5. MSK (index 0.5) | D = rate/4: at least 100 Hz, so 400/s and faster only | needs coherent detection to pay; without it worse than wide 2-FSK | 400 to 4800: P. Slower: I |
| 6. GMSK | the pulse is fixed. At slow rates the repeated pulse is square, so it is MSK, not GMSK | | I |
| 7. Audio tones over FM (AFSK) | FM path sent 1200/2200 Hz upstream | behind the threshold: needs about as much signal as voice (ESTIMATED) | S for contact, I for range |
| 8. M-ary FSK, more than 4 tones | needs level dithering, or the FM path under 300 Hz | the detector takes any number | P for 8 tones, else U |
| 9. Narrow multi-tone FSK in the style of FT8 or JS8 | same | same; needs frequency held to about 1/4 of the tone spacing | R |
| 10. Chirp | FM path or dithered steps | the rebuilt phase would do | R; no gain over FSK in noise, some against fading |
| 11. Correlation signaling (a few long codewords) | yes, as patterns of the 4 tones | yes: this is what the sync detector does | P; good for ACK and status |
| 12. Ultra-low rate, minutes long | yes by repetition | the low end, oscillator drift and phase noise decide | U; breaks the 30 s rule |

## By rate, for slow 4-FSK and 2-FSK

Tone spacing 2D/3 (4-FSK) or 2D (2-FSK) must be at least the symbol rate.

| Symbols/s | Repeats N | Symbol | Least D 4-FSK / 2-FSK | Suggested D, index of 4-FSK | Samples a symbol | Frequency drift allowed in a message | Class | 4-FSK bits/s raw |
|---|---|---|---|---|---|---|---|---|
| 4800 | 1 | 0.21 ms | today: 2400 | 0.33 | 1.7 | existing sync | S | 9600 |
| 2400 | 2 | 0.42 ms | 1800 / 1200 | 2400, 0.67 | 3.3 | | S to send; P for data | 4800 |
| 1200 | 4 | 0.83 ms | 1800 / 600 | 1800, 1 | 6.7 | ±300 Hz | P | 2400 |
| 600 | 8 | 1.7 ms | 900 / 300 | 900, 1 | 13.3 | ±150 Hz | P | 1200 |
| 300 | 16 | 3.3 ms | 450 / 150 | 450, 1 | 26.7 | ±75 Hz | P | 600 |
| 150 | 32 | 6.7 ms | 225 / 100 | 300, 1.3 | 53.3 | ±37 Hz | P | 300 |
| **80** | 60 | 12.5 ms | 120 / 100 | 300, 2.5 | 100 | ±20 Hz | P | 160 |
| 75 | 64 | 13.3 ms | 113 / 100 | 300, 2.7 | 106.7 | ±19 Hz | P | 150 |
| **50** | 96 | 20 ms | 100 / 100 | 300, 4 | 160 | ±12 Hz | P | 100 |
| 25 | 192 | 40 ms | 100 / 100 | 300, 8 | 320 | ±6 Hz | P, needs the low end proven under 0.1 Hz | 50 |
| 12.5 | 384 | 80 ms | 100 / 100 | 300, 16 | 640 | ±3 Hz | U | 25 |

* **Prefer rates that divide 4800 and 8000: 160, 100, 80, 50.** Whole samples a symbol make the receiver simple. 150 and 75 work too.
* Clock drift is no constraint: 10 ppm over a 25 s message is 0.25 ms, 1.3 % of a 50/s symbol.
* Drift bounds are a quarter of the symbol rate, without tracking. A radio held 2 Hz over 5 minutes upstream; warm-up in a 20 s high-power transmission is unmeasured.
* D = 300 Hz suffered least from an uncorrected low end in the model: 100 Hz and 1 kHz were both worse at 50/s. 0.7 kHz occupied leaves ±1.3 kHz of a 1.7 kHz filter for tuning error.
* **Fading** was not simulated here (S2's part). Doppler spread at 450 MHz is about 2 Hz walking and 45 Hz at 110 km/h, so 50/s in a car is at its limit and 80 to 160/s is safer; at 150 MHz a third of that.

## Does 100 characters fit in 30 s?

S2's compression puts 100 Hebrew characters at about 420 bits on average (its early figures, a 5 KB table). With 60 bits of header and checksum, code rate 1/2, 16 sync symbols, 0.5 s of key-up at each end and a 48-bit confirmation in the same mode:

| 4-FSK | One way | With confirmation | Room for one full repeat in 30 s |
|---|---|---|---|
| 160/s | 3.6 s | 4.5 s | yes |
| 80/s | 6.7 s | 8.0 s | yes |
| 50/s | 10.4 s | 12.2 s | yes |
| 25/s | 20.3 s | 23.4 s | **no** |
| 12.5/s | 40 s | 46 s | does not fit once |

ESTIMATED. Without compression (UTF-8, 1,440 bits) it takes 19 s one way at 80/s. A position or a status under 100 bits fits at any rate.

## Complexity, memory, coexistence, risk

| | 4-FSK 160 to 50/s | wide 2-FSK, averaged |
|---|---|---|
| Processor, searching | 3 to 11 % ESTIMATED | about 1 % ESTIMATED |
| RAM | 3.9 to 6.6 KB, measured prototype | under 1 KB ESTIMATED |
| M17 on the same receiver | same samples, same radio set-up at 3.75 kHz. The narrow filter (1.7 kHz) is far too narrow for M17, so search wide, or accept 1 dB, and narrow only once a slow signal is found | same |
| Old radios hearing it | silent: 0 false calls in 3 hours simulated | same |
| Main risk | low end and AFC; phase noise of the synthesizers | threshold; D over 1 kHz is wide |
| Must be proven on the bench | [BENCH_VALIDATION_PLAN.md](BENCH_VALIDATION_PLAN.md) steps 1 to 5 | steps 2, 3 |
