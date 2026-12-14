<!-- SPDX-License-Identifier: MIT -->
# Handoff: Phase 15A, firmware memory optimization (Session 4)

Branch: `claude/trusting-dirac-jdzh3t`. Base: `5be7a85`. The assigned branch name differs from the brief's preferred `feature/firmware-memory-optimization` because the session environment requires this one. Nothing was merged, rebased or force-pushed.

## 1. What this phase delivers

| Deliverable | Where |
|---|---|
| Two additional profiles, `m17link-lean` and `m17link-lean-net` | `firmware/scripts/build_profiles.sh`, [firmware/lean/README.md](../../firmware/lean/README.md) |
| Overlays 0500 (include guard fix), 0501 (Tools > Roaming hidden without roaming) and 0502 (a call guarded by its callee's build condition) | `firmware/overlays/` |
| Build matrix B00-B21 (44 rows), measured | [BUILD_MATRIX.md](BUILD_MATRIX.md), `firmware/memory/matrix.tsv`, `tools/memory/build_matrix.sh` |
| ELF and map analyzer, comparison, reports, dashboard | `tools/memory/analyze_firmware.py`, `compare_builds.py`, `collect_matrix.py`, `make_reports.py`, [MEMORY_DASHBOARD.html](MEMORY_DASHBOARD.html) |
| Menu audit of integration, lean and lean-net | `tools/memory/menu_audit.sh` |
| Tests for the tools | `tests/memory/test_memory_tools.py` |
| Analyses and studies | [BASELINE](BASELINE.md), [FEATURE_DEPENDENCIES](FEATURE_DEPENDENCIES.md), [RAM_ANALYSIS](RAM_ANALYSIS.md), [FLASH_ANALYSIS](FLASH_ANALYSIS.md), [NETWORK_COMPATIBILITY](NETWORK_COMPATIBILITY.md), [DMR_DEPENDENCIES](DMR_DEPENDENCIES.md), [STRUCTURAL_OPTIMIZATIONS](STRUCTURAL_OPTIMIZATIONS.md), [EXTERNAL_FLASH](EXTERNAL_FLASH.md), [FUTURE_FEATURE_BUDGET](FUTURE_FEATURE_BUDGET.md), [STACK_REPORT](STACK_REPORT.md), [REGRESSION_REPORT](REGRESSION_REPORT.md), [KNOWN_ISSUES](KNOWN_ISSUES.md), [INTEGRATION_REQUESTS](INTEGRATION_REQUESTS.md), [REPORT_HE](REPORT_HE.md) |

## 2. Results

Measured under the measurement identity (`RFOUNDRY_GIT_TIME=1797270058`), so all rows compare byte for byte with the
physical baseline. Percentages are of the 880 KB application flash and the 206.5 KB RAM region; RAM includes the
33,152 B FreeRTOS heap.

| Build | Flash | RAM | Free flash / RAM | vs integration | Target A (82 / 78) | Target B (80 / 75) | Stretch (75 / 65) |
|---|---|---|---|---|---|---|---|
| B00 m17link-integration | 751,804 (83.43 %) | 184,200 (87.11 %) | 149,316 / 27,256 | | no | no | no |
| **B18 m17link-lean** | 635,648 (70.54 %) | 164,304 (77.70 %) | 265,472 / 47,152 | −116,156 / −19,896 | **yes** | **yes** | no |
| B19 m17link-lean-net | 663,732 (73.66 %) | 173,848 (82.21 %) | 237,388 / 37,608 | −88,072 / −10,352 | flash yes, RAM no (+0.21 points) | flash yes, RAM no | no |
| B20b lean-net, `TCP_CONNS=1` | 663,208 (73.60 %) | 172,368 (81.51 %) | 237,912 / 39,088 | −88,596 / −11,832 | yes | flash yes, RAM no | no |

Lean misses the absolute stretch by 4,048 B of RAM (47,152 free; 51,200 needed) and by 41,728 B of flash (265,472 free; 307,200 needed).
The only measured row that reaches any stretch target is B20a (no emergency, no crash report: 74.57 % RAM). It is
not a candidate, because it removes two preserved features ([DMR_DEPENDENCIES.md](DMR_DEPENDENCIES.md) §3).

All task stacks fit with the static 128 B margin intact in all three profiles. The least headroom is dmrrf: 76 B in integration and 116 B in both lean profiles ([STACK_REPORT.md](STACK_REPORT.md)).

## 3. Candidate identities

Built by `firmware/lean/build_lean.sh --twice m17link-lean m17link-lean-net` from a clean checkout of source commit
**`44c027ad7ed2a1b3eced9ada6ff76a5ec4508dc1`** (0 modified tracked files). The candidate identity uses that commit's time,
`RFOUNDRY_GIT_TIME=1797280052` (2026-12-14 20:27:32 UTC). Each profile was built, its build tree wiped, and built again:

| Profile | Size | sha256 (first build = clean second build) |
|---|---|---|
| m17link-lean | 635,648 B | `f3c55f910016ace3ebd5b86efc78f2366c72a5e599f46c5e2240e999242a1f64` |
| m17link-lean-net | 663,732 B | `5b43f35db89472cd1d08414fa1cbbe2636ddcd5af8327a7d944f573fa7cf60a9` |

- Sizes equal the measurement builds B18 and B19 byte for byte. Only the embedded time stamp differs, so the SHA-256 differs
  from the matrix values (KNOWN_ISSUES K10).
- The image version reads `56417e3e-dirty`: that is the RadioFoundry tree with the M17Link overlays applied, as for every
  M17Link image.
- The commit that records these hashes is a docs-only commit made afterwards. It does not change the firmware source, so
  the identities above stay tied to `44c027a`. To reproduce them, check out `44c027a` and run the command above.
- No binary is published.

## 4. Scripts (all host-only: nothing flashes, opens a serial port or transmits)

| Task | Command |
|---|---|
| Baseline build (the physically verified image, bit for bit) | `tools/memory/build_matrix.sh B00` (measurement identity) |
| Lean build, candidate identity, twice from clean | `firmware/lean/build_lean.sh --twice m17link-lean` |
| Lean-net build | `firmware/lean/build_lean.sh --twice m17link-lean-net` |
| Full feature matrix | `tools/memory/build_matrix.sh` (about 40 minutes on 4 cores) |
| Memory analysis of one build | `python3 tools/memory/analyze_firmware.py --build <build dir> --output <dir>` |
| Profile comparison | `python3 tools/memory/compare_builds.py --baseline firmware/_work/memory/B00 --candidate firmware/_work/memory/B18 --output <dir>` |
| Report regeneration | `python3 tools/memory/make_reports.py` |
| Menu audit | `tools/memory/menu_audit.sh` |
| Tool tests | `python3 -m pytest -q tests/memory` |

WSL 2 with Ubuntu 24.04: [firmware/lean/README.md](../../firmware/lean/README.md).

## 5. Hardware validation checklist (operator, with runtime TX inhibit on)

Before any RF: flash only with the operator's approval, using the existing flashing procedure; keep the two verified backups untouched.

1. Boot: start-up screen, home design D, no crash screen; DebugLink `version` shows the candidate's build identity.
2. `view --section tasks`: record `heap_free`, `heap_min_free` and every task's stack high-water mark at boot and after 10 minutes idle ([STRUCTURAL_OPTIMIZATIONS.md](STRUCTURAL_OPTIMIZATIONS.md) §9.6 plan).
3. Menus: walk Tools, Settings and M17 messages; Band scope and the combined inbox are absent; Tools > Roaming is absent; the three dimmed rows say "not in this build".
4. Analog RX: VHF and UHF FM with CTCSS and DCS, broadcast FM, airband AM. PTT on airband and broadcast FM must refuse.
5. DMR RX: a talkgroup on a repeater and a simplex channel; a private call; the contact list.
6. M17 RX: voice 3200 and 1600 from the bench; a packet; a message into the messenger with Hebrew text.
7. KISS: Studio connects, `GET_INFO` shows the identity, quick replies sync (`QR_GET`, `QR_SET`).
8. lean-net only: PPP up, `GET /status` and `GET /api/view?section=m17link` answer; `/ws` returns 404.
9. Repeat step 2 after steps 4-8. Compare with integration on the same radio.
10. TX tests only after all of the above, into a dummy load, following RXTX_OPERATOR_TEST_PLAN.md, with the TX guard's Remote TX permission off unless a step needs it.

## 6. Decisions left to the operator

- Whether `m17link-lean` or `m17link-lean-net` becomes the daily image. Recommendation in [REPORT_HE.md](REPORT_HE.md) §20.
- Whether to accept `TCP_CONNS=1` in lean-net (B20b) to meet Target A's RAM limit.
- Whether DMR emergency may be reviewed for removal. It is kept, and B20a only measures its cost.
