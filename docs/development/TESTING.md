# Testing

Every automated test is software-only: simulated radios, a mock Telegram, synthetic IQ and synthetic positions.
No test touches a real radio, SDR, Telegram account or the Internet. Hardware checks are separate and manual:
[docs/release/HARDWARE_VALIDATION_MATRIX.md](../release/HARDWARE_VALIDATION_MATRIX.md).

## Suites

| Suite | What | Command | Typical time (x86 dev container) |
|---|---|---|---|
| C core (ctest) | M17 PHY/FEC/frames, KISS, TNC, firmware unit tests | `ctest --test-dir build` | < 1 min |
| Conformance | official M17 vectors (969 checks) | `tests/conformance/run.sh build/conformance.json` | 1 min |
| `tests/sdk`, `tests/integration`, `tests/tools`, `tests/sdr` | SDK, KISS, SDR decoder, campaign | `python -m pytest -q tests/integration tests/sdk tests/tools tests/sdr` | 7 min |
| `tests/gateway` | gateway state machine, API, Telegram mock, IR-1..4 | `python -m pytest -q tests/gateway` | 2 min |
| `tests/home_station` | Home Station incl. the real gateway on loopback | `python -m pytest -q tests/home_station` | 1–2 min |
| `tests/station_map` | engine, store, server, JS checks (node) | `python -m pytest -q tests/station_map` | 10 s |
| `tests/system` | the 35 end-to-end scenarios (Phase 16G) | `python -m pytest -q tests/system` | 10 s |
| `tests/memory` | memory tool checks | `python -m pytest -q tests/memory` | < 1 s |
| Links | relative links in all Markdown | `python tools/repo/check_links.py` | < 1 s |

Run the Python suites in **separate processes**: `tests/gateway`, `tests/home_station` and `tests/station_map` each
have a `conftest.py`, and pytest cannot import two modules called `conftest` in one run.

Environment for a local run from the repository root:

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j   # the SDK loads build/core/libm17link
export QT_QPA_PLATFORM=offscreen                                          # Studio tests
export M17LINK_CODEC2=$PWD/build/codec2/install/lib/libcodec2.so          # voice tests, after tools/scripts/build_codec2.sh
```

## Longer runs (manual or scheduled)

| Run | Command | Output |
|---|---|---|
| Scale (1…1000 stations) | `python tools/phase16/scale_run.py --out docs/phase16/data/perf` | `scale.json`, `scale.md` |
| Endurance (all three apps) | `python tools/phase16/endurance.py --minutes 60 --out docs/phase16/data/endurance` | JSON + Markdown |
| 24 h on a Raspberry Pi | `tools/phase16/pi_endurance_24h.sh` | adds temperature and throttling |
| Gateway stress | `python tools/gateway_stress.py --quick` | JSON |
| Offline demo check | `python tools/demo/launch_demo.py --check` | all three answer |

## Labels

Every reported result says what it is: **HOST** (unit or integration test on a PC), **SIMULATION** (simulated
radio/world), **SYNTHETIC** (generated IQ or data), **HARDWARE** (a real radio, SDR or Pi). x86 numbers are never
called Raspberry Pi numbers.
