# Embedded review

Source reading and arithmetic at the pinned commits. **No C-SKY build was made and no cycle was measured.** Stack, heap and real load are open.

**Answer: LRD-M can very probably be built into the `dedicated` profile, but the 8.7 of 9.0 KB is not a budget for the receiver that was simulated.** That receiver, taken literally, needs about 20 KB. A version
redesigned to run causally was estimated here at about 11 to 13 KB. **S2's phase 2 has since written one that keeps 6.5 to 7.5 KB; it works, 0.5 to 0.75 dB worse** (last section). The rest of this document is about the pinned commits.

## RAM

The sum is right: finder 7,104 + path 512 + tracker 660 + tag 128 + text 200 + answer 80 = **8,684 B**, with soft values and Viterbi (5,824 B) taking turns with the finder. What it leaves out:

| Item | Budgeted | Simulated receiver | Why |
|---|---|---|---|
| Carrier tracker | 660 B, 33 states | about 2 KB | `modem.py` `REACH = 120`, `FINE = 6`: 89 states at 60 ms, 45 at 30 ms |
| **Past samples** | none | 3.8 to 7.7 KB | `close()` goes back 24 tones before the opening (1.4 s) while the finder still runs |
| **Tone energies of the whole burst** | none | 1.4 KB (60 ms), 3.1 KB (30 ms) as single bytes | `track()` smooths the noise level 16 tones **ahead**; `soft_bits()` takes its scale from the whole burst |
| Viterbi | 4,096 B, sliding traceback | 18.9 KB (448 bits), 23 KB (576) with full traceback | the 8-bit decoder that exists is zero-tailed; the proposed tail-biting sliding decoder was never run |
| Equaliser, 257 taps | none | about 0.5 KB | `radio.py`; a short recursive filter could replace it |
| Finder's input window | in a note, not all of it | about 0.6 KB | 160 complex samples |
| Decoded text, retry state | none | 0.2 to 0.4 KB | unless a message buffer is lent |

| RAM, 60 ms formats | |
|---|---|
| Optimistic: everything redesigned to run forward | about 8 KB, not simulated |
| **Likely** | **11 to 13 KB** |
| As simulated | about 20 KB |

The finder and the decoder may share memory: one burst at a time, and a DM32 cannot send and listen together. The price is that the radio is **deaf to other bursts** while it follows one and while it decodes. At 4 false
openings an hour followed to the end that is under 3 % of the time.

**Are 9.0 KB all there is?** No. The 9.0 KB are what is left under the project's own line of 85 % of 211,456 B, which `build_profiles.sh` enforces. The linker has about 40 KB more. Two blocks already counted are idle while LRD-M
runs: the 7.9 KB HD DATA pool, and the 7.9 KB Codec 2 workspace while nobody speaks. Lending one, with an explicit owner, solves the RAM question more honestly than squeezing. The same project document asks for
8 KB free for FP3.2; LRD-M would use that up.

S1's detector and S2's finder are alternatives. Counted together they need 12.6 to 15.3 KB and do not fit; S2's replaces S1's. The parallel M17 and HD receivers are already in the total and add nothing.

## Flash

46.9 KB of 76.9 KB, of which 31.3 KB are the text model: credible. The model is a constant table and could be dropped to 5.4 KB for 18 % more bits.

## Processor and stack

| | S2 | This review |
|---|---|---|
| Finder | 1.8 % | 3 to 4 % |
| Tracker | 1.0 % | 3 to 5 % (89 states) |
| Equaliser | not counted | up to 4 % |
| Viterbi, 0.3 s | 7.7 % | 5 to 16 % |

Not a problem in total. Two conditions: the Viterbi is 15 to 50 ms of solid work and must be cut into pieces, because the sample ring holds 64 ms; and phase must be kept as a whole-number accumulator that wraps (exact modulo one turn).
Fixed-point reception was simulated only for the finder's sums and the soft values.

**Stack.** S1 reports 512 B left in the `dmr` task, the project's floor for the same task is 676 B in `stack_floors.json`. The numbers contradict each other and could not be checked without a build. If 676 is right, almost nothing may be added to that task: the
receiver needs its own task or must run in another one.

## Transmit

* Repeated symbols work with the driver as it is: four levels, 144 or 288 repeats, phase continuous.
* **Tone spacing**: only in steps of about 25 Hz. [PHYSICAL_MODEL_AUDIT.md](PHYSICAL_MODEL_AUDIT.md), P-4.
* The message path stops a transmission after **2.5 s** (`M17_MSG_MAX_TX_MS`, `radio_sm.c`). A 25 s burst needs a new, reviewed limit. That limit protects the radio and the channel; it is a safety check and must not simply be raised.
* The channel's own time-out timer is 180 s by default, but a channel set to 15 s would cut the burst.
* 25 s at 5 W: heat and drift not measured.

## Time

Between key-up and the first tone lie about 0.12 s, and M17 packets wait for a free channel: about 0.2 s on average, up to 5 s when busy. S2's 29.8 to 29.9 s start at the first tone. **From pressing "send" the plan as published ends at 30.1 to 30.5 s.**
See [RECEIVER_FAIRNESS.md](RECEIVER_FAIRNESS.md) for the price of fixing it.

## Since then: S2 phase 2, `db4fbde`

`phase2/native/lrdm.c` is a fixed-point receiver that stores no past samples and no table of tone energies. Compiled here for the PC (no pointers inside the shared part, so sizes nearly equal those on the radio):

| | All state | Finder | Tracker | Decoder | Soft bits | Samples kept |
|---|---|---|---|---|---|---|
| 30 ms, up to 576 bits | **6,456 B** | 3,436 | 456 | 4,096 | 1,728 | 512 |
| 60 ms, up to 448 bits | **7,512 B** | 6,492 | 896 | 4,096 | 1,344 | 912 |

S2 had published no error rates for it. Measured here, one 100-character burst (448 bits), same samples into both receivers, 80 runs, fresh seeds (`scripts/probe_s2_phase2.py`):

| | 60 ms: 20.0 | 20.5 | 21.5 | 30 ms: 20.5 | 21.0 | 22.0 |
|---|---|---|---|---|---|---|
| Published receiver | 73 % | 98 % | 100 % | 76 % | 91 % | 99 % |
| **Fixed point, forward** | 39 % | 69 % [58, 78] | 98 % | 58 % | 80 % [70, 87] | 96 % [90, 99] |

The 90 % point moves by about 0.75 dB (60 ms) and 0.5 dB (30 ms). So "fits in 9.0 KB" is now credible for the receiver itself, with 1.5 to 2.5 KB left for text, exchange and tag, and the honest thresholds are about **21.1** and **21.4 dB-Hz**. Stack and
cycles are still unmeasured.
