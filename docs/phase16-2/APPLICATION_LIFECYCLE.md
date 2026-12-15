# Phase 16.2: application lifecycle

How each application starts, is checked, stops and recovers, on the operator PC (Studio, launcher) and on the
Raspberry Pi (systemd). Code references are to this branch.

## Start

| Path | What happens | Owner of the processes |
|---|---|---|
| Studio → Start integrated simulation | `ServiceManager.start_simulation()`: Station Map, Gateway, Home Station demos in that order (the Home Station links to the map) under `<Studio data>/simulation/<service>` | Studio (process handles) |
| Studio → Open Station Map | start if needed, wait for health, open the browser | Studio, unless already running |
| `windows/SIMULATION.bat` | Studio with `--simulation --open-map` | Studio |
| `m17link_apps.py simulation --headless` | the same manager without a window; Ctrl+C stops | the launcher |
| `m17link_apps.py map` / `home` | real mode: the map with real sources; the Home Station only with a configuration file | the launcher |
| `tools/demo/launch_demo.py` | the three demos, older tool kept for its users | the script |
| systemd (Pi) | `m17link-gateway`, `m17link-home`, `m17link-home-receiver`, example `m17link-station-map` | systemd |

## Health

| Service | Endpoint | Unauthenticated | Used by |
|---|---|---|---|
| Station Map | `/api/v1/health` (has `schema`) | yes (loopback) | Studio, launcher, Pi runner |
| Home Station | `/api/v1/livez` | yes, says only alive/not | Studio, launcher, Pi runner, systemd watchdog (sd_notify) |
| Gateway | `/api/v1/livez` | yes | same |

Identity is checked separately (OpenAPI `info.title`), so another program on the port is never taken for ours.

## Stop

| Path | Behaviour |
|---|---|
| Studio Stop / Stop what Studio started / closing Studio | `terminate()` (SIGTERM on POSIX, TerminateProcess on Windows); wait up to 10 s; then kill. Owner record removed |
| Launcher Ctrl+C | `ServiceManager.shutdown()`: the same for every service it started |
| systemd | `KillSignal=SIGTERM`, `TimeoutStopSec=20`; the services finish the current request, close SQLite cleanly |
| Pi validation runner | stops only its own `--simulated` demos; never touches installed services |

## Recovery

| Failure | Detection | Recovery |
|---|---|---|
| Service crash (PC) | exit code seen by Studio | Error state with log tail; the operator starts it again (no automatic restart loop on the PC) |
| Service crash (Pi) | systemd | `Restart=on-failure`, 5 s, growing to 2 min (Home Station); exit 2 (bad configuration) is not restarted |
| Hang (Pi) | `WatchdogSec` (Home Station 30 s, Gateway 60 s) | restart |
| Stale owner record | dead PID | record removed at Studio start |
| Corrupt Station Map database | `quick_check` | moved aside as `*.corrupt-<time>`, new database (now also on Windows) |
| Interrupted 24 h validation | `state.json` | the same command continues; the gap is reported |
| Power loss | SQLite WAL | databases consistent; e2e s13 checks integrity after restart |

## What never happens automatically

- No service transmits on its own. The Gateway queues radio messages for the operator's authorization (screenshot 21).
- Studio never stops a process it did not start.
- No location is shared without the operator's explicit confirmation (the Station Map sharing switch asks for a
  typed confirmation and is off at every start).
