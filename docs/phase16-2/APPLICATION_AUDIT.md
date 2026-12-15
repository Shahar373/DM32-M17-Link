# Phase 16.2A: application audit

Starting point: `develop` at `4f93987`. Scope: the applications this session owns (Studio, Station Map, Home
Station, Gateway, SDR receiver, SDK integration, launchers, CI). Firmware is out of scope (Phase 16.1).
All observations are HOST (x86-64 container) or GitHub CI runners. No Raspberry Pi, radio or SDR was used.

## 1. Entry points

| Application | Package / module | Console script | Launchers before 16.2 | Added in 16.2 |
|---|---|---|---|---|
| Studio (PySide6) | `studio/m17link_studio` | none (`python -m m17link_studio`) | `run_studio.bat` in the Windows package, `tools/windows/phase9/run_studio.bat` | `windows/STUDIO.bat`, `SIMULATION.bat`; `--simulation`, `--open-map`, `--language` |
| Station Map | `station_map/m17link_station_map` | `m17link-station-map` | `station_map/*.bat` (own `.venv`), `start_map.sh` | `windows/STATION_MAP.bat`; example systemd unit |
| Home Station | `home_station/m17link_home` | `m17link-home` | systemd units, `tools/home_station/install.sh` | `windows/HOME_STATION.bat` (Windows start fixed, see §6) |
| Gateway | `gateway/m17link_gateway` | `m17link-gateway` | systemd unit, `gateway/deploy/install.sh` | started by Studio |
| SDR receiver | `sdr/m17link_sdr` | none (`python -m m17link_sdr`) | `sdr/windows/*.bat` (own `.venv-sdr`) | unchanged |
| Unified demo | `tools/demo/launch_demo.py` | – | `launch_demo.bat` | now tested on Windows CI |
| Operator launcher | `tools/apps/m17link_apps.py` | – | – | new: verify, install, studio, simulation, map, home, diagnostics, test, data, logs, support-report |

Before 16.2 there were four separate install paths on Windows (`station_map/.venv`, `.venv-sdr`, the Windows
package's `run_studio.bat` with a system `py -3`, and none for the Home Station or Gateway). 16.2 adds one isolated
environment for the applications (`%LOCALAPPDATA%\M17Link\venv-apps`) without removing the existing ones, which
other documents and the SDR package still reference.

## 2. Dependencies

| Package | Used by | Bound |
|---|---|---|
| fastapi | Gateway, Station Map, Home Station | `>=0.110,<1` |
| uvicorn | same | `>=0.29,<1` |
| pydantic | Gateway, Home Station | `>=2.5,<3` |
| websockets | Station Map | `>=12,<18` |
| pyserial | Gateway (radio), SDR | `>=3.5,<4` |
| numpy | SDR, Studio research tabs | `>=1.24` |
| PySide6 | Studio only | unpinned (Studio was never a pip package) |
| libm17link (C) | SDK, Gateway, SDR | built with CMake; `M17LINK_LIB` overrides |
| libcodec2 (C) | Gateway voice-message scenario | `tools/scripts/build_codec2.sh` |

Finding: the Home Station imports the Gateway package (`m17link_gateway.web.server.Limiter`, `events`). It is
therefore not installable alone; `home_station/requirements.txt` notes it. Not changed (shared code, low risk).

## 3. Configuration, data, logs, ports

| Application | Default port (bind) | Configuration | Data / database | Logs |
|---|---|---|---|---|
| Station Map | 8417 (127.0.0.1) | command line + `settings.json` in its data folder | `M17LINK_MAP_DATA`, else `%LOCALAPPDATA%\M17Link\StationMap` or `~/.local/share/m17link-station-map`; `station_map.sqlite3` | stdout |
| Home Station | 8020 (127.0.0.1) | `/etc/m17link-home/home.toml` | `/var/lib/m17link-home/home.sqlite3`, `sessions/`, `backups/` | journald |
| Gateway | 8017 (127.0.0.1) | `/etc/m17link-gateway/gateway.toml` | `/var/lib/m17link-gateway/gateway.sqlite3`, `files/`, `voice/` | journald |
| SDR receiver | none (writes files) | `sdr` TOML / CLI | session logs | session folder |
| Studio | – | `studio-settings.json` | `M17LINK_STUDIO_DATA`, else `%LOCALAPPDATA%\M17Link\Studio` or `~/.local/share/m17link-studio` (`run/`, `logs/`, `simulation/`, `reports/`) | `logs/<service>.log` |

All three services bind to loopback by default. Studio's simulation moves to a free port if the default is taken;
in real mode a taken port is an error and nothing is stopped.

## 4. Processes and lifecycle

| Situation | Before 16.2 | After 16.2 |
|---|---|---|
| Studio and the Station Map | `EmbeddedStationMap` adapter, nothing started (K11) | Studio's start page starts, checks, opens and stops all three services |
| Who stops what | – | only the child processes Studio started in this session (its own process handles); `run/<key>.owner.json` records them for the next session, which never signals them; an instance that was already running is used and left running |
| Stale PID | – | an owner record whose PID is dead is removed; a live one is reported, not signalled |
| Crash of a service | – | state ERROR with the last log lines; Start again |
| Health | – | `/api/v1/health` (map), `/api/v1/livez` (home, gateway); identity by OpenAPI title |
| Shutdown | – | closing Studio stops its own services (SIGINT/terminate, then kill after 10 s) |

## 5. Authentication

| Application | Mechanism | Notes |
|---|---|---|
| Gateway | bearer tokens, PBKDF2, expiry (IR-2), revocation; legacy tokens get a 30-day grace (K12) | rate limit 240/min |
| Home Station | bearer tokens with mandatory expiry; WebSocket authenticates in its first message | rate limit 300/min |
| Station Map | loopback trust for reading; a per-start UI token (`X-M17Map-UI`) for changes; ingest bearer token in `<data>/ingest_token` | CSP unchanged |
| Studio → web apps | demo tokens passed in the URL fragment (`#token=`), never in the query string; the page removes it from the address bar | simulation only |

## 6. Platform assumptions found

| Assumption | Where | Effect | 16.2 |
|---|---|---|---|
| `signal.SIGHUP` exists | Home Station `serve` | the Home Station could not start on Windows, so Studio's simulation failed there | fixed, tested on Windows CI |
| renaming an open file works | Station Map corrupt-database recovery | recovery failed on Windows | fixed |
| `connect()` proves a port is free | Studio port check | a listener with a full backlog looked free on Windows | bind probe added |
| console encoding is UTF-8 | `tests/station_map/test_web_js.py` | false failure on Windows | fixed |
| `ps` exists | a Studio test | not on Windows | portable check |
| `/proc`, systemd | Pi validation runner, Home Station sysmon | Linux only by design | documented |
| `msvcrt` device lock path | `m17link/devlock.py` | was never run on Windows (K16) | now on Windows CI, paths with spaces and Hebrew |
| ARM64 | all Python apps | `apps-arm64` runs the suites on an ARM64 GitHub runner (not a Pi) | unchanged |

## 7. Duplication

- Three launchers start the same three services (`launch_demo.py`, Studio's `services.py`, the Phase 16 endurance
  harnesses). `services.py` is the most complete (ownership, health, port conflicts); `launch_demo.py` stays for its
  documented `--check` users. Merging them is a follow-up, not done here, to keep the existing tool stable.
- Two device-lock implementations existed before Phase 16 IR-9; there is now one (`m17link/devlock.py`).
- Rate limiter and body limit: the Home Station reuses the Gateway's. Kept.
