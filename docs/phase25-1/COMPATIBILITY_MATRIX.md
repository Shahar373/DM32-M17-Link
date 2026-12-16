# Phase 25.1: compatibility matrix

**Labels:** SOURCE REVIEW, HOST, SIMULATION, BUILD. No hardware.

## PR × PR

| | #14 storage 18B | #13 messenger 19B | #12 audio 22B | #11 Home E.3 |
|---|---|---|---|---|
| **#14** | – | the 19B adapter and 18B's m17a@1.0 claimed conversation ids 1 and 2 differently and used different flag sets → **conflict**, resolved by m17a@1.1 (one contract, one source of truth) | independent | independent |
| **#13** | | – | independent | same source file `m17link_ui.c`, disjoint hunks; no overlay overlap; combined in config D/E, gallery `e3_v2` |
| **#12** | | | – | independent (module not linked) |
| **#11** | | | | – |

## Feature × profile (after Phase 25.1)

| Profile | Home | Messenger V2 | Storage | Audio diagnostics |
|---|---|---|---|---|
| lean | D | off | not linked | not linked |
| lean-net | D | off | not linked | not linked |
| integration | D | off | not linked | not linked |
| daily | none (stock) | off | not linked | not linked |
| experimental | E | on | not linked | not linked |

No default changed in Phase 25.1. E.3 and V2 in Lean are evaluated only as non-default configurations
([BUILD_MATRIX.md](BUILD_MATRIX.md)).

## Evaluated combinations

| Config | Definition | Builds | Stack gate | Budget | Simulation |
|---|---|---|---|---|---|
| A | lean | yes | PASS | PASS | Home D |
| B | lean + E.3 | yes | PASS | PASS | E.3 test suite 29/29 |
| C | lean + V2 | yes | PASS | PASS | messenger flows |
| D | lean + E.3 + V2 | yes | PASS | PASS | combined gallery `e3_v2`, 120/120 checks |
| E | lean-net + E.3 + V2 | yes | PASS | PASS | as D |
| F | experimental + E.3 | yes | PASS | PASS | not separately rendered (E.3 + V2 covered by D) |

## Storage interfaces

| Layer | Owner | Users after 25.1 |
|---|---|---|
| m17s (container on NOR) | 18B | m17s_model, simulation |
| m17m@0.1 (data model) | 18B | m17a, 19B adapter |
| m17a@1.1 (application contract) | 18B, amended in 25.1 | 18B tests; the 19B adapter checks the shared numbers at compile time (`_Static_assert`) and its tests open the adapter's store through m17a |

Version 1.0 → 1.1: new reserved ids (1 Everyone, 2 unknown destination, 16+ stations), direct-chat flag 0x04,
META 4 floor honoured by both writers. A 1.0 store with a station at id 1 or 2 needs a migration
(IR-25.1-S3). No 1.0 store exists outside simulation.
