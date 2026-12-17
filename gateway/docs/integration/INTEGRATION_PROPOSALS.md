# Integration proposals (changes outside `gateway/` that this session did not make)

This session's write scope was `gateway/` (plus `.github/workflows/gateway-ci.yml`). Everything below would touch
shared code or documents. Each item is a proposal for the owner of that area. None is required for the vehicle
gateway to work.

| # | Area (owner) | Proposal | Why | Risk if left |
|---|---|---|---|---|
| P1 | `firmware/`, `docs/protocol/` (firmware session) | DM32 gateway-mode additions F1–F5 | See [FIRMWARE_HANDOFF.md](FIRMWARE_HANDOFF.md) | DM32 backend stays text-only |
| P2 | `docs/protocol/KISS_INTERFACE.md:4`, `firmware/README.md` (docs owner) | Update the stale "firmware side not written yet" status | Misleads readers | Confusion only |
| P3 | `docs/architecture/RASPBERRY_PI_GATEWAY.md` (docs owner) | Replace "USB CDC" with UART0 via the CH340 programming cable (which also carries PTT) | Wrong hardware description; PTT risk not mentioned | An installer may expect a CDC device |
| P4 | `sdr/` (SDR owner) | Add a `pyproject.toml` so `m17link_sdr` can be pip-installed | The gateway release has to vendor it today (`vendor/m17link_sdr`) | Two copies on a Pi |
| P5 | `gateway/m17link_gateway` (Phase 10) and `gateway/vgw` | **Convergence.** Make the vehicle gateway the single Pi gateway once it is validated on hardware: keep the Phase 10 package as a library (its `RadioAdapter` is already reused), retire its web UI and service | Two gateways share `/opt/m17link-gateway`, `/etc/m17link-gateway`, `/var/lib/m17link-gateway` today. They are kept apart by different unit names (`m17link-gateway` vs `m17link-vgw`), different config files (`gateway.toml` vs `vehicle-gateway.toml`), a data sub-directory (`vehicle/`) and different ports (8017 vs 8480), and only one can hold the radio (device lock) | Operator confusion; two services to maintain |
| P6 | `tests/` root `conftest.py` naming (test owner) | The gateway suite is `gateway/tests`, run in its own pytest process. If it is ever added to the root CI run, its conftest name must not collide (AGENTS.md: suites run in separate processes) | Same `conftest` module name issue the repository already documents | A combined pytest run fails to import |
| P7 | `.github/workflows/ci.yml` (CI owner) | Nothing required. `gateway-ci.yml` is path-filtered and separate. Optionally list it among the required checks once stable | Keep the main CI unchanged | none |
| P8 | `tests/tools/test_systemd_units.py` (tools owner) | Nothing required: it already scans the new units and they pass. Optionally add `m17link-vgw.service` to `test_units_found` | Guards against the unit being deleted | none |
| P9 | `station_map/` (Station Map owner) | Expose the `location.v1` validation as a small importable function | The gateway re-implements the same validity rules (no 0,0, ranges) | Drift between two validators |
