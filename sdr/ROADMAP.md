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
| S3 | Packaging (`pyproject.toml`, `m17link-sdr` entry point, extras) | HOST_VERIFIED, ARM64_CI_VERIFIED (once CI passes) | clean venv install, `doctor` | install on a Pi (SDR-PL-10) |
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

## What would move the numbers next

1. **A coherent 4FSK demodulator in the core** (integration proposal P2). The modem gains only 0.5–1 dB in CNR because
   the FM discriminator is non-coherent. This is a `core/` change and needs its own branch.
2. **An equaliser for 200 µs multipath.** Both receivers fail there.
3. **Per-device calibration from SDR-PL-05.** It narrows the AFC search and moves the channel off the band edge.
