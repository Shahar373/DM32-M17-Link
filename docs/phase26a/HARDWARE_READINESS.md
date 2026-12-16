<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: hardware readiness

What is ready for a first test on the owner's DM-32UV, what is not, and what only hardware can show.

## Ready (verified on the host)

| Item | Evidence | Kind |
|---|---|---|
| Level 0 changes nothing | Image SHA-256 identical to a build without overlay 1400 (lean, lean-net, experimental) | HOST |
| Levels 1 and 2 build cleanly | 0 warnings, stack gate PASS, both reserves kept, the screen linked | HOST |
| Combined with PR #16 and PR #17 | Overlays 1200, 1300 and 1400 apply in order; five Preview variants build, gate PASS | HOST |
| Formatters and the error log | 160 checks, 20,000 cycles, ASan and UBSan clean; every reply ≤ 1024 B | HOST, SYNTHETIC |
| Section 53 with PR #17's real module | 22 keys kept, 0 dropped | HOST |
| The Device info screen | Simulator: English, Hebrew, unknown values, low battery, Back | SIMULATION |
| The collector | 65 tests, 10,000-cycle stress (two seeds), allowlist, privacy, mock radio failures | HOST, SYNTHETIC |
| Backup analyzer stays read-only and private | 8 tests on synthetic images | HOST, SYNTHETIC |

## Not ready / needs the integration step

- No menu row opens the screen yet: the Preview menu (Session 1, PR #16) adds it
  ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md)). Until then the screen is reachable only in the simulator.
- The Preview profile passes no diagnostics level by default; the integration build sets it with
  `M17LINK_PREVIEW_EXTRA`.
- `m17link-preview` has no entry in `firmware/stack_floors.json`; the trial used the lean floors.

## Only hardware can show

| Question | Hardware test |
|---|---|
| The debug link answers sections 50 to 53 through the CH340 cable | B2, F1 |
| Runtime stack marks per task on a real radio, and their trend over hours | B4, H3 |
| Heap lowest free in real use | B4, H2 |
| Battery voltage against a meter | D1 |
| GPS fix, satellites and fix age; no coordinates anywhere | E2, E3 |
| Codec timing with real audio | F3 |
| The screen at 240×320 on the real display, in Hebrew | C1 to C3 |
| No transmission at any point | B6, F4, G1 |
| No change to the radio's storage | I2 |

## Risk notes

- A snapshot takes a critical section for a few microseconds (the error log copy). It has not been timed on the radio
  (PERFORMANCE has the host figures).
- Reading the debug link while the radio receives voice has not been tried on hardware. The collector sends seven short
  requests, one at a time.
