# Hand-off: SDR modem session

Template from `docs/development/PARALLEL_SESSIONS.md`. The other sessions running at the same time were Session 1
(DM32 firmware) and Session 2 (gateway, Telegram, web, DB, deployment).

- **Branch and last commit:** `feature/sdr-modem` @ the PR head; PR [Shahar373/DM32-M17-Link#27](https://github.com/Shahar373/DM32-M17-Link/pull/27) → `develop` (not merged). Based on `develop` @
  `b7d2421`, which has not moved.
- **Done (with evidence label):**
  - `ModemReceiver`: AFC ±8 kHz, per-bin background, 6 kHz channel filter, `cfo_total_hz` and `offset_total_hz`.
    Drop-in for `Decoder`. **SYNTHETIC** (20-sweep campaign, n=100 per point, 0 wrong payloads).
  - Independent M17 reference encoder and `compat-check` (25 checks). **HOST**.
  - Channel model with 15 kinds of impairment, sweep framework, plots, machine-readable results in `sdr/results/`.
    **SYNTHETIC**.
  - Telemetry schema, channel activity, voice assembly by FN, golden Codec 2 loopback (bit-exact). **SYNTHETIC**.
  - TX burst shaping and waveform analyzer (−72.7 dBc beyond ±12.5 kHz with a ramp, −43.8 dBc without). **SYNTHETIC**.
  - Pluto HAL (read-only inspection), fake IIO device, half-duplex state machine (41 fake-device tests). **HOST**,
    no hardware.
  - Lab CLI (12 commands), benchmarks and endurance runs. **HOST x86_64, not a Raspberry Pi.**
  - Packaging (`sdr/pyproject.toml`) and CI on x86_64 and on the ARM64 runner. **ARM64_CI, not a Raspberry Pi.**
  - Documents: contract, gateway hand-off, audit, known issues, compatibility matrix, hardware matrix, Hebrew install
    and lab guides, Hebrew engineering report, receiver DSP, performance (`sdr/docs/README.md`).
- **Not done / blocked (and why):**
  - Everything physical: SDR-PL-01…15 (Pluto, DM32, Raspberry Pi, RF). No hardware in this session, by rule.
  - FILE_REPLAY on real recordings. Operator recordings are private and were not available.
  - A coherent 4FSK demodulator (P2). It is a `core/` change, outside this session's scope.
- **Tests run and results (commands):**
  - `python -m pytest -q sdr/tests`: 125 passed.
  - `python -m pytest -q tests/sdr`: 114 passed, 1 skipped.
  - `python -m pytest -q tests/tools/test_ci_policy.py`: passed.
  - `python tools/repo/check_links.py`: 0 broken.
  - `PYTHONPATH=sdr:host/sdk/python python sdr/benchmarks/run_sweeps.py --trials 100`: 0 wrong payloads.
  - Gateway unit + integration tests with the G2 lines, in a scratch worktree of `feature/gateway` @ `68d63a0`:
    257/257.
- **Contracts changed (old version still supported?):** no existing contract changed. `run` keeps
  `--receiver baseline` as the default. `ModemReceiver` events add the keys `afc_hz` and `offset_total_hz`; `offset`
  keeps its meaning (the decoder's residual). The new contract is `sdr/docs/GATEWAY_INTEGRATION_CONTRACT.md`.
- **Integration requests for other owners:**
  - Gateway: G1–G9 (`sdr/docs/GATEWAY_SESSION_HANDOFF.md`). G1 and G2 first.
  - Core: P1–P4.
  - Firmware: none (F1–F2 are documentation only).
  - STATUS.md: a suggested line in `sdr/docs/INTEGRATION_PROPOSALS.md`.
- **Hot files touched:** none outside `sdr/`, apart from the new `.github/workflows/sdr-modem-ci.yml`. The following are
  unchanged:
  - `ci.yml`, STATUS.md, ROADMAP.md, `docs/INDEX.md`;
  - `firmware/upstream.lock`, `gateway/`.
- **Hardware checks needed before this can be called validated:** SDR-PL-01…05 first (device, noise, settings,
  calibration; no transmission). Then SDR-PL-06…11 (lab transmitter through an attenuator, Raspberry Pi). Last come the
  class T tests SDR-PL-14 and -15 (dummy load, operator approval) and the interop tests SDR-PL-12 and -13 with a DM32.
  The procedure is in `sdr/docs/LAB_VALIDATION_HE.md`.
- **Next step:** the gateway session applies G1 and G2. The operator runs SDR-PL-01…05.
