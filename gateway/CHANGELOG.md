# Vehicle gateway changelog

## FP3 laboratory: HD DATA (unreleased; SIMULATION)

- Web page *HD DATA*, English and Hebrew: send text, voice (IMBE or Opus), files, position, telemetry; progress, resume and cancel; received objects with playback, download and map link.
- `[hddata] source = "dm32"`: receive only over the DM32's existing serial connection. It sends nothing, receipts included. Off by default; tried with the simulated DM32 only.
- Received positions and telemetry go into the normal tables, marked `hd-data`. Telegram gets nothing of HD DATA.
- HD bursts take turns with M17 transmissions. `sim --hddata` starts the simulator with HD DATA.

## HD DATA prototype (unreleased, branch `feature/hd-data-prototype`; SIMULATION)

- `/api/v1/hddata`: reliable text, position, telemetry, file and voice transfers over a simulated link. Off by default (`[hddata]`), refused on every physical backend, own database file. No web page yet.

## FP2.1 (unreleased, branch `integration/field-preview-2.1`; SIMULATION)

- Control center web application, DM32 readiness (preflight, reconnect, user units), `GET /api/v1/readiness` on the dashboard.
- Optional online street maps (`[maps]`, off by default), with a policy limited to the configured hosts.
- `DELIVERY_UNKNOWN` is counted while it lasts, for messages and voice, and explained on the item.
- The two user units set `UMask=0027`. No database change; an older gateway refuses a file with `[maps]`.

## 0.1.0 integration round: G16 and SDR PR #27 (unreleased, branch `feature/gateway`)

