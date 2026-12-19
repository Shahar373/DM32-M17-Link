# Raspberry Pi 5, Stage A (first physical Pi validation)

Label: **PI_VERIFIED, Stage A: synthetic IQ on a physical Raspberry Pi 5.** No Pluto, no SDRplay, no RF, no antenna.
Figures below were reported by the operator (not measured by the development session); the raw run output stays with
the operator. Nothing here is a statement about RF sensitivity.

## Platform

Raspberry Pi 5 Model B Rev 1.0, 4 GB, host `oldsdr`, Debian 13.4 (Trixie) ARM64, Python 3.13.5, NumPy 2.2.4.
Every step of `sdr/pi/rx_validate.sh` Stage A returned exit code 0; compatibility 25 passed, 0 failed.

## Results

| Item | Pi 5 | HOST x86_64 (dev machine, same benchmark) | HOST / Pi |
|---|---|---|---|
| 250 kS/s baseline, x real time | 26.55 | 43.73 | 1.65 |
| 250 kS/s modem | 17.10 | 33.24 | 1.94 |
| 1 MS/s baseline | 12.04 | 19.14 | 1.59 |
| 1 MS/s modem | 8.28 | 15.01 | 1.81 |

Real time, 1 MS/s modem: CPU 16 % of one core, latency mean 7.953 ms / p95 9.239 / p99 9.535 ms, 0 dropped blocks,
0 dropped samples.

Endurance (602.7 s, real time): CPU 19.1 % of one core; clean text 256/256 exact; dropout text 26/27; accepted damaged
payloads 0; false detections 0; voice events 59/59, voice frames 3875 valid / 0 missing; 15 injected discontinuities
and 15 decoder rebuilds; 32 CRC failures; **peak RSS 392 MB; maximum lag 0.363 s**; post-test 53.2 C, throttling 0x0.

## Reading the memory and lag figures (analysis, partly open)

- **Peak RSS 392 MB.** The synthetic endurance generates IQ **in the same process** (reference encoder, 1 MS/s block
  synthesis, channel impairments). The figure is therefore an **upper bound** for the receiver alone; it is not a
  receiver footprint. It is 10 % of 4 GB, so there is no capacity problem. What is *not* known from a single peak
  value is whether RSS is flat or creeping after the 15 rebuilds. **Operator-reported per-interval series (MB, about
  one sample a minute):** 186.3, 156.8, 298.1, 133.8, 177.3, 173.5, 302.7, 248.7, 187.9, 293.8 (mean 215.9, min 133.8,
  max sampled 302.7; the 392 MB peak fell between samples). It rises and falls with no trend (the last value is below the
  third and the seventh): **no progressive growth, no leak indicated** over 10 minutes. The saw-tooth is what an
  in-process generator allocating and freeing 1 MS/s blocks plus the allocator's release behaviour produces; it was not
  separated from the receiver's own footprint. Ten minutes does not exclude a slow leak: the 1-hour live run
  (SDR-PL-10) is the test for that. Label: PI_VERIFIED (Stage A, synthetic IQ).
- **Maximum lag 0.363 s.** `max_lag_s` is "how far behind its deadline the pacing loop fell". **Operator-reported: the
  maximum cumulative lag was 0.363 s in every interval, including the first.** An identical value in all intervals, with
  no growth, means the lag is **not progressive and not tied to the decoder rebuilds** (my earlier rebuild hypothesis
  is not supported: the first interval has the same value). It behaves like a constant offset of the pacing loop
  (start-up deadline slip of the in-process generator sharing the one core) that is neither accumulated nor recovered;
  with 7.95 mean / 9.5 ms p99 block latency and 0 dropped blocks the receiver itself is not behind. It is above one
  frame (40 ms), so it matters for end-to-end latency accounting, not for correctness. The exact origin (pacing start vs
  generator) is not isolated; a receive-only replay without the generator (`sdr/pi/offline_bench.py`) would separate it.
- Thermal: 53.2 C and no throttling after 10 minutes at 19 % of one core: no concern at this load.

## Use for the coherent-receiver feasibility question

The research branch (`sdr/research/coherent/`, not merged here) uses these numbers: the Pi figures are the **real-time budget**, not a measurement of the
coherent prototype. The prototype is HOST-only and unmeasured on the Pi; a Pi estimate would only be a scaling of host
time by roughly 1.6 to 1.9 (the HOST/Pi ratio of the existing receivers above), which is an indication, not a result.
