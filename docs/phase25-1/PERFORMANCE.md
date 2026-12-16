# Phase 25.1: performance

**Labels:** HOST and SIMULATION on a shared Linux x86-64 VM (timings are indicative; tails are noisy). No timing on
the CK803S (HARDWARE NOT VERIFIED).

## Storage

| Item | Before | After | Evidence |
|---|---|---|---|
| `m17s_put` area scans per add (S1) | 2 | 1 | SOURCE REVIEW; about 19 % faster adds at 256 KiB (SIMULATION, review agent) |
| endurance harness voice verification (S2) | quadratic (581,406 `voice_get` calls in 1,389 verifications at 10k ops) | linear | gprof (SIMULATION); output byte-identical at 10k/20k/40k ops |
| full 500k campaign | stopped at 200,000 ops by a 2-hour job limit (Phase 18B) | **1,402 s (23.4 min), PASS** | [STORAGE_INTEGRATION.md](STORAGE_INTEGRATION.md) §4 |
| launcher short run (4,000 ops) | – | PASS in seconds, labelled "shorter run, not the campaign" | HOST |

## Firmware builds

The develop baseline run of seven configurations (eval_matrix, one prepared tree, `make -j`) took tens of minutes (not timed precisely)
on this VM, under load from other jobs. The two reproducibility runs took 40 s and 41 s each (prepare, build, stack check):
[REPRODUCIBILITY.md](REPRODUCIBILITY.md). The CI step builds only configuration D.

## Test suites (local run)

| Suite | Wall time |
|---|---:|
| tests/sdk | 5 min 24 s |
| four apps in one process | 3 min 35 s |
| audio-lab | 2 min 23 s |
| tests/gateway | 1 min 54 s |
| tests/home_station | 1 min 29 s |
| tests/tools | 1 min 14 s |
| tests/sdr | 1 min 12 s |
| storage (pytest) | 43 s |
| messenger-ui (C tests + 133 flows) | 42 s |
| audio-lab selftest | 35 s |
| system | 26 s |
| home-e3 | 20 s |
| station_map | 10 s |
| integration | 8 s |

## Audio diagnostics

`adiag_fuzz 1604 100`: 40,000 calls in about 5 s under ASan/UBSan (HOST). Execution time on the CK803S per 40 ms block
is unknown (KI-22B-10).

## UI

The combined gallery (4 builds × 120 screens with simulator checks) renders in a few minutes on this VM (not timed precisely); E.3's screen draw
time on the radio is not measured.
