<!-- SPDX-License-Identifier: MIT -->
# Other people's bursts: what they cost, and a proposal to let go of them early

**The first half is SIMULATION with the unchanged receiver. The second half is a proposal: nothing of it is implemented, and no protocol was changed.**

## What 73 % means

In the long run of [`false.csv`](RESULTS.md#what-it-takes-for-a-signal) the receiver was busy for 73 % of the time with bursts between other radios. That traffic is a worst case on purpose: exchange after exchange on one frequency, one second apart, among them the 26 s reference burst that is not meant for production.

<!-- table occupancy -->

| Of the time | % |
|---|---:|
| a burst for somebody else is on the air | 82.0 |
| the receiver is busy | 73.4 |
| ... while such a burst is on the air | 72.6 |
| ... while none is (answers, decoding, letting go) | 0.8 |

<!-- end -->

* **It is the air time, not waste of the receiver's own.** The receiver is busy only while a burst is on the air, less the 2 s that its front takes. On a quieter channel it is busy for just as much less.
* **Nothing wrong comes out of it:** no message, no answer, no line on the screen. Ordinary M17Link goes on being heard, its modem runs in front of LRD.
* **It costs no extra processor time or memory.** Following a burst takes less than searching.

**What it does cost: an own message that begins while another burst is being followed.**

<!-- table collide -->

| An own position message | read by the receiver as it is | had the receiver been free |
|---|---:|---:|
| begins during the other burst, 10 dB weaker | 0 % | 12 % |
| begins during the other burst, 3 dB weaker | 0 % | 89 % |
| begins during the other burst, equally strong | 0 % | 100 % |
| begins during the other burst, 3 dB stronger | 0 % | 100 % |
| begins during the other burst, 6 dB stronger | 0 % | 100 % |
| begins during the other burst, 10 dB stronger | 0 % | 100 % |
| begins during the other burst, 20 dB stronger | 12 % | 100 % |
| begins 0 s after its end | 100 % | 100 % |
| begins 0.1 s after its end | 100 % | 100 % |
| begins 0.3 s after its end | 100 % | 100 % |
| begins 1 s after its end | 100 % | 100 % |

<!-- end -->

* **It is lost even if it is 10 dB stronger.** Had the receiver been free at that moment, it would have read it, even at the other's own level, and nearly always 3 dB below: the tones are narrow and two radios seldom have the same carrier error. (That error was up to 900 Hz here. Radios trimmed to ±200 Hz lie closer together and would disturb each other more. Not simulated.)
* A burst that begins right behind the other one is not lost.
* **The sender sees "not confirmed".** Nothing is reported as delivered that was not.

What follows for planning, without any change to the protocol:

1. One LRD frequency carries few users: a text exchange occupies it for 27 s, a position for 15. The ordinary attempt first and short bursts for positions help everybody.
2. Periodic positions must be spread at random and be rare. With ten radios sending one every five minutes the channel is half full.
3. Before a burst the sender should listen whether its own receiver is just following one, and wait for the end. `lrd_svc` knows it. This is a rule for the sender, not for the air; it does not help against stations that cannot hear each other. **Not implemented.**
4. A failed text may be tried again, by the operator, after a random pause.

## Proposal: let go when the burst is certainly for somebody else

**Goal:** free the receiver during foreign bursts without losing one weak burst of one's own.

**What is there already.** Each burst carries a tag of 2 × 16 tones, computed from pair and message number: one half in the middle of the data, the other at the end. When the middle half is in, this much is over:

| Burst | tag's first half complete after | of | deaf time saved, at most |
|---|---:|---:|---:|
| 440 tones | 6.6 s | 11.4 s | 50 % |
| 690 tones | 9.1 s | 16.4 s | 50 % |
| 1040 tones | 12.6 s | 23.4 s | 50 % |

The receiver counts as deaf from the end of the front (1.9 s). So the busy share could fall from 73 % to about 37 %, no further, with the burst as it is.

**The principle that protects weak signals: only certainty rejects.** The test asks "is it impossible that this is mine?", never "does it look like mine?". A weak or faded tag proves nothing, and the receiver goes on. Weak foreign bursts therefore stay; strong ones, the ones that arrive from nearby all day, go.

**Three candidates**

| | How | For | Against |
|---|---|---|---|
| **A. The middle half as it is** | compare with all own pairs and all 256 numbers | **no protocol change** | 8 pairs × 256 numbers are 2,048 words for 16 tones: the best of them agrees in 11 or more places nearly half the time by chance. With today's word generator that is some 50 to 90 million instructions a burst, too much without a faster one |
| **B. The middle half from the pair alone** | 8 words instead of 2,048, the number stays in the last half | far clearer, almost no computing | a protocol change. The proof that an answer belongs to *this* message then rests on fewer tones; that must be measured again |
| **C. A few bits of the destination in front** | part of the closing word or of the opening | lets go after 2 s; three bits would send seven of eight foreign bursts away | a protocol change where the search is most sensitive. A front that says more is found less easily, or gets longer |

Estimate on paper for A and B, not a simulation: 16 tones, steady signal, hard decisions, tone errors of an ideal detector plus 1.1 dB.

| C/N0 | own burst agrees in fewer than 9 of 16 | in fewer than 12 |
|---|---:|---:|
| 21.5 dB-Hz (threshold) | 10 % | 61 % |
| 23 | 1 % | 25 % |
| 25 | 5 × 10^-5 | 1.5 % |
| 27 | 2 × 10^-9 | 4 × 10^-5 |
| 30 | under 10^-20 | 4 × 10^-13 |

A foreign burst agrees by chance in 9 or more places with one of 8 words in 6 %, in 12 or more with one of 2,048 in 8 % of cases.

**A fixed limit would thus lose weak bursts of one's own. A limit that follows the measured level need not:** near the threshold it never rejects, from about 25 (B) or 27 dB-Hz (A) on it rejects nine foreign bursts in ten.

**Steps**

1. Offline, in Python, on recorded evidence of the tag (`d->tag` holds it already): A, B and C with a limit that depends on the level. Steady, 1, 10 and 36 Hz, because a fade over the middle tag must never count as a "no".
2. The two best in the C receiver, behind a switch, in simulation.
3. The collision experiment above again, now with the real rejection instead of the ideal one.
4. Only then a decision about the format, together with S7, and before any radio carries the present one.

**It is accepted only if all of these hold**

| | Limit |
|---|---|
| Loss of sensitivity, whole messages, paired, upper 95 % bound | 0.05 dB steady and 0.1 dB at 1 Hz |
| Own bursts rejected that would have been decoded | under 1 in 1,000 at every level, with fading |
| Foreign bursts at 30 dB-Hz let go at the middle | at least 90 % |
| Memory | none beyond the 3,188 B |
| Processor | no longer worst block |
| False confirmations (B) | the interval of today, measured again |

**It is given up** if A needs more processor time than the search leaves, and B or C cost more than 0.1 dB. Then the sender's rule (3 above) is the remedy.

**What the simulation cannot answer:** how many bursts of others a radio will hear at all, how far apart the carriers of real radios lie, and whether the detector lets two signals through side by side as the model does.
