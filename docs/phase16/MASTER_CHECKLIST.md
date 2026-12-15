# Phase 16 — master checklist

Status words:
- **DONE**: implemented and checked in software.
- **PARTIAL**: some of it is missing, named in the row.
- **BLOCKED**: something outside this session prevents it.
- **NOT VERIFIED**: implemented, but not checked where it matters (usually hardware).
- **PLAN**: written down; the owner decides.

Evidence labels: HOST, SIMULATION, SYNTHETIC, HARDWARE. Nothing in Phase 16 is HARDWARE.

## 16.0 Audit and 16A Git structure

| Item | Status | Evidence |
|---|---|---|
| Audit of all branches, both root histories, containment | DONE | [BRANCH_AUDIT.md](../development/repository/BRANCH_AUDIT.md) |
| `main` and `develop` permanent; prefix policy | DONE (policy) | [GIT_WORKFLOW.md](../development/GIT_WORKFLOW.md) |
| `integration/phase-16`: S1 → S4 → S2 → S3 merged, no conflicts, tips contained | DONE | [MERGE_REPORT.md](MERGE_REPORT.md) |
| Default branch → `main` | **BLOCKED** (API 403) | [CI_REPORT.md](CI_REPORT.md) §4 |
| Branch protection on `main` and `develop` | **BLOCKED** (API 403); exact settings written for the owner | [CI_REPORT.md](CI_REPORT.md) §4 |
| PR `integration/phase-16` → `develop` | DONE: opened; merged only with green checks (see [HANDOFF.md](HANDOFF.md)) | PR on GitHub |
| `main` stays at the accepted baseline `5be7a85` | DONE | `git log origin/main` |
| Branch and PR cleanup | PLAN (owner) | [REPOSITORY_CLEANUP.md](REPOSITORY_CLEANUP.md) |

## 16B Build matrix

| Item | Status | Evidence |
|---|---|---|
| 20 profiles build, 0 warnings | DONE (HOST) | [BUILD_REPORT.md](BUILD_REPORT.md) |
| Important profiles built twice, bit-identical | DONE (HOST) | [data/reproducibility](data/reproducibility/m17link-lean.txt) |
| RadioFoundry pin unchanged (`56417e3`) | DONE | `firmware/upstream.lock` untouched |

## 16C Memory and stack

| Item | Status | Evidence |
|---|---|---|
| Re-measure lean, lean-net, integration | DONE (HOST) | [MEMORY_REPORT.md](MEMORY_REPORT.md) |
| lean-net with one TCP connection | DONE (HOST); two clients at once NOT VERIFIED | K5 |
| Lean keeps DMR emergency, crash report, FM V/UHF, broadcast FM, airband, M17; drops Band Scope and advanced DMR | DONE (build flags) / NOT VERIFIED on radio | [MEMORY_REPORT.md](MEMORY_REPORT.md) |
| Stack audit: UI 416 B against the 384 B gate | DONE; gate not weakened; floors = measured − 32 B | [STACK_REPORT.md](STACK_REPORT.md) |
| High-water stack readings on the radio | NOT VERIFIED | K3, K4 |

## 16D Location / GPS

| Item | Status | Evidence |
|---|---|---|
| `m17link.location.v1` in SDR decoder, Gateway, Studio adapter, Home Station, Station Map | DONE (HOST) | [GPS_INTEGRATION.md](GPS_INTEGRATION.md) |
| Format B host and simulation only; META GNSS kept | DONE | same |
| Firmware: sharing off after restart; sign of −1…0; missing fix never fresh; manual ≠ GPS; no RSSI position; export needs confirmation | DONE (host tests) / NOT VERIFIED on radio | same, tests in `tests/` |

## 16E–16G Applications

| Item | Status | Evidence |
|---|---|---|
| Home Station IR-1…IR-9 | DONE (SIMULATION) | [HOME_STATION_INTEGRATION.md](HOME_STATION_INTEGRATION.md) |
| Naming, Hebrew/English, RTL, navigation by link, unified launcher | DONE (SIMULATION) | [gallery](../development/ui-previews/phase16/index.html) |
| 35 end-to-end scenarios | DONE: 37 tests pass (SIMULATION) | [END_TO_END_TESTS.md](END_TO_END_TESTS.md) |

## 16H Performance and endurance

| Item | Status | Evidence |
|---|---|---|
| 1, 10, 50, 100, 500, 1000 stations | DONE (SYNTHETIC, x86) | [PERFORMANCE.md](PERFORMANCE.md) §1 |
| Memory growth investigated | DONE: no leak; bounded cache plus 1.4 KB per distinct station | [PERFORMANCE.md](PERFORMANCE.md) §2 |
| WebSocket and REST latency | DONE (x86) | [PERFORMANCE.md](PERFORMANCE.md) §3 |
| 60-minute endurance, all three apps | DONE (SIMULATION, x86) | [ENDURANCE.md](ENDURANCE.md) |
| 24-hour Raspberry Pi run | NOT VERIFIED; script ready | `tools/phase16/pi_endurance_24h.sh`, K15 |

## 16I CI

| Item | Status | Evidence |
|---|---|---|
| Consolidated, `contents: read`, fast PR checks, long runs weekly/manual | DONE | [CI_REPORT.md](CI_REPORT.md) |
| Required checks and local commands documented | DONE | same §3 |
| Required checks enforced | BLOCKED (protection refused) | same §4 |

## 16J Repository and deliverables

| Item | Status |
|---|---|
| README, CHANGELOG, CONTRIBUTING, SECURITY, ROADMAP (16–24), STATUS, AGENTS.md | DONE |
| docs/INDEX.md; architecture (4); development (6); release (2) | DONE |
| PR and issue templates; `.gitignore` | DONE |
| Superseded documents marked | DONE |
| Parallel-session templates | DONE ([PARALLEL_SESSIONS.md](../development/PARALLEL_SESSIONS.md)) |
| Phase 17 security design (design only, no encryption code) | DONE ([PHASE17_SECURITY_DESIGN.md](../planning/PHASE17_SECURITY_DESIGN.md)) |
| Screenshot gallery (real screenshots, simulated data, offline) | DONE ([index.html](../development/ui-previews/phase16/index.html)) |
| The 17 deliverables in `docs/phase16/` | DONE |

## Acceptance

Phase 16 is **complete as a software phase**.

It is **not hardware-accepted**. The hardware items are listed in [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md), and
the next release candidate cannot be called validated until they pass.

Two GitHub settings items are blocked on the owner: the default branch and branch protection (K8).
