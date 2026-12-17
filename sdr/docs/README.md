# SDR modem documentation (`sdr/docs`)

These documents cover the SDR modem layer added on branch `feature/sdr-modem`. The SDR receiver and Telegram notifier
documentation that already existed in the repository is unchanged.

Every number here comes with a label:

| Label | Meaning |
|---|---|
| SYNTHETIC | generated IQ |
| HOST | the development host (x86_64) |
| ARM64_CI | the GitHub ARM64 runner, which is not a Raspberry Pi |
| HARDWARE | real RF hardware. No hardware was used on this branch, so no document uses this label for a result. |

| Document | For | Content |
|---|---|---|
| [INSTALL_HE.md](INSTALL_HE.md) | operator (Hebrew) | installation, `doctor`, first checks |
| [LAB_VALIDATION_HE.md](LAB_VALIDATION_HE.md) | operator (Hebrew) | physical tests SDR-PL-01…15, step by step |
| [ENGINEERING_REPORT_HE.md](ENGINEERING_REPORT_HE.md) | owner (Hebrew) | engineering report: what was done, measured and not verified |
| [HARDWARE_VALIDATION_MATRIX.md](HARDWARE_VALIDATION_MATRIX.md) | operator, reviewer | test classes R0/R1/T, SDR-PL-01…15, mapping to the gateway's PL/SP/DM checks |
| [GATEWAY_INTEGRATION_CONTRACT.md](GATEWAY_INTEGRATION_CONTRACT.md) | gateway session | API, events, telemetry schema, TX rules, safety |
| [GATEWAY_SESSION_HANDOFF.md](GATEWAY_SESSION_HANDOFF.md) | gateway session | changes G1–G9 with evidence |
| [RECEIVER_DSP.md](RECEIVER_DSP.md) | developer | receiver design, before/after measurements, estimator accuracy |
| [PERFORMANCE.md](PERFORMANCE.md) | developer | throughput, real-time, endurance, Pi procedure |
| [TX_WAVEFORM.md](TX_WAVEFORM.md) | developer | offline TX waveform: ramp, back-off, spectrum |
| [M17_COMPATIBILITY_MATRIX.md](M17_COMPATIBILITY_MATRIX.md) | developer | M17 features against the specification and the tests |
| [AUDIT.md](AUDIT.md) | reviewer | audit of the receive chain (A1–A11) |
| [KNOWN_ISSUES.md](KNOWN_ISSUES.md) | everyone | limits and open issues (S1–S19) |
| [INTEGRATION_PROPOSALS.md](INTEGRATION_PROPOSALS.md) | other owners | proposed changes outside `sdr/` |
| [COHERENT_DEMOD_ASSESSMENT.md](COHERENT_DEMOD_ASSESSMENT.md) | developer | coherent (MLSE/PSP) demodulator: math, synthetic gain, go/no-go |
| [MULTIPATH_FADING.md](MULTIPATH_FADING.md) | developer | remaining losses in multipath and fading, by failure mode |
| [RF_BANDWIDTH_REVIEW.md](RF_BANDWIDTH_REVIEW.md) | gateway session, operator | the 400 kHz `rx_rf_bandwidth` proposal (G6): model and measurement plan |
| [FREQUENCY_CALIBRATION.md](FREQUENCY_CALIBRATION.md) | operator, developer | per-device frequency calibration without touching the device |
| [COHERENT_RESEARCH.md](COHERENT_RESEARCH.md) | developer | EXPERIMENTAL offline coherent receiver: three-receiver comparison, sensitivity, cost, diversity (SYNTHETIC) |
| [DM32_RECORDING_CHECKLIST_HE.md](DM32_RECORDING_CHECKLIST_HE.md) | operator (Hebrew) | receive-only recording checklist for characterising the DM32 transmitter |
| [../pi/README_HE.md](../pi/README_HE.md) | operator (Hebrew) | Raspberry Pi receive-only validation package, exact commands |

Machine-readable results are in [`../results`](../results), and the stage status is in [`../ROADMAP.md`](../ROADMAP.md).
The session hand-off is [`../HANDOFF.md`](../HANDOFF.md).
