<!-- SPDX-License-Identifier: MIT -->
# FP3.1 S1: firmware updater and recovery

2026-12-25. Evidence level of everything here: **HOST / SIMULATED**. No radio, cable, Raspberry Pi or Windows PC was
used. Nothing was flashed.

| Document | What |
|---|---|
| [TOOL_AUDIT.md](TOOL_AUDIT.md) | the external flashing tool |
| [UPDATE_PATHS.md](UPDATE_PATHS.md) | first install, routine update, recovery, configuration backup |
| [FAILURE_MATRIX.md](FAILURE_MATRIX.md) | what can and cannot be recovered; fault injection coverage |
| [TIMING.md](TIMING.md) | simulated phase times and what is not known |
| [ACCEPTANCE.md](ACCEPTANCE.md) | physical acceptance procedure (**not run**) |
| [WIRELESS_FEASIBILITY.md](WIRELESS_FEASIBILITY.md) | wireless update: study only, nothing implemented |
| [HANDOFF.md](HANDOFF.md) | session hand-off |
| [REVIEW_RESPONSE.md](REVIEW_RESPONSE.md) | the findings of UPDATER_REVIEW, one by one |
| [screenshots/](screenshots/) | Hebrew web page and Windows window, simulated radio; web: managed by S4's real gateway; Windows: standalone |
| `requests/` | changes needed in files other sessions own |

## Code

| Path | What |
|---|---|
| `updater/m17link_updater/` | engine, tool adapter, store, journal, lease, simulator, Hebrew view, Windows window, Pi agent, CLI |
| `gateway/vgw/m17link_vgw/update/`, `.../api/routers/update.py` | web API (mounted by the gateway's loader) |
| `gateway/frontend/src/features/update/` | Hebrew web page (registered by S4's `features/update-shell`) |
| `gateway/deployment/updater/` | Pi service and installer ([Hebrew](../../../gateway/deployment/updater/README_HE.md)) |
| (no `windows/*.bat` yet, request 007) | the Windows window starts with `py -3 -m m17link_updater gui` |
| `tests/fp31_updater/` | tests and the timing script |
