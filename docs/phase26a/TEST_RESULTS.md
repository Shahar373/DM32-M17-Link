<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: test results

All runs on the session's Linux container (Python 3.13, the pinned C-SKY toolchain, Chromium for the form test).
**No test ran on a radio.** Kinds: HOST, SIMULATION, SYNTHETIC; HARDWARE: none.

## Phase 26A suites

| Suite | Command | Result | Kind |
|---|---|---|---|
| Collector, backup audit, hardware kit | `python -m pytest -q -p no:cacheprovider tests/device_diagnostics` | **80 passed** (65 + 8 + 7) | HOST, SYNTHETIC |
| Firmware module, plain and ASan+UBSan | `tests/device_diagnostics/c/run.sh` | 160 checks, 0 failures, 20,000 cycles (19 simulated restarts, 0 bad cycles) | HOST, SYNTHETIC |
| Section 53 filter | same script, `atest_compat_test` | 13 checks, 0 failures; widest 608 B | HOST, SYNTHETIC |
| Section 53 with PR #17's real module | `M17L_ATEST_SRC=<PR #17 firmware/apps> tests/device_diagnostics/c/run.sh` | 41 checks, 0 failures; 22 keys kept, 0 dropped, 453 B | HOST |
| RadioFoundry host test | `make run-m17l-devdiag` (`firmware/_work/dev/tests/host`) | 160 checks pass | HOST |
| Device info in the simulator | `make run-m17l-devdiag-ui` | 7 scripts pass (English, Hebrew, unknown values, low battery, Back, end of the list in English and in Hebrew) | SIMULATION |
| Dashboard examples current | `python tools/device-diagnostics/make_dashboard.py --check` | up to date | HOST |
| Hardware kit current | `python tools/device-diagnostics/make_kit.py --check` | up to date | HOST |
| Results form in a browser | `test_hwkit.py::test_form_round_trip` (Playwright, Chromium) | export, Hebrew RTL, import round trip; no network request; no page error | HOST |

## Stability (§16)

| Run | Result |
|---|---|
| C module, 20,000 cycles, ASan + UBSan | 0 failures, no sanitizer report |
| Collector `stress --cycles 10000` (seed 26, the default) | 0 exceptions, memory stable ([data/stress_10000.json](data/stress_10000.json)) |
| Collector `stress --cycles 10000 --seed 2026` | 0 exceptions, memory stable ([data/stress_10000_seed2026.json](data/stress_10000_seed2026.json)) |

Each cycle parses one of the fixture answers, two cycles in three after damaging it (`mutate()`): cut short, random
bytes, another schema number, a bad value (`-`, empty, text, negative, too large), too many error entries, a counter
at its top, shuffled lines, keys outside the schema (`mem.0x…`, register-like names); then it builds the JSON and the text summary, and compares every 50th snapshot
with the one before.

## Firmware builds (§17)

| Build | Result |
|---|---|
| lean, lean-net, experimental at levels 0, 1, 2 (`build_variants.py --identity`) | 9 of 9: gate PASS, 0 warnings, symbols PASS, reserves kept; level 0 SHA-256 identical to no overlay for all three |
| Preview with PR #16 and PR #17 (5 builds, scratch tree) | 5 of 5: gate PASS, 0 warnings, reserves kept; screen linked when diagnostics ≥ 1; section 53 only with Audio Test 2 + diagnostics 2 |
| Compile check of section 53 with `-Werror` | pass |

Data: [MEMORY_REPORT.md](MEMORY_REPORT.md).

## Regression suites (each in its own pytest process, as AGENTS.md asks)

| Suite | Result |
|---|---|
| `tests/firmware_validation` | 28 passed |
| `tests/storage` | 40 passed |
| `tests/gateway` | 105 passed |
| `tests/home_station` | 145 passed |
| `tests/station_map` | 157 passed |
| `tests/system` (after building `m17link_core`) | 50 passed |
| `tests/tools` | 150 passed |
| RadioFoundry host tests with overlay 1400 applied (`make -j8 -k run` in `tests/host` of the development tree) | every target passed (exit code 0; 114 test summaries, no failure) — HOST, SIMULATION |
| `tools/repo/check_links.py` | all relative links resolve (after this document existed) |
| `tools/repo/check_case_collisions.py` | 0 collisions |
| `tools/repo/make_project_dashboard.py --check` | up to date |

The first regression run failed to import `fastapi`, `serial` and `PySide6`, and later `libEGL.so.1`, because the
container lacked them. After installing what CI installs (`gateway`, `station_map`, `home_station` and `sdr`
requirements, `pyserial`, `PySide6`, and the system's `libegl1`), every suite passed. No test was changed or skipped.

## Not run

- Anything on hardware: the 33 tests in [hardware_kit/CHECKLIST.md](hardware_kit/CHECKLIST.md) are NOT TESTED.
- `tests/integration`, `tests/sdk`, `tests/sdr`: not affected by this phase (no shared code changed); left to CI.
