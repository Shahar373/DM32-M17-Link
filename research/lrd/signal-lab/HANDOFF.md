# Hand-off

From LRD-S2 (signal laboratory) to LRD-S1 (hardware) and to whoever builds a prototype. Everything here is simulation; the questions below decide whether it is
true on a radio. **This session flashed nothing and transmitted nothing.** Whoever does the bench work needs the owner's consent and a dummy load or cable.

## The one finding that matters to S1

The contract warns that slower symbols do not earn 10·log10 of the rate behind an FM discriminator. That is right for *filtering the frequency samples*
(we measure 2 dB lost per dB). It is **not** right for the samples themselves: added up to a phase and turned into exp(j·phase) they are the limited signal
again, and a narrow filter works on it about 1 dB behind true IQ, 20 dB below the FM threshold. The weak tone lives in the exact area of the noise clicks. So
everything that touches the clicks or the slowest part of the signal decides between 20 dB of gain and none.

Contract 1.0 (`dd8d7de`) agrees, from S1's own simulator. What it could not say, and what is new here: **the discriminator itself must never saturate.** A click is a full turn in microseconds;
a discriminator that stops at ±100 kHz already costs 6 dB, ±20 kHz 14 dB (`results/click_limit.csv`). One that computes phase steps modulo one turn costs nothing at any sample rate.

## Questions, in order of what they decide

| # | Question | How to answer it without transmitting | Good enough for LRD-M |
|---|---|---|---|
| Q1 | Is a weak tone still a line? (Q2 to Q4 in one) | the decisive test below | the line stands within 2 dB of the model |
| Q2 | Does the discriminator saturate? | the same recording: compare the line with the model; without a line but with a sound low end, this is the reason. The histogram alone cannot tell, because the 3 kHz filter comes after | loss below 1 dB |
| Q3 | Is there a high-pass below 6 Hz, or an AFC? Same corner on both radios and after a restart? | strong carrier on a cable, offset stepped 0, +200, -200 Hz, 60 s each: does the mean stay? Then repeat with the AFC-off bit (0x73, bit 4) set, in a bench image and with the owner's consent | AFC off; a linear high-pass up to 5 Hz is fine if its corner is known to 10 % |
| Q4 | Scale in counts per Hz below 300 Hz, both radios, over temperature | the same steps | known to 2 % (5 % for 30 ms tones) |
| Q5 | When does the ±1.7 kHz weak-signal filter act? | noise spectrum of the raw samples with and without a weak carrier | known: it decides LRD-L's deviation, and helps LRD-M |
| Q6 | Drift and phase noise of both radios over 25 s at full power | needs a transmission into a dummy load: **owner's consent** | below 3 Hz/s; tones 67 Hz apart stand clear of each other |
| Q7 | Turn-around time; is 26 s of transmission allowed by the time-out timer and heat? | as Q6 | 0.25 s; yes |
| Q8 | RAM: are 8.7 KB really free while this mode runs, or more when voice is off? | link map | 8.7 KB |

**The decisive test, five minutes.** Feed an unmodulated carrier through a cable at about 25 dB-Hz of C/N0 (about -143 dBm at a 6 dB noise figure; set it by the attenuator), store 60 s of raw 8 kHz
samples, form exp(j·cumsum(2π·f/8000)) and take spectra of 30 ms, 60 ms and one second. If a sharp line stands at the offset, LRD-M will work. `src/lrd/radio.py: remod()` is that computation;
run it on the file before writing any firmware. If there is no line, look at Q3, then Q2.

## Bench validation, if Q1 to Q4 pass

1. **Files.** Recorded noise plus a carrier: compare the measured line with the model. Then recorded LRD-M bursts from a signal generator that plays our waveform, received by the
   DM32, decoded on a computer with this laboratory's receiver. Expect 90 % at the levels in RESULTS.md, plus or minus 1 dB.
2. **Two radios on a cable**, attenuators in between, both ends in shielded boxes. 50 messages at each of 5 levels, FP3.1 and LRD-M alternating.
3. **DM32 to SDR** (RSP1B): the same bursts, IQ. Separates sender faults from receiver faults.
4. Only then the field, and only the *difference* to FP3.1 at the same place and minute counts.

Stop when the cable result is more than 3 dB behind the simulation. If Q1 to Q3 fail and cannot be corrected, continue with LRD-L; if only a low corner near 0.3 Hz is in the way, with 15 ms tones.

## For the next software session

* `src/lrd/modem.py` is the reference; `lean()`, `close()`, `track()` are written the way a radio would work, with 8-bit sums. A C port should reproduce `listen(..., bits8=True)`.
* `fec.vit_i8` is the fixed-point decoder, zero-tailed; tail-biting needs 72 more steps each side.
* The text model was trained on Tatoeba sentences (CC BY 2.0, attribution needed if the table ships). `experiments/build_textmodel.py` rebuilds it.
* When S1 publishes a new contract: change `configs/dm32.json`, then `./run.sh full`. This work used revision 1.0, the newest when it ended.
* Open: 8 tones or more (0.9 to 1.9 dB on ideal IQ, nothing in our one blind trial) if dithered dibits prove clean; coherent reception on the SDR side (up to about 4 dB in theory); 120 ms tones for
  positions (1.3 dB better blind in simulation, `results/bursts_gps.csv`) if drift is as small as S1 quotes; LRD-L with 1.0 to 1.4 kHz deviation validated as a whole exchange; a longer answer for
  30 ms tones (a way back 3 dB weaker costs them 1.6 dB); why 15 ms bursts are lost on strong, fast-fading signals.
* One detector or two: S1 warns that memory allows one slow header rate. Here one tone length at a time is listened to (all its formats). 30 ms for everything is the simplest rule.
