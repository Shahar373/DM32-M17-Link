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

## Hand-off: SDR session, round "noise floor validation → offline integration" (PARALLEL_SESSIONS.md template)

- **Branch and last commit:** `feature/sdr-offline-integration` (stacked on PR #35 `feature/sdr-pi-offline-bench`; PR to
  `develop`, not merged by the author). Merged earlier this round: PR #34 (passband noise floor), PR #41 (noise-floor
  validation package, rate study, follow-up fixes).
- **Done (label):**
  - Passband-aware noise-floor estimator, level-step relearn, `notify_gain_change()`: **SYNTHETIC/HOST**.
  - Comparative validation tool `floor_validate` (five modes, CSV/JSON, Hebrew procedure): **HOST/SYNTHETIC**; never run on hardware.
  - 1.0 vs 1.2 MS/s study: **SYNTHETIC/HOST**. Baseline stays **RX 1.0 / TX 1.2 MS/s** (hardware timing not measured).
  - Pi offline benchmark package and DM32 IQ recording requirements incl. real voice V3/V4 (IR-S4-4): documentation + tool, **FILE_REPLAY** only.
  - Offline integration tests `sdr/tests/offline_integration/` (voice with the real Gateway `VoiceService`, half-duplex scheduling with the real `HalfDuplexController`, reliable messaging with a reference double): **SIMULATION/SYNTHETIC**.
  - Consolidated hardware checklist `docs/HARDWARE_VALIDATION_CHECKLIST.md`, PR #39 review `docs/INTEGRATION_REVIEW_PR39.md`.
