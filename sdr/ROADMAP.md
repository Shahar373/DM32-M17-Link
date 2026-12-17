# SDR modem roadmap (S0–S17)

This file tracks the SDR modem layer on branch `feature/sdr-modem`. The repository roadmap is `ROADMAP.md` at the
root; this file does not replace it.

Labels:

| Label | Meaning |
|---|---|
| NOT_IMPLEMENTED | not written |
| IMPLEMENTED | code exists and has tests |
| SYNTHETIC_VERIFIED | measured on generated IQ |
| FILE_REPLAY_VERIFIED | measured on recorded IQ files |
| HOST_VERIFIED | run on the development host (x86_64) |
| ARM64_CI_VERIFIED | run on the GitHub ARM64 runner (not a Raspberry Pi) |
| PI_VERIFIED | run on a Raspberry Pi |
| HARDWARE_VERIFIED | run with real RF hardware |
| BLOCKED | waiting for something outside this session |

No stage is PI_VERIFIED or HARDWARE_VERIFIED. No hardware was used in this session.

| Stage | Content | State | Evidence | Next |
|---|---|---|---|---|
| S0 | Audit of the receive chain, gateway use, risks | IMPLEMENTED | `docs/AUDIT.md` (A1–A11) | — |
| S1 | Baseline measurements of the existing decoder | SYNTHETIC_VERIFIED | `results/sweeps/*` (receiver `baseline`) | — |
| S2 | M17 compatibility, golden vectors, independent reference encoder | SYNTHETIC_VERIFIED, HOST_VERIFIED | `m17ref.py`, `compat-check` (25 checks), `docs/M17_COMPATIBILITY_MATRIX.md` | on-air interop with a DM32 and another M17 implementation (SDR-PL-12) |
| S3 | Packaging (`pyproject.toml`, `m17link-sdr` entry point, extras) | HOST_VERIFIED, ARM64_CI_VERIFIED | clean venv install, `doctor` | install on a Pi (SDR-PL-10) |
| S4 | Synthetic channel (CNR, CFO, SRO, fading, multipath, adjacent and co-channel, dropouts, DC, IQ imbalance, clipping, phase noise, chunking) | IMPLEMENTED | `channel.py`, `sweep.py`, deterministic seeds | — |
| S5 | CFO, timing and sensitivity analysis | SYNTHETIC_VERIFIED | `docs/RECEIVER_DSP.md`, `results/estimators` | — |
| S6 | Receiver improvements: AFC, per-bin background, 6 kHz channel filter | SYNTHETIC_VERIFIED | before/after sweeps, n=100 per point | confirm on air (SDR-PL-05, -06) |
| S7 | Pluto HAL (read-only inspection) and a fake IIO device | IMPLEMENTED | `hw/pluto.py`, `hw/fakeiio.py`, 41 tests | SDR-PL-01…04 |
| S8 | Half-duplex state machine (RX→TX→RX, fail-closed) | IMPLEMENTED | `hw/halfduplex.py`, tests with the fake device | switching latency (SDR-PL-14); gateway wiring |
| S9 | Telemetry (validated schema, `rssi_dbm` honestly `None`) | IMPLEMENTED | `telemetry.py`, `examples/telemetry_example.json` | calibrated power (SDR-PL-08) |
| S10 | Channel activity (IDLE / M17 / OTHER, stale means busy) | SYNTHETIC_VERIFIED | `activity.py` tests | thresholds on air (SDR-PL-07) |
| S11 | Voice: frame-number ordering, duplicates, untrusted frames, late entry | SYNTHETIC_VERIFIED | `voice.py`, golden Codec 2 loopback (bit-exact) | on-air voice with a DM32 (SDR-PL-13) |
| S12 | Offline TX waveform validation (ramp, back-off, spectrum) | SYNTHETIC_VERIFIED | `modem_tx.py`, `docs/TX_WAVEFORM.md`, `results/waveform` | spectrum analyser into a dummy load (SDR-PL-15, class T) |
| S13 | IQ record and replay (SigMF ci16/cf32/ci8/cu8), calibration report | IMPLEMENTED, SYNTHETIC_VERIFIED | `replay`, `analyze --psd`, `calibration-report`, `run --record` | FILE_REPLAY on operator recordings (not committed: private) |
| S14 | Benchmarks (throughput and real-time pacing) | HOST_VERIFIED | `results/bench` (HOST x86_64) | Pi 4/5 (SDR-PL-10). ARM64 CI numbers are not Pi numbers |
| S15 | Gateway integration contract and hand-off | IMPLEMENTED | `docs/GATEWAY_INTEGRATION_CONTRACT.md`, `docs/GATEWAY_SESSION_HANDOFF.md`, `examples/` | gateway session (G1–G9) |
| S16 | Reliability and endurance (1 h accelerated, 1 h real time) | SYNTHETIC_VERIFIED, HOST_VERIFIED | `results/endurance` | 24 h on a Pi with a live SDR (SDR-PL-11) |
| S17 | Documentation and the hardware test package | IMPLEMENTED | `docs/HARDWARE_VALIDATION_MATRIX.md`, `docs/LAB_VALIDATION_HE.md`, `docs/INSTALL_HE.md` | operator runs SDR-PL-01…15 |


