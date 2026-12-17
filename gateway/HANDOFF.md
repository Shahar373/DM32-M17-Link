# Hand-off: Vehicle gateway session (G0–G15)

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

Endurance numbers (HOST, x86_64 container, simulator): [docs/reports/ENDURANCE_HOST.md](docs/reports/ENDURANCE_HOST.md).
Two 2-hour real-time runs: [realistic](docs/reports/ENDURANCE_HOST_2H_REALISTIC.md),
[congestion](docs/reports/ENDURANCE_HOST_2H_CONGESTION.md), with hand-written [notes](docs/reports/ENDURANCE_HOST_2H_NOTES.md)
(the congestion page's "older fix shown as current: 2" is a runner error, explained there and fixed in the runner).

## Not done / blocked (and why)

- Anything on real hardware (Pluto, RSP1B/SDRconnect, DM32): forbidden in this session. See
  [HARDWARE_VALIDATION_MATRIX](docs/hardware/HARDWARE_VALIDATION_MATRIX.md) for the operator steps.
- Anything on the Raspberry Pi (install, 24 h soak, power cut, temperature): forbidden in this session.
- Real Telegram: only the mock was used.
- DM32 voice, location, channel-busy and RSSI over KISS: need firmware F1–F4.
- The operator's lab scripts `telegram_to_m17.py` / `telegram_rc1_once.py` are not in the repository and were
  not assumed. The Pluto +3600 Hz correction is not a default.
- The DM32 Hebrew notification asterisk bug belongs to the firmware session and was not touched.
- Code issues K14–K18 are resolved or justified in the stabilization round ([KNOWN_ISSUES](KNOWN_ISSUES.md)).
- Unattended physical TX: only a [proposal](docs/architecture/AUTONOMOUS_OPERATION.md), awaiting approval.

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
```

The results of the final run are in the PR description.

## Contracts changed

None. The DM32 KISS/M17L contract is used as it is (status ext v3, opcodes 0x01–0x09). Proposed additions are
only proposals: [DM32_GATEWAY_CONTRACT](docs/integration/DM32_GATEWAY_CONTRACT.md) F1–F5.

## Integration requests for other owners

- Firmware session: [FIRMWARE_HANDOFF](docs/integration/FIRMWARE_HANDOFF.md) (F1 channel busy, F2 location
  forwarding, F3 capability bit 10 + RX_META 0x40, F4 session confirmation, F5 host role).
- Repository owners: [INTEGRATION_PROPOSALS](docs/integration/INTEGRATION_PROPOSALS.md) P1–P10 (for example,
  packaging metadata for `m17link_sdr`, and converging the Phase 10 and vehicle gateways).

## Hot files touched

Only files under `gateway/` (`gateway/vgw/`, `gateway/frontend/`, `gateway/tests/`, `gateway/deployment/`,
`gateway/docs/`, `gateway/scripts/`, top-level `gateway/*.md`, `gateway/pytest.ini`) and
`.github/workflows/gateway-ci.yml`. The Phase 10 package `gateway/m17link_gateway/` was not modified.

## Hardware checks needed before this can be called validated

PI-1…PI-8, PL-1…PL-6, SP-1…SP-4, DM-1…DM-4 and TG-2 in the
[validation matrix](docs/hardware/HARDWARE_VALIDATION_MATRIX.md). Each needs saved operator evidence.

## Next step

1. Review and merge the PR (owner's decision).
2. On the Pi: `make-release.sh`, `install.sh`, `start.sh` with the simulator backend; run PI-1…PI-5.
3. Pluto receive-only checks (PL-1, PL-2) with the per-unit frequency correction measured.
4. Firmware F1 and F3, then the DM32 checks.
