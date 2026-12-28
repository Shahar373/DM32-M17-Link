<!-- SPDX-License-Identifier: MIT -->
# Hardware contract for LRD-S2

**Revision 1.4, 2026-12-28.** 1.4 corrects what the stack figure means: 696 is what the modem task's **deepest** path may grow (floor 676). A detector called beside that path may be 1,156 bytes deep without changing it; LRD-S2's is 388 ([phase 3](PHASE3_READINESS.md)). 1.3 takes LRD-S2's phase 2 figures for a detector that stops, and says what noise alone can show; no hardware value changed. 1.2 corrected one figure: the modem task has 696 bytes of stack left, not 512, and FP3.1 keeps a floor of 676. 1.1: No value of 1.0 (`dd8d7de`) changed; the section "New in 1.1" adds to them. From source, upstream bench figures, images built here and a path model. **No radio was touched.** Machine-readable: [hardware_contract.json](hardware_contract.json).

## New in 1.1

Written after S2's final results (`493fc9f`). S2's signal model agrees with this contract, but **both are models of the same assumptions**: agreement is no proof of the hardware.

| | Value | Class |
|---|---|---|
| Does the discriminator saturate on clicks | **unknown**, and it decides LRD-M: total loss against IQ for 60 / 30 ms symbols: no stop 1.1 / 1.5 dB, ±300 kHz 3.9 / 3.1, ±100 kHz 6.9 / 5.1, ±50 kHz 9.7 / 7.5, ±20 kHz 15.0 / 11.6 | loss: S2 phase 2, synthetic |
| Can that be seen without a signal | no: a stop at ±50 kHz or wider is told from none in 51 to 59 % of tries. It takes a weak carrier, 5 s or more without a gap, three times ([review of S2](S2_PHASE2_REVIEW.md)) | S2, synthetic |
| High-pass or AFC below 6 Hz | still **unknown**; can now be looked for in plain noise with one receiving radio, down to 0.3 Hz with twenty captures of 5 s; 0.1 Hz needs minutes without a gap | synthetic |
| ... and what symbols stand | 0.1 Hz: 30 ms and shorter. 0.3 Hz: 15 ms. 1 Hz: none. Known within 10 % and undone: up to 5 Hz (60 ms symbols: 1 Hz). AFC loop of 0.3 Hz or faster: none. LRD-L: up to 5 Hz | S2, synthetic |
| Scale error allowed | 5 % for 15 and 30 ms symbols, 2 % for 60 ms | S2, synthetic |
| Receive gain | leave it: twice the gain breaks 30 and 60 ms symbols | S2, synthetic |
| Safest choice of symbol while all this is open | **30 ms**, with 15 ms as the way out | judgment |
| Raw recordings | [LRD-CAPTURE-V1](capture-v1/SPEC.md) at `9ca490a`. Gapless: 5.1 s (quiet) or 12.2 s at 115200 baud; 60 s only from 230400 baud, untried | simulation |
| LRD-L | outer deviation 1.0 to 1.4 kHz, so that the 1.7 kHz weak-signal filter does not hurt | S2, synthetic |
| Flash and RAM | unchanged: FP3.1 at `8daa4dd` has the same firmware | built |

## Use these as constraints

| | Value | Class |
|---|---|---|
| What the firmware receives | FM discriminator samples, real, 8 kHz, 16 bit. **No IQ, no IF** | source |
| Audio band of those samples | about 6 Hz to 3 kHz (−4 dB), −33 dB at 3.6 kHz | upstream bench |
| Scale | 5.7 to 6 counts per Hz: ±5.6 kHz is full scale, bare noise clips | upstream bench |
| Filter **before** the discriminator | 1.7, 2, 2.5, 3, 3.75, 4, 4.25 or 4.5 kHz each side; today 3.75 (set-up A) or 3.0 (B), and 1.7 for weak signals | source; true shape not measured |
| What the firmware can send | one of 4 frequencies per 1/4800 s: ±D and ±D/3, phase continuous | source |
| Slower symbols | repeat the symbol: 4800/N per second, any N | source; N = 2 on air upstream |
| D | 100 Hz to 6 kHz in 25 to 27 Hz steps, one value per transmission | upstream bench to 2.4 kHz |
| Holding one frequency, sending | droop under 0.2 % in 300 ms | upstream bench |
| Holding one frequency, receiving | fine to about 100 ms; longer depends on the RF chip's AFC and on any high-pass under 6 Hz | **unknown** |
| Symbols that survive a high-pass left alone | 0.1 Hz: 75/s and faster. 0.3 Hz: 150/s. 1 Hz: 300/s, 150/s with 1 dB lost. If the corner is known within 10 % and undone: 50/s and faster | synthetic |
| Gain under 100 Hz | must be calibrated within 2 % for the phase to be rebuilt | synthetic |
| Start of every transmission | about 45 ms of bare carrier | upstream bench |
| Room for a detector | the prototype takes 1.8 KB flash, 3.9 or 6.6 KB RAM, 3 to 11 % CPU | built; CPU estimated |
| Frequency offset | plan for ±1 kHz untrimmed, ±200 Hz trimmed; drift 2 Hz in 5 min | assumption; one radio measured |
| Clock error | plan for 10 ppm | assumption; under 3 ppm measured |
| Flash and RAM free under the 85 % gate | `m17link-dedicated` 76.9 KB and 9.0 KB; `m17link-fp3-full` 1.8 KB and 2.4 KB | built here |

## The trap, and the way around it

Averaging or low-passing the discriminator does **not** give the full 10·log(rate): below the FM threshold its noise is clicks, and slowing down gains 3 dB for 48 times the time.
**Adding the samples up to a phase and filtering `exp(j·phase)` does** give it, within 0.5 to 1 dB of real IQ, on condition that the low end is as clean as assumed above. S2's front end `remod` is the same thing; the two simulators agree.
Figures by rate: [WAVEFORM_FEASIBILITY.md](WAVEFORM_FEASIBILITY.md).

Run every candidate both ways: with the low end intact, and with a 0.3 Hz high-pass undone 10 % wrong. Do not lean on noise in the discriminator being Gaussian: soft values of the present modem must be limited.

## Rules the hardware imposes on the frame

1. Rates that divide 4800 and 8000: 160, 100, 80, 50.
2. The sync is found on provisional hits. A starting carrier trips a 16-symbol pattern on most key-ups, so a better hit must replace an earlier one, and only a header with a checksum may open anything.
3. One slow header rate for all slow modes: memory allows one detector, two at most.
4. One transmission holds its frequency to within a quarter of the symbol rate, as far as anyone knows; plan tracking if the message is over 10 s.

## Not for S2 to assume

IQ; more than 4 tones; changing D within a transmission; the 1.7 kHz filter while also listening for M17 (cost: 1 dB in data, 1.5 to 2.3 dB at a 16-symbol sync); a signal wider than the filter in use.
