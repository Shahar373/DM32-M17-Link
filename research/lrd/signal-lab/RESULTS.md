# Results

**All of this is simulation. Nothing was measured on a radio.** The labels say how much of the radio is in it:

| Label | Meaning |
|---|---|
| BOUND | theory, no receiver can do better |
| ESTIMATE | calculated, not simulated |
| IDEAL | simulated with something given to the receiver, or for an ideal IQ receiver |
| HW-SIM | "hardware-constrained simulation": the DM32's sample path as the S1 contract describes it, receiver told nothing, whole exchange with answer and 30 s limit |

Levels are C/N0 in dB-Hz at the receiver's input. SNR in 12.5 kHz = C/N0 - 41 dB. For a receiver with a 6 dB noise figure, C/N0 = received dBm + 168.

## The answer

100 Hebrew characters, confirmed within 30 s, steady signal, HW-SIM:

| | 50 % | **90 %** [95 % interval] | 95 % | 99 % | Better than FP3.1 as it is | at equal time (30 s) | at equal energy |
|---|---|---|---|---|---|---|---|
| FP3.1, three tries | 44.7 | **45.4** | 45.6 | 46.1 | | | |
| FP3.1, repeating for 30 s | 43.5 | **43.9** | 43.9 | 44.0 | 1.5 | | |
| **LRD-M, 30 ms** | 20.2 | **20.8** [20.7, 20.9] | 21.0 | 21.5 | **24.6** | **23.1** | 22.4 |
| **LRD-M, 60 ms** | 19.8 | **20.3** [20.3, 20.4] | 20.5 | 21.0 | **25.1** | **23.5** | 22.9 |
| **LRD-L** | 29.7 | **30.3** [30.1, 30.4] | 30.4 | 30.8 | **15.1** | **13.6** | 13.0 |
| LRD-M 60 ms, IQ receiver at both ends (IDEAL) | 18.8 | **19.2** [19.1, 19.4] | 19.4 | 19.7 | **26.2** | **24.6** | 24.0 |

A position:

| | 50 % | **90 %** | 95 % | 99 % | Better than FP3.1 as it is | at equal time | at equal energy |
|---|---|---|---|---|---|---|---|
| FP3.1, three tries | 44.2 | **45.0** | 45.3 | 45.7 | | | |
| FP3.1, repeating for 30 s | 43.2 | **43.5** | 43.8 | 44.0 | 1.4 | | |
| **LRD-M, 30 ms** | 18.7 | **19.8** [19.6, 19.9] | 20.2 | - | **25.2** | **23.8** | 23.2 |
| **LRD-M, 60 ms** | 16.0 | **16.9** [16.8, 17.0] | 17.2 | 17.8 | **28.1** | **26.7** | 26.1 |
| **LRD-L** | 27.2 | **28.1** [27.9, 28.4] | 28.5 | 29.2 | **16.8** | **15.4** | 14.8 |
| LRD-M 60 ms, IQ receiver at both ends (IDEAL) | 14.8 | **15.4** [15.1, 15.6] | 15.6 | 16.0 | **29.6** | **28.1** | 27.6 |

"Equal energy" lets FP3.1 transmit for as long as LRD-M does (25.3 s) and takes the deadline away; it then reaches 43.2 (text) and 43.0 (position).

![100 characters](plots/sensitivity_text.png)
![position](plots/sensitivity_position.png)

**The condition.** LRD-M needs two things nobody has measured: samples that are sound down to 0 Hz (or behind a *known* high-pass; an AFC loop is not one), and a discriminator that
does not saturate on noise clicks (next section). If either fails, LRD-M gives nothing and LRD-L is what remains. LRD-S1's own simulator, written separately, agrees that the
re-modulated samples are within 0.5 to 1 dB of IQ (contract 1.0).

## The discriminator must not saturate

A noise click is a full turn of the phase in microseconds: its peak frequency lies far above the channel. A discriminator that takes phase differences modulo one turn keeps the
turn at any sample rate. One that stops at some frequency loses part of it, and the phase wanders off. 22 dB-Hz, 60 ms tones (`results/click_limit.csv`, IDEAL):

