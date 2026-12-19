# DM32 transmitter characterisation: exact IQ recording requirements

Purpose: measure what the DM32-UV (RC1) actually transmits (deviation scale, pulse shape, modulation index, symbol
clock, carrier offset and drift, preamble/sync timing) so that a receiver model can be fitted on facts. Used offline by
`sdr/research/coherent/characterize.py` (PR #33, research only). **Recording only: no Pluto transmission, no Telegram,
no gateway.** The radio transmitting is the operator's own licensed DM32 doing its normal M17 transmission.

## RF path (R1 class, see HARDWARE_VALIDATION_MATRIX.md)

* DM32 → attenuated cable/dummy-load path → Pluto RX. Total attenuation such that the received level is about
  −50 … −40 dBm at the Pluto port and **never above the Pluto's maximum input**; verify with the first recording
  (peak ≤ −6 dBFS, `clipped_values = 0`). Do not use an over-the-air path for this series (multipath would be mixed
  into the measurement).
* DM32 power set to the lowest level that gives CNR ≥ 30 dB (12.5 kHz) at the receiver; repeat at the highest level
  only with enough attenuation (power-dependent distortion is one of the questions).
* Pluto: manual gain (no AGC; record the gain), RX sample rate 1,000,000 S/s, RF bandwidth 200 kHz, LO at channel −50 kHz
  (channel +50 kHz from the LO, the laboratory setup), and **no frequency correction** applied (record the Pluto
  correction field as 0). Repeat the P1 series once with the LO exactly on the channel +20 kHz to separate LO leakage.
* Do not run the gateway or any process that writes Pluto attributes during recording.

## Recordings (one SigMF file each; ci16 or cf32, `m17link record` or the lab script)

| ID | Content | Duration / count | Why |
|---|---|---|---|
| N0 | noise only (DM32 off), start and end of the session | 10 s each | noise floor, passband shape, LO spike |
| P1 | DM32 M17 packet, **known text of the maximum 800+ bytes** (25–33 frames), fixed seed text | ≥ 30 bursts | frame/clock statistics over ≥ 1 s |
| P2 | short SMS (≈ 20 bytes) | ≥ 50 bursts | preamble/sync/LSF timing, power ramp |
| V1 | voice stream with Codec 2 3200, spoken test pattern, fixed content | ≥ 20 transmissions of 5 s | continuous-stream deviation and clock |
| V2 | voice with GPS/data slots if used | 10 × 5 s | LICH/data slot behaviour |
| T1 | warm vs cold: first 5 min after power-on, then again after 30 min of repeated TX | 5 + 5 min | carrier drift and deviation vs temperature |
| L1 | power levels (low, medium, high) of P1 | ≥ 15 bursts each | PA distortion, ramp shape |
| F1 | channel offsets ±3 kHz of the nominal (if the operator can retune) | ≥ 10 bursts each | CFO accuracy |

Each transmission is separated by ≥ 2 s of silence; a recording starts ≥ 1 s before and ends ≥ 1 s after.

## Metadata (required in the SigMF `global`/captures; the tool refuses files without it)

centre and LO frequency, sample rate, RX gain mode and value, RF bandwidth, Pluto serial/hostname, pyadi-iio version,
DM32 firmware (RC1 + commit), DM32 power setting, attenuation (dB), cable, temperature if known, the exact transmitted
text/bytes (as a sidecar `.expect.json`), start time (UTC), and `clipped_values` (must be 0).

## Acceptance of a recording

CNR ≥ 25 dB in P1/P2/V1 (the tool prints it), peak ≤ −6 dBFS, no discontinuities (`dropped_samples = 0`), the known text
decodes with the production `modem` receiver (proves the recording is usable), files hashed (`sha256sum`) and the hashes
listed in the session note. **Private recordings are not committed to the repository**: keep them off-repo and send the
analysis output (`characterize` JSON) and the hashes.

## What the analysis answers

Deviation scale (Hz per symbol level) and its spread; the effective pulse (RRC roll-off / truncation); modulation index;
symbol-clock offset in ppm and its drift over a burst and over temperature; CFO and drift; preamble/sync alignment
jitter; amplitude ramp; residual vs the ideal CPM model. These decide whether a coherent receiver model (PR #33,
synthetic-only so far) matches the real transmitter. Until then coherent stays research-only.
