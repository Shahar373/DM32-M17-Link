<!-- SPDX-License-Identifier: MIT -->
# Test results (Phase 16.1)

All tests ran in a Linux cloud container (Ubuntu, Python 3.13, csky-elf-gcc 14.2.0). No radio, serial device or SDR
was connected. **HARDWARE: none.** Each Python suite ran in its own pytest process, as AGENTS.md asks.

## 1. Results

| Suite | Command | Kind | Result |
|---|---|---|---|
| Core C library | `cmake -S . -B build && cmake --build build && ctest --test-dir build` | HOST | 15/15 pass |
| RadioFoundry host suite with all 36 overlays (final tree) | `make -C firmware/_work/pr/tests/host -j4 run` | HOST, SIL | exit 0; 134 suites report "0 failures", none reports a failure; includes `m17lStackViewTest` (26 checks) |
| RadioFoundry UI flows | `make -C firmware/_work/pr/tests/host -j4 run-ui` | SIMULATION | exit 0 |
| `m17lStackViewTest` under ASan + UBSan | `make m17lStackViewTest SANFLAGS="-fsanitize=address,undefined -fno-sanitize-recover=all"` | HOST | 26 checks, 0 failures, no sanitizer report |
| Toolkit | `python -m pytest -q tests/firmware_validation` | HOST | 28 passed |
| Firmware and repository tools | `python -m pytest -q tests/tools` | HOST | 119 passed |
| Memory tools | `python -m pytest -q tests/memory` | HOST | 16 passed, 6 skipped (below) |
| SDK | `python -m pytest -q tests/sdk` | HOST | 298 passed + 19 bidi tests passed after installing `python-bidi` (first run: 3 skipped for the missing module) |
| System (end to end, simulated) | `python -m pytest -q tests/system` | SIMULATION | 37 passed |
| UI regression gallery | `python3 tools/firmware-validation/ui_gallery.py` | SIMULATION | 102/102 scenario runs pass; 6 layout runs complete ([UI_REGRESSION.md](UI_REGRESSION.md)) |
| Menu audit | `tools/memory/menu_audit.sh` | SIMULATION | integration 79, lean 73, lean-net 74 screens; navigation checks passed |
| Profile matrix | `python3 tools/fwmatrix/profile_matrix.py --build` | BUILD | 20/20 built, 0 warnings |
| Feature matrix | `python3 tools/firmware-validation/feature_matrix.py` | STATIC | 5 profiles, 18 mandatory features, 0 problems |
| Static stack check + gate | `make stack-check` ×5, `tools/fwmatrix/stack_gate.py` | STATIC | every task fits; gate pass with raised floors |
| Preflight (CI steps) | `m17link_preflight.py`, `check_fw_report.py` | BUILD | GO for daily, integration, experimental, released RX-only image |
| LGPL relink kit | `firmware/scripts/make_relink_kit.sh m17link-daily` | BUILD | relinked image identical |
| Reproducibility | `firmware/lean/build_lean.sh --twice` ×2 clean clones, 5 profiles | BUILD | 20/20 builds reproducible, A = B ([REPRODUCIBILITY.md](REPRODUCIBILITY.md)) |
| Toolkit offline flow | `python3 tools/firmware-validation/fwval.py simulate` | SYNTHETIC | NOT VERIFIED (by design); every step passes |

The other suites (`tests/gateway`, `tests/home_station`, `tests/station_map`, `tests/sdr`) cover applications that
Phase 16.1 did not change. They belong to the Phase 16.2 session and were not run here.

## 2. Skipped tests and why

| Test | Reason |
|---|---|
| `tests/memory/test_memory_tools.py` (6 cases) | Builds B00, B18 and B19 of the Phase 15 memory matrix were not measured in this phase (`tools/memory/build_matrix.sh B00 B18 B19`). Not needed for 16.1 |
| `tests/sdk/test_bidi.py`, `test_m17h_diff.py` (3, first run) | `python-bidi` was not installed. After installing it, all 19 tests in those files passed |

## 3. Environment failures (not code failures)

| Test | First result | Cause | After fixing the environment |
|---|---|---|---|
| `tests/tools/test_phase9_kit.py::test_kit_builds_and_checks_offline` | FAIL | pyserial, PySide6 and `libegl1` missing in the container (CI installs them) | pass |
| `tests/system` | all skipped | `fastapi` missing | 37 passed |

## 4. Regression tests added for bugs fixed in this phase

| Bug | Test |
|---|---|
| The profile matrix lost the RAM figure when ld printed it in KB | `tests/firmware_validation/test_profile_matrix_parse.py` |
| The toolkit showed the static free figure as the runtime minimum (it is net of the 128 B margin) | `test_reading_below_the_static_prediction_is_reported` (5 cases) in `tests/firmware_validation/test_fwval.py` |
| `m17_stack` boundary cases (128/127, zero, untracked, too many tasks, reply width) | `m17lStackViewTest` |

No threshold was lowered. The stack floors in `firmware/stack_floors.json` were only raised.
