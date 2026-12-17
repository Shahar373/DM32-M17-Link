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
  value is whether RSS is flat or creeping after the 15 rebuilds. The run's JSON holds `rss_mb_first_last_max` and a
  per-interval `rss_mb` series; **requested from the operator: that series (first/last/max and the intervals)**. A
  plateau after the first rebuilds means no leak; monotonic growth would. Decision deferred until the series is seen.
- **Maximum lag 0.363 s.** `max_lag_s` is "how far behind its deadline the pacing loop fell". With 7.95 mean / 9.5 ms
  p99 block latency and 0 dropped blocks the steady state is not the cause; the plausible cause is the 15 injected
  discontinuities (a decoder rebuild plus AFC re-acquisition) and the in-process generator sharing the one core.
  The lag **recovered** (no dropped samples, 256/256 clean). It is below one M17 frame group but above a frame (40 ms),
  so it matters for end-to-end latency, not correctness. Not proven; the per-interval `max_lag_s` would show whether
  it occurs only in rebuild intervals.
- Thermal: 53.2 C and no throttling after 10 minutes at 19 % of one core: no concern at this load.

## Use for the coherent-receiver feasibility question

The research branch (`sdr/research/coherent/`, not merged here) uses these numbers: the Pi figures are the **real-time budget**, not a measurement of the
coherent prototype. The prototype is HOST-only and unmeasured on the Pi; a Pi estimate would only be a scaling of host
time by roughly 1.6 to 1.9 (the HOST/Pi ratio of the existing receivers above), which is an indication, not a result.