- **Round 12 (G-5b/G-5c, inbound GPS):** G-5b root cause was the gateway role flapping on a momentary incoming call (not the poll interval): role by authorization, 3 s debounce of soft reasons, bounded ACK wait with latency ring, one inbound route per wire id ([G5B_EVIDENCE](docs/integration/G5B_EVIDENCE.md)); G-5c receipt evidence recovery and bounded repeat hold, never replaying after restart ([G5C_RECEIPT_RECOVERY](docs/integration/G5C_RECEIPT_RECOVERY.md)); inbound position: receive time vs fix time, continuous dashed track by reception, optional PR #59 `PositionReceiver` path, EN/HE browser test (all HOST/SIMULATION).
- **Round 11 (finalize reliable DM32 path, begin GPS):** GET_DEVICE 69/74/93-byte records with the identity block (last host packet and receipt, never shown as aired or delivered), identity cross-check, G-5 scenario matrix, SDK R-SDK-1..4 feature detection, G-6 loss summary in API and page with a 125 s bound, DM32 field-handheld position adapter and simulator contract, voice audit and offline framing tests. Reliable messaging and real-device authorization stay off by default. See [DM32_HOST_PATH](docs/integration/DM32_HOST_PATH.md), [DM32_GPS_INTEGRATION](docs/integration/DM32_GPS_INTEGRATION.md), [DM32_VOICE_AUDIT](docs/integration/DM32_VOICE_AUDIT.md).
- **Round 10 (DM32 host path):** G-5 Gateway side (bit 12 discovery, role declared only while the Gateway can acknowledge, host wire ids, ACK result, late receipts, duplicate re-ack), GET_DEVICE read-only status and device roles in the management view and API (EN/HE, simulator controls), G-6 defensive validation of receiver loss metadata, read-only RX_META capture, capability roadmap. Reliable messaging stays off by default. See [DM32_HOST_PATH](docs/integration/DM32_HOST_PATH.md).
- **Round 9 (Gateway, DM32 host link, radio management):** PR #48 SDR receipts integrated through feature detection (`on_ack`, `vd_repeats="report"`, `vd_dst`, wire metadata) and the ACK doubles replaced by the real interface when present; G-3 fixed (voice loss recorded); busy channel is a deferral, not an attempt; configurable single field handheld; DM32 management view, Radio page section (EN/HE), static config validation and a simulated DM32 (`sim --dm32`, `run-sim-dm32.sh`); browser coverage of `receipt_missing`; release adds `DEPENDENCIES.txt`, `README-RELEASE.txt`, the Hebrew runbook and a dry-run check of the simulated DM32. Reliable messaging stays off by default; builtin voice stays the default.
- **Round 8 (real implementation integration):** G-1 fixed (Codec 2 1600 air time) and tested with the real datavoice/modem/scheduler; the strict xfail removed in its own commit; reliable messaging adapters for the physical SDR paths (VD encode, `on_ack` feature detection, `allow_physical` gate, `delivery = unsupported` fallback, DM32 stays plain); 16 real-SDR air-path integration tests; voice priority 4 (below receipts); browser tests of the reliable UI (EN/HE, desktop/mobile); `sim --reliable`; reproducible release archive; installed-release dry run and endurance smoke.
- **Round 7 (owner decisions of 2026-12-18, second set):** reliable messaging on the Gateway side (SIMULATION; [RELIABLE_GATEWAY_SIDE](docs/integration/RELIABLE_GATEWAY_SIDE.md)): per-station capability negotiation with a one-shot probe, a single retry owner declared by the backend, same-wire-id repeats bounded at 3 transmissions, duplicate suppression with the message CRC, receiver role through the TX gate, `GET/POST /api/v1/reliable`, receipt row in the message detail; real-`m17link_dv` chain tests and a gateway-ci guard; `datavoice/` discovered by `_paths.py`; `develop` merged.
- **Round 6 (owner decisions of 2026-12-18):** no RC1 operator override (G1 and every TX safety unchanged);
  - optional Session 4 voice engine `voice.engine = "dv"` (IR-S4-1; offline fixtures only, default stays builtin because PR #39 is not merged), evidence of the plan and call statistics;
  - DATA ONLY status service, API (`/api/v1/dataonly`) and web page `/data` (simulation stage, never "played");
  - radio page: channel activity and half-duplex timing cards; browser tests incl. Hebrew RTL on a phone;
  - `run-endurance.sh` (detached, progress, evidence kept, never reuses a directory) and `endurance/` in the release; dry-run checks the release and the served web app;
  - isolated oldsdr installation through a git worktree ([INSTALL_OLDSDR](docs/hardware/INSTALL_OLDSDR.md) 2a).
- **oldsdr laboratory integration (operator decisions of 2026-12-17):**
  - opt-in profile `deployment/raspberry-pi/profiles/oldsdr-lab.toml` (ModemReceiver with AFC, manual RX gain 40 dB,
    `lo_offset_hz = 50000`, TX correction +3600 Hz as an experimental per-unit value, TX still disabled); no global default
    changed; tests in `tests/unit/test_oldsdr_profile.py`;
  - half-duplex timing instrumentation (`radio/timing.py`): queue wait, encoding, radio configuration, waveform, receiver
    blind time, full RX recovery, end to end; in `GET /api/v1/radio` → `scheduler.timing`; measurement only;
    [HALF_DUPLEX_TIMING](docs/integration/HALF_DUPLEX_TIMING.md) with the procedure for reducing delays;
  - offline sample-rate evaluation at common 1.0 and 1.2 MS/s (`tests/lab/eval_sample_rate.py`, SYNTHETIC);
  - docs: RX-only checklist, SDR dependencies, reliable-messaging proposal (not implemented), evidence collection now saves
    `timing.json` and `receiver.json`, the profile and checklist ship in the release.

- **Operator hardware report (2026-12-17), documentation only:** the lab path (Pi 5, Pluto Rev.C, DM32-UV on RC1) is
  recorded as LAB_VERIFIED in both directions, in the hardware matrix (LAB-1…LAB-9, PL-1/2/4 revised, new PL-14…PL-16)
  and in [LAB_PATH_INTEGRATION](docs/integration/LAB_PATH_INTEGRATION.md). It is not a validation of this gateway.
  A second report (a short supervised half-duplex demonstration by the lab bridge, 3 TX cycles, TX function 1669 ms
  mean) is recorded as LAB-10…LAB-14 with the lab parameters compared against the gateway's. Long-term reliability,
  automatic acknowledgements and production readiness are explicitly not claimed.

- **G1, listen before talk:** only a fresh (≤ 2 s), consistent, plain-boolean idle report clears the channel.
  - Unknown, stale, inconsistent, disconnected or raising reports block transmission; the message waits and the
    attempt is not counted.
  - A really busy channel still times out as `channel_busy`.
  - The verdict is checked again right before key-up.
  - An RC1 DM32 (no F1) therefore cannot transmit (K7).
- **SDR PR #27 (G2–G9):**
  - Receiver selection follows the SDR integration contract v1.1: `[radio] receiver = "baseline"` (the `Decoder`) is
    the default; `"modem"` (`ModemReceiver` with `ActivityDetector`, `VoiceAssembler` and `telemetry`) is opt-in
    until the physical checks SDR-PL-01…05 pass. If the modem cannot be built, or its `feed()` raises, the gateway
    builds a `Decoder`, feeds it the same block, and logs one RECEIVER_FALLBACK. It never falls back the other way.
    `health.modem.receiver_selection` reports requested, active, fallbacks and last_fallback. Nothing is copied from
    the SDR session.
  - The carrier offset comes from `offset_total_hz`.
  - TX edges are ramped with `modem_tx.shape()`, in place and at the same level.
  - The Pluto RF bandwidth stays 200 kHz (SDR RF_BANDWIDTH_REVIEW: no change until SDR-PL-04 is measured). It is
    configurable (`rx_rf_bandwidth_hz`, `tx_rf_bandwidth_hz`) and `check-config` notes a channel near the edge.
  - `check-config` and the install self-test check for a single m17link_sdr copy.
  - The frequency-correction sign convention is documented.
  - SNR is shown when RSSI is uncalibrated.
  - A new `sdr-modem` CI job runs the gateway tests against PR #27's `sdr/`.
- **DM32 data line = PTT line (PR #26):**
  - The gateway never writes while the radio sends to it. This covers status polls, messages and the "Host TX?"
    arm request, which a new SIMULATION test caught writing.
  - Polling is adaptive: idle 5 s, 0.5 s while a transmission waits, 2 s during `rx_active`.
  - The channel state comes from F1.
  - Firmware request F6 asks how a radio would announce session retention.
- **G16 autonomous session**, disabled by default and SIMULATION only:
  - explicit, bounded activation, on the web and in Telegram;
  - every end condition from the approved policy, with the queue held at the end and no resume after a restart;
  - session airtime and voice limits;
  - a heartbeat to the admins;
  - STOP for every user, and a radio STOP SMS from `stop_callsigns`;
  - `sim --autonomy` and `simulation.enforce_arming`;
  - schema 5 (`autonomy_sessions`).

  Physical unattended transmission is refused in code.
- **Endurance:** `tests/endurance/run_vehicle12h.py`, a 12 h real-time simulated run with sessions, outages, radio
  failures, restarts and congestion. New simulator actions `channel` and `tx_fail`.
- **Pi package:**
  - `deployment/raspberry-pi/collect-evidence.sh` (read only);
  - the operator form `docs/hardware/OPERATOR_EVIDENCE.md`, shipped in the release;
  - runbook step 10a.

## 0.1.0 stabilization round (unreleased, branch `feature/gateway`)

**TX safety and queue (HOST-tested):**

- TX gate: an hourly airtime budget (`radio.max_airtime_s_per_hour`, 360 s) next to the count budget; both are
  persisted in a `tx_log` table and survive a restart. Normal traffic keeps a reserve for urgent messages
  (`messaging.urgent_reserve`, 10 %).
- Message priority `urgent` / `normal` (API `priority`, web app toggle, `bad_priority`), queue statistics in
  `status.queue.detail`, a `queue_congested` alert, a voice queue limit (`voice.queue_limit`, 20).
- TX watchdog: a transmission not returned after its airtime + 10 s is reported failed, TX is disarmed and refused
  (`tx_stuck`) until the call returns.
- Telegram: queued location answers are superseded by a newer one and expire with the fix.
- Telegram is told once per radio outage and once on recovery, not on every reconnect attempt.

**Known issues K14–K18 (see KNOWN_ISSUES.md):** Pluto refusals are failed results (K14); voice state-transition
table (K15); one `Gateway` object can start, stop and start again (K16); device locks in `/run/m17link` and in the
Phase 10 lock directory, with a wait-and-retry while another program holds the radio (K17); per-file `SHA256SUMS`
in the release, checked by `install.sh` (K18).

**Pluto path:** IQ built in one preallocated buffer and a `radio.pluto.max_tx_iq_mb` guard (30 s voice at 1 MS/s:
peak RSS 392 MB, HOST); bounds for `sample_rate` and `lo_offset_hz`; RX blanked 0.2 s after a burst; frames from
our own callsign dropped; the measured carrier offset shown in `health.modem.carrier_offset_hz` (measurement only).

**API:** one error shape for 404 / 405 / 422 (with `fields`) / 502 / 500; unexpected errors never leak a trace.

**Deployment and tools:** `install.sh --with-pluto` (pyadi-iio, reinstalled on upgrade while a Pluto backend is
configured); Windows simulator launcher `gateway/scripts/windows/run-sim.ps1` with a `windows-sim` CI job; endurance
runner profiles `realistic` and `congestion`; `report_md.py` renders the queue sections; the runner checks
out-of-order positions against the stored track and counts unheard injections as `not_received`.

**Documents:** autonomous-operation proposal (not enabled) in English and Hebrew; Hebrew runbook for `oldsdr`;
Pluto path review with a hardware checklist; visual review package; queue policy in API.md.

## 0.1.0 (unreleased, branch `feature/gateway`)

**Gateway package `m17link_vgw`:**

- Configuration, SQLite storage and event bus.
- Radio abstraction with four backends: simulator, Pluto, split SDR and DM32 serial.
- TX gate and half-duplex scheduler.
- Messages, voice messages, locations and Telegram (including live location).
- System and network monitoring.
- REST + WebSocket API.
- CLI: `run`, `sim`, `check-config`, `token`, `backup`, `migrate`.

**Other parts:**

- Web app (`gateway/frontend`): React + TypeScript + Vite + Tailwind PWA, 10 screens, English and Hebrew (RTL),
  offline map.
- Tests (`gateway/tests`): unit, integration and browser tests, plus an endurance run on the development host.
- Raspberry Pi deployment (`gateway/deployment`):
  - release builder;
  - inspect / check-deps / install / configure / start / stop / status / upgrade / backup / rollback / uninstall;
  - systemd units and a backup timer.
- CI: `.github/workflows/gateway-ci.yml` (path-filtered).
- Documentation:
  - architecture, safety, reuse matrix, API;
  - DM32 contract and firmware hand-off;
  - hardware validation matrix;
  - Hebrew installation and operator guides, Hebrew engineering report.

- SDR passband noise-floor integration (pass-through `radio.floor_estimator`, `notify_gain_change()` after gain writes, extra `afc` diagnostics); sample-rate evaluation report (SYNTHETIC, no recommendation change: single `sample_rate`).
- DM32 session/arming policy (`radio/dm32/session.py`) resolving the 250 ms poll / 3 s stale / 30 s session-hold conflict; POST_CALL keepalive; idle poll default 10 s (max 20 s); SIMULATION tests with injected cable faults.
- Reliable-messaging application interface and delivery states (`core/delivery.py`, `messaging.reliable`, off by default); no wire protocol.
- `install.sh --profile oldsdr-sim|oldsdr-hardware|oldsdr-lab`, new profiles, `docs/hardware/INSTALL_OLDSDR.md`.
- Honest 12 h endurance status (not completed). SDR contract v1.3 verified against the SDR branch.
