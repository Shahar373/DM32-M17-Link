<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: executive summary

**M17Link Preview 1: device diagnostics and hardware readiness** (Session 3 of three).

## What was built

- **A read-only diagnostics module for the DM-32UV** (overlay 1400, `CONFIG_M17LINK_DEVDIAG` 0/1/2, off by default):
  firmware identity, uptime and reset cause, crash record (kind and task only), heap, per-task runtime stack marks
  (summary; per task from section 49), battery, GPS state (never coordinates), message counts (never contents), voice
  engine counters, a 16-entry RAM error log, and the Phase 22C Audio Test's 22 `atest.*` keys through a strict filter.
  Fixed-size static structs, no allocation, no background work, nothing written to flash.
- **A Device info screen** (240×320, English and Hebrew) with a registration interface for the Preview menu.
- **A Windows-friendly host collector** (`tools/device-diagnostics`) with seven allowlisted read requests, typed
  confirmation, an offline EN/HE dashboard, before/after comparison and five `.bat` launchers (plus Linux scripts).
- **A review of the Phase 18 backup analyzer**, with permanent tests that it stays read-only and private, and a Hebrew
  Windows guide.
- **A hardware validation kit**: 33 tests in groups A to I, an offline results form that exports JSON, and templates.
- 24 documents in `docs/phase26a/` (the 22 required, the observability audit and the Hebrew backup guide), with an index.

## Results

| Area | Result | Kind |
|---|---|---|
| Level 0 | Byte for byte the image without the overlay (lean, lean-net, experimental) | HOST |
| Levels 1 and 2 | 0 warnings; stack gate PASS; UI and host stack margins unchanged; reserves kept; +7.6 KB flash / +1.2 KB RAM (level 1), +9.1 KB / +1.4 KB (level 2) | HOST |
| With PR #16 and PR #17 | The three overlays apply together; five Preview builds pass the gate with 0 warnings; section 53 links only with the Audio Test at level 2 | HOST |
| Firmware module | 160 checks, 20,000 cycles, ASan/UBSan clean; every reply ≤ 1024 B | HOST, SYNTHETIC |
| Audio Test telemetry | PR #17's real module through the filter: 22 keys kept, 0 dropped | HOST |
| Collector | 80 tests in `tests/device_diagnostics`; 10,000-cycle stress twice with 0 exceptions | HOST, SYNTHETIC |
| Device info screen | English, Hebrew, unknown values, low battery, Back | SIMULATION |
| On a radio | **Not tested** (no hardware access in this phase) | HARDWARE: NOT TESTED |

## Key answers

- **Runtime stack high-water marks are genuinely supported** on the DM32 build for every task (up to 16) and the IRQ
  stack, through existing RadioFoundry code. They are "deepest seen so far", not a bound; the static stack check stays
  the authority. See [STACK_DIAGNOSTICS.md](STACK_DIAGNOSTICS.md).
- **Charging state is unsupported** on this hardware and is shown as a dash.
- **Two defects were found and fixed** in this phase's own work: false stack paths from function pointers, and a screen
  table entry that would not have been linked on the radio (`CONFIG_THERMAL=0`).

## What the owner does next

1. Merge order at integration: PR #16, PR #17, then this branch; apply the integration requests
   ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md)), including the CI step for the new suite.
2. When ready, run the hardware kit ([HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md)).

Hebrew report: [REPORT_HE.md](REPORT_HE.md).
