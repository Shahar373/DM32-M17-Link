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

## Follow-up: receiver performance (`feature/sdr-rx-performance`)

- **Branch:** `feature/sdr-rx-performance`, from `feature/sdr-modem` after PR #27 merged into `develop`. PR to `develop`,
  not merged.
- **Done (with evidence label):**
  - Runtime fallback in `ReceiverRun`: a modem constructor or `feed` failure rebuilds the baseline `Decoder`, re-feeds
    the block, logs `RECEIVER_FALLBACK` and reports `status()["receiver"]`. **HOST** (5 tests).
  - Coherent demodulator assessment: 2.7–2.9 dB uncoded, about 2 dB coded with hard output; PSP pull-in ±75 Hz.
    **SYNTHETIC**. The recommendation is an offline prototype only after physical recordings
    (`docs/COHERENT_DEMOD_ASSESSMENT.md`).
  - Multipath and fading analysis: a 200 µs / −3 dB echo is a detector limit (SER 0.15 at 30 dB). Fading losses are
    frame-level, worst at 5–10 Hz; the modem is significantly better than the baseline in fading (p = 1.6·10⁻⁶).
    **SYNTHETIC** (`docs/MULTIPATH_FADING.md`).
  - Paired comparison tool `python -m m17link_sdr.compare` with a `--gate`. The committed campaign passes: modem never
    significantly worse, 0 wrong payloads. **HOST** on SYNTHETIC data.
  - Raspberry Pi receive-only package `sdr/pi/rx_validate.sh` and its Hebrew guide. Stage A ran on the development
    host only: **HOST, not a Pi**.
  - Calibration: `calibration-aggregate`, `calibration-sign-check`, `calibration-show`, with profiles stored as host
    files only. **SYNTHETIC**.
  - 400 kHz review: **MODEL**; no default changed (`docs/RF_BANDWIDTH_REVIEW.md`).
- **Not done / blocked:** anything physical. Stage B of the Pi package, SDR-PL-04/05, the coherent prototype on real
  recordings.
- **Contracts:** `GATEWAY_INTEGRATION_CONTRACT.md` §2a (v1.1): baseline default, opt-in modem, fallback, and a
  `receiver` status block. The existing v1 imports are unchanged.
- **Hot files touched:** none outside `sdr/`.

## Coherent research session (branch `feature/sdr-coherent-research`)

- **Done:** prototype receiver, three-receiver paired comparison, sensitivity, FER-floor re-measurement, reduced-state and native cost, characterisation tool, Hebrew recording checklist, diversity analysis (`docs/COHERENT_RESEARCH.md`). Corrected the MAC-count error in `COHERENT_DEMOD_ASSESSMENT.md`.
- **Labels:** SYNTHETIC / HOST only. Nothing on the Pi, nothing on RF. Baseline remains the default; production untouched.
- **Open:** acquisition at low SNR, streaming implementation, real DM32 recordings (operator), Pi measurement of any native version.
- **Hot files touched:** none outside `sdr/`.
