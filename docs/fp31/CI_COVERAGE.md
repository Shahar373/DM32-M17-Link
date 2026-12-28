<!-- SPDX-License-Identifier: MIT -->
# CI coverage and skipped tests

2026-12-24. Owner: S7. Read from the workflow files, and from the job logs of CI on `d3c3c17` and `8609b6b` (HOST, SIMULATION, BUILD VERIFIED).

## What runs where

| Suite | Workflow, job | Starts | RadioFoundry there | Result |
|---|---|---|---|---|
| `tests/fp3` | `ci`, `messenger-ui` | every push | yes; its absence fails (`M17LINK_REQUIRE_FW`) | 229 passed, 2 skipped |
| `tests/fp3_kit` with ST-02 | `fp3-kit`, 5 parts on Linux and Windows | paths of the kit | yes, both pinned revisions | `8609b6b`: passed, but 25 tests skipped on Linux and 28 on Windows: see G-8 |
| `tests/fp31` | `ci`, `memory-and-docs` | every push | not needed | passed |
| Firmware: 12 M17Link and 2 receive-only profiles, stack floors, preflight | `ci`, `firmware` | every push | yes | passed |
| `gateway/tests` (vehicle gateway) | `gateway-ci` | paths, **widened in Phase 1** | no | `8609b6b`: 992 passed, 14 skipped, on x86-64 and arm64 |
| `gateway/tests`, the C4B/C5 tests that need firmware | `ci`, `messenger-ui` | every push | yes | 4 + 7 passed |
| `tests/gateway` (Phase 10) | `ci`: `gateway`, `apps`, `apps-arm64` | every push | not needed | passed |
| `tests/system_integration` | `ci`, `system-integration` | every push | yes; `guard.py` fixes the count at 209 and names the expected xfail | 206 passed, 2 skipped, 1 xfail |
| `tests/hddata`, `tests/datavoice` | own workflows | paths; every pull request | no | not started |

**A frozen candidate runs everything** (2026-12-27): the path filters start only what a commit touches, so the candidate itself could have two green workflows and seven taken over from earlier commits.
A change of [`CANDIDATE_REVISION`](CANDIDATE_REVISION) starts all of them. Change it only to freeze a candidate.

## Tests skipped without RadioFoundry

| Tests | Without it | Covered by | State |
|---|---|---|---|
| `tests/fp3` (all modules) | skipped | `messenger-ui` | covered |
| `tests/fp3_kit` (83 in the Phase 0 run) | skipped | `fp3-kit` | covered when a kit path changes |
| 10 of the 12 ST-02 tests | skipped, **also in `fp3-kit`**, here and on the release branch | none | **closed**, G-8 |
| `gateway/tests` `test_rc23_c4b.py` (4), `test_rc23_c5.py` (7) | skipped in `gateway-ci` | `messenger-ui` | covered |
| `tests/memory/test_small_libc_formats.py` (3 profiles) | skipped in **every** job | none | **closed:** now in `firmware`, where a skip fails |
| `tests/tools/test_phase9_kit.py` (1) | skipped in **every** job | none | open, low: a kit of an old phase |
| `tests/memory/test_memory_tools.py` (6) | need the old memory-matrix builds | none | open, low |

A green local run without RadioFoundry says nothing about these. Give the skip count with every result.

Not RadioFoundry: 2 tests of `tests/fp3` skip because the IMBE codec library is not built in that job. HD voice objects of that codec are
therefore not carried through the firmware chain in CI.

## Gaps

| # | Gap | State |
|---|---|---|
| G-1 | `gateway-ci` did not start for changes of code the gateway runs from the checkout: SDK, `core`, `hddata`, `datavoice`, `sdr`, `station_map`. S2 and S3 could break the vehicle gateway with a green CI | **closed** |
| G-2 | `test_small_libc_formats.py`, above | **closed** |
| G-3 | `long.yml` and the weekly part of `sdr-modem-ci.yml` **cannot start**: GitHub takes schedules and manual runs only from workflows on the default branch, which has `ci.yml` alone | **closed for FP3.1** without a change of the default branch: [VALIDATION](VALIDATION.md) runs their checks on a push to `validation/fp31-*`. The two files themselves still cannot start |
| G-4 | `gateway/tests` declares a mark `endurance`, but no test carries it: `-m "not endurance"` leaves nothing out | no gap in tests; the long runs are scripts and are in [VALIDATION](VALIDATION.md) |
| G-5 | Two equal firmware builds were checked only in `long.yml`, and for no FP3 profile | **closed:** two clean builds on two runners, compared byte by byte, for FP3 Full, Dedicated and Engineering |
| G-6 | The 85 % flash and RAM lines have no gate | reported as a warning; a gate is S3's (X-4) |
| G-7 | Skip reasons were not printed in the `linux` and `gateway-ci` jobs | **closed** (`-rs`) |
| G-8 | `fp3-kit` was green while 10 ST-02 tests skipped (the job puts RadioFoundry in `_work/pr`, the test looked in `_work/rf`) and 15 workbook tests skipped (no LibreOffice). Its earlier green runs, also on `1d71e79`, are **no evidence** for these tests | **closed:** both are there now, and on Linux a skip fails the job |
| G-9 | Tests skipped for a missing Python package: `scipy` (SDR, gateway receivers), `bidi` (SDK) | **closed:** installed |
| G-10 | 2 tests of `test_get_device.py` in `system_integration` want local firmware trees (`/home/user/dm32-c10`, `-c12`) that no job has | open, low |
| G-11 | `sdr-modem`, job `gateway-integration`, tested the gateway of **`develop`**, not of the commit: a changed gateway was never tested there | **closed** |
| G-12 | The job `gateway-integration` of `sdr-modem` had `continue-on-error`: it failed on `29f77959` while the workflow said "success" | **closed**: S6 fixed the race and reproduces it without timing; the exception is removed, the job is binding |
| G-13 | `tests/fp31_studio` and `tests/fp31_firmware` would have run nowhere | **closed** |
| G-14 | A newer push cancels a run that is still **waiting**. With seven branches and full queues most `ci` runs end as "cancelled" | few pushes; cancelled is not passed |
| G-15 | Nothing checked every Python file against 3.11, the oldest version in use. S4's syntax error was found only because `gateway-ci` imports that file | **closed**: `tests/fp31/test_python311.py`, run with 3.11 in `memory-and-docs` |
| G-16 | S6's lab screens (`tools/station_map/lab_screens.mjs`) run in no job. Run by hand on the merged tree: map, graphs, events, comparison and report pass; the research tab waits for S5's result files, which are not on this branch on purpose, so the script ends with an error there and the later screens were not run | open: S6 makes that tab optional in the script, then S7 adds it to the `browser` job |
| G-17 | `composite` in `system-integration` built `develop` also for the integration branch, and could fail without a red workflow. It did, seven times | **closed:** on `integration/**` it builds the pushed commit and must pass. **Look at jobs, not at workflows:** the job `integration` in `datavoice` may still fail quietly; it tests two old branches |

