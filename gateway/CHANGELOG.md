# Vehicle gateway changelog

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
