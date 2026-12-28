# Hand-off

From LRD-S2 (signal laboratory) to LRD-S1 (hardware) and to whoever builds a prototype. Everything here is simulation; the questions below decide whether it is
true on a radio. **This session flashed nothing and transmitted nothing.** Whoever does the bench work needs the owner's consent and a dummy load or cable.

## The one finding that matters to S1

The contract warns that slower symbols do not earn 10·log10 of the rate behind an FM discriminator. That is right for *filtering the frequency samples*
(we measure 2 dB lost per dB). It is **not** right for the samples themselves: added up to a phase and turned into exp(j·phase) they are the limited signal
again, and a narrow filter works on it about 1 dB behind true IQ, 20 dB below the FM threshold. The weak tone lives in the exact area of the noise clicks. So
everything that touches the clicks or the slowest part of the signal decides between 20 dB of gain and none.

## Questions, in order of what they decide

| # | Question | How to answer it without transmitting | Good enough for LRD-M |
|---|---|---|---|
| Q1 | Does the sample's response reach 0 Hz? Is there a high-pass, where, and is it always the same? | Signal generator into the antenna socket through a cable, strong, unmodulated, offset stepped 0, +200, -200 Hz: log 60 s of raw samples | mean follows the offset and stays there; or a first-order high-pass whose corner is stable within ±5 % |
| Q2 | Does the discriminator limit, blank or smooth clicks? | No signal at all: histogram of 60 s of raw samples | spread about 2.2 kHz rms at ±3.75 kHz, tails beyond ±5 kHz, nothing piled up at a limit |
| Q3 | AFC: can it be read, frozen, switched off? | as Q1 with an offset step, watch the mean for 30 s | off, or corner below 0.02 Hz |
| Q4 | Scale in counts/Hz, over temperature and units | as Q1 | known to ±2 % |
| Q5 | Do 60 ms of one dibit hold the frequency? | Transmit into a dummy load with 60 dB of attenuation to an SDR: **transmission, needs consent** | droop below 5 Hz in 60 ms |
| Q6 | Drift of the carrier in the first 30 s of transmitting and receiving; phase noise at 5 to 50 Hz from the carrier | same recording | drift below 6 Hz/s; tones stand clear of their neighbours |
| Q7 | Key-up and key-down times; is 26 s of transmission allowed by the time-out timer and heat? | same | 0.25 s; yes |
| Q8 | RAM: are 8.7 KB really free while this mode runs, or more when voice is off? | link map | 8.7 KB |

**The decisive test in five minutes (Q1 to Q4 together).** Feed an unmodulated carrier through a cable at about 25 dB-Hz of C/N0 (about -145 dBm at a 4 dB noise
figure; set it by the generator's attenuator), store 60 s of raw 8 kHz samples, form exp(j·cumsum(2π·f/8000)) and take one long spectrum. If a sharp line stands at
the offset, LRD-M will work. If there is no line but the histogram of Q2 is clean, look for a high-pass (Q1). `src/lrd/radio.py: remod()` is that computation; run it
on the file before writing any firmware.

## Bench validation, if Q1 to Q4 pass

1. **Files.** Recorded noise plus a carrier: compare the measured line with the model. Then recorded LRD-M bursts from a signal generator that plays our waveform, received by the
   DM32, decoded on a computer with this laboratory's receiver. Expect 90 % at the levels in RESULTS.md, plus or minus 1 dB.
2. **Two radios on a cable**, attenuators in between, both ends in shielded boxes. 50 messages at each of 5 levels, FP3.1 and LRD-M alternating.
3. **DM32 to SDR** (RSP1B): the same bursts, IQ. Separates sender faults from receiver faults.
4. Only then the field, and only the *difference* to FP3.1 at the same place and minute counts.

Stop when: the cable result is more than 3 dB behind the simulation; or Q1 to Q3 fail and cannot be corrected (then continue with LRD-L).

## For the next software session

* `src/lrd/modem.py` is the reference; `lean()`, `close()`, `track()` are written the way a radio would work, with 8-bit sums. A C port should reproduce `listen(..., bits8=True)`.
* `fec.vit_i8` is the fixed-point decoder, zero-tailed; tail-biting needs 72 more steps each side.
* The text model was trained on Tatoeba sentences (CC BY 2.0, attribution needed if the table ships). `experiments/build_textmodel.py` rebuilds it.
* When S1 publishes a new contract: change `configs/dm32.json`, then `./run.sh full`. This work used revision preliminary-1; there was none newer when it ended.
* Open: 8 tones or more (0.5 to 1.5 dB) if dithered dibits prove clean; coherent reception on the SDR side (up to about 4 dB in theory); 120 ms tones for positions
  (1.3 dB better blind in simulation, see `results/bursts_gps.csv`) once drift is known.
