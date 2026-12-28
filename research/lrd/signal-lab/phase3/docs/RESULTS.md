<!-- SPDX-License-Identifier: MIT -->
# Results

**SIMULATION and HOST. Nothing here was measured on a radio.** Levels are C/N0 in dB-Hz. Thresholds are 90 % points. Each simulated path has its own carrier error (up to ±1 kHz), drift (up to 1 Hz/s) and clock error (up to 10 ppm). Noise-free and faulty radios: [HARDWARE_UNCERTAINTY](HARDWARE_UNCERTAINTY.md).

The reference in Python is phase 2's "50 symbols/s, long": 1190 tones, 448 bits, 29.9 s with its answer. Unchanged and still in place.

## Sensitivity: C against Python

<!-- table sense -->

<!-- end -->

The reference finds bursts from recordings held in memory with the whole front at once; the C receiver decides as it goes, in 8-bit samples and with sums of one byte.

<!-- table fading -->

<!-- end -->

## The same samples through both

60 bursts a line. "Place" and "carrier" are the error of the burst's found start and frequency.

<!-- table parity -->

<!-- end -->

The result stands 0.28 s after the last tone, decoding included.

## K = 7 or K = 9

The last column of the first table compares the codes alone, on equal soft values, thousands of messages a level. What they cost in the radio: [RESOURCES](RESOURCES.md).

* **Chosen: K = 9, rate 1/3, tail-biting, 64 rows of memory.** More rows gain nothing that can be measured.
* K = 7 costs a few tenths of a dB and saves 1,176 bytes of working memory and three quarters of the decoding time. It is the choice if LRD must own its memory.
* FP3.1's present decoder as it is, in two blocks, costs the most, because it must begin and end twice.

## Whole transactions

Two stations run the service that the firmware would run. The time is counted from the operator's key to the confirmation. Both ways share one path and its fading.

<!-- table transactions -->

<!-- end -->

* **"Unknown" is what the sender reads when the answer is lost.** The message may be there. It is never called failed, and never confirmed without the answer to this very message.
* **A position gains nothing beyond 15 to 20 s.** There the answer, 144 tones, is what fails first: about one exchange in twenty at these levels ends with a delivered message and "unknown".
* "Ordinary first" means: 2.9 s for the ordinary message and its receipt, then the 27 s format. It ends within 30 s.
* Pauses are gaps in the carrier in which the operator's key could be looked at. The receiver is not told. **Whether the radio can do it is open.**

<!-- table transactions_fading -->

<!-- end -->

Around 1 Hz (walking) a fade lasts longer than the code reaches; around 10 Hz it is the kindest. 36 Hz is 90 km/h at 433.5 MHz.

## The answer

<!-- table answer -->

<!-- end -->

## Strong signals

<!-- table strong -->

<!-- end -->

An early version lost one message in thirty at 60 dB-Hz: full sums at neighbouring places, and the wrong one won. Since then a strong burst is placed by its power (`place()`), and a test watches it.

## Lost samples

<!-- table gaps -->

<!-- end -->

**A block that disappears without a word ends the message at any level.** The receiver does not follow the clock within a burst; it relies on the count of samples. So the firmware must report every gap with its length. It can: every half of the ring has its time stamp.

## What it takes for a signal

<!-- table false -->

<!-- end -->

* "Other people's LRD": the front is the same for all, so the receiver follows the burst and then finds that the checksum belongs to another pair.
* A message is accepted with a 24-bit checksum tied to the pair. With 8 pairs, a random burst passes once in two million.

## Ordinary M17Link beside it

FP3.1's own modem, framer and receiver, compiled for this computer, listen to the same samples.

<!-- table ordinary -->

<!-- end -->

M17 packets only. HD traffic was tried in the other direction: it does not open the LRD receiver for long (table above).

## S1's capture format

`experiments/from_capture.py` runs the compiled receiver over an LRD-CAPTURE-V1 folder: blocks of 256, gaps from the time stamps. Tried: a synthetic capture with a burst and a gap inside (decoded), S1's own examples (run through), a wrong sample rate (refused). S1's validator accepts the synthetic one. **No capture from a radio exists.**

## What was not shown

* Anything on a radio. HD traffic between bursts for the ordinary receiver. Two bursts at once. Radios with clocks worse than 10 ppm.
* The reviewer's findings, ten faults mostly in the service around the receiver, are repaired, each with a test (`tests/test_service.py`, `tests/test_rx.py`). A second review did not take place.