| Discriminator | Loss against IQ |
|---|---|
| 24, 192 or 768 kHz, never saturates | 1.0 dB |
| 768 kHz, stops at ±300 kHz / ±100 / ±50 / ±20 kHz | 1.1 / 5.8 / 8.7 / 14 dB |
| 192 kHz, stops at ±50 kHz | 5.7 dB |

In whole bursts 3 dB above the limit, a stop at ±50 kHz loses 5 % with 30 ms tones and all with 60 ms; ±20 kHz loses all. LRD-L decodes every burst even at ±3 kHz.
A limit *after* the 3 kHz audio filter is another matter: at today's audio level it is rare enough (0.02 % of samples) and is in the model.

## Where the gain comes from

Each row replaces the one above; the differences add up once.

| 100 characters, steady | 90 % confirmed at | Better than FP3.1 as it is | Label |
|---|---|---|---|
| FP3.1 as it is, three tries | 45.4 | 0.0 | HW-SIM, fast model |
| + 30 s of repeats of missing frames | 43.9 | 1.5 | HW-SIM, fast model |
| (aside) 25 s on the air, deadline given up: equal energy | 43.2 | 2.2 | HW-SIM, fast model |
| + compression | 43.7 | 1.7 | HW-SIM, fast model |
| + all copies added perfectly, timing given (no such receiver) | 27.7 | 17.7 | BOUND |
| LRD-L: spread two-level FSK on the frequency samples | 30.3 | 15.1 | HW-SIM |
| LRD-M: narrow tones on the re-modulated samples, radio-sized receiver | 20.3 | 25.1 | HW-SIM |
| the same burst into an IQ receiver (both ends) | 19.2 | 26.1 | IDEAL |

![attribution](plots/attribution.png)

* **Time alone** gives little: below the discriminator's threshold (about 43 dB-Hz for today's symbols) every repeat fails alike.
* **Compression alone** gives today's link 0.2 dB on a steady signal, because it only removes frames. In a coded burst the same 1417 → 325 bits are worth 6.4 dB of energy: it is inside
  the LRD rows, not in addition to them.
* **Adding copies** would bring most of the gain in theory (outlined bar): but 27.7 is a bound with timing, carrier and copy boundaries given at levels where today's sync finds nothing.
* **Narrow tones on re-modulated samples** make the difference between LRD-L and LRD-M: about 10 dB. Behind the discriminator, linear averaging loses 2 dB per dB of level; exp(j·phase) does not.
* **IQ instead of the DM32's samples**: 1.1 to 1.5 dB more.

## Moving

100 characters, C/N0 averaged over the fading, 90 % confirmed. Doppler at 433 MHz: 1 Hz = 2.5 km/h, 10 Hz = 25 km/h, 36 Hz = 90 km/h.

| | Steady | 1 Hz | 10 Hz | 36 Hz |
|---|---|---|---|---|
| FP3.1, three tries | 45.4 | 52.2 | 53.1 | not run |
| FP3.1, repeating for 30 s | 43.9 | 43.8 | 46.1 | not run |
| LRD-M, 30 ms | 20.8 | 23.6 (48 runs) | 23.7 | **never**: 77 % at best |
| LRD-M, 60 ms | 20.3 | 24.9 | 25.6 (48 runs) | not run |
| **LRD-L** | 30.3 | 32.9 (48 runs) | 32.1 | **31.5** |
| Position: LRD-M 60 ms / 30 ms | 16.9 / 19.8 | 21.9 / - | - / 20.7 (48 runs) | - / 25.1 (48 runs) |
| Position: LRD-L | 28.1 | - | - | 28.5 |

![fading](plots/sensitivity_fading.png)

