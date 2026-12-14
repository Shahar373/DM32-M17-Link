# Regression report (Phase 11.12)

Everything was run in this container (Linux x86_64), on the branch's head after overlay 0307. Nothing ran on a radio. The tests were not repeated until they passed: each figure below comes from one run, and every failure seen is listed under "Failures seen".

## Firmware builds

`firmware/scripts/build_profiles.sh m17link-daily m17link-integration m17link-experimental m17link-c1a m17link-c1a-ramfft m17link-msg-long daily-rx-only`

| Profile | Flash | RAM | Warnings | Image checks |
|---|---|---|---|---|
| m17link-daily | 678,636 | 183,536 | 0 | TX guard, no RAM stub, 1600, KISS, no simulator code, no prototypes: OK |
| m17link-integration | 751,132 | 184,200 | 0 | same: OK |
| m17link-experimental | 751,664 | 184,200 | 0 | same: OK |
| m17link-c1a | 682,092 | 184,032 | 0 | same: OK |
| m17link-c1a-ramfft | 682,088 | 185,192 | 0 | same, FFT in RAM: OK |
| m17link-msg-long | 678,996 | 186,456 | 0 | same: OK |
| daily-rx-only | 586,992 | 173,000 | 0 | `tx()` stub, no RAM stub, KISS: OK |

Integration and experimental were rebuilt after overlay 0307 (Hebrew strings only); the other five are from the same branch before it, and 0307 does not reach them (no `CONFIG_LANG_HE`).

Stack check: every task of every profile fits. UI task free: 392 B (daily, integration, experimental, c1a, c1a-ramfft), 332 B (msg-long), 428 B (rx-only). Details in MEMORY_REPORT.md.

## Fresh tree, repeated sync

| Check | Result |
|---|---|
| A new RadioFoundry worktree at the pinned commit `56417e3e`, `build_profiles.sh` with `M17LINK_FW_TREE` pointing at it | 27 of 27 overlays applied (before 0307) |
| Its m17link-integration and m17link-daily images against the working tree's | byte-identical (sha256 `010bb7d4…`, `d395f359…`) |
| `build_profiles.sh` run again on the same tree (sync_tree again, overlay stamp) | overlays skipped by the stamp, image byte-identical |
| With overlay 0307 (28 overlays), a second new worktree (m17link-integration) | 28 of 28 applied, 751,132 B flash, 184,200 B RAM; byte-identical to the working tree built at the same commit (sha256 `1c98e3e3…` at `3620d9b`) |

The image carries the M17Link commit's time (`build_profiles.sh` passes `RFOUNDRY_GIT_TIME`), so an image's sha256 changes with each commit even when no source changes: compare images built at the same commit. The first comparison with 0307 used a working-tree image built at an earlier commit and differed in 7 bytes, all of them the stamp (the CPS date string and the version record); rebuilding the working tree at `3620d9b` gave the fresh tree's bytes.

## Host tests

| Suite | Command | Result |
|---|---|---|
| RadioFoundry host suite with the overlays | `make -C firmware/_work/pr/tests/host -j4` | exit 0, 0 warnings, 2 min 50 s |
| Editor and messaging flows on the real UI code | (part of the suite) `m17lInputTest` D / E / no MSG_UX / layout B | 172 / 174 / 129 / 172 checks, 0 failed |
| Voice message screen (simulator) | `run-m17l-vmsg` | OK |
| ctest | `cmake --build build && ctest --test-dir build` | 13 of 13 passed |
| ctest under ASan and UBSan | `-fsanitize=address,undefined -fno-sanitize-recover=all` | 13 of 13 passed |
| New unit tests with `-Wall -Wextra -Wpedantic -Wconversion -Werror` and both sanitizers | `test_m17l_vmsg`, `test_m17l_settings` | 43 / 40 checks, 0 failed |
| Windows cross-build (MinGW, as CI) | `cmake -DCMAKE_TOOLCHAIN_FILE=mingw.cmake` | every target built, 0 warnings (not run: no Wine here; CI runs them on Windows) |
| pytest, as CI's linux job | `QT_QPA_PLATFORM=offscreen pytest -q tests/integration tests/sdk tests/tools` | 548 passed, 0 failed, 0 skipped (6 min 4 s) |
| pytest, gateway | `pytest -q tests/gateway` | 83 passed, 0 failed, 0 skipped (1 min 43 s) |

## The 22 areas of the brief

