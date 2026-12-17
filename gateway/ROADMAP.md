# Vehicle gateway roadmap

**Stage plan:**

- The stage plan of the original brief, G0–G15, and where each stands.
- Status words as in the [validation matrix](docs/hardware/HARDWARE_VALIDATION_MATRIX.md).
- **Nothing is PI_VERIFIED or HARDWARE_VERIFIED yet.**

| Stage | Content | Status |
|---|---|---|
| G0 | Repository survey, reuse matrix, parallel-session boundaries | done ([REUSE_MATRIX](docs/architecture/REUSE_MATRIX.md)) |
| G1 | Configuration, storage with migrations, event bus | HOST_VERIFIED |
| G2 | Radio abstraction, TX gate, half-duplex scheduler | HOST_VERIFIED |
| G3 | Simulator backend and simulated world | SIMULATION_VERIFIED |
| G4 | Messages (state machine, dedup, recovery), stations | SIMULATION_VERIFIED |
| G5 | REST + WebSocket API, authentication | HOST_VERIFIED |
| G6 | Web app (10 screens, English/Hebrew, PWA) | HOST_VERIFIED (browser tests) |
| G7 | Telegram (commands, routing, outbox) | HOST_VERIFIED with the mock transport |
| G8 | Location, live map, Telegram live location | HOST_VERIFIED with the mock transport |
| G9 | Voice messages (Codec 2 ⇄ OGG/Opus) | HOST_VERIFIED (conversion, codec, framing levels) |
| G10 | Reliability: recovery, retention, watchdog, backups | HOST_VERIFIED; Pi power-loss test pending |
| G11 | Pluto and split-SDR backends | IMPLEMENTED; hardware BLOCKED |
| G12 | Network monitoring (interfaces, Tailscale, probes) | HOST_VERIFIED (read-only) |
| G13 | DM32 backend and contract | SIMULATION_VERIFIED (text); firmware requests F1–F5 open |
| G14 | Raspberry Pi deployment scripts and systemd | HOST_VERIFIED under a test root; Pi pending |
| G15 | Tests, CI, documentation, hand-off | done; HOST endurance: 30 min ([ENDURANCE_HOST](docs/reports/ENDURANCE_HOST.md)) and two 2 h real-time runs, [realistic](docs/reports/ENDURANCE_HOST_2H_REALISTIC.md) and [congestion](docs/reports/ENDURANCE_HOST_2H_CONGESTION.md) ([notes](docs/reports/ENDURANCE_HOST_2H_NOTES.md)); endurance on the Pi pending |
| S1 | Stabilization round: K14–K18, queue policy, airtime budget, TX watchdog, device locks, Windows simulator, oldsdr runbook | HOST_VERIFIED / SIMULATION_VERIFIED (see [KNOWN_ISSUES](KNOWN_ISSUES.md), [CHANGELOG](CHANGELOG.md)) |
| I1 | SDR PR #27 integration (G1–G9), DM32 line discipline (PR #26) | SIMULATION/SYNTHETIC verified; CI job `sdr-modem` |
| G16 | Authorized autonomous session ([design](docs/architecture/AUTONOMOUS_OPERATION.md)) | IMPLEMENTED, disabled by default, **SIMULATION only**; physical unattended TX refused in code; 12 h simulated run in [ENDURANCE_VEHICLE_12H](docs/reports/ENDURANCE_VEHICLE_12H.md) |

## Next, in order

1. **Pi bring-up (operator).** Follow [RUNBOOK_OLDSDR_HE.md](docs/hebrew/RUNBOOK_OLDSDR_HE.md).
   - Run `inspect.sh`, then `install.sh`, using the simulator backend.
   - Run the PI-1…PI-8 checks.
   - Run a 24 h soak and record the real Pi numbers.
2. **Pluto receive only (operator).** Measure the per-unit frequency correction, then receive a DM32 SMS
   (PL-1, PL-2).
3. **Pluto TX into a dummy load (operator).** Do PL-3 and PL-6, then a DM32 receiving the gateway's SMS (PL-4).
4. **DM32 over KISS (operator + firmware session).** Do DM-1…DM-4, then the firmware requests F1–F3 (channel busy,
   location forwarding, RX metadata).
5. **DM32 voice (gateway).** Only after the firmware supports session retention (R2/F6) and H1–H6 pass.
6. **Convergence with the Phase 10 gateway (P5).** After the hardware results.
7. **Autonomous session on hardware (G16).** Code is done for the simulator. Physical use needs a separate written
   authorization from the licence holder, a code change to `PHYSICAL_AUTONOMY_AUTHORIZED`, and the AU-1…AU-3
   checks on a dummy load.

## Not planned

- Remote control of frequency, power or mode of a DM32.
- Text-to-speech or speech-to-text.
- Any cloud service.
- Automatic re-sending after a restart.