* Equal-time gains shrink in slow Rayleigh fading (19 dB at 1 Hz instead of 23.5) because an FP3.1 that repeats for 30 s waits for good moments.
* 30 ms tones are 1 to 2 dB better than 60 ms at 1 to 10 Hz, 0.5 dB worse standing still.
* **At 36 Hz LRD-M is no longer reliable at any level** (the Doppler spreads each tone over its neighbours); LRD-L is.
* Fades that last as long as the message (0.1 Hz) defeat every scheme that must finish in 30 s: LRD-M then needs 27.7 dB-Hz.

## Confirmation and time

| | At | Confirmed | Delivered, not confirmed | Median | P95 | P99 | Never confirmed | Sender on the air per confirmed message | Energy at 5 W |
|---|---|---|---|---|---|---|---|---|---|
| Text, LRD-M 30 ms | 21 | 94.5% | 0.0% | 29.9 s | 29.9 s | 29.9 s | 5.5% | 27.9 s | 139 J |
|  | 22 | 100.0% | 0.0% | 29.9 s | 29.9 s | 29.9 s | 0.0% | 26.3 s | 132 J |
| Text, LRD-M 60 ms | 20.5 | 92.0% | 0.0% | 29.8 s | 29.8 s | 29.8 s | 8.0% | 27.5 s | 138 J |
|  | 21 | 99.0% | 0.0% | 29.8 s | 29.8 s | 29.8 s | 1.0% | 25.6 s | 128 J |
| Text, LRD-L | 31 | 100.0% | 0.0% | 27.7 s | 27.7 s | 27.7 s | 0.0% | 24.5 s | 123 J |
| Position, LRD-M 30 ms | 20 | 93.0% | 0.0% | 29.9 s | 29.9 s | 29.9 s | 7.0% | 27.3 s | 136 J |
| Position, LRD-M 60 ms | 17 | 90.5% | 1.5% | 29.8 s | 29.8 s | 29.8 s | 9.5% | 26.9 s | 135 J |
|  | 18 | 98.0% | 0.0% | 29.8 s | 29.8 s | 29.8 s | 2.0% | 24.9 s | 124 J |
| Position, LRD-L | 29 | 99.0% | 0.0% | 29.8 s | 29.8 s | 29.8 s | 1.0% | 26.9 s | 134 J |

* The time is fixed by design: the message arrives after about 25.5 s and is confirmed after 29.8 s, or it is not confirmed at all. The medians above count confirmed messages; the last column is
  the share that never was. Including those, the P95 is infinite wherever fewer than 95 % are confirmed.
* Two short tries confirm in 14.8 s when the first one succeeds, at the price of 0.8 to 1.2 dB.
* A way back 3 dB weaker costs 0.1 dB with 60 ms tones; with 30 ms tones it costs 1.6 dB, because their answer is shorter.
* In all 15,976 exchanges and every other run of the study: **0 wrong texts accepted, 0 false confirmations**.

## False events (HW-SIM, `results/false.csv`)

| On the air | LRD-M, DM32: openings per hour | LRD-M, IQ | LRD-L | Wrong texts accepted | False confirmations |
|---|---|---|---|---|---|
| noise, 1 h | 4 | 7 | 1 | 0 | 0 of 180 |
| FP3.1 4FSK, 0.4 h | 2.5 | 5 | 30 | 0 | 0 of 72 |
| FM voice-like, 0.4 h | 5 | 5 | 0 | 0 | 0 of 72 |
| drifting carrier, 0.4 h | 5 | 5 | 0 | 0 | 0 of 72 |
| other people's LRD, 0.4 h | 202.5 | 205 | 5 | 0 | 0 of 72 |

An opening is harmless (it costs computing). A wrong text needs the 24-bit check to agree by chance: at most 6e-8 per decoding and known pair. No event in 2.6 hours per receiver says only
"fewer than about one an hour"; the small numbers come from the bound, not from the runs.

## What it survives, 3 dB above its limit

40 bursts each, 100 characters: "yes" is 97 % or more, which is known to about ±9 %. `results/stress_*.csv`.

