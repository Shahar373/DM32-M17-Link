# Hand-off: Vehicle gateway session (G0–G16)

- **Branch and last commit:** `feature/gateway` @ see `git log -1 origin/feature/gateway`; PR [Shahar373/DM32-M17-Link#23](https://github.com/Shahar373/DM32-M17-Link/pull/23) → `develop` (not merged).
- **Write scope kept:** `gateway/` and `.github/workflows/gateway-ci.yml` only. No firmware, Studio, shared protocol,
  build infrastructure or root documentation was changed. `firmware/upstream.lock` was not touched.

## Done (with evidence label)

| Area | What | Label |
|---|---|---|
| G1 Config, storage | Pydantic config, SQLite with numbered migrations, event bus, `check-config` | HOST_VERIFIED |
| G2 Radio, TX gate | One half-duplex scheduler for all backends. Physical TX is off by default (`tx_enabled = false`); arming is admin-only, held in memory for 600 s and lost at restart; inhibit is persisted; a per-hour airtime budget applies; nothing transmits while the radio is not connected | HOST_VERIFIED |
| G3 Simulator | Simulated world: stations, movement, ACKs, duplicates, out-of-order positions, link/Internet faults, voice; optional real M17 modem path (`sim --modem`) | SIMULATION_VERIFIED (modem path: SYNTHETIC IQ) |
| G4 Messages | State machine, deduplication, bounded retries, restart recovery (held + DELIVERY_UNKNOWN, nothing re-sent automatically) | SIMULATION_VERIFIED |
| G5 API | REST + WebSocket with sequence numbers and replay, roles (viewer/operator/admin), CSRF, rate limits, redacted diagnostics | HOST_VERIFIED |
| G6 Web app | React + TS + Vite + Tailwind PWA, 12 pages, English/Hebrew RTL, status bar, offline MBTiles map | HOST_VERIFIED (15 Playwright scenarios, desktop/phone/tablet) |
| G7 Telegram | Long polling, commands, routing, outbox | HOST_VERIFIED with `MockBotApi` only; no real message was ever sent |
| G8 Location | Live map, track history, Telegram live location (off by default; the Settings switch lasts only until restart) | HOST_VERIFIED with the mock |
| G9 Voice | ≤ 30 s, Codec 2 3200 ⇄ OGG/Opus; conversion, codec and framing levels kept separate | HOST_VERIFIED (conversion, codec, framing); RF level not verified |
| G10 Reliability | Recovery, retention every 60 s, disk-full refusal, watchdog (sd_notify), unclean-stop alert, backups | HOST_VERIFIED |
| G11 Pluto, split SDR | Backends with honest capability reports | IMPLEMENTED; tests with fakes only; hardware BLOCKED |
| G12 Network | Interfaces, Tailscale, probes (read-only; never changes host networking) | HOST_VERIFIED |
| G13 DM32 | KISS/M17L serial backend over the Phase 10 adapter and the exclusive device lock; contract and firmware hand-off | SIMULATION_VERIFIED (text, with the Phase 10 `SimWorld`/`PeerTransport`) |
| G14 Pi deployment | inspect, deps, install, configure, start, stop, status, upgrade, backup, rollback, uninstall; systemd units | HOST_VERIFIED under a test root (`deployment/test-dry-run.sh`); not run on a Pi |
| G15 Tests, CI, docs | `gateway/tests` (unit, integration, endurance runner, browser), path-filtered CI | HOST_VERIFIED |
| SDR G1 | Unknown, stale, inconsistent, disconnected or raising channel reports inhibit TX (36 regression tests) | SIMULATION_VERIFIED |
| SDR G2–G9 | PR #27 ModemReceiver/ActivityDetector/VoiceAssembler used when installed (detected, not copied), `offset_total_hz`, `shape()` edge ramps, Pluto bandwidth, single-copy check, SNR display; CI job `sdr-modem` | SYNTHETIC/HOST_VERIFIED against PR #27 head `f6ec11a` and against develop's `sdr/` |
| DM32 line discipline | No host write while the radio sends (data line = PTT line, PR #26); adaptive polling; F1 channel state | SIMULATION_VERIFIED; hardware checks H1–H6 are operator work |
| G16 autonomous session | Disabled by default, explicit bounded activation, all end conditions, queue held, limits, heartbeat, STOP from every channel; physical refused in code | SIMULATION_VERIFIED |
| Pi evidence package | `collect-evidence.sh` (read only), `docs/hardware/OPERATOR_EVIDENCE.md` | HOST (shellcheck, dry-run); not run on a Pi |

Endurance numbers (HOST, x86_64 container, simulator): [docs/reports/ENDURANCE_HOST.md](docs/reports/ENDURANCE_HOST.md).
Two 2-hour real-time runs: [realistic](docs/reports/ENDURANCE_HOST_2H_REALISTIC.md),
[congestion](docs/reports/ENDURANCE_HOST_2H_CONGESTION.md), with hand-written [notes](docs/reports/ENDURANCE_HOST_2H_NOTES.md)
(the congestion page's "older fix shown as current: 2" is a runner error, explained there and fixed in the runner).

## Round 9 (Gateway, DM32 host link, radio management)

| Area | What | Label |
|---|---|---|
| PR #48 receipts | `on_ack` / `vd_repeats="report"` / `vd_dst` / wire metadata used by feature detection on the SDR `Decoder`; doubles replaced by the real interface when present; reliable stays off by default and physical needs `allow_physical` | SYNTHETIC against the PR #48 head (not merged) |
| G-3 | Received voice records carry missing frames and loss | SIMULATION/SYNTHETIC; PR #44's strict xfail XPASSes, expected values untouched |
| Busy vs attempt | A busy channel defers (no attempt, no TX); UNKNOWN keeps QUEUED; EXPIRED explains "never transmitted" | SIMULATION |
| Field handheld | `[field] station` default destination; other stations not attributed to it | SIMULATION |
| DM32 management | `/api/v1/radio/dm32`, Radio page section (EN/HE), static validation, `sim --dm32` / `run-sim-dm32.sh` (SIMULATED, never from config) | SIMULATION; hardware NOT verified |
| Release | `DEPENDENCIES.txt`, `README-RELEASE.txt`, Hebrew runbook, simulated DM32 in the dry run, reproducible SHA256 | HOST |

### Remaining blockers to merging PR #23 (exact)

1. PR #48 (SDR receipts), PR #45 (firmware bit 12 / Q1) and PR #44 (composite suite) are open. #44's two I-2 tests flip once #48 is
   in the tree; its owner must update them (not edited here).
2. REL-5 (acknowledged exchange with a real radio), every DM32 hardware check and the Pluto / SDR hardware checks are NOT_VERIFIED.
3. The 12 h endurance on the Pi (ENDUR-1) has not been run; only the 0.3 h smoke (HOST).
4. DM32 reliable ownership stays `none`: the SDK cannot set a host wire id. No DM32 voice, GPS, RX_META or RSSI over KISS.
5. Owner decision to merge (this session never merges). CI on the final head must be green (checked after the push, see the PR).

## Not done / blocked (and why)

- Anything on real hardware (Pluto, RSP1B/SDRconnect, DM32): forbidden in this session. See
  [HARDWARE_VALIDATION_MATRIX](docs/hardware/HARDWARE_VALIDATION_MATRIX.md) for the operator steps.
- Anything on the Raspberry Pi (install, 24 h soak, power cut, temperature): forbidden in this session.
- Real Telegram: only the mock was used.
- DM32 voice, location and RSSI over KISS: need firmware F2–F4. Without F1 (RC1) the DM32 cannot transmit
  through the gateway at all (G1, K7).
- The operator's lab scripts `telegram_to_m17.py` / `telegram_rc1_once.py` are not in the repository and were
  not assumed. The Pluto +3600 Hz correction is not a default.
- The DM32 Hebrew notification asterisk bug belongs to the firmware session and was not touched.
- Code issues K14–K18 are resolved or justified in the stabilization round ([KNOWN_ISSUES](KNOWN_ISSUES.md)).
- Unattended physical TX: not authorized. G16 is implemented for the simulator only, and a code constant
  (`PHYSICAL_AUTONOMY_AUTHORIZED = False`) refuses it on physical backends
  ([AUTONOMOUS_OPERATION](docs/architecture/AUTONOMOUS_OPERATION.md)).

## Tests run and results (commands)

```bash
cmake -S . -B build && cmake --build build --target m17link_core
cd gateway && python -m pytest -q                       # unit + integration (endurance tests are opt-in)
cd .. && python -m pytest -q tests/gateway              # Phase 10 gateway, unchanged
python -m pytest -q tests/tools/test_ci_policy.py tests/tools/test_systemd_units.py
cd gateway/frontend && npm ci && npm run typecheck && npm run build
gateway/tests/browser/run.sh                            # 16 browser scenarios
sh gateway/deployment/test-dry-run.sh [--web]           # install/upgrade/backup/uninstall under a test root, SHA256SUMS
powershell -File gateway\scripts\windows\run-sim.ps1 -Check   # Windows (CI job windows-sim)
python gateway/tests/endurance/run_endurance.py --minutes 120 --profile realistic --out <json>
python gateway/tests/endurance/run_endurance.py --minutes 120 --profile congestion --out <json>
python gateway/tests/endurance/run_vehicle12h.py --hours 12 --out <json> --progress <json>   # G16 vehicle scenario
PYTHONPATH=<sdr-modem checkout>/sdr python -m pytest -q gateway/tests/unit/test_sdr_integration.py
```

The results of the final run are in the PR description.

## Contracts changed

None. The DM32 KISS/M17L contract is used as it is (status ext v3, opcodes 0x01–0x09). Proposed additions are
only proposals: [DM32_GATEWAY_CONTRACT](docs/integration/DM32_GATEWAY_CONTRACT.md) F1–F5.

## Integration requests for other owners

- Firmware session: [FIRMWARE_HANDOFF](docs/integration/FIRMWARE_HANDOFF.md) (F1 channel busy, F2 location
  forwarding, F3 capability bit 10 + RX_META 0x40, F5 host role, F6 announce session retention; F4 withdrawn in
  its original form). Line discipline: [DM32_LINE_DISCIPLINE](docs/integration/DM32_LINE_DISCIPLINE.md).
- SDR session: the gateway uses PR #27's modules as installed; nothing was copied into `gateway/`.
- Repository owners: [INTEGRATION_PROPOSALS](docs/integration/INTEGRATION_PROPOSALS.md) P1–P10 (for example,
  packaging metadata for `m17link_sdr`, and converging the Phase 10 and vehicle gateways).

## Hot files touched

Only files under `gateway/` (`gateway/vgw/`, `gateway/frontend/`, `gateway/tests/`, `gateway/deployment/`,
`gateway/docs/`, `gateway/scripts/`, top-level `gateway/*.md`, `gateway/pytest.ini`) and
`.github/workflows/gateway-ci.yml`. The Phase 10 package `gateway/m17link_gateway/` was not modified.

## Operator hardware report of 2026-12-17

LAB_VERIFIED, by the operator's lab scripts and **not by this gateway**: DM32 → Pluto → Pi → Telegram (10/10 Hebrew
messages), Telegram → Pi → Pluto → DM32 (one message), pyadi-iio reception at 1 MSPS, one 242000-sample TX burst
(Pi 5, Pluto Rev.C fw 0.32, pyadi-iio 0.0.17, DM32-UV on RC1). A later short supervised
half-duplex demonstration by the lab bridge (3 TX cycles, listen before talk, the real Telegram Bot API; matrix
LAB-10…LAB-14) is recorded as the operator's HARDWARE_VERIFIED for that bridge only. **Not validated:** long-term
reliability, automatic delivery acknowledgements, production readiness, and the production gateway on the Pi. Open
decisions D1 (TX sample rate 1.2 MS/s in the lab, one rate in the gateway) and D2 (manual RX gain) are in
LAB_PATH_INTEGRATION §3a. The matrix rows are LAB-1…LAB-9 and PL-14…PL-16;
the integration order is in [LAB_PATH_INTEGRATION](docs/integration/LAB_PATH_INTEGRATION.md). The evidence files are
not yet attached.

## Hardware checks needed before this can be called validated

PI-1…PI-8, PL-1…PL-13, SP-1…SP-4, DM-1…DM-7, H1–H6, AU-1…AU-3 and TG-2 in the
[validation matrix](docs/hardware/HARDWARE_VALIDATION_MATRIX.md). Each needs saved operator evidence.

## This round (HOST / SIMULATION only)

- **12 h endurance:** not completed (two container interruptions). Partial evidence in `docs/reports/evidence/`; run it on the Pi ([INSTALL_OLDSDR](docs/hardware/INSTALL_OLDSDR.md) step 1).
- **DM32 session policy:** `radio/dm32/session.py` replaces the adapter's 3 s stale test for arming (K26); firmware PR #36 handoff followed except the SDK pause API (the gateway pumps `process()` only when the line allows it instead).
- **SDR contract v1.3:** `radio.floor_estimator`, `notify_gain_change()`, floor diagnostics (D-10 in SDR_DEPENDENCIES).
- **Reliable messaging, Gateway side (SIMULATION):** capability negotiation, single retry owner, same-id repeats, duplicate suppression, receiver role, `GET /api/v1/reliable` ([RELIABLE_GATEWAY_SIDE](docs/integration/RELIABLE_GATEWAY_SIDE.md)); physical backends stay plain SMS until R-TX-1 / R-SDR-1 / Q1 are answered by the SDR, firmware and backend owners. PR #40 is not merged.
- **Voice engine:** `voice.engine = "dv"` stays optional (builtin is the default); tests use the real `m17link_dv` of PR #39 (not merged) and run in CI automatically once `datavoice/` is in the tree.
- **Round 8:** G-1 fixed and verified (VOI-2); physical-backend adapters and real-SDR air-path tests (REL-7); browser coverage of the reliable UI (K29); reproducible release (`make-release.sh` gives the same SHA256 for the same commit); dry run with web passed; installed-package endurance smoke of 0.3 h passed (SIMULATION, scripts under a test root; the first attempt found a status race, fixed and re-run). Open: R-SDR-1 (SDR owner), Q1 (firmware owner), REL-5 on hardware, the 12 h endurance on the Pi. `allow_physical` stays false.
- **`ci / linux` failure of 9808a22:** an SDK wall-clock test unrelated to this branch (K31).
- **Install:** `install.sh --profile`, three profiles, exact instructions in INSTALL_OLDSDR.

## Next step

1. Review and merge the PR (owner's decision).
2. On the Pi: `make-release.sh`, `install.sh`, `start.sh` with the simulator backend; run PI-1…PI-5.
3. Pluto receive-only checks (PL-1, PL-2) with the per-unit frequency correction measured.
4. Firmware F1 and F3, then the DM32 checks.
5. Collect evidence with `collect-evidence.sh` and fill in [OPERATOR_EVIDENCE](docs/hardware/OPERATOR_EVIDENCE.md).
