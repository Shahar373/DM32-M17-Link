# Phase 27A test results (HOST, SIMULATION, SYNTHETIC, BUILD)

Run locally on Linux (Python 3.12, gcc, the pinned RadioFoundry tree with overlays 0001–1500) by
`tools/phase27a/run_regression.sh` (which runs `tools/phase25_1/run_regression.sh` first), on the integration branch
before the remote merges. CI results: CI_REPORT.md.

| Suite | Result | Notes |
|---|---|---|
| ctest (core library) | PASS, 15/15 | |
| gateway | PASS, 105 | |
| home_station | PASS, 145 | |
| station_map | PASS, 157 | |
| system | PASS, 50 | |
| sdk | PASS, 313 (3 skipped) | |
| sdr | PASS, 114 (1 skipped) | |
| integration | PASS, 160 (3 skipped: need the LGPL Codec 2 build) | first run: 6 collection errors, the container lacked libEGL (PySide6); rerun after installing it |
| tools | PASS, 150 | first run: 1 failure, same libEGL cause; rerun |
| memory | PASS, 30 (6 skipped) | |
| firmware_validation | PASS, 28 | |
| storage (+ C, ASan) | PASS, 40; ctest 15/15 | |
| four apps in one process | PASS, 457 | |
| audio-lab, full mode required | PASS, 231 | first run: 22 errors (c2fx not fetched in the container, full mode refuses skips) and 1 real failure: the Phase 22C test forbade any profile enabling the Audio Test; narrowed to "only m17link-preview" (PR_REVIEW.md) |
| audio-lab selftest | PASS, 9/9 | |
| Audio Test host checks (levels 1–3, fuzz, ASan + UBSan) | PASS (1,395,130 + 1,568 + 279,665 checks) | after fetching the pinned c2fx |
| messenger C / UI | PASS, 1402 checks / 2 | |
| home-e3 | PASS, 29 | |
| device diagnostics (pytest) | PASS, 83 | 3 tests added in 27A |
| device diagnostics C, plain + ASan, with the real Audio Test module | PASS (13 + 41 checks; 20,000 cycles) | |
| diagnostics dashboard / hardware kit / 27A examples checks | PASS | |
| preview (Phase 25B + RC1 simulator, EN/HE) | PASS, 120 | 28 RC1 cases (incl. the F-8 regression case) |
| RF tree host tests, `make run`, `run-ui`, `run-m17l-rc1` | PASS | |
| case collisions, documentation links, project dashboard | PASS | |
| stability campaigns | PASS | STABILITY_TESTS.md |

Not run: anything on a radio, an SDR or a real microphone.
