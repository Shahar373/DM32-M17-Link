# Phase 16 merge report

Branch `integration/phase-16`, created from `develop` (= `main` = `5be7a85`, the Phase 12.1 hardware-validated
baseline). Merge order S1 → S4 → S2 → S3, as planned in the [branch audit](../development/repository/BRANCH_AUDIT.md).
No branch was rebased, rewritten or force-pushed; every session branch still points at its recorded tip.

## Merges

| # | Commit | Source (tip) | Content | Files | Conflicts | Resolution |
|---|---|---|---|---|---|---|
| 0 | `01bc838` | pre-squash line (Phases 0–8, tip `3177899`) | joins the second root history; strategy `ours`, **no content change** | 0 | n/a | containment checked first: the old line has no file that the new line lacks |
| 0b | `afca13d` | `3177899` | the owner's ROADMAP line "Frequency hopping", the only unique content of the old line | 1 | – | ported by hand |
| 1 | `e31072c` | Session 1, `claude/eloquent-meitner-ukhjdw` (`f1aae5d`) | Phases 12.2–12.4: CSMA diagnostics (overlay 0309), messenger reasons (0310), SDR decoder fixes, offline campaigns, Studio SDR monitor, GPS design | 135 | none | – |
| 2 | `c42798a` | Session 4, `claude/trusting-dirac-jdzh3t` (`d8a325e`) | Phase 15A memory: lean / lean-net profiles, memory tools and reports | 51 | none (git merged `build_profiles.sh` hunks automatically) | the two sessions' hunks in `build_profiles.sh` do not overlap; checked by building every profile |
| 3 | `0e11aac` | Session 2, `claude/dreamy-pasteur-3v0ec5` (`059ca04`) | Phase 13A Station Map | 115 | none | – |
| 4 | `0946db6` | Session 3, `claude/tender-lovelace-jo518r` (`bc7aba7`) | Phase 14A Home Station, IR-1…IR-9 requests | 107 | none | – |

## Checks after the merges

| Check | Result |
|---|---|
| Each session tip is an ancestor of `integration/phase-16` | yes (`git merge-base --is-ancestor`) |
| All 20 firmware profiles build, 0 warnings | yes ([BUILD_REPORT.md](BUILD_REPORT.md)) |
| Python suites of every session pass on the merged tree | yes (gateway, home_station, station_map, sdr, sdk) |
| CI on the merged tree | first run red: two pre-existing gaps exposed by combining the sessions (Windows SDR tests without the DLL path; Home Station tests need the native core). Fixed in `143e1d7`, see [CI_REPORT.md](CI_REPORT.md) |

## Phase 16 commits on top

| Commit | Section |
|---|---|
| `d6cb56c` | 16.0 audit |
| `616306c` | 16D firmware location fixes |
| `75e34ac` | 16D SDR/SDK, IR-5/6/7 |
| `78cac42` | 16E IR-1…4, 8, 9 |
| `7cfe696` | 16B/C/F matrix tool, stack floors, launcher, navigation |
| `b8ca09b` | 16H/I scale and endurance tools, CI apps jobs |
| `0b036cc` | 16G 35 scenarios |
| `143e1d7` | 16I CI fixes |
| `ae22a1f` | 16C/D lean-net one TCP connection, positions dated by report |
| `7bd84a4` and later | 16J documentation |
