# Component matrix (Phase 16)

> **Historical record.** The current feature list is [FEATURE_MATRIX](../field-preview-2.1/FEATURE_MATRIX.md).

Levels: **HW** = verified on real hardware by the operator; **SIM** = verified in simulation or on synthetic data;
**HOST** = unit/integration tests on a PC; **BUILD** = compiles and passes static checks only; **—** = not done.
The authoritative per-item hardware list is [HARDWARE_VALIDATION_MATRIX.md](../release/HARDWARE_VALIDATION_MATRIX.md).

| Component | Path | Language / runtime | Port | Database | Software level | Hardware level | Tests |
|---|---|---|---|---|---|---|---|
| M17 core | `core/` | C11 | – | – | HOST (conformance 969/0) | DM32 SMS path HW (Phase 12.1) | ctest, conformance |
| KISS + control ext. | `host/kiss/` | C, Python | – | – | HOST | — (physical host path pending) | ctest, `tests/sdk` |
| Python SDK | `host/sdk/python/m17link/` | Python 3.11+ | – | – | HOST | partial (SDR path) | `tests/sdk` |
| Firmware `m17link-integration` | `firmware/` | C (RadioFoundry) | – | flash settings | BUILD + host UI tests | boot, identity, SMS HW (Phase 12.1) | firmware CI, stack gate |
| Firmware `m17link-lean` (preferred daily, pending HW) | `firmware/` | same | – | – | BUILD + stack gate | — | same |
| Firmware `m17link-lean-net` (optional) | `firmware/` | same | – | – | BUILD + stack gate | — | same |
| Gateway | `gateway/` | FastAPI, SQLite | 8017 | schema v4 | SIM | — (Pi, radio, Telegram not verified) | `tests/gateway` (99) |
| SDR receiver | `sdr/` | Python, numpy | – | session JSONL | SIM / SYNTHETIC | RSP1A + SDRconnect → Telegram HW (Phase 12.1) | `tests/sdr` |
| Station Map | `station_map/` | FastAPI, SQLite, JS | 8417 | store v2 | SIM | — | `tests/station_map` (144) |
| Home Station | `home_station/` | FastAPI, SQLite, JS | 8020 | schema v2 | SIM | — (no Pi run) | `tests/home_station` (143) |
| Studio + CPS | `studio/` | PySide6 | – | – | HOST (offscreen) | — | `tests/integration` |
| OnAir plugin | `plugins/onair/` | C ABI v1 | – | – | HOST (stand-in host) | — (not loaded in OnAir) | ctest |
| Demo launcher | `tools/demo/` | Python | 8017/8417/8020 | temp folders | HOST | n/a | `tests/integration/test_demo_launcher.py` |
| System scenarios | `tests/system/` | pytest | – | – | 35 scenarios SIM | n/a | 37 tests |
