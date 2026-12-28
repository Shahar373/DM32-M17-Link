# Blind reception, the whole exchange, and a fair comparison

SYNTHETIC throughout.

## Is the receiver given anything it could not know?

| | Finding |
|---|---|
| Time, carrier, format, level, message number | not given. True start and carrier are used only to count, never to decode |
| Second candidate | `listen()` sorts candidates by score over the **whole recording** and follows the best two. A radio cannot look ahead. Replaced by "first opening wins, a better one only within 32 tones": **no loss** (75 of 80 against 75 of 80; 74 against 74). Not a flaw in practice |
| Noise before the burst | only 0.3 to 0.6 s in the exchange runs. Continuous listening is covered by the separate false-event runs, not together |
| Noise level | taken from the whole burst, 16 tones ahead. Needs memory the radio does not have, see [EMBEDDED_REVIEW.md](EMBEDDED_REVIEW.md) |
| Known peers | one pair in the exchange, 16 in the false-event runs. Fine |
| Audio response | the equaliser is the exact inverse of the simulated response. On a radio it will be off by tenths of a dB |
| Tone spacing | assumed exact. **It is not**, P-4 |
| FP3.1's receiver | ideal timing given: the comparison favours FP3.1 |

## What else is on the air

| | Checked by | Result |
|---|---|---|
| Receiver noise | S2 1 h; here 2 h | 4 openings an hour; here 4.5 [2.1, 8.5]. Nothing accepted |
| M17 and HD traffic, FM voice, slow carrier | S2, 0.4 h each | nothing accepted; bounds are weak (below 7.5 an hour) |
| FP3.1 on the same channel | S2 | up to 10 dB stronger survives, 15 dB does not |
| Next channel | S2 | only the filter is in the model; blocking and oscillator noise are not |
| **Another LRD burst at the same time** | **not by S2**; here 40 runs a cell at 26 dB-Hz, 30 ms, starts within 3 s | equal level, same carrier: **47 % [33, 63]**. 6 dB stronger than the other, or 400 Hz away from an equal or a 10 dB stronger one: 40 of 40 |
| **Steady strong signal** | **not by S2 above 25 dB-Hz**; here 24 runs a cell | text 60 and 30 ms, position 30 ms, LRD-L at 35, 50, 70 and 95 dB-Hz: 384 of 384 confirmed |
| Receiver switched on during a burst | not simulated by anyone | by design lost: the front is at the start only |
| Transmitter's own cut-off, partial bursts | not simulated | message lost, check bits refuse it |
| While one burst is followed the radio is deaf to others | by design | up to 26 s. In a busy net this matters more than noise |

The channel is occupied for 30 s a message. Carrier sense cannot hear an LRD-M burst: it lies 20 dB below what the radio can detect as a carrier. **Collisions therefore cannot be avoided by listening**, only by a finder that runs before sending. Neither author treats this.

## Time

S2's exchange ends at 29.81 s (60 ms) and 29.87 s (30 ms), counted from the first tone. Key-up adds 0.12 s, channel access 0.2 s on average: **30.1 to 30.5 s from "send"**. The published plan misses the owner's limit by a little.

The cure is cheap (`probe_s2.py shorter`, 60 runs):

| | 90 % region | Confirmed |
|---|---|---|
| 60 ms, 0.72 s less data | 20.5 | 93 % (was 92) |
| 30 ms, 0.72 s less data | 21.0 | 97 % (was 91 to 95) |
| 30 ms, **6 s less**, to try normal mode first | 21 / 22 / 23 | 53 / 93 / 100 % |

So a plan with a second in hand costs nothing measurable, and **normal attempt first, then LRD-M, all inside 30 s costs about 1 dB**. With 60 ms tones 6 s less leaves 500 coded bits for 448: not possible. That is one more reason for 30 ms.

## Delivery and confirmation

* One try only. The message arrives after about 25.5 s; if the answer is lost, it **was delivered and the sender says it was not confirmed**: up to 13 % of 60 ms positions near the limit, almost none for text. The user interface must say "not confirmed", not "failed".
* Sending the same message again is recognised by pair and number and shown once; the number has 256 values, a position's own counter only 32.
* Asymmetric paths: a way back 3 dB weaker costs 0.1 dB (60 ms) or 1.6 dB (30 ms, shorter answer). Two handhelds with different noise around them differ by more than 3 dB easily. A longer answer for 30 ms is advisable; there is time only if the burst shrinks.

