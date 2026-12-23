<!-- SPDX-License-Identifier: MIT -->
# FP3 HD laboratory: status and file ownership for parallel sessions

23 December 2026. Branch `integration/fp3-hd-lab`, from `integration/field-preview-2.1` @ `7261563`. **Published for inspection. Not flashed, not on air, not approved for either radio.**
QA and kit sessions: branch from here, do not push here, report findings instead of editing owned files.

## State

| Area | State |
|---|---|
| Firmware, IMBE 4400 and HD DATA reception, standard M17 | integrated; HOST, SIMULATION and BUILD |
| Flash, RAM, stacks | 81.79 %, 82.11 %, every task fits ([RESOURCES](../fp3/RESOURCES.md)) |
| Radio-side host interface | receiving half done, [HDRAW v1](../hd-data/RAW_FRAME_INTERFACE.md), [KISS](../protocol/KISS_INTERFACE.md) |
| Gateway, SDR, Studio, web page | integrated and tested; no further work planned here |
| Final suites | results marked "pending" in [TEST_REPORT](../fp3/TEST_REPORT.md) are still running |

## What stops a hardware candidate

| # | Blocker | Who |
|---|---|---|
| 1 | **Nothing can send HD.** The laboratory image is receive only, so two radios cannot exchange HD voice or data. It needs a signal generator (gate G6 of the [plan](../fp3/HARDWARE_PLAN.md)) or a transmitter, [stage T1 on](../fp3/TX_PLAN.md) | owner decides |
| 2 | The preflight tool says **NO-GO** for both images. It has no mode for a locked transmitter and expects a real transmit entry. This is right and must not be bypassed; it needs a mode that proves the lock | this session |
| 3 | No kit maker for these profiles; `tools/fp21/make_kit.sh` is for FP2.1 only | kit session |
| 4 | IMBE licence review is open: **no image or built library may be given away**, not even as a CI artifact or a public kit download (the repository is public). No new IMBE recordings either | owner |
| 5 | Execution times and modem SRAM behaviour are unknown until steps A4 and A6 | hardware |
| 6 | Full backup and tried recovery for **each** radio, the new one included; its hardware and stock version may differ | owner |

What two radios can do now: stages A and B. A runs the laboratory image and does its self-test (IMBE both ways, HD frames, from memory); B sends standard M17 with its approved firmware.

## Owned by this session

Do not edit; send a request.

- `firmware/**`, `host/kiss/**`, `.github/workflows/ci.yml`, `.github/workflows/hddata-ci.yml`
- `hddata/**`, `research/m17link-hd-voice-data/**`
- `tests/fp3/**`, `tests/hddata/**`, `tests/unit/test_m17link_hdraw.c`, `test_m17l_apps_hd.c`, `test_m17link_libc.c`, `tests/preview/test_preview_profile.py`
- `tools/fp3/**`, `tools/modem/**`, `tools/preflight/**` (for blocker 2)
- `docs/fp3/**`, `docs/hd-data/**`, `docs/protocol/KISS_INTERFACE.md`, `STATUS.md`, `CHANGELOG.md`

## Changed here, now released

Already modified on this branch. No edits are in progress; another session may take them if it says so first.

- **Gateway:** `gateway/vgw/m17link_vgw/`: `_paths.py`, `cli.py`, `api/`, `config/`, `events/`, `location/` (each `__init__.py`), `core/gateway.py`, `core/hddata.py`, `radio/scheduler.py`,
  `radio/dm32/{__init__,hdraw,simulated}.py`, `telegram/{live,service}.py`; `gateway/tests/integration/test_api_hddata*.py`; `gateway/docs/api/API.md`
- **Web page:** `gateway/frontend/src/`: `App.tsx`, `api/{client,types}.ts`, `components/{Layout.tsx,nav.ts}`, `i18n/{en,he}.ts`, `lib/wav.ts`, `pages/HdData.tsx`; `gateway/tests/browser/{hddata.mjs,run.sh}`
- **SDR:** `sdr/m17link_sdr/{hd,hd_rx,cli,labcli,config,runner}.py`, `sdr/benchmarks/hd_{air,sweep}.py`, `sdr/docs/`, `tests/sdr/test_hd_reception.py`
- **Studio:** `studio/m17link_studio/{app,hddata_view}.py`, `tests/integration/test_hddata_studio.py`

Free for the kit session: a new folder `tools/fp3-kit/` and `docs/fp3-kit/`. Free for QA: `tests/fp3_qa/` and `docs/fp3-qa/`.

## Start here

[HD_LAB](../fp3/HD_LAB.md) (what it is, how to build), [ACCEPTANCE](../fp3/ACCEPTANCE.md), [RISKS](../fp3/RISKS.md), [HARDWARE_PLAN](../fp3/HARDWARE_PLAN.md), [hand-off](FP3_HD_LAB_HANDOFF.md).
