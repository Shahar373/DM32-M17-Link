# Review of phase 3: k9-tight as committed

LRD-S3, 2026-12-29. **No radio, no SDR, no transmission, no flashing.** Labels: HOST (the C code run here), SIMULATION (signals made here), BUILD (the project's pinned toolchain), ANALYSIS (linker map, call graph, counted instructions). Nothing here is HARDWARE, except one upstream figure that is named where it is used.

| | Commit |
|---|---|
| S2, reviewed | `1ee6e93b6c0e340a1a68539bfe557910f52bbf72` (`research/lrd-signal-lab`) |
| S1, reviewed for question 10 | `5c93e880` (`research/lrd-hardware-phy`) |
| Production reference | FP3.1 Candidate 4, `83e6afc93886c21ca086c97ae0d1b973089e3027` |

Findings F-23 and up are in [FINDINGS.md](FINDINGS.md), decisions in [DECISION.md](DECISION.md), figures in `results/phase3_*.json`, scripts in `scripts/phase3/`.

S2 pushed phase 4A (`984c514e`) while this review was being finished. **It is not reviewed here.** It leaves the receiver and service files of phase 3 unchanged, so F-23 to F-26 hold for it too.

## Summary

| # | Question | Answer |
|---|---|---|
| 1 | Code | receiver sound; **the service has one serious defect (F-23)** and four smaller ones |
| 2 | Memory, lifetimes | correct, reproduced by build, sanitizers and a preemption test |
| 3 | Stack | reproduced: 20 B above the floor on `dmr`, and **not used up by LRD**. The sender's side is not built, so not shown |
| 4 | Processor | 24.6 % and 27.0 % with the ordinary modem: under 30 %. **About 43 % when HD DATA comes in: over it.** Estimate |
| 5 | False delivery, false ACK | none by chance; **one by design, every time its condition holds (F-23)** |
| 6 | 95 % bounds | all 19 correct; they cover chance only, and k9-tight has 4,500 of the 25,450 exchanges |
| 7 | Saturation | confirmed in kind: 0.9 dB at ±300 kHz, **2.5 dB at ±100 kHz** here, against 0.67 and 1.94. Still far from fatal |
| 8 | 1 Hz fading | **the loss is real:** 0.7 dB (0.3 to 1.1) against Python; two limits in the finder explain about 0.5 of it. Repair is S2's choice, no obstacle |
| 9 | Occupancy | S2's result confirmed: a burst that begins during a foreign one is lost |
| 10 | S1's measurement | can decide the main question; **needs one more rule and a named carrier** |
| 11 | 3,872 B of RAM | justified for a dedicated profile as a reservation, not as linked code yet |

## 1. Code

Read in full: `native/lrd_rx.c`, `lrd_link.c`, the decoder and packing, `integration/lrd_svc.c`, the trial hooks. S2's tests here: 13, 25, 29 (4 skipped), 1 (2 skipped) and 3 passed; with the C-SKY compiler and the emulator 34 passed, 2 skipped, among them the bit-for-bit comparison of the compiled code.
The package equals its sources.

**Looks right:** the finder's evidence as a likelihood ratio, the 32-bit tracker, tail-biting, packing soft values in place, message number bound through the tag, wrap of the millisecond clock.

**Shown on the unchanged code** (`service_defects.py`, HOST):

| | What happens | Finding |
|---|---|---|
| Same words, same number, six hours later | answered, **not shown**; 96, 176 and 448 bits alike | F-23 |
| Transmitter not free when the answer is due | the answer waits 28 s, own messages are refused all that time; a transmitter free after 10 s sends all 144 tones although the window closed after 90 ms | F-24 |
| 448 bits with a deadline of 10 s | begun, cut after 10.0 of 23.4 s | F-25 |
| Gap flag with a stamp 1 µs early | burst lost; exact or late: decoded | F-26 |

**Answer timing** (`answer_timing.py`): polled every 10 or 32 ms, all 60 confirmed. Every 60 ms with up to 60 ms of keying the answer comes up to 112 ms late, outside the 90 ms window: 19 of 20. FP3.1's radio task polls every 25 ms, so this works; the documented "at least every 60 ms" is too generous (F-26).

## 2. Memory and lifetimes

* BUILD on Candidate 4: `none` 688,924 / 170,744 B, `k9-tight-static` 710,500 / 174,616 B. **+21,576 flash, +3,872 RAM: exactly S2's figures.** 5,121 B stay free below the 85 % line (S2: 5,129, on an older base). The plain Candidate 4 built here has the published sizes.
* The 3,872 B: 3,332 of working memory (the receiver, or the transmitter; the decoder lies inside the receiver's block), the rest state of service and trial. Decoder and tone history overlap only after the last tone was taken over; the traceback stays inside.
* The two tasks: `race.py` lets a signal interrupt the poll at any instruction, 100,000 times and more, with and without address and undefined-behaviour sanitizers: no error, no wrong text, no double or missing result, switching off and on included.
* **Two conditions.** The hand-over needs one core and `dmr` above `radio` in priority; both hold in FP3.1 and should be written into the code. And in a stress run where the radio task stood still for 35 to 75 s, a text came out mixed from two messages (2 of 45). No working radio does that, but a note should carry a counter.

## 3. Stack

ANALYSIS, reproduced on Candidate 4 with and without LRD:

| Task | Deepest | Free | Floor | Above the floor | LRD's own chain |
|---|---:|---:|---:|---:|---|
| `dmr` | 1,156 | 696 | 676 | **20** | 392 B, beside the deepest one: 784 B above the floor |
| `radio` | 2,092 | 816 | 784 | 32 | 2,088: 4 B below the deepest |

* **The 20 B are not a safety margin and not LRD's cost.** The safety margin is the 696 B that stay free. The floor is a gate: Candidate 4 has the same 20 B without LRD.
* They do mean that `dmr` cannot grow. A later compiler, or a hook that is inlined, uses them up: S2 lost 12 of 20 that way once. The hook must stay `noinline`, and the gate must run on every build.
* Not shown: the transmit side. Nothing in the trial calls `lrd_svc_tx` from the real keying path (F-27). And a call graph is no high-water mark; that needs a radio.
* The poll belongs in the radio task's main loop, not in `radio_m17_poll`. S2 says so; the trial does it otherwise.

## 4. Processor

S2 brackets cycles per instruction between 1.16 and 1.93. One point can be calibrated: upstream **measured** 8.5 % on this platform for its modem on noise. The same source compiled here takes 257,680 instructions a block, so **1.77 cycles an instruction** (`cycles.py`). Today's modem with the M17 profile takes 322,343: **10.6 %, not the 8.5 % that S1 and S2 add up.**

| One 32 ms block | LRD, worst | with the M17 modem | with HD DATA's decoder too |
|---|---:|---:|---:|
| search | 13.9 % | **24.6 %** | 40.3 % |
| decoding | 16.4 % | **27.0 %** | **42.8 %** |
| preparing the answer | 12.1 % | 22.7 % | 38.4 % |

* S7's gate says finder and modem under 30 %: met on noise, with 3 to 5 points to spare. With HD DATA it is not met. Everything stays under half of the block, so no sample is lost by this estimate.
* Upstream's own guideline is 15 % on average. Search and modem need about 22 % **all the time**: battery and heat, and a point nobody has raised.
* `dmr` and `audio` have the same priority. 5 to 10 ms of LRD and HD work in one go can delay audio. To be looked at in the prototype.
* One calibration point carries about ±15 %. Within that, 30 % can be missed even without HD. **`rx_load` on a radio decides**, and the hook lies inside the part it counts.

## 5. False delivery and false ACK

| Way | Result |
|---|---|
| Noise or a foreign signal taken for a message | none; checksum pair about 6 in 10^8 decoded words |
| Noise taken for an answer | 0 in 59,400 windows, at most 5 in 100,000 |
| Same number, other words after a restart | handled: shown |
| **Same number, same words after a restart or after 256 messages** | **the sender reads "confirmed", the other operator sees nothing (F-23)** |
| Late ordinary receipt | ignored; the message counts as unknown. Safe |
| Answer meant for another message | bound to pair, 8-bit number and version, not to the content. Only within the 160 ms window, so accepted |

F-23 is not rare: a radio that starts counting at 0 each morning and sends "OK" first meets it every day, as long as the other radio stayed on and heard fewer than eight messages in between. The comment in the code calls the same case with other words "the worst of all lies". ARCHITECTURE.md ("loses nothing") is wrong here.
Repair: forget an entry after 60 to 90 s, longer than any repeat, or begin counting at a random number **and** forget. Not a change of the signal.

## 6. The bounds

All 19 intervals in `statistics.csv` were computed again from the beta and gamma functions (`bounds3.py`): **none differs.** Denominators counted again: 55 h, 59,400 windows, 25,450 exchanges. Wording to be kept:

* They bound chance, under the simulated conditions. F-23 happens with probability 1 under its condition and none of the 25,450 exchanges could show it, because the test never repeats a message later.
* **k9-tight alone has 4,500 exchanges: below 6.7 in 10,000**, not 1.2. The rest was run with k9, whose search is the same and whose decoder keeps more rows.
* The sensitivity curves carry 90 % ranges, the tables 95 %. Say which.
* No interval covers a wrong model of the radio.

## 7. Saturation

`paired.py`, SIMULATION: transmitter, channel, noise and detector written for this review, the stop computed exactly along straight lines 2.6 us long, the same noise with and without it; S2's C receiver (k9-tight) behind it. 448-bit bursts, 100 a level, seven levels.

| Detector stops at | S2, dB (95 %) | Here, close levels | Here, first run, coarse levels |
|---|---:|---:|---:|
| ±300 kHz | 0.67 (0.56 to 0.78) | **0.89** (0.74 to 1.08) | 0.80 (0.59 to 1.00) |
| ±100 kHz | 1.94 (1.80 to 2.08) | **2.45** (2.27 to 2.53) | 2.57 (1.96 to 2.85) |
| ±50 kHz | about 3.4 | | 4.5 (4.3 to 4.6) |

* S2's revision is right in direction and size, and its explanation of the old 3.1 to 3.9 dB (long single tones against an ideal receiver) holds. The older "about 0.5 dB" is withdrawn by S2 itself.
* At ±100 kHz the two models differ by 0.5 dB, more than their intervals allow. They differ in filter, sample rate and burst; which of these does it was not isolated. **Quote 0.7 to 0.9 and 1.9 to 2.5 dB.** The interval of one simulation does not contain the choice of the model.
* The lead over LRD-L stays at 6 to 8 dB. Where the radio's detector stops, if it does, is unknown.


### Other detectors, and the scale

`paired.py other`, the same method, 176-bit bursts, 80 a level:

| Receiver or sender | Cost at 90 %, dB (95 %) |
|---|---:|
| sine, delay 2.6 / 10.4 us | 3.5 (3.0 to 3.9) / more than 8.6 |
| XOR, delay 10.4 us | 8.6 (8.0 to 8.8) |
| product without limiter | never works up to 30 dB-Hz |
| receiver's counts per Hz 5 % low / high | **2.1** (1.7 to 2.6) / **1.0** (0.6 to 1.3) |
| 10 % low / high | **5.7** (5.2 to 6.1) / 3.5 (3.0 to 4.0) |
| sender's deviation 10 % low / high | 2.2 (1.8 to 2.6) / 2.0 (1.7 to 2.4) |

* F-02 holds for the C receiver: a folding detector takes most or all of the lead over LRD-L.
* **The scale matters more than S2's table says** (S2: 5 % high costs 0.1 dB). The factor is one constant in flash, the same for every radio; nothing measures or corrects it (F-33).

## 8. Fading at 1 Hz

`paired.py fade`, SIMULATION: 500 bursts at each of 22, 24, 26, 28 and 30 dB-Hz with new seeds, the same bursts through every receiver. S2's channel, S2's Python as reference.

| Receiver | 90 %, dB-Hz | Behind Python, dB (95 %) | Given up | Wrong place |
|---|---:|---:|---:|---:|
| Python | 26.2 | | 0 % | 10.9 % |
| k9 | 26.9 | **0.73** (0.32 to 1.09) | 4.2 % | 10.2 % |
| **k9-tight** | 26.9 | **0.72** (0.32 to 1.09) | 4.2 % | 10.2 % |
| gives up later | 26.7 | 0.55 (0.16 to 0.93) | 0.2 % | 10.2 % |
| closing word surer | 26.6 | 0.41 (0.03 to 0.74) | 4.2 % | 8.5 % |
| both | 26.4 | 0.20 (-0.17 to 0.56) | 0.2 % | 8.5 % |

* S2 reported 0.47 (-0.13 to 1.06), which could still have been chance. **It is not chance.** The causes S2 names are right: with both changed, what is left cannot be told from zero.
* k9-tight is no worse here than k9. Smaller memory is not the reason.
* It is small beside what fading costs anyway: some 5 dB against a steady signal.
* The price of the repair is about 2 s more of deafness after a broken burst. In a pair of radios worth it; on a busy channel not. Whichever is chosen, false events and parity must be measured again. **Not a reason to hold anything.**
* Limit: one channel model, one speed. Measured fades of the owner's surroundings do not exist.

## 9. Recognition and occupancy

`occupancy.py`, SIMULATION: k9-tight, 180 own bursts at random moments, foreign bursts for other pairs at 30 dB-Hz.

| Pause between foreign bursts, mean | Channel used | Own bursts begun during a foreign one | of them decoded | Begun on a free channel | of them decoded |
|---:|---:|---:|---:|---:|---:|
| 300 s | 14 to 17 % | 1 | 0 | 59 | 59 |
| 60 s | 29 to 32 % | 16 | 0 | 44 | 44 |
| 15 s | 53 to 55 % | 29 | 3 | 31 | 31 |

Together 3 of 46 and 134 of 134. Half of the own bursts were 10 dB stronger than the foreign ones; that did not help. So the share lost is simply the share of time the channel is in use. S2's experiment says the same.

* Noise costs next to nothing: 2.8 openings an hour, 0.17 % of the time (S2's figures).
* This is a property of a single receiver without early release, not a defect of the code. Unrelated LRD traffic within reach is lost time: at the 30 dB-Hz used here one foreign burst makes the radio deaf to LRD for up to 24 s. The ordinary modem goes on hearing.
* Bearable for a pair of radios and one Pi. **Not for a shared channel.** Early release is S2's proposal and changes the signal (its variant B or C), so it must be decided **before** the format is fixed, not after.

## 10. S1's receive-only measurement

Tried with S2's judge, S1's rule and signals of this review (`carrier_rule.py`: slow high-pass, saw-tooth, sine, triangle and unlimited detectors; the carrier present 15 s before the record starts). SYNTHETIC:

| Receiver | 30 dB-Hz | 36 | 40 | 42 |
|---|---|---|---|---|
| sound | **passes 4 of 4** | passes 4 of 4 | undecided | undecided |
| high-pass 0.1 Hz | line not found, or fails | fails | fails | fails |
| high-pass 0.3 and 1 Hz | line not found | line not found | mostly not found | fails, or not found |
| sound, but of the saw-tooth kind | passes 3 of 4 | passes 1 of 4 | undecided | undecided |
| sine, triangle | line not found | line not found | mostly not found | fails |
| no limiter | line not found | line not found | line not found | line not found |

* **No unsound receiver passed**, in any of 96 records. The suspicion that a long-settled filter could slip through is not confirmed. So yes: this step can decide whether the phase survives, for a sound receiver at 30 to 36 dB-Hz.
* **But most unsound ones end as "line not found: undecided", not as "failed" (F-28).** At 30 dB-Hz a sound receiver always shows the line. Rule to add: *carrier confirmed by the RSP1B at 30 dB-Hz or more, and no line in the DM-32 in three records, means failed.* And: the line must move by the tuning step.
* 42 dB-Hz is too strong: even a sound receiver stays undecided from 40 up. Narrow "20 to 42" to **28 to 34**, 30 first.
* No carrier is named. S1 looks for "a multiple of the reference". Without a steady carrier of known level the session decides nothing.
* Records of noise alone (A4) cannot exclude a corner of 0.1 Hz; S1 says so itself. S1 still gives 1.4 dB as the price of such a corner. S2's receiver loses **7.1 dB** if it is not known (F-29).
* It cannot show: what the transmitter sends, drift during 24 s of sending, keying, heat, cycles, stack in use.
* S1's own tests here: 106 passed, 4 skipped. The 117 tests of the laboratory package **were all skipped**, because they need the image, the flasher and pyserial by path. Its safety is therefore taken from S1's word and from reading, not from a run here. The image must be built again for the FP3.1 that is installed first.

## 11. Is 3,872 B justified?

| Form | RAM | Left below the line | Receives while HD DATA is on |
|---|---:|---:|---|
| k9-tight, own memory | **3,872** | 5,121 | yes |
| lent from `m17l_pool` (S2's figure) | about 540 | about 8,450 | **no** |
| K = 9, 64 rows, own memory (S1) | 5,048 | 3,945 | yes |

* **Yes, for `m17link-dedicated` only.** It is the only form that hears in every mode, costs no measurable sensitivity against the larger decoder, and leaves more than half of the reserve. In a profile whose purpose is reach, 2 % of the RAM is fair.
* `m17link-fp3-full` has 1,712 B of flash left; LRD needs 21,576. Not possible there.
* It takes 43 % of all that is left. Reserve it as a **line in the budget** until the carrier measurement has passed. Linking it earlier buys nothing.
* If the measurement fails, the reservation is void: LRD-L needs a receiver of its own.
