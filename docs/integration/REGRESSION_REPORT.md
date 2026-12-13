<!-- SPDX-License-Identifier: MIT -->
# Complete regression (Phase 9.10)

Every suite was discovered in the integrated tree and run there. The counts are this tree's own, not sums of earlier
reports. Earlier results are kept for reference at the end. Environment: Linux container, GCC host build, Python
3.13, PySide6 offscreen. No radio and no SDR were connected.

## Results

| Suite | Command | Result |
|---|---|---|
| CTest (C unit tests, fresh `build/`) | `cmake -B build && cmake --build build && ctest --test-dir build` | **11/11 passed**, 0 warnings |
| CTest under ASan + UBSan | `cmake -B build-asan -DCMAKE_C_FLAGS="-fsanitize=address,undefined"`, `ctest` | **11/11 passed**, no sanitizer report |
| pytest (SDK, integration, Studio offscreen, tools, conformance, fault injection) | `QT_QPA_PLATFORM=offscreen python3 -m pytest tests -rs` | **542 passed, 0 failed, 0 skipped** (6 min 3 s) |
| RadioFoundry host suite (with all 22 overlays) | `make -C firmware/_work/pr/tests/host run` | **exit 0**: every unit, SIL, uiFlowTest, UI crawl, i18n and TX guard test passed |
| M17Link uiSim checks | `m17lMenuAudit`, `m17lInputTest --layout 0/1`, the uiSim variants | **76 screens** audited; keypad A **129/129**, keypad B **129/129**; five uiSim builds, 0 warnings |
| Host TX state screen (new) | four `expect:` checks in `run-ui` (overlay 0300) | passed (unavailable, busy 3/8, stopping, inhibit) |
| Hebrew differential tests | `test_m17h_text`, `test_m17h_input` (512 checks), `tests/sdk/test_m17h_diff.py`, `test_bidi.py` | passed |
| Codec 2 golden | `research/codec2/fetch.sh`, `build_host.sh`, `golden.sh`, `golden.sh --radio-dsp`, `golden.sh --sanitize` | all rc 0; bench, random and sweep OK; speech digest `0x25931957`, 275 frames; `test_c2x1600` PASS |
| TNC conformance | `tests/sdk/test_firmware_status_conformance.py` on fixtures regenerated from the integrated C | passed |
| Transport fault injection | `tests/tools/test_campaign_determinism.py`, bearer and CR-002/005 tests | passed |
| Firmware build matrix | 7 profiles, twice (incremental, clean) | identical hashes, 0 warnings (BUILD_MATRIX.md) |
| Static stack analysis | `make stack-check` per profile | every task fits (MEMORY_REPORT.md) |
| Overlay application | all 22 on a fresh `56417e3e` worktree | apply once, in order, byte-identical result |
| Windows kit | `tests/tools/test_phase9_kit.py`, `kit_check.py --any-python` | 9/9 checks PASS on the assembled kit |

C unit check counts: `test_core` 1,233; `test_kiss` 13,841; `test_tnc` 154; `test_m17link_port` 56; `test_m17l_apps`
227,945; `test_m17l_apps_long` 228,003; `test_m17h_input` 512; `test_m17h_text`, `test_onair_host`,
`m17l_vd_vectors`, `tnc_status_fixtures`: passed.

## Skipped tests

**None in the final run.** The first full run had 3 skips, all with the same cause:

| Test | Skip reason | Action |
|---|---|---|
| `tests/integration/test_pipeline.py:254` (2 cases) | `run tools/scripts/build_codec2.sh`: the reference Codec 2 library was not built | Built (Codec 2 `c7d739e`); both pass |
| `tests/integration/test_pipeline.py:282` | same | passes |

The RadioFoundry host suite, CTest and the uiSim checks have no skip mechanism; all of their tests ran. The HIL tests
(`firmware/_work/pr/tests/hil`) need a radio and were not run: they are hardware tests, not part of this
regression.

## Session 1's campaign nondeterminism

The report said the same seed gave 556 successes / 173 corrupt in one run and 558 / 186 in another.

| Revision | Result (successful / rejected / detected corrupt / undetected / timeout / cancelled, watchdog) |
|---|---|
| `cb52305`, `aec3eab`, the integration head (PYTHONHASHSEED 1 and 2), `cb52305^` with the script copied | 558 / 186 / 171 / 0 / 23 / 62, watchdog 91, identical JSON apart from the wall time, also under CPU load |
| `8ceb66d`, `ad79b3b`, `0fd03f1` (before `8038f84` aligned the simulator with the firmware) | 523 / 206 / ... |

No committed revision gives 556 / 173. Every committed revision reproduces its own numbers exactly, whatever the hash
seed, the clock and the CPU load. The 556 / 173 figure therefore came from an uncommitted working tree: **a code
change, not wall-clock behavior, scheduling or shared state.**

`tests/tools/test_campaign_determinism.py` keeps it that way, without retrying anything:

- the same seed twice in one process gives identical results;
- a monotonic clock that leaps forward does not change the distribution;
- PYTHONHASHSEED 0 and 4242 give the same results;
- a pin for n=64: successful 39, rejected 12, detected corrupt 7, undetected 0, timeout 2, cancelled 4.

## Earlier records (kept)

| Source | Reported |
|---|---|
| Session 1 | 468 pytest passed, 0 failed, 0 skipped; CTest 7/7 |
| Session 2 combined firmware | CTest 11/11; 225 pytest passed, 43 skipped; RadioFoundry host suite passed |
| Session 3 | CTest 9/9; 512 keypad unit checks; 129 input flow checks; 76 menu screens |

The integrated tree runs the union of these suites plus Phase 9's own tests, so its counts are not their sum.