## Runs of the integration branch

2026-12-25, 16:15 UTC, the candidate `4f96ed84`:

| Commit | Passed |
|---|---|
| `8d52d25e`, tests and documents after the candidate | `ci` [51797126669](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51797126669), `gateway-ci` [51797126622](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51797126622) |
| `4f96ed84` | `fp31-s3-firmware` [51790227205](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51790227205), `hddata` [51790227152](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51790227152), `fp31-validation` [51793380200](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51793380200) |
| `622a01de` | `ci` [51787700172](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51787700172), `gateway-ci` [51787700229](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51787700229), `sdr-modem` [51787700168](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51787700168), `fp31-s1-updater` [51787700179](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51787700179), `fp31-s2-studio` [51787700202](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51787700202) |

Red runs of the day, by cause: [COORDINATION](COORDINATION.md#red-runs-since-phase-2-by-class). Before that:

Read on 2026-12-25, 00:26 UTC, job by job. Waiting, running and cancelled are **not** passed.

| Commit | Workflow | Result |
|---|---|---|
| `60333a17` | `ci` [51680703940](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51680703940) | **all 19 jobs passed**; skips below |
| `92c007d9` | `system-integration` 51687298572, `fp3-kit` 51687298556 (10 parts), `hddata` 51687298593 | passed |
| `92c007d9` | `sdr-modem` 51687298401 | passed, **and its job `gateway-integration` really did**: 71 run, none skipped, now against this commit's gateway |
| `92c007d9` | `ci` 51687298509, `gateway-ci` 51687298384, `datavoice` 51687298495 | `datavoice` passed; `ci` running, 2 of 17 jobs passed, none failed; `gateway-ci` waiting |
| `ff26f3b4` | `gateway-ci` 51680474869 | all 7 jobs passed; `gateway/tests` 1017 passed, 12 skipped, on x86-64 and arm64 |
| `ff26f3b4`, `29f77959`, `02a594bc` | `ci` | cancelled, replaced by a newer push |
| `29f77959` | `gateway-ci` 51680460728 | all 7 jobs passed; `gateway/tests` 1014 passed, 12 skipped, on x86-64 and arm64 |
| `29f77959` | `sdr-modem` 51680460721 | shows success, but job `gateway-integration` **failed** (1 of 71): intermittent, a test race older than the merge ([evidence](s7/requests/001-s6-ack-race.md)). Nothing was reverted |

Skipped in `ci` of `60333a17`:

| Job | Skipped | Why |
|---|---|---|
| `windows-apps` | 5 | reason not printed |
| `memory-and-docs` | 9 + 1 + 1 | the last: Playwright for Node is not installed; the others: reason not printed |
| `system-integration` | 2, and 1 expected failure | G-10; the numbers are fixed by `guard.py` |
| `messenger-ui` | 2 | the IMBE codec library is not built |
| `windows-labs` | 26 + 1 | one needs a POSIX launcher; the others: reason not printed |
| `linux` | 8 | FastAPI is not installed there (6; the `apps` jobs run them), Windows only (1), no RadioFoundry (1) |
| `windows-validation` | 4 | reason not printed |

Classes used for a red job: product regression, test regression, existing baseline failure, infrastructure, missing dependency, intermittent, superseded.

## Intermittent failure: `test_a_lost_final_report_is_asked_for`

**Finding: a defect of the test. Not a product defect, not a race, not the environment.** No change of Gateway code is needed.

The test drops the radio's `DONE` report to see that the gateway asks for it. It recognized the report by fixed offsets in the raw KISS
frame. The burst number stands before the state byte and is random (`radio/dm32/hdtrx.py`), and KISS sends the bytes `0xC0` and `0xDB` as two. With such
a number the test did not recognize the report, dropped nothing, and failed with `assert ([])`. Expected rate: 1 − (254/256)² = 1.6 %.

| Evidence (HOST, SIMULATION) | Result |
|---|---|
| Old test, number forced to `0x00C0`, `0xC012`, `0x00DB`, `0xDB12` | fails every time, same message |
| Old test, forced `0x1234`, `0x0003` | passes |
| Old test, random numbers, 700 runs, 12 processes and 4 busy loops on 4 cores | 17 failures; each with an escaped number, and no run with an escaped number passed |
| New test, same load | 120 of 120 passed |

The test now decodes the frame, always uses `0x00C0`, and checks which burst it dropped. Nothing waits longer, repeats or asserts less.
The file belongs to S4: S4 takes the change with the next merge of the integration branch.
