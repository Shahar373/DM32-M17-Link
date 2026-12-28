<!-- SPDX-License-Identifier: MIT -->
# Results

**SIMULATION and HOST. Nothing here was measured on a radio.** Levels are C/N0 in dB-Hz. Thresholds are 90 % points. Each simulated path has its own carrier error (up to ±1 kHz), drift (up to 1 Hz/s) and clock error (up to 10 ppm). Noise-free and faulty radios: [HARDWARE_UNCERTAINTY](HARDWARE_UNCERTAINTY.md).

The reference in Python is phase 2's "50 symbols/s, long": 1190 tones, 448 bits, 29.9 s with its answer. Unchanged and still in place.

## Sensitivity: C against Python

<!-- table sense -->

| Receiver | whole burst decoded, 90 % | 90 % interval | found, 90 % | code alone, against the first row of C |
|---|---:|---:|---:|---:|
| Python reference, K = 9, 1/3 | 21.6 | 21.5–21.7 | 20.2 | – |
| K = 9, 1/3, 64 rows (measured everywhere) | 21.4 | 21.3–21.5 | 20.4 | +0.00 dB |
| K = 9, 1/3, 96 rows | 21.4 | 21.3–21.5 | 20.4 | -0.02 dB |
| K = 9, 1/3, 48 rows | 21.4 | 21.4–21.5 | 20.4 | +0.06 dB |
| K = 9, 1/3, 48 rows, four-bit soft values | – | – | – | +0.09 dB |
| K = 9, 1/2, 64 rows | 21.6 | 21.6–21.7 | 20.3 | +0.24 dB |
| K = 9, 1/2, 48 rows | 21.7 | 21.7–21.8 | 20.3 | +0.36 dB |
| K = 7, 1/3, tail-biting, 64 rows | 21.6 | 21.5–21.7 | 20.4 | +0.27 dB |
| K = 7, 1/3, tail-biting, 48 rows | 21.6 | 21.6–21.7 | 20.4 | +0.28 dB |
| K = 7, 1/2, tail-biting (FP3.1's polynomials) | 21.8 | 21.7–21.9 | 20.4 | +0.50 dB |
| FP3.1's own decoder, unchanged, two blocks | – | – | – | +0.83 dB |

<!-- end -->

The reference finds bursts from recordings held in memory with the whole front at once; the C receiver decides as it goes, in 8-bit samples and with sums of one byte.

**At 1 Hz the C receiver lies behind Python by more than the 0.5 dB aimed at.** Where it comes from, and a better measurement of it: [REVIEW_QUESTIONS, part 8](REVIEW_QUESTIONS.md#8-slow-fading-why-c-lies-behind-python).

<!-- table fading -->

| Fading at 433.5 MHz | Python | C, K = 9 1/3 | C, 48 rows | C, K = 7 1/3 | C, K = 7 1/2 |
|---|---:|---:|---:|---:|---:|
| 1 Hz, walking | 26.1 | 27.2 | 27.2 | 27.2 | 27.1 |
| 10 Hz, 25 km/h | 23.2 | 23.6 | 23.6 | 23.9 | 23.9 |
| 36 Hz, 90 km/h | 25.3 | 25.1 | 25.2 | 25.2 | 25.7 |
| 72 Hz, 180 km/h | 27.2 | 27.6 | 27.7 | 27.7 | 28.5 |

<!-- end -->

## The same samples through both

60 bursts a line. "Place" and "carrier" are the error of the burst's found start and frequency.

<!-- table parity -->

| Level, dB-Hz | fading | place, C / Python, ms | carrier, C / Python, Hz | wrong coded bits, C / Python | same hard bits | soft values, correlation | information a bit, C / Python | decoded, C / Python |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 19.5 | steady | 1.3 / 1.3 | 7.8 / 9.0 | 25.8 % / 25.8 % | 84.3 % | 0.861 | 0.23 / 0.25 | 0 % / 0 % |
| 21.0 | steady | 1.1 / 1.3 | 6.1 / 8.4 | 18.4 % / 18.2 % | 89.2 % | 0.921 | 0.42 / 0.43 | 47 % / 60 % |
| 22.5 | steady | 0.9 / 0.9 | 4.4 / 7.7 | 11.3 % / 10.8 % | 93.2 % | 0.956 | 0.62 / 0.64 | 98 % / 97 % |
| 25.0 | steady | 0.9 / 0.6 | 4.1 / 8.5 | 3.1 % / 2.8 % | 97.9 % | 0.979 | 0.88 / 0.90 | 100 % / 100 % |
| 30.0 | steady | 0.6 / 0.4 | 2.2 / 8.3 | 0.0 % / 0.0 % | 100.0 % | 0.991 | 1.00 / 1.00 | 100 % / 100 % |
| 60.0 | steady | 0.4 / 2.2 | 1.9 / 9.1 | 0.0 % / 1.4 % | 98.6 % | 0.848 | 1.00 / 0.92 | 100 % / 100 % |
| 26.0 | 1 Hz | 0.6 / 0.8 | 4.2 / 8.4 | 7.7 % / 7.7 % | 96.0 % | 0.975 | 0.74 / 0.68 | 90 % / 93 % |
| 26.0 | 36 Hz | 1.0 / 1.5 | 15.4 / 17.5 | 13.4 % / 13.9 % | 90.3 % | 0.930 | 0.56 / 0.48 | 100 % / 97 % |
| 40.0 | 36 Hz | 0.8 / 0.7 | 13.2 / 14.8 | 0.1 % / 0.1 % | 99.8 % | 0.994 | 0.99 / 0.98 | 100 % / 100 % |

<!-- end -->

The result stands 0.28 s after the last tone, decoding included.

## K = 7 or K = 9

The last column of the first table compares the codes alone, on equal soft values, thousands of messages a level. What they cost in the radio: [RESOURCES](RESOURCES.md).

* **Measured everywhere on these pages: K = 9, rate 1/3, tail-biting, 64 rows of memory.** More rows gain nothing that can be measured.
* **Proposed for the radio: the same code with 48 rows and four-bit soft values.** 3,188 bytes instead of 4,364, as many as K = 7 needs, for about a tenth of a dB.
* K = 7 costs a few tenths of a dB and saves three quarters of the decoding time, but no memory against that.
* FP3.1's present decoder as it is, in two blocks, costs the most, because it must begin and end twice.

## Whole transactions

Two stations run the service that the firmware would run. The time is counted from the operator's key to the confirmation. Both ways share one path and its fading.

<!-- table transactions -->

| Plan (all of it, answer included) | confirmed, 90 % | delivered, 90 % | latest confirmation | delivered, sender told “unknown” | exchanges | wrong text | shown twice | false confirmation |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| text 20 s | 22.9 | 22.9 | 18.6 s | 0 | 750 | 0 | 0 | 0 |
| text 25 s | 22.3 | 22.3 | 24.3 s | 2 | 750 | 0 | 0 | 0 |
| text 27 s | 22.0 | 22.0 | 26.5 s | 2 | 750 | 0 | 0 | 0 |
| text 30 s | 21.7 | 21.7 | 29.9 s | 3 | 750 | 0 | 0 | 0 |
| text 30 s, ordinary first | 22.0 | 22.0 | 29.6 s | 1 | 750 | 0 | 0 | 0 |
| position 10 s | 22.1 | 22.1 | 9.7 s | 1 | 750 | 0 | 0 | 0 |
| position 15 s | 21.3 | 21.2 | 14.8 s | 37 | 750 | 0 | 0 | 0 |
| position 20 s | 21.2 | 21.1 | 19.8 s | 41 | 750 | 0 | 0 | 0 |
| position 27 s | 21.3 | 21.2 | 26.9 s | 44 | 750 | 0 | 0 | 0 |
| telemetry 15 s | 21.8 | 21.8 | 14.8 s | 2 | 750 | 0 | 0 | 0 |
| telemetry 20 s | 21.4 | 21.4 | 19.9 s | 24 | 750 | 0 | 0 | 0 |
| text 27 s, 100 ms every 5 s | 22.0 | 22.0 | 26.0 s | 1 | 750 | 0 | 0 | 0 |
| text 27 s, 100 ms every 2.5 s | 22.1 | 22.1 | 26.0 s | 1 | 750 | 0 | 0 | 0 |
| text 27 s, 100 ms every 1.5 s | 22.2 | 22.2 | 26.0 s | 0 | 750 | 0 | 0 | 0 |
| text 27 s, 60 ms every 2.5 s | 22.0 | 22.0 | 26.2 s | 1 | 750 | 0 | 0 | 0 |

<!-- end -->

* **"Unknown" is what the sender reads when the answer is lost.** The message may be there. It is never called failed, and never confirmed without the answer to this very message.
* **A position gains nothing beyond 15 to 20 s.** There the answer, 144 tones, is what fails first: about one exchange in twenty at these levels ends with a delivered message and "unknown".
* "Ordinary first" means: 2.9 s for the ordinary message and its receipt, then the 27 s format. It ends within 30 s.
* Pauses are gaps in the carrier in which the operator's key could be looked at. The receiver is not told. **Whether the radio can do it is open.**

<!-- table transactions_fading -->

| Confirmed, 90 %, dB-Hz | 1 Hz | 10 Hz | 36 Hz |
|---|---:|---:|---:|
| text 30 s | 27.3 | 23.9 | 25.5 |
| text 30 s, ordinary first | 27.5 | 24.2 | 26.2 |
| position 15 s | 26.9 | 22.9 | 24.6 |
| text 27 s | 27.7 | – | 26.0 |
| position 20 s | 26.0 | – | 24.9 |
| telemetry 15 s | 27.6 | – | 25.8 |
| telemetry 20 s | 26.2 | – | 24.9 |

<!-- end -->

Around 1 Hz (walking) a fade lasts longer than the code reaches; around 10 Hz it is the kindest. 36 Hz is 90 km/h at 433.5 MHz.

## The answer

<!-- table answer -->

| Answer heard, 90 %, dB-Hz | steady | 1 Hz | 36 Hz |
|---|---:|---:|---:|
| C | 20.6 | 22.9 | 23.4 |
| Python | 20.1 | 22.6 | 23.2 |

False answers: **0 in 33,600** windows (noise, other pair, other message, random tones).

<!-- end -->

## Strong signals

<!-- table strong -->

| Confirmed at | 28 dB-Hz | 36 dB-Hz | 46 dB-Hz | 56 dB-Hz | 72 dB-Hz |
|---|---:|---:|---:|---:|---:|
| text 30 s, ordinary first, steady | 100 % | 100 % | 100 % | 100 % | 100 % |
| text 30 s, ordinary first, 36 Hz fading | 97 % | 100 % | 100 % | 100 % | 100 % |
| position 15 s, steady | 100 % | 100 % | 100 % | 100 % | 100 % |
| position 15 s, 36 Hz fading | 100 % | 100 % | 100 % | 100 % | 100 % |

| One burst, steady, at | 24 | 30 | 40 | 50 | 60 | 70 | 80 | 100 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| found | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % |
| decoded | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % |

<!-- end -->

An early version lost one message in thirty at 60 dB-Hz: full sums at neighbouring places, and the wrong one won. Since then a strong burst is placed by its power (`place()`), and a test watches it.

## Lost samples

<!-- table gaps -->

| Samples lost inside a 1190-tone burst | decoded, 90 % | cost | decoded at 40 dB-Hz |
|---|---:|---:|---:|
| none | 21.5 | +0.0 dB | 100 % |
| 1 of 32 ms | 21.6 | +0.1 dB | 100 % |
| 10 of 32 ms | 21.6 | +0.0 dB | 100 % |
| 40 of 32 ms | 21.8 | +0.2 dB | 100 % |
| 3 of 0.5 s | 21.6 | +0.1 dB | 100 % |
| 1 of 1.9 s | 21.7 | +0.2 dB | 100 % |
| 1 of 32 ms in the front | 21.7 | +0.2 dB | 100 % |
| 1 of 0.5 s in the front | 21.9 | +0.4 dB | 100 % |
| 1 of 2.5 s | – | **never 90 %** | 0 % |
| 1 of 32 ms, length unknown | – | **never 90 %** | 0 % |
| 1 of 32 ms, not told at all | – | **never 90 %** | 56 % |

<!-- end -->

**A block that disappears without a word costs about every second message even at 40 dB-Hz, and most weak ones.** Reported gaps of up to 2 s cost 0.4 dB at most. The receiver does not follow the clock within a burst; it relies on the count of samples. So the firmware must report every gap with its length. It can: every half of the ring has its time stamp.

## What it takes for a signal

<!-- table false -->

| On the channel | level, dB-Hz | hours | taken for a burst, an hour | receiver busy with it | taken for a message (16 pairs) | false answers |
|---|---:|---:|---:|---:|---:|---:|
| noise | – | 20.0 | 2.8 | 0.17 % | 0 | 0 of 21600 |
| M17-like | 60 | 5.0 | 3.0 | 0.33 % | 0 | 0 of 5400 |
| HD-like | 60 | 5.0 | 2.0 | 0.14 % | 0 | 0 of 5400 |
| M17-like | 40 | 5.0 | 1.4 | 0.09 % | 0 | 0 of 5400 |
| voice-like FM | 60 | 5.0 | 0.2 | 0.05 % | 0 | 0 of 5400 |
| drifting carrier | 40 | 5.0 | 2.8 | 0.54 % | 0 | 0 of 5400 |
| tone FM | 50 | 5.0 | 1.6 | 0.37 % | 0 | 0 of 5400 |
| other people's LRD | 30 | 5.0 | 170.2 | 73.36 % | 0 | 0 of 5400 |

<!-- end -->

* "Other people's LRD": the front is the same for all, so the receiver follows the burst and then finds that the checksum belongs to another pair. What that costs: [EARLY_REJECTION](EARLY_REJECTION.md).
* A message is accepted with a 24-bit checksum tied to the pair. With 8 pairs, a random burst passes once in two million.

## Ordinary M17Link beside it

FP3.1's own modem, framer and receiver, compiled for this computer, listen to the same samples.

<!-- table ordinary -->

| Between the M17 packets | level, dB-Hz | packets sent | lost | wrong | messages that nobody sent | false sync words, all rejected |
|---|---:|---:|---:|---:|---:|---:|
| noise | – | 120 | 0 | 0 | 0 | 12356 |
| 50-symbol/s bursts | 22 | 120 | 0 | 0 | 0 | 16654 |
| 50-symbol/s bursts | 30 | 120 | 0 | 0 | 0 | 13560 |
| 50-symbol/s bursts | 40 | 120 | 0 | 0 | 0 | 7846 |
| 50-symbol/s bursts | 50 | 120 | 0 | 0 | 0 | 9886 |
| 50-symbol/s bursts | 60 | 120 | 0 | 0 | 0 | 12469 |
| 50-symbol/s bursts | 80 | 120 | 0 | 0 | 0 | 8444 |

<!-- end -->

M17 packets only. HD traffic was tried in the other direction: it does not open the LRD receiver for long (table above).

## S1's capture format

`experiments/from_capture.py` runs the compiled receiver over an LRD-CAPTURE-V1 folder: blocks of 256, gaps from the time stamps. Tried: a synthetic capture with a burst and a gap inside (decoded), S1's own examples (run through), a wrong sample rate (refused). S1's validator accepts the synthetic one. **No capture from a radio exists.**

## What was not shown

* Anything on a radio. HD traffic between bursts for the ordinary receiver. Two bursts at once. Radios with clocks worse than 10 ppm.
* The reviewer's findings, ten faults mostly in the service around the receiver, are repaired, each with a test (`tests/test_service.py`, `tests/test_rx.py`). A second review did not take place.