| | 15 ms tones | 30 ms tones | 60 ms tones | LRD-L |
|---|---|---|---|---|
| Channel filter ±3 to ±5 kHz, scale 2 % wrong, offset 1 kHz, clock 20 ppm, drift 3 Hz/s | yes for clock, else not run | yes | yes | yes |
| Channel filter ±1.7 kHz | not run | yes | yes | **no** (7 %) at ±2 kHz deviation, see below |
| Scale 5 % wrong | yes | yes | **no** (0 to 15 %) | yes |
| **Unknown** high-pass at 0.1 / 0.3 / 1 Hz | yes / 93 % / **no** | yes / **no** / **no** | 55 to 62 % / **no** / **no** | yes, up to 5 Hz |
| **Known** high-pass, undone with its corner 10 % wrong, 0.3 / 1 / 5 Hz | yes / yes / yes | yes / yes / yes | yes / yes / **no** | not needed |
| AFC loop at 0.1 / 0.3 / 0.5 Hz | - / 85 % / - | yes / **no** / **no** | 65 % / **no** / **no** | yes |
| Drift 6 / 10 Hz/s | yes / - | 72 to 75 % / **no** | 12 to 17 % / **no** | yes / yes |
| Clock 30 ppm | - | yes | yes | **no** (5 %) |
| Audio level twice as high (samples clip at ±2.8 kHz) | - | **no** | **no** | yes |
| 45 ms of bare carrier before the burst | yes | yes | yes | - |

| On the air | 30 ms tones | 60 ms tones |
|---|---|---|
| FP3.1 on the next channel (12.5 kHz), 65 dB stronger | yes | yes |
| FP3.1 on the same channel, 10 / 15 dB stronger | yes / 5 % | yes / 38 % |
| A carrier 700 Hz away, 15 / 20 / 25 dB stronger | 95 / 80 / 17 % | 93 / 85 / 45 % |
| Ignition pulses, clicks of 5 ms | yes | yes |
| Noise 20 dB up for 2 s, once in 10 s on average | 75 % | 60 % |

The next-channel result has only the filter in it: blocking and oscillator noise of a real receiver are not modelled.

**How wide LRD-L should be** (`results/fallback_width.csv`, 32 bursts a point). The radio has a ±1.7 kHz filter for weak signals, and nobody knows when it acts:

| Deviation | ±3.75 kHz | ±3.0 kHz (RF set-up B) | ±1.7 kHz, radios trimmed to ±200 Hz |
|---|---|---|---|
| 2.0 kHz, validated above | 84 % at 30 dB-Hz | 100 % at 30 | **0 % at 32** |
| 1.4 kHz | 6 % at 30, 100 % at 32 | 88 % at 30 | 100 % at 30, 31 % at 28 |
| 1.0 kHz | 72 % at 32 | 6 % at 30, 100 % at 32 | **78 % at 28**, 100 % at 30 |

So: 2 kHz when the wide filter is certain, 1.4 kHz when it is not, and 1 kHz with the narrow filter switched on purpose gains about 2 dB, if the radios are trimmed.

## Text and position

| 100 characters, 150 held-out messages each | Hebrew | English | Mixed |
|---|---|---|---|
| UTF-8 | 1417 bits | 800 | 1188 |
| FP3.1's compact pages (5-bit) | 520 | 572 | 544 |
| Small model, order 1, 5.4 KB | 385 | 390 | 386 |
| **Chosen: order 2, trimmed, 31 KB** | **325** (P95 363) | **297** | **315** |
| Order 3, 270 KB, does not fit | 272 | 237 | 262 |
| Fit into the 448-bit burst | 98.7 % | 99.3 % | 100 % |

What does not fit goes in the 576-bit burst (21.2 dB-Hz, 0.4 dB more); all of these did. Emoji, niqqud, passwords and foreign scripts survive but cost up to 25 bits a character.
The sentences are everyday ones from Tatoeba, not radio traffic; the field messages written for this study did about as well (100 to 105 characters: 355 to 518 bits, the numbers-heavy mixed ones worst).

A position is 72 bits (latitude and longitude to 1.2 m, altitude, battery, age of the fix, urgent flag) plus 24 of check.

## Which modulation, which code

What 448 bits in 25.3 s would need on an **ideal IQ** receiver (`results/families.csv`):