- **Not done / blocked:** every hardware check (Pluto USB connector damaged); real DM32 voice recording; real
  `ReliabilityPort`/Gateway scheduler integration (not importable from the SDR tree); coherent receiver stays research-only
  (PR #33, not merged, not a production option).
- **Tests run:** `python -m pytest -q sdr/tests tests/sdr sdr/tests/offline_integration` with `M17LINK_LIB=build/core/libm17link.so`,
  `PYTHONPATH=sdr:host/sdk/python:gateway`; `python tools/repo/check_links.py` (0 broken). CI results are on the PR.
- **Contracts changed:** `GATEWAY_INTEGRATION_CONTRACT.md` §10 v1.3 (`radio.floor_estimator`, diagnostics); old versions still accepted.
- **Integration requests for other owners:** Gateway: replace `refmodel.LbtScheduler` with the real scheduler, call `notify_gain_change()` after gain writes (already wired), treat UNKNOWN as busy. Reliable messaging / data-only-voice: run `test_reliable_messaging.py` against the real `ReliabilityPort` when PR #39 merges.
- **Hot files touched:** none outside `sdr/` (STATUS.md unchanged: no component state changed beyond SYNTHETIC/HOST evidence).
- **Hardware checks needed before validated:** see `sdr/docs/HARDWARE_VALIDATION_CHECKLIST.md` (all PENDING).
- **Known finding:** a steady non-M17 carrier > ~1 s is adopted as AFC background and the detector flickers busy for seconds after it ends (busy-side, safe); see `docs/OFFLINE_INTEGRATION_TESTS.md`.  (Fixed in the follow-up branch `feature/sdr-reliable-interop`.)
- **Next step:** repair the Pluto; run checklist rows 0–5 under supervision; then rows 6–10.

## Hand-off: SDR session, round "reliable messaging interoperability + receiver correctness" (PARALLEL_SESSIONS.md template)

- **Branch and last commit:** `feature/sdr-reliable-interop` (on develop after PR #43 and PR #40 merged); PR to `develop`, not merged by the author.
- **Done (label):**
  - R-SDR-1: `ack` event, wire id / CRC / DST preserved, opt-in `vd_repeats="report"`, duplicate and late ACK delivered: **SYNTHETIC/SIMULATION**.
  - R-TX-1: `vd_text_wire`/`vd_ack_wire`, `M17Transmitter.vd_text`/`vd_ack`, byte- and sample-identical retries, **no retry owner in the SDR layer**: **SYNTHETIC**.
  - IR-S4-8 reproduced (digital-zero gap lost the second call) and fixed (level-step gate); long non-M17 carrier false BUSY fixed (smoothed AFC background); never false IDLE: **SYNTHETIC/HOST**.
  - Real Gateway code (PR #23 checkout via `M17LINK_VGW_DIR`, read-only): `AckResponder`, `acknowledged_wire`, `RxFrame` accept the SDR output: **SIMULATION**.
  - Paired old/new receiver comparison: outcomes identical in all 1680 sweep trials, 0 wrong payloads: **SYNTHETIC/HOST**.
- **Not done / blocked:** every hardware check (Pluto USB damaged); real firmware ACK over the air; Gateway-side adoption (PR #23 unmerged) of `vd_repeats="report"`, the `ack` event mapping and the `signal` dict wrapping; clean CPU measurement on a Pi.
- **Tests run:** `sdr/tests tests/sdr` (375 passed, 3 skipped), `sdr/tests/offline_integration` with and without `M17LINK_VGW_DIR`; `check_links.py`.
- **Contracts changed:** `GATEWAY_INTEGRATION_CONTRACT.md` §11 v1.4 (additive).
- **Integration requests:** Gateway owner: enable `vd_repeats="report"` with `messaging.reliable.enabled`, wrap `signal` into `SignalReport`, map the `ack` event, own all retries. Data-only-voice owner: `KNOWN_ISSUES` 17 / IR-S4-8 is fixed on the SDR side; the test docstring can be updated (PR #39 files not edited here).
- **Hot files touched:** none outside `sdr/`.
- **Next step:** repair the Pluto, run the checklist rows under supervision.

## Hand-off: SDR session, round "interop validation, backend matrix, G-3" (PARALLEL_SESSIONS.md template)

- **Branch:** `feature/sdr-backend-interop` (after PR #48 merged as `9fc519c`); PR to `develop`, not merged by the author.
- **Done (label):** firmware-generated reliable vectors through synthetic IQ (HOST SIMULATION + SYNTHETIC); real-Gateway validation of the PR #48 interfaces including the Gateway's own wrapper (SIMULATION, latest PR #23 `9d3864a`); unskippable gate `M17LINK_REQUIRE_REAL=1`; Pluto vs DM32-KISS interoperability matrix (DOCUMENT/CODE REVIEW); G-3 voice loss metadata; extended regression (SYNTHETIC).
- **Bugs found and fixed in SDR code:** `ModemReceiver` hid `on_ack`/`vd_repeats` from the Gateway's capability probe (physical SDR would report `reliable_owner="none"`); corrupted frame numbers inflated `frames_missing` to thousands; blocks of seconds lost frames.
- **Not done / not verified:** all hardware; real firmware ACK on the air; PR #45 (open) vectors; Gateway adoption (`vd_repeats`, `text_crc`, `vd_dst`, loss evidence); DM32 backend reading VD type-6 packets; RSSI calibration; timestamps latency.
- **Integration requests:** Gateway (PR #23 owner): pass `vd_repeats="report"`, map `text_crc`, use `modem.voice_loss_evidence` for G-3. Data-only-voice: the non-required `integration` job fails (strict XPASS of G-1, Gateway already fixed).
- **Hot files touched:** none outside `sdr/`.

## Hand-off: SDR session, round 6 "receiver correctness and G-6" (PARALLEL_SESSIONS.md template)

- **Branch:** `feature/sdr-round6` (from develop after PR #49 merged as `ac955d6`); PR to `develop`, **not merged by the author**.
- **Done (label):** G-6 reproduced with PR #44's own case (323 s / 8082 frames before PR #49; 41 frames now; SYNTHETIC) and 0/200 inflated calls in the 40-trial study with 60-500 ms dropouts (was ~45 %); airtime bound on the frame-number span, out-of-span frames never stored (`sdr/tests/test_g6_voice_span.py`, 75 tests, SYNTHETIC/HOST); real Gateway `32a04ce` re-evaluated with mandatory real tests (`test_gateway_round6.py`, SIMULATION); firmware vectors regenerated on develop with PR #45/#46 (14 packets byte-identical, host-owned scenarios and counters added, HOST SIMULATION); ownership transitions tested; Pluto vs DM32 matrix and `GET_DEVICE` (draft PR #51) comparison (DOCUMENT/CODE REVIEW): [sdr/docs/ROUND6_RECEIVER_AND_GATEWAY.md](docs/ROUND6_RECEIVER_AND_GATEWAY.md).
- **Bug found and fixed in SDR code:** PR #49's plausibility rule still accepted one *trusted* corrupted number (up to 5 s) and chains of them; out-of-span frames were stored (memory grew with garbage).
- **Not done / not verified:** all hardware; the airtime slack (0.48 s) is chosen from the block size (0.25 s), not from a measured USB jitter; `GET_DEVICE` field offsets not re-derived; coherent reception stays experimental.
- **Integration requests (Gateway, PR #23 owner):** fold `frames_lead_missing`/`tail_unknown` into `engine.stats.lost`/`rx`; add a duration guard in `VoiceService`; DM32 backend: VD type-6 results, `ackreq`/`text_crc`/`vd_repeat`, `GET_DEVICE`. Data-only-voice: `integration` job strict XPASS of G-1 on develop.
- **Hot files touched:** none outside `sdr/` (tests, docs, `sdr/m17link_sdr/voice.py`).

## Hand-off: SDR session, round 7 "receiver finalization and backend interoperability" (PARALLEL_SESSIONS.md template)

- **Branch:** `feature/sdr-round7` (from develop after PR #54 merged as `d3b19a1`); PR to `develop`, **not merged by the author**.
- **Done (label):** airtime allowance studied (needs 2 slots, up to 7 with 0.25 s blocks; 6 failed by one; derived minimum 8; **12 kept**, no hardware evidence to lower it) (SYNTHETIC); two further SDR faults fixed (trusted garbage before frame 0 moving the start back across zero; first heard number beyond 125 s no longer reported as 32752 lost frames: `lead_unknown`); combined SDR + Gateway guard tests against real Gateway `edb2cf6` (SIMULATION); Gateway re-evaluation; GET_DEVICE 93 B and provenance-classified Gateway-facing semantics (DOCUMENT/CODE REVIEW); offline corpus of 18 synthetic cases (SYNTHETIC): [sdr/docs/ROUND7_FINALIZATION.md](docs/ROUND7_FINALIZATION.md), [sdr/docs/GATEWAY_FACING_SEMANTICS.md](docs/GATEWAY_FACING_SEMANTICS.md), [sdr/corpus/README.md](corpus/README.md).
- **Gateway defects found at edb2cf6 (reported; FIXED at feature/gateway 03efe8f, verified here: both strict xfails XPASSed and the markers were removed):** GW-1 `sanitize_rx` refuses every genuine 3200-mode count (frames counted with the 8 B Codec 2 size, not the 16 B stream frame); GW-2 the 125 s guard truncates 3200-mode calls at 62.5 s. Now ordinary tests in `test_gateway_round7.py` (need Gateway >= 03efe8f).
- **Open:** F2 answer from the firmware session (questions sent); PR #53 is open (offsets from its document); real USB block timing (decides whether 12 slots can shrink).
- **Not verified:** all hardware.
- **Hot files touched:** none outside `sdr/`.


## Round 8 hand-off (finalization)

* **Owned files:** `sdr/` only (voice.py units, modem.py `vd_repeat`/`units`, corpus + `compare_backends.py`, tests, docs, `.github/workflows/sdr-modem-ci.yml` job `gateway-integration`).
* **Done:** PR #58 merged (86e8a4b); combined Gateway 03efe8f tests for both Codec 2 modes; explicit frame units; corpus QA command; PR #59 reviewed; matrix and semantics updated. Details: `sdr/docs/ROUND8_FINALIZATION.md`.
* **Open:** the firmware answers arrived (source-read, not executed; incorporated); the CAN-squelch 0-byte-frame caveat is theirs; switch the `gateway-integration` checkout to develop when PR #23 merges; hardware validation.
* **Do not:** change AIR_SLACK without hardware evidence; enable the coherent receiver by default; touch firmware/ or gateway/.
