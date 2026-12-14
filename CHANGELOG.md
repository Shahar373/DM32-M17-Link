# Changelog

All notable changes. Dates are UTC. "Software" means host, simulation or synthetic data; nothing in an entry is
hardware-validated unless it says so. There are no public releases or tags yet.

## [Unreleased] — Phase 16: integration and stabilization (2026-12-14)

### Repository
- `main` (stable, Phase 12.1 baseline `5be7a85`) and `develop` created; `integration/phase-16` merges Sessions 1–4
  (Phases 12.2–12.4, 13A Station Map, 14A Home Station, 15A memory). The two unrelated histories were joined
  without rewriting either (`01bc838`). Branch audit: `docs/development/repository/BRANCH_AUDIT.md`.
- Root docs (CONTRIBUTING, SECURITY, AGENTS, this file), `docs/INDEX.md`, architecture/development/release docs,
  PR and issue templates, a stricter `.gitignore`.

### Firmware (built and stack-checked; NOT flashed)
- Location sharing is OFF after every reboot (never stored as on).
- Coordinates between −1° and 0° keep their minus sign on the radio's screen.
- A missing fix is never shown as fresh; a typed-in position is never sent as GPS.
- Format B location (fix time, source) behind `M17L_VD_LOC_V2`, off in every profile (simulation and host tests only).
- `m17link-lean-net` uses one TCP connection (owner decision; −1,480 B RAM).
- Stack floors per profile (`firmware/stack_floors.json`) checked in CI.

### Gateway
- `UNCERTAIN` delivery state; never re-sent automatically (IR-1).
- API tokens expire (IR-2); Host/Origin allow-list (IR-3); cursor pagination (IR-4).
- Contact positions carry their reception time (`location_v1`); schema v4.

### SDR receiver
- `LOCATION` session events with `m17link.location.v1`; `--status-file`; `SessionLog.abandon()`; repeating
  synthetic source; device lock for live sources.

### Home Station
- Schema v2: positions, Station Directory location column, link to the Station Map, export only with confirmation.
- Reads gateway positions; shared device lock.

### Station Map
- Link back to the Home Station (no iframe); Studio adapter `from_contact()` dates positions by their report.

### Tools and tests
- `tools/demo/launch_demo.py` (+ `.sh`, `.bat`): Gateway, Station Map and Home Station side by side, offline.
- `tests/system`: the 35 end-to-end scenarios of Phase 16G.
- `tools/fwmatrix/` build matrix and stack gate; `tools/phase16/` scale and endurance runs, a 24 h Pi script.

## Earlier phases

Phases 0–12.1 are described in [ROADMAP.md](ROADMAP.md) ("Phase history") and their reports under `docs/phase*/`
and `docs/release/`. Phase 12.1 (2026-12-14) is the first hardware-validated result: two broadcast M17 SMS from a
DM32 to a private Telegram chat via an RSP1A and SDRconnect on Windows.