| Area | Where it is tested | Result |
|---|---|---|
| Boot splash | `run-m17l-splash` (240x320 and 128x64), visual package | pass |
| Hebrew coverage | coverage script (HEBREW_LOCALIZATION.md), 1325 of 1325 | pass |
| Hebrew row fit | `tests/tools/test_he_row_fit.py` | pass |
| Bidi sentences | `tests/sdk/test_m17h_diff.py` (reference and python-bidi UAX #9) | pass (pytest) |
| Keypad input, both layouts | `m17h_input_unit`, `m17lInputTestD`/`B` | pass |
| Word delete | `m17h_input_unit`, `m17lInputTest` | pass |
| Draft keep and restore | `m17lInputTest` (held Back, Write restores) | pass |
| Discard confirmation | `m17lInputTest` (once, twice, a later visit asks again) | pass |
| Home D | `m17lInputTestD`, visual package | pass |
| Home E | `m17lInputTestE` ("unknown", "now") | pass |
| Conversations and threads | `m17lInputTest` conv flows | pass |
| Delivery status | `m17lInputTest`: delivered only after a receipt, "awaiting", "unknown" after 2 min, nothing resent | pass |
| Two-step Delete | `m17lInputTest` delete once / twice | pass |
| Quick replies: Delete/Restore ask first | `m17lInputTest` quick restore once / left / twice | pass |
| Notifications, no duplicates | `m17lInputTest` notices (`2x`) | pass |
| Link quality | `run-m17l-lq` (scaled, full, none) | pass |
| Host TX state / DATA ONLY | uiSim `m17host:` states (visual package), `test_tnc` ABORTED | pass |
| Voice messages | `test_m17l_vmsg`, `run-m17l-vmsg` | pass |
| Settings persistence | `test_m17l_settings` (migration, corruption, power cuts) | pass |
| Gateway decisions | `tests/gateway` incl. `test_no_bulk_approve` | 83 passed |
| Prototypes out of images | `build_profiles.sh` nm checks, 7 profiles | pass |
| Menu navigation | `m17lMenuAudit 6` and `--check` (home D): 79 screens reached, navigation checks passed (78) | pass |

## A regression test per bug

| Bug (found in Phase 11) | Test |
|---|---|
| Delete selected once stayed armed for the next visit | `m17lInputTest` "delete once", then leave and come back |
| The Discard question survived a later visit | `m17lInputTest` discard flows |
| Hold `*` cleared the whole text | `m17h_input_unit` word delete cases |
| Conversation order compared raw millisecond stamps (wrong across a clock wrap) | `m17lInputTest` `conv_flow` (clock carried over), `cv_newer` wrap-safe |
| Quick-reply Delete and Restore acted on one Select | `m17lInputTest` "quick restore once", "quick restore, left" |
| Two Hebrew rows cut on Messages settings | `tests/tools/test_he_row_fit.py` |
| Four quick-menu labels and the Band scope row cut in Hebrew | `uiSim --ellipsis` (0304) |
| The minus sign of "-85 dBm" moved to the end in RTL (Home E) | `m17lInputTestE`, visual package `home_e_he` |
| `/approve all` authorized every waiting message | `tests/gateway/test_telegram.py::test_no_bulk_approve` |

## Failures seen

- My first pytest run left out `QT_QPA_PLATFORM=offscreen`, which CI sets, and a Qt Studio test waited for a display. I stopped that run and ran the suites as CI does. No test failed.
- The first fresh-tree build stopped because a new worktree has no `third_party/` submodules. It was rerun with `RFOUNDRY_THIRD_PARTY` pointing at the existing checkout.
- The visual package's first Discard shot did not reach the Discard row (wrong key count in my script, not a radio bug); fixed in `phase11_review.py`.

## CI

GitHub Actions `ci` at `ff809d7` (the Phase 11 docs commit), both the push run (49296481563) and the pull_request run (49296497637): **all 9 jobs green**: linux, gateway, firmware, sanitizers, windows-msvc, windows-mingw-cross, windows-validation, codec2-research, release.

- The firmware job now builds, preflights and stack-checks m17link-integration, and its new gate printed `ui ... free 392` (at least 384 required).
- CI's m17link-integration image at `ff809d7` is sha256 `a15ffd70…`. A local `build_profiles.sh m17link-integration` at the same commit gave the same sha256: local and CI builds are byte-identical.
- Earlier Phase 11 commits (`73cdf7a`, `495b410`, `3620d9b` push) were green as well, and so was `f99836b` (push and pull_request).
- **Not green:** the pull_request run of `3620d9b` hung in the linux job's integration tests (over 30 minutes; usually 6). Cause unknown, log not yet available, see KNOWN_ISSUES.md 21. The step now has a 20-minute timeout.
- **Failed once, fixed:** the push run of `fddeb56` failed one Studio test on a race in the test (KNOWN_ISSUES.md 22). The test now waits for the label; the fix is in the commit after it.
