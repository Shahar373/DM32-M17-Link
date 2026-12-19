# Common sample rate: 1.0 versus 1.2 MS/s

Labels: SYNTHETIC, FILE_REPLAY and HOST timing (x86_64). **No hardware.** Reproduce: `python -m m17link_sdr.rate_study`
(`sdr/results/rate_study/rate_study.json`). Tests: `sdr/tests/test_floor_validate.py`.

## The question
The laboratory bridge receives at 1.0 MS/s and transmits at 1.2 MS/s. A common rate would remove the sample-rate write
between RX and TX. Which rate, and what does it cost?

## What the 1669 ms TX figure can and cannot say
The lab TX function contains **1100 ms of intentional sleeps** (operator). One burst is 242 000 padded samples, which at
1.2 MS/s is 201.7 ms on the air. So 1100 + 202 = **about 1302 ms of the 1669 ms is the sleeps and the airtime; at most
about 367 ms is left for everything else** (encoding, filling the buffer, attribute writes, the two sample-rate writes,
the RX re-arm). That 367 ms is an *upper bound* on the sample-rate switching, not a measurement of it: the switching
time is **not measured**. Do not attribute the 1669 ms to switching. A hardware timing of the two `sample_rate` writes
alone (receive-only and TX-idle, with the lab script's marks) is needed.

## Receive side, same channel model (200 kHz RF bandwidth, channel +50 kHz from the LO, 30 single-message trials per cell)

| | 1.0 MS/s | 1.2 MS/s |
|---|---|---|
| decode at CNR 12 / 8 / 6 dB (12.5 kHz) | 30/30, 29/30, 20/30 | 30/30, 28/30, 15/30 |
| FFT size, bin width | 2048, 488 Hz | 4096, 293 Hz |
| passband reference bins | 355 | 607 |
| idle noise: busy segments, IDLE share | 0 %, 100 % | 0 %, 100 % |
| time to first IDLE after start | 16 ms | 31 ms |
| CPU per signal second (HOST) | 0.080 s | 0.108 s (+35 %) |
| SigMF replay of the same burst through `modem` | decoded | decoded |
| burst airtime for one short message | 0.162 s | 0.162 s |

At CNR 6 dB 1.2 MS/s decoded fewer (15 vs 20 of 30; independent samples of 30, not a significant difference by itself,
and the paired comparison was not run); at 8 dB and above they are equal. CPU is 35 % higher at 1.2 MS/s, which matters
on a Pi 5 at the 16 % baseline (1.0 MS/s modem, measured in Stage A): about 22 % expected at 1.2, **not measured**.

## Recommendation (no hardware evidence yet)
* RX stays at **1.0 MS/s** (the only rate physically verified for reception, and cheaper).
* A common rate is possible only at 1.0: TX at 1.0 MS/s has **not** been verified on a Pluto (the FIR chain must lock for
  TX too, since 1.0 MS/s is below the 2.083 MS/s the device lists); the lab proved TX at 1.2 only. Receiving at 1.2 MS/s
  is also unverified.
* Hardware checks needed before any change (receive-only plus one supervised TX into a dummy load, by the operator):
  (a) time the two `sample_rate` writes and the RX re-arm separately; (b) TX at 1.0 MS/s: spectrum and a DM32 decode;
  (c) RX at 1.2 MS/s: `floor_validate` and decode.
Until those, keep RX 1.0 / TX 1.2.
