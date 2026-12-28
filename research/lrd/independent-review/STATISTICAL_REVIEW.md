# Statistical review

**The published 90 % points and their intervals are sound. The weak spots are the far tails, rare events and the claim "survives" on 40 bursts.**

## Thresholds, refitted

S2's published counts, three curve shapes, 300 parametric resamplings (`scripts/exp_stats.py`).

| | Runs | Points on the slope | 90 %: logistic / probit / Gumbel | 95 % interval | S2 | 99 %: logistic / probit / Gumbel |
|---|---|---|---|---|---|---|
| Text 60 ms | 1000 | 3 | 20.34 / 20.37 / 20.37 | 20.26 to 20.42 | 20.3 [20.3, 20.4] | 21.0 / 20.9 / 21.3 |
| Text 30 ms | 800 | 2 | 20.80 / 20.84 / 20.76 | 20.64 to 20.93 | 20.8 [20.7, 20.9] | 21.5 / 21.4 / 21.5 |
| Position 60 ms | 1000 | 4 | 16.87 / 16.93 / 16.97 | 16.75 to 16.97 | 16.9 [16.8, 17.0] | 17.8 / 17.7 / **18.3** |
| Position 30 ms | 800 | 4 | 19.78 / 19.80 / 20.10 | 19.62 to 19.95 | 19.8 [19.6, 19.9] | 21.0 / 20.7 / **22.1** |
| LRD-L text | 400 | 2 | 30.25 / 30.25 / 30.32 | 30.11 to 30.37 | 30.3 [30.1, 30.4] | 30.8 / 30.7 / 31.2 |
| LRD-L position | 400 | 2 | 28.14 / 28.19 / 28.12 | 27.90 to 28.38 | 28.1 [27.9, 28.4] | 29.2 / 29.0 / 29.4 |

* 90 % points: interpolated, the shape does not matter. Quote them.
* **99 % points: extrapolated.** They move by 0.3 to 1.4 dB with the shape, while the resampling interval of one shape looks like ±0.2 to 0.3. Do not quote them as requirements. S2's 99 % column should say "extrapolated".
* These intervals cover chance only. The model uncertainty (detector, deviation, audio response) is 1 to 15 dB and dwarfs them. "20.3 [20.3, 20.4]" is precise, not accurate.

## Latency percentiles

P95 and P99 of confirmed messages are constants of the burst plan (one try, fixed length), not statistics. S2 says so. Honest wording: "confirmed at 29.8 s or not at all".

## Events never seen

| Seen | What it allows, 95 % |
|---|---|
| no false confirmation in 60 noise tests | below 4.9 % a test, says nothing by itself |
| none in 24 (other signals) | below 12 % |
| no wrong text in 1 h of noise | below 3 an hour |
| none in 2.6 h of everything | below 1.2 an hour |
| none in 15,976 exchanges | below 1.9·10⁻⁴ an exchange, **with one known pair on the air** |

* S2's table says "0 of 180" and "0 of 72". `false.csv` has 60 and 24 **per receiver**; the sum adds three different receivers. For the DM32 path it is 60 and 24.
* What protects is the design, not the runs, and that holds: 24 check bits give at most 6·10⁻⁸ per decoding and known pair. With 16 peers, two candidates and 200 openings an hour in a busy net that is about 4·10⁻⁴ wrong
  texts an hour, one in 2,600 hours; in noise one in 130,000. The answer test has a proven bound (likelihood ratio, Markov) of 10⁻⁷ per answer **if the noise is as assumed**: it fails to hold for a steady carrier or a strong neighbour.
* Two further hours of receiver noise here, new seeds: 9 openings (4.5 an hour, 95 % 2.1 to 8.5, S2 had 4), nothing accepted, so below 1.5 an hour.

## "Survives" with 40 bursts

40 of 40 allows a true rate of 91 %. S2 writes "about ±9 %", correct. About 60 such cells were tried; a few are likely to be a class too good. They are a screening, fit to reject, not to accept. Before implementation the conditions that matter need 200 runs at the
90 % level, not 40 at 3 dB above it.

## Selection

* The final plans were chosen on earlier seeds and confirmed on new ones (100000 and up). Good practice; our own seeds (7.3 million and up) give the same.
* Settings (tone length, front, answer length, thresholds) were chosen with the ideal detector, one audio response and exact tones. The optimum may lie elsewhere on the radio.
* The best of several candidates is reported. With intervals of ±0.1 dB and gaps of 0.5 dB between them the bias is small.

## Held-out text

Sentences for testing are those whose number ends in 0. Near-copies of one sentence in both parts are possible on Tatoeba and were not removed. Our own messages, written for this review, are the better test:
see [RECEIVER_FAIRNESS.md](RECEIVER_FAIRNESS.md).

## Error floors and strong signals

S2 ran no steady LRD-M signal above 25 dB-Hz. Here 35, 50, 70 and 95 dB-Hz: 384 of 384 confirmed over four formats, so a floor, if any, lies below 0.8 % (95 %). At 36 Hz Doppler LRD-M has one: at best 77 % at any level (S2). 15 ms bursts are lost on strong, fast fading signals for a reason S2 has not found. That is open.
