# Handoff: Phase 14A, Raspberry Pi Home Station

Branch: `claude/tender-lovelace-jo518r` (from `5be7a85`). Not merged. Nothing outside the new directories was changed:
`home_station/`, `tests/home_station/`, `tools/home_station/`, `docs/home-station/`,
`docs/development/ui-previews/home-station/`.

## State

| Area | State |
|---|---|
| Profile A (SDR receive-only) | implemented; tested with the SYNTHETIC source and the simulated receiver; **no real RSP** |
| Profile B (gateway, viewer) | implemented; tested against the real gateway code with its simulated radio and mock Telegram; **no real DM32** |
| Dashboard (11 pages, en/he RTL, dark/light, WebSocket, offline) | implemented; browser-checked with Playwright (Chromium), desktop and Pixel 7 emulation |
| systemd units, tmpfiles, backup timer | written; `systemd-analyze verify` clean; **not installed anywhere** |
| install / upgrade / rollback / uninstall / backup / restore / preflight / diagnostics / release | tested in temporary staging roots only |
| Tests | 136 tests in `tests/home_station`, Python 3.11 and 3.12; existing `tests/gateway` + `tests/sdr` unchanged (146 passed, 1 skipped) |
| Performance | short scenarios + a 60 min soak on x86-64 (PERFORMANCE.md); 24 h and Pi runs are for the operator (24H_SOAK.md) |

## Run it

The development environment needs Python 3.11+ and the dependencies:

```bash
python3 -m venv .venv && .venv/bin/pip install -r home_station/requirements.txt httpx pytest pytest-cov websockets
```

```bash
export PYTHONPATH=home_station:gateway:sdr:host/sdk/python:tools
```

The offline demo: everything SIMULATED, no hardware, no network.

```bash
.venv/bin/python -m m17link_home demo
```

The tests (`test_hs_worker`, `test_hs_gateway` and the installer tests need the native core in `build/core`; see
`gateway/deploy/build-native.sh`):

```bash
.venv/bin/python -m pytest -q tests/home_station --cov=m17link_home
```

Performance:

```bash
.venv/bin/python tools/home_station/perf.py --scenarios all --out /tmp/perf
```

A simulated gateway for Profile B work:

```bash
.venv/bin/python tools/home_station/sim_gateway.py --data /tmp/gw --viewer-token-out /tmp/gw/viewer.token
```

## Code map

| Path | What |
|---|---|
| `home_station/m17link_home/station.py` | `HomeStation`: wires store, adapter, supervisor, components, API data |
| `…/store.py`, `db.py` | ingest into SQLite, forwarding-state ranks, dedup, retention; schema and migrations |
| `…/adapters/sdr_session.py` | Profile A: tails `m17link_sdr` session logs + the worker heartbeat |
| `…/adapters/gateway_api.py` | Profile B: gateway REST, viewer token only |
| `…/adapters/simulated.py` | the simulated receiver (real SessionLog/Bridge, MockBotApi) |
| `…/receiver_worker.py` | the receiver service: lock, `make_source` + `ReceiverRun`, heartbeat, sd_notify |
| `…/supervisor.py` | components with backoff and states |
| `…/auth.py`, `redact.py`, `locks.py` | tokens, redaction, device locks |
| `…/sysmon.py`, `discovery.py`, `preflight.py`, `backup.py` | health, read-only hardware discovery, checks, backups |
| `…/web/app.py`, `web/static/` | REST + WebSocket; vanilla JS dashboard, i18n, CSS |
| `…/cli.py` | `m17link-home` commands: run, receiver, demo, check-config, discover, preflight, diagnostics, token, backup, verify-backup, restore, integrity |
| `home_station/deploy/systemd/` | units |
| `tools/home_station/` | install/upgrade/rollback/uninstall/backup/restore/preflight/diagnostics/release, `perf.py`, `soak_24h.sh`, `sim_gateway.py` |

## First run on the Pi (checklist for the operator)

1. Run `install.sh --dry-run`, then `install.sh` (RASPBERRY_PI_INSTALL.md). Note any error, especially from the
   native build and pip on aarch64.
2. Run `m17link-home discover` with the RSP plugged in, and send the output.
3. Install SDRconnect headless (or the API + SoapySDRPlay3) yourself. Set `sdr_rx.toml` (`source`, `port`,
   `channel_hz`) with Telegram still off.
4. Start both services. Check the Receiver page: device, sample rate, stage counters. Send a test message from a
   radio.
5. Unplug and replug the RSP. The dashboard should show "not connected", then receiving again, without a restart
   loop.
6. Reboot. Both services should come back, and no message should be lost or duplicated.
7. Only then: the Telegram token file (owned by `m17link`, mode 0600), `allowed_sources`, `enabled = true`.
8. Run `soak_24h.sh --installed` for 24 h and send `summary.txt` + `soak.csv` + the diagnostics bundle.

## Open items

See KNOWN_ISSUES.md and INTEGRATION_REQUESTS.md. The most important ones:

* a Pi run;
* IR-1 (gateway re-sends after a restart);
* a decision on manual re-sending of `interrupted` messages (deliberately not implemented: it is a transmit-like
  action and needs its own design).