### Receiver performance (branch `feature/sdr-rx-performance`)

| Stage | Content | State | Evidence | Next |
|---|---|---|---|---|
| S18 | Runtime fallback: modem → baseline on constructor or `feed` failure, `RECEIVER_FALLBACK` event, `status()["receiver"]` | IMPLEMENTED, HOST_VERIFIED | `runner.py`, `tests/test_runner_fallback.py` | gateway adopts contract §2a |
| S19 | Coherent demodulator assessment (CPM h=1/3 trellis, PSP, coded comparison) | SYNTHETIC_VERIFIED (assessment only) | `docs/COHERENT_DEMOD_ASSESSMENT.md`, `results/demod_study` | physical recordings, then an offline prototype |
| S20 | Multipath and fast-fading analysis | SYNTHETIC_VERIFIED | `docs/MULTIPATH_FADING.md`, `results/multipath_study`, `results/compare` | recordings from a mobile station |
| S21 | Paired receiver comparison (exact McNemar, threshold CNR, failure modes, regression gate) | IMPLEMENTED, HOST_VERIFIED | `compare.py`, `tests/test_compare.py`, `results/compare/COMPARE.md` | run in CI on every sweep change |
| S22 | Raspberry Pi receive-only validation package | IMPLEMENTED; stage A HOST_VERIFIED, not run on a Pi | `pi/rx_validate.sh`, `pi/README_HE.md`, `tests/test_pi_package.py` | operator runs it on a Pi (PI_VERIFIED, then HARDWARE) |
| S23 | Per-device calibration: aggregation, sign check, suggested settings (host files only) | IMPLEMENTED, SYNTHETIC_VERIFIED | `calibration.py`, `docs/FREQUENCY_CALIBRATION.md`, `tests/test_calibration.py` | SDR-PL-05 recordings |
| S24 | Review of `rx_rf_bandwidth` 400 kHz (G6) | MODEL only; no default changed | `docs/RF_BANDWIDTH_REVIEW.md`, `benchmarks/rf_bw_model.py` | SDR-PL-04 noise-floor PSD at 200/250/400 kHz |

## What would move the numbers next

1. **A coherent 4FSK demodulator in the core** (integration proposal P2). The modem gains only 0.5–1 dB in CNR because
   the FM discriminator is non-coherent. The assessment (S19) measured 2.7–2.9 dB uncoded and about 2 dB coded with
   hard output, SYNTHETIC. Recommendation: offline prototype first, `core/` only after physical recordings.
2. **An equaliser or diversity for long multipath.** Both receivers fail at 200 µs / −3 dB; it is a channel limit for
   the discriminator (S20). Repetition at the application layer is the cheapest fix for fading losses.
3. **Per-device calibration from SDR-PL-05.** It narrows the AFC search and moves the channel off the band edge.

## S25 - experimental coherent receiver (research branch `feature/sdr-coherent-research`)

Offline prototype in `sdr/research/coherent/` (never imported by production). SYNTHETIC: about 3 dB over the modem at 50 % success,
robust to CFO / audio-path filter / clock error, no false payloads; weak points are acquisition below Es/N0 9 dB and a deviation mismatch above 5 %.
The earlier 3-5 % PSP floor did not reproduce with the real FEC chain. `L = 2` reduced state fails; M = 16 survivors lose nothing measurable.
Next, and blocked on the operator: high-SNR DM32 recordings (`DM32_RECORDING_CHECKLIST_HE.md`) -> `coherent.characterize`. See `docs/COHERENT_RESEARCH.md`.
