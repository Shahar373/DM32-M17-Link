# Phase 16.2B: known issues review

Source list: [../phase16/KNOWN_ISSUES.md](../phase16/KNOWN_ISSUES.md) (K1–K18). An issue is marked **resolved** only
with evidence in this branch: a test that fails on the old behaviour, or a CI job that exercises it. Firmware issues
belong to the Phase 16.1 session and are only listed.

| ID | Area | 16.2 status | Evidence | What remains |
|---|---|---|---|---|
| K1 | Validation | **open** (unchanged by nature) | nothing in 16.2 ran on hardware | [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md) |
| K2–K5 | Firmware | not in scope (16.1) | – | 16.1 session |
| K6 | Reproducibility | not in scope | – | – |
| K7 | CI firmware artifact | **resolved** | `firmware` job uploads only `firmware-evidence` (flags, versions, checks, SHA-256 JSON); `release` uploads `release-evidence`, never the zip; both run `tools/repo/check_no_binaries.py`; `tests/tools/test_ci_policy.py` fails on the old `ci.yml` (verified). CI run on `8014c8e`: `firmware` and `release` green | the owner may still download artifacts of older runs until they expire |
| K8, K9 | GitHub settings | not changed (out of scope: no repository admin changes) | – | owner |
| K10 | Location format | by design | – | firmware profile decision |
| K11 | Studio does not start the Station Map | **resolved** | Studio start page (`hub_view.py`) + `services.py`; `tests/system/test_studio_services.py` (13), `tests/integration/test_studio_hub.py` (4); launcher `simulation --headless --check` on Linux and Windows CI; screenshots 01–05 | the page is checked offscreen and on CI, not on a desktop with a real browser |
| K12 | Legacy tokens without expiry | **resolved** | Gateway schema v5: legacy tokens get `legacy_grace` and a 30-day deadline at upgrade; the deadline is not extended by restarts; a v4 backup restored later is migrated the same way; CLI `token list` marks them; startup warning + system event; `/api/v1/status` lists them for admins. `tests/gateway/test_k12_legacy_tokens.py` (6) | operators must replace them within 30 days of upgrading (documented in the warning) |
| K13 | conftest collisions | **resolved** | `tests/<suite>/__init__.py` + relative imports; the four suites run in ONE pytest process: 424 passed locally; `apps` CI job step "All four application suites in ONE pytest process" | – |
| K14 | `test_file_session.py` slow | **open**, measured only | not changed | – |
| K15 | No Pi numbers | **open** | `tools/phase16_2/pi_validation.py` (24 h runner with resume) ready; not run on a Pi | HARDWARE_CHECKLIST P1/P2 |
| K16 | Windows device lock and demo launcher untested | **resolved for CI** | `windows-apps` job (windows-2022, Python 3.12 x64, MSVC core): `tests/sdk/test_devlock.py`, `test_devlock_portable.py` (paths plain / with space / Hebrew, other-process holder dies, wait timeout), launchers from a Hebrew path, `launch_demo.bat --check`. Lock owner record written in binary mode (no CRLF rewrite) | not run on an end user's PC (HARDWARE_CHECKLIST W1–W6) |
| K17 | Security review / encryption | open (Phase 17) | – | Phase 17, not started |
| K18 | Map keeps every station forever | **resolved** | schema v3 `archived`; inactive stations (30 d) are archived, never deleted unless the operator sets `delete_inactive_days`; favorites are never archived or deleted; simulated stations deleted 24 h after archiving; archived stations revive when heard; restore via API and UI; `sources` map bounded. `tests/station_map/test_k18_retention.py` (12) | default deletion of real stations stays off by policy |

## New issues found in 16.2 (and their state)

| ID | Found by | Issue | State |
|---|---|---|---|
| N1 | IR-7 re-verification | `make_source()` had a `repeat` parameter, but no caller passed it, so a long synthetic soak split into many sessions | fixed: `[receiver] synthetic_repeat`, `run --repeat`; regression test fails on the old code (3 sessions instead of 1) |
| N2 | windows-apps CI | Home Station could not start on Windows (`signal.SIGHUP`) | fixed |
| N3 | windows-apps CI | Station Map corrupt-database recovery could not move the file on Windows (connection left open) | fixed |
| N4 | windows-apps CI | Studio port check missed a listener with a full backlog on Windows | fixed (bind probe) + test |
| N5 | gallery run | Studio's dependency check ignored the checkout's application folders | fixed + test |
| N6 | UI review | Studio start page in Hebrew showed English details and a bidi-reordered button | fixed + test |
| N7 | systemd review | backup unit had no empty capability bounding set | fixed; every unit statically reviewed by `tests/tools/test_systemd_units.py` |
| N8 | performance probe | `/conversations` scanned and joined every message (190 ms at 100 000 messages) | fixed: 53 ms (API p50) |
| N9 | Pi readiness | the Gateway's serial lock defaults to its own state folder, not the shared `/run/m17link`; Gateway unit has no memory/task limits; the Station Map had no unit | documented; example map unit added; Gateway limits not set without Pi measurements |
| N10 | CI | `codec2-research` failed once on `packages.microsoft.com` returning 403 to `apt-get` | runner infrastructure; passed on the next run |
| N11 | endurance runs | Home Station WebSocket clients of the endurance harness report hundreds of sequence gaps | **by design, explained**: the Home demo's scripted scenario injects a 300-message burst every 200 s (`cli.py` `Scenario`), about 610 bus events; a client more than `ws_queue` (200) behind gets its backlog dropped and one `resync` (designed slow-client path). The harness's client shares the GIL with the load generator and falls behind; a standalone client received the same burst with no gap. Gaps = resyncs × ~200 in every run |
| N12 | endurance runs | Station Map exits with -15 (SIGTERM) where Gateway and Home Station exit 0 | **cosmetic**: the log shows a complete graceful shutdown ("Application shutdown complete"), then uvicorn 0.57 re-raises the captured signal (`signal.raise_signal`). systemd treats death by SIGTERM as a clean stop. Not changed |
| N13 | scale runs | Station Map `GET /api/v1/stations` returns every station: 135 ms p50 / 200 ms p95 at 1000 stations (3–9 ms up to 50) | **open**: paging or a bounding-box filter changes the API; fine for current deployments (ENDURANCE.md) |
| N14 | endurance runs | Gateway demo RSS floor rose 68.6 → 75.8 MB in 120 min with shrinking steps, identical on the unmodified baseline | **open, predates 16.2**: leak vs cache to be decided by a 24 h run (`pi_validation.py`) |
