# Instructions for AI coding agents

This file is for Claude Code, Codex and any other agent working in this repository. Humans: see
[CONTRIBUTING.md](CONTRIBUTING.md).

## Start of a session

1. Read [STATUS.md](STATUS.md), [ROADMAP.md](ROADMAP.md) (Phases 16–24) and
   [docs/phase16/HANDOFF.md](docs/phase16/HANDOFF.md).
2. Branch from `develop` (`claude/<topic>` or `feature/<topic>`), never from a historical session branch.
3. Fill in the session-start template in [docs/development/PARALLEL_SESSIONS.md](docs/development/PARALLEL_SESSIONS.md)
   if other sessions run at the same time, and stay inside the files your session owns.

## Hard rules

- **Never** flash a radio, transmit, connect to a real radio or SDR, write a radio's external flash, or change a
  physical device's settings. Use the simulators (`gateway` sim world, `m17link_sdr` synthetic source, Station Map
  simulation, Home Station `demo`).
- **Never** use real Telegram credentials or send real Telegram messages. Use `MockTelegramApi` / `MockBotApi`.
- **Never** force-push, rewrite shared history, delete a branch with unique commits, or discard uncommitted work.
- **Never** remove or weaken a safety check, the stack gate or a test to get a green build.
- **Never** change `firmware/upstream.lock` (the RadioFoundry pin) unless the task is exactly that.
- **Never** publish firmware binaries or create a public release.
- Label results honestly: HOST, SIMULATION, SYNTHETIC or HARDWARE. "Not verified" is an acceptable answer.

## Where things are

| Path | What |
|---|---|
| `core/`, `host/kiss/` | M17 core library (C) and KISS |
| `host/sdk/python/m17link/` | Python SDK (messenger, vdata, location, devlock, CPS) |
| `firmware/` | overlay, profiles, scripts; `firmware/_work/` is the local build tree (ignored) |
| `gateway/` | Raspberry Pi gateway (FastAPI + SQLite) |
| `sdr/` | receive-only SDR decoder and Telegram notifier |
| `station_map/` | Station Map (positions; FastAPI + vanilla JS) |
| `home_station/` | Home Station dashboard (FastAPI + vanilla JS) |
| `studio/` | desktop Studio (PySide6) |
| `tests/` | one folder per component; `tests/system` = end-to-end scenarios |
| `tools/` | build matrix, stack gate, demo launcher, repo tools, performance runs |
| `docs/` | start at [docs/INDEX.md](docs/INDEX.md) |

## Running tests

Each Python suite runs in its own pytest process (their `conftest.py` modules share a name):

```bash
python -m pytest -q tests/gateway; python -m pytest -q tests/home_station; python -m pytest -q tests/station_map
python -m pytest -q tests/system
```

The native library must be built first (`cmake -S . -B build && cmake --build build --target m17link_core`).
Firmware: [docs/development/BUILD_MATRIX.md](docs/development/BUILD_MATRIX.md). Do not commit while a firmware
reproducibility build runs: the build identity uses the commit time of `HEAD`.

## End of a session

Write the hand-off template from PARALLEL_SESSIONS.md, update STATUS.md if a component's state changed, push your
branch and open a PR to `develop`. Do not merge your own PR unless the owner asked for it and CI is green.
