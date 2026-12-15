# Phase 16 known issues

Open items after Phase 16, most important first. Earlier lists stay valid where not superseded:
[phase11](../phase11/KNOWN_ISSUES.md), [phase12](../phase12/KNOWN_ISSUES.md),
[station-map](../station-map/KNOWN_ISSUES.md), [home-station](../home-station/KNOWN_ISSUES.md),
[memory](../memory/KNOWN_ISSUES.md).

| # | Area | Issue | Impact | Next step |
|---|---|---|---|---|
| K1 | Validation | Everything new in Phase 16 is software-only. No radio, SDR or Pi run | nothing new is hardware-validated | [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md) |
| K2 | Firmware | `m17link-lean` (preferred daily) has never run on a DM32 | it cannot replace integration yet | HW-F3, F5–F9 |
| K3 | Firmware | `dmrrf` task has 76 B static headroom in integration/daily/experimental (upstream crash path) | stack overflow possible only if the checker misses a path | high-water reading on the radio |
| K4 | Firmware | UI stack 404–416 B static free, but no high-water mark measured | same | stack plan in [STACK_REPORT.md](STACK_REPORT.md) §5 |
| K5 | Firmware | lean-net with one TCP connection: two simultaneous clients untested | the gateway and Studio may have to take turns | HW-F4 |
| K6 | Reproducibility | Resolved for lean, lean-net, integration and daily-rx-only-novoice: clean-checkout records of `cdc5df2` show 0 modified files and identical images ([BUILD_REPORT.md](BUILD_REPORT.md) §2). The `m17link-daily` record is still from a modified tree | none for the four main images | rebuild daily from the release commit |
| K7 | CI | The `firmware` job keeps the `daily-rx-only-novoice` image as a workflow artifact (pre-existing behaviour) | on a public repository, signed-in users can download artifacts for the retention period | owner decision: keep (RX-only, no stock codec bytes) or drop the upload step |
| K8 | GitHub | Default branch is still `claude/stoic-goldberg-go1z0c`, and `main`/`develop` have no protection: the session's API writes were refused (HTTP 403, [CI_REPORT.md](CI_REPORT.md) §4) | new clones get the old line; direct pushes possible | owner applies §4 in Settings |
| K9 | GitHub | PRs #1 and #2 still open against `codex/c1a-timing` | confusion | close as superseded ([REPOSITORY_CLEANUP.md](REPOSITORY_CLEANUP.md)) |
| K10 | Location | Format B (fix time, source) is host/simulation only; v1 has no fix time, so a radio's position is never better than "recent" on the map | by design; freshness is conservative | firmware profile decision + two-radio test |
| K11 | Station Map | `EmbeddedStationMap` (Studio) is an adapter; Studio does not start it | no map tab in Studio yet | Studio session |
| K12 | Gateway | Tokens created before schema v3 have no expiry until replaced | a leaked old token stays valid | `token list`, re-create tokens after upgrade |
| K13 | Tests | `tests/gateway`, `tests/home_station` and `tests/station_map` cannot run in one pytest process (`conftest` name clash) | must be run separately (CI does) | rename to packages in a later refactor |
| K14 | Tests | `tests/sdk/test_file_session.py` is slow (minutes) under CPU load | long local runs | none needed; noted in TESTING.md |
| K15 | Performance | All performance numbers are x86-64 (dev container) or GitHub runners | Pi numbers unknown | `tools/phase16/pi_endurance_24h.sh` on a Pi |
| K16 | Windows | `launch_demo.bat` and the device-lock Windows path (`msvcrt`) untested on Windows | – | HW-D3, Windows CI step later |
| K17 | Security | No external security review; encryption not implemented (Phase 17 design only) | – | Phase 17 |
| K18 | Station Map | Every station ever seen stays in memory (≈ 1.4 KB each; no age-based eviction) | slow growth on a busy channel over months | optional eviction later ([PERFORMANCE.md](PERFORMANCE.md) §2) |