## Against FP3.1, honestly

90 % confirmed, 100 Hebrew characters, steady, dB-Hz. FP3.1 figures reproduced here with own code to 0.1 dB.

| Comparison | FP3.1 | LRD-M 30 ms | Gain | LRD-L | Gain |
|---|---|---|---|---|---|
| A. As it is, three tries | 45.4 | 20.8 | 24.6 | 30.3 | 15.1 |
| B. Same deadline, 30 s of repeats | 43.9 | 20.8 | **23.1** | 30.3 | **13.6** |
| C, D. Same time on the air, same energy | 43.2 | 20.8 | 22.4 | 30.3 | 12.9 |
| F. Same compressed text in both, same deadline | 43.6 to 43.7 | 20.8 | 22.8 | 30.3 | 13.3 |
| E. Same information, FP3.1's own 5-bit pages in LRD (about 520 bits) | 43.7 to 43.9 | 21.2 (576-bit burst) | 22.6 | | |
| E. Same information, plain UTF-8 in LRD (1,417 bits) | 43.9 | about 27, estimate | about 17 | | |
| **G. Against the best mode already designed (S5's robust 4800/s frame)** | **39.9** | 20.8 | **19** | 30.3 | **9.6** |

* G is the figure that should decide whether LRD is worth building: S5's robust frame needs no unknown property of the receiver, takes 3 to 8 s, and already gives about 5 dB. It carried 40 letters there, not 100, so G flatters S5 a little. S2 mentions it in `BASELINE.md` but leaves it out of the headline.
* Most of LRD-M's gain is patience: 33 tones a second instead of 4,800 symbols, over 25 s. That is legitimate, but it occupies the channel 10 to 25 times as long.
* The waveform and the text model must not be added: 24.6 dB **includes** the text model.
* In 1 Hz fading the gain at equal time falls to about 19 dB (30 to 60 ms), S2's figure, not reproduced here.

## Text format

Own messages, written for this review and never seen by S2 (`scripts/exp_payload.py`): 20, each 100 characters. Bits include 9 of header and 24 of check.

| Kind | Bits on the air, check included | Fits 448 | Fits 576 |
|---|---|---|---|
| Everyday Hebrew (3) | 374 to 418 | 3 of 3 | 3 |
| Field messages, Hebrew (3) | 426 to 461 | 2 | 3 |
| English (2) | 440 to 474 | 1 | 2 |
| Mixed Hebrew and English (3) | 495 to 669 | 0 | 1 |
| Rare words, names, medical terms (3) | 607 to 644 | 0 | **0** |
| Numbers and coordinates (3) | 598 to 875 | 0 | **0** |
| Links, codes (2) | 1165 to 1225 | 0 | **0** |
| List with line breaks (1) | 891 | 0 | **0** |

**100 characters are not guaranteed.** 9 of 20 fitted the largest burst. The messages were chosen to be awkward, so 45 % is not a rate to expect; but they are what a rescue team, a hiking group or an electrician sends. S2's 98.7 to 100 % hold for
everyday sentences in its own corpus. What does not fit is **refused**, not cut.

Consequences: the screen must show the space left as one types, in bits, not characters; the promise to users must read "about 100 characters of ordinary text"; anything longer goes in two bursts, outside the 30 s, or in normal mode. A guaranteed
100 characters with 5 bits each needs 524 bits plus escapes: possible only for plain letters.

Correctness is good: every one of the 20 and 3,000 random Unicode strings (points, controls, emoji, line breaks) came back identical.

## Position format

72 bits: kind 2, urgent 1, counter 5, latitude 24, longitude 25, altitude 9, battery 3, age 3; then 24 check bits masked by the pair, which carries identity.

| | Result |
|---|---|
| Accuracy, 5,042 places, poles and date line included | worst 1.2 m, median 0.4 m. Better than the GPS itself |
| ±180°, ±90° | right |
| Altitude | -500 to +4,600 m in 10 m steps; **higher is silently reported as 4,600 m**, lower as -500 |
| Battery | 6 steps of about 17 %; **8 % reads as 0 %** |
| Age of the fix | in classes, the last one "over 30 minutes" |
| No fix, NaN, latitude 91 | own code for no fix; the others refused |
| Negative age (clock error) | silently becomes "unknown". Acceptable |

No defect that matters. Altitude should say "above 4,600" instead of a false number.