| | dB-Hz | On a DM32 | |
|---|---|---|---|
| Any scheme, phase known | 11.3 | | BOUND |
| Coherent BPSK, polar | 13.8 | no: deviation too large | IDEAL |
| Chirps; 64 tones | 16.4 | only with dithered dibits | ESTIMATE; IDEAL |
| 16 / 8 tones | 16.8 / 17.4 | only with dithered dibits | IDEAL |
| **4 tones** | **18.3** | **yes, exactly its four frequencies** | IDEAL |
| 2 tones | 20.3 | yes | IDEAL |
| GMSK without phase | 23.3 | no | ESTIMATE |

| 10 % loss, Eb/N0 of one bit-metric channel | 448 bits, rate 1/2 | 96 bits, rate 1/3 | RAM |
|---|---|---|---|
| Polar, list 8, with CRC | **5.5** | 6.4 | 37 KB |
| K = 11 | 5.6 | 6.2 | 16 KB |
| LDPC, sum-product | 5.8 | 6.5 | large |
| **K = 9, tail-biting (chosen)** | 5.9 | **5.8** | 4 KB |
| K = 7 (today's class) | 6.2 | 6.1 | 1 KB |
| Repetition of K = 5 | | 6.8 | |
| BCH / Reed-Solomon, hard | 7.7 / 7.9 | 8.9 / 9.3 | |

## Rejected, and why

| Idea | Why |
|---|---|
| Slow today's 4FSK down and filter the frequency samples | each halving of the rate earns 1.5 dB, not 3; LRD-L is the best of this kind |
| Repeat today's frames, with or without voting | below the threshold every copy fails; sync is lost first |
| Several short tries with adding | 0.8 to 1.2 dB worse than one long burst; 1.7 KB more memory |
| Polar, LDPC, K = 11 | at most 0.4 dB better, or worse on positions; memory |
| BCH, Reed-Solomon, hard decisions | 2 to 3 dB worse |
| 8, 16 or more tones | need dithered dibits, outside the contract; a blind trial with 16 tones gained nothing |
| Chirps (LoRa-like) | no better than as many tones; needs hundreds of frequencies |
| Coherent PSK, GMSK | smallest deviation too large; phase over seconds unknown |
| FT8 or WSPR as they are | frame too small (six FT8 frames = 76 s) or longer than 30 s; their ideas are used |
| Tones inside today's FM audio | at least 1.7 dB lost, and the threshold stays |
| 15 ms tones as the first choice | 1 to 1.5 dB worse than 30 ms standing still. **Kept as the way out** if an unknown high-pass or AFC near 0.3 Hz turns up. At 36 Hz they reach 94 % at 28 dB-Hz with the large finder, but fall off again on stronger signals; LRD-L does not |
| 120 ms tones | 1.3 dB better for positions, but phase noise and warm-up drift at that scale are unmeasured, and a high-pass or a wrong scale hurts them more |
| A finder with stored spectra | 50 KB; the 8-bit running sums do as well in 7 KB |

## How far to trust it

* The simulation chain reproduces the earlier study byte for byte and FP3.1's published curve within 0.15 dB. The central claim (re-modulation costs about 1 dB) was found again by code
  written separately from a description ([experiments/independent](experiments/independent/README.md)).
* Final numbers come from 200 whole exchanges per level (100 in fading) with seeds nothing else used; `exchange_*` files are the screening before, 48 each. The screening agrees within
  0.5 dB for text. For **positions it was up to 1.4 dB better**, because it used the large finder; the numbers above are the radio-sized ones.
* FP3.1 is computed by a fast model of its frames. Checked against whole waveforms it is right, or too kind to FP3.1, in fading.
* The first version of the independent check found only 0.6 dB lost by a discriminator limit at ±20 kHz. It simulated at 48 kHz, where the fastest clicks do not exist; at 768 kHz the
  same limit costs 14 dB. The table above replaces it.
* Not in the model: phase noise near the carrier, blocking, heat, anything about antennas and terrain.
