# Recommendations

## Decision

**Measure before building.** Record 60 seconds of raw receive samples on a cable ([HANDOFF.md](HANDOFF.md)). That decides between about 23 dB and about 14 dB of gain, and no simulation can.
LRD-S1 comes to the same conclusion on its own.

## Candidates, in order

| | Candidate | 100 characters, 90 % confirmed at | Better than FP3.1 as it is / equal time / equal energy | Position at | Class | Needs |
|---|---|---|---|---|---|---|
| 1 | **LRD-M, 30 ms tones**, one try | 20.8 dB-Hz; 23.7 in 10 Hz fading | 24.6 / 23.1 / 22.4 dB | 19.8 dB-Hz | H2 | no AFC, no unknown high-pass above 0.1 Hz, no saturating discriminator |
| 2 | **LRD-M, 60 ms tones**, one try | **20.3 dB-Hz**; 25.6 in 10 Hz fading | 25.1 / 23.5 / 22.9 dB | **16.9 dB-Hz** | H2 | the same, cleaner still; scale within 2 %, drift within 3 Hz/s |
| 3 | **LRD-L**, spread two-level FSK | 30.3 dB-Hz; **31.5 at 90 km/h** | 15.1 / 13.6 / 13.0 dB | 28.1 dB-Hz | H1 | the ±1.7 kHz filter not acting, or 1.4 kHz deviation |

All are hardware-constrained simulations: steady signal, both directions equal, whole exchange with its confirmation inside 30 s. In walking-speed fading candidate 1 or 2 is about 27 dB better
than FP3.1 as it is, but only 19 to 20 dB better than an FP3.1 that keeps repeating for 30 s.

**Why 30 ms first although 60 ms reaches further on paper.** It costs 0.5 dB on text, is 1 to 2 dB better in every fading tried, and stands a scale error of 5 %, a 0.1 Hz unknown high-pass and
more drift, all of which stop 60 ms tones. Use 60 ms for positions from a radio at rest (3 dB) once the radio is measured. If the measurement finds an AFC or a high-pass near 0.3 Hz, go to 15 ms tones
(1.2 dB worse than 30 ms), which survive it.

**LRD-L is not only the fallback.** At 36 Hz Doppler (90 km/h on UHF) LRD-M never confirms more than 77 %, at any level; LRD-L confirms 98 % at 32 dB-Hz. A finished product wants candidates 1 and 3.

## Settings

| | |
|---|---|
| Modulation | 4-FSK at ±100 and ±33.3 Hz, 33.3 (or 16.7) tones a second, non-coherent |
| Transmit deviation | D = 100 Hz, the smallest allowed; only the spacing has to be a multiple of 1/T. S1's simulator found D = 300 Hz a little sounder against an uncorrected low end; ours corrects it. Not decided |
| Receive filter | ±3.75 or ±3.0 kHz as today. ±1.7 kHz on purpose: 0.4 to 0.7 dB for LRD-M, about 2 dB for LRD-L at 1 kHz deviation, both only with trimmed radios |
| Code | tail-biting K = 9, mother rate 1/3, 8-bit soft values. Polar with list 8 is up to 0.4 dB better at 448 bits, worse at 96, and does not fit the memory |
| Adding soft values | between two tries of the same message only; not needed when one burst fills the time |
| Message | one long burst; two short ones only when the level is known to be 2.5 dB above the limit |
| Answer | 3 to 5 s of a sequence only the sender expects, no coded packet |
| Hebrew | static model of order 2, 31 KB: 100 characters in 325 bits on average instead of 1417 |
| Position | 72 bits plus CRC-24 |

## Against LRD-S1's own proposal

S1 suggests 80 symbols a second first (100 characters in 8 s at about 29 dB-Hz, uncoded errors 5 %). That is a good *middle* mode and a safer first step on the bench: it stands a 0.3 Hz high-pass.
It spends a quarter of the time and so cannot reach as far. The two agree on the principle, the receiver and the risks; the bench result should decide how slow to go.

## What not to do

* Do not slow FP3.1's modem down and filter its frequency samples: every halving of the rate earns 1.5 dB, not 3 (`plots/waveforms.png`).
* Do not repeat today's frames for longer: 30 s of repeats earn 1.5 dB on a steady signal.
* Do not promise kilometres. 23 dB is a gain in level. In free space it would be 14 times the distance, along the ground with a fourth-power law 3.8 times, behind a hill perhaps nothing.
