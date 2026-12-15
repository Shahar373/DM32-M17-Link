# Phase 16.2K: CI report

Workflow: `.github/workflows/ci.yml` (one workflow, 14 jobs). `long.yml` unchanged. No repository settings and no
branch protection were changed.

## Required checks kept

| Branch | Required (unchanged) | 16.2 effect |
|---|---|---|
| `develop` | linux, gateway, firmware, apps (3.11), apps (3.12), memory-and-docs | all kept, same names; `apps` gained steps |
| `main` | linux, gateway, firmware, sanitizers | unchanged |

## Changes

| Change | Why | Where |
|---|---|---|
| `firmware` job uploads `firmware-evidence` only (flags, versions, sizes, SHA-256 JSON), never images | K7: an artifact of a public repository is distribution | `tools/repo/firmware_evidence.py`, `tools/repo/check_no_binaries.py` |
| `release` job uploads `release-evidence`, never the zip | K7 | same |
| `tests/tools/test_ci_policy.py` reads `ci.yml` and fails if an upload step can carry a binary | keeps K7 from coming back | `linux` and `windows-apps` jobs |
| `apps`: all four application suites in ONE pytest process | K13 regression guard | `apps` (3.11, 3.12) |
| `apps`: Studio service manager, launcher, portable lock, systemd units, Pi runner tests; `m17link_apps.py simulation --headless --check` | 16.2D/F/G | `apps` |
| `apps`: `build_codec2.sh` before the one-process run | the voice demo scenario in `tests/gateway` needs libcodec2 | `apps` |
| New job `windows-apps` (windows-2022, Python 3.12 x64, MSVC core) | K16/16.2F: device lock, Station Map, Studio services, launchers from a path with a space and Hebrew letters, `launch_demo.bat --check` | new |
| Launcher and Pi-runner tests skip only when FastAPI/uvicorn are missing (the `linux` job installs neither) | they start real demo services | `tests/tools/` |

## Failures found by CI during the session (all fixed in this branch)

| Commit | Job | Failure | Fix |
|---|---|---|---|
| `ec19ad8` | memory-and-docs | broken link to an unwritten doc | doc written |
| `ec19ad8` | apps | voice demo needed libcodec2 | `build_codec2.sh` step |
| `674a277` | windows-apps | `signal.SIGHUP` missing on Windows (Home Station could not start) | handler only where SIGHUP exists |
| `674a277` | windows-apps | corrupt Station Map DB could not be renamed (WinError 32) | `_connect` closes on `DatabaseError` |
| `674a277` | windows-apps | `test_web_js` read UTF-8 with the Windows code page | `encoding="utf-8"` |
| `674a277` | windows-apps | Studio port check missed a listener with a full backlog | bind probe |
| `674a277` | linux | launcher tests need FastAPI, not installed there | skip when absent |
| `120b4ba` | windows-apps | the port test's own backlog fill timed out on Windows | fill best-effort (`ac24fe8`) |
| several | codec2-research | `packages.microsoft.com` returned 403 to `apt-get` | runner infrastructure (N10), not required, passed on later runs |

## Final runs

| Run | Commit | Event | Result |
|---|---|---|---|
| 49581704447 | `ac24fe8` | push | **all 14 jobs green** (release included) |
| 49584151348 | `9a736d3` | pull_request (PR #4) | **13 green**, `release` skipped (runs on push only) |

Job times on the PR run (minutes): linux 9.5, firmware 8.3, apps 3.11 6.3, apps 3.12 6.5, gateway 5.8,
apps-arm64 4.0, windows-apps 3.2, codec2-research 2.7, windows-validation 2.6, windows-msvc 1.6,
windows-mingw-cross 1.4, sanitizers 0.2, memory-and-docs 0.2. The new `windows-apps` job adds about 3 minutes in
parallel; it does not lengthen the run (linux is the longest).

The commits after `9a736d3` change only documents; their CI results are on the PR.
