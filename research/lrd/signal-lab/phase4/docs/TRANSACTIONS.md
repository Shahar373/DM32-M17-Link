<!-- SPDX-License-Identifier: MIT -->
# Whole transactions in the proposed time

**Result: the budgets hold when the channel is free at once. With FP3.1's own wait for the channel they do not: the fallback is refused in about three of four messages.** A shorter ordinary window mends that at no cost that shows here. It is a proposal; nothing was changed.

All SIMULATION. The LRD side is phase 3's C code at both ends. The ordinary try is phase 1's model of HD DATA, not its code.

## Where the time goes, seconds from "send"

| | Text | GPS, short telemetry | Long telemetry |
|---|---:|---:|---:|
| Ordinary try, up to two attempts and their answers | 2.90 | 2.90 | 2.90 |
| Keying up | 0.12 | 0.12 | 0.12 |
| LRD burst | 23.36 | 11.36 | 16.36 |
| Turnaround | 0.55 | 0.55 | 0.55 |
| Answer | 2.88 | 2.88 | 2.88 |
| **Planned end** | **29.81** | **17.81** | **22.81** |
| Budget | 30 | 18 | 23 |

## Channel free at once

100 exchanges at each of five levels. "90 %" is the level at which nine of ten were confirmed inside the budget, ordinary try, fallback, turnaround and answer included. Budgets in brackets.

| Channel | Text (30 s) | GPS (18 s) | Short telemetry (18 s) | Long telemetry (23 s) |
|---|---:|---:|---:|---:|
| steady | 22.1 dB-Hz | 21.3 | 21.3 | 21.5 |
| fading at 1 Hz | 26.7 | 26.8 | 27.0 | 26.6 |
| fading at 10 Hz | 23.9 | 23.4 | 23.4 | 23.4 |
| fading at 36 Hz | 25.8 | 24.7 | 24.8 | 25.1 |
| latest confirmation | 29.70 s | 17.88 s | 17.87 s | 22.84 s |

In 8,000 exchanges: none confirmed too late, no wrong text, no false confirmation, nothing shown twice, no fallback refused. In 208 the message arrived and the answer was lost; the sender then honestly says "unknown".

With a strong signal (30 dB-Hz and more for LRD) everything was confirmed: from 60 dB-Hz by the ordinary try, below by the fallback, typically 15.3 s (GPS, short telemetry), 20.3 s and 27.3 s after "send". At 12 dB-Hz nothing was, as expected.

## With FP3.1's wait for the channel

FP3.1 waits a random time before it sends: steps of 50 ms, one chance in four at each, 0.2 s on average. The sender's code starts the fallback only if burst, answer and 0.65 s still fit. So the fallback must begin by 3.11 s, and the ordinary window ends at 2.9 s. **0.21 s are left for the waits.**

| Waits that move the timeline | Fallback refused | Label |
|---|---:|---|
| both, as built | **73.7 %** | arithmetic |
| both, 4,000 exchanges | 70 to 78 % by kind | SIMULATION |
| one, the window counting from "send" | 31.7 % | arithmetic |

## Ways out

| Ordinary window | Budget | Refused, both waits | Ordinary try at 46 dB-Hz |
|---:|---|---:|---:|
| 2.9 s | as proposed | 73.7 % | 96.2 % |
| 2.9 s | 0.5 s longer | 10.1 % | 96.2 % |
| 2.9 s | 1 s longer | 0.9 % | 96.2 % |
| 2.3 s | as proposed | 6.4 % | 96.2 % |
| **2.0 s** | **as proposed** | **1.5 %** | **96.2 %** |
| 1.7 s | as proposed | 0.3 % | 94.5 % |

Two attempts still fit into 2.0 s; into 1.7 s they do not always. The whole simulation again with 2.0 s and both waits, steady and at 36 Hz: 44 of 4,000 refused (1.1 %), thresholds within 0.4 dB of those above, latest confirmation 29.3, 17.7 and 22.3 s.

**Recommended to S7 and LRD-S3: an ordinary window of 2.0 s, the budgets as they are.** To be checked first: the 2.0 s rest on a model of HD DATA's answer time, 0.2 s of turnaround. If the radio needs more, the second attempt falls out.

## Found on the way

**The 0.65 s in the sender's rule do not hold keying.** Turnaround (0.55) and keying (0.12) are 0.67 already. One of 4,000 exchanges with both waits was confirmed 17 ms after its budget. The rule should ask for 0.8 s. With the 2.0 s window there is room for that. Phase 3's file is frozen, so it stands there as it was.

**A busy channel is not in this.** The wait above is the least possible one. If somebody else is sending, FP3.1 waits up to 5 s and then gives up, and no budget here covers that.

Sources: `results/budget.csv`, `budget_options.csv`, `transactions_*.csv`.
