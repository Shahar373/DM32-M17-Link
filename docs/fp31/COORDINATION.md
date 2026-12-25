<!-- SPDX-License-Identifier: MIT -->
# State of the six sessions

2026-12-25, 13:45 UTC. Owner: S7. Refresh the heads before you rely on a line. "Merged" means read, tested by S7 up to that commit and on `integration/field-preview-3.1`, **not** the later commits on the branch.
The candidate is described in [CANDIDATE](CANDIDATE.md).

| | S1 updater | S2 Studio, CPS | S3 firmware | S4 Gateway | S5 adaptive | S6 maps, analytics |
|---|---|---|---|---|---|---|
| Branch | `feature/fp31-quick-updater` | `feature/fp31-studio-cps` | `feature/fp31-firmware-experience` | `feature/fp31-gateway-operations` | `research/fp31-adaptive-link` | `feature/fp31-mapping-analytics` |
| Merged | `c4346a12e11516f3843ec0cba192bcb84466b2ef` | `ba09049e0f21c308448bf71ba36b7fc8feb60c86` | `9c7f5958acf7c0e8067b47648f2972d864765f9b` | lock package `d933e808` | nothing, on purpose | `5d3285336bf16a8a930fc41f89d4bb5039eb7a07` |
| Merge commit | `ca06be08` | `622a01de` | `4f96ed84` | `37bbd3e2` | – | `c3ac711f` |
| Latest seen | the same | the same | `3ae19d5c29b048ef47fcc4b07aebbb32947424ec` | `03abd7e7a7cdcf17b05a663ee4ec4f8374166167` | `da3c59d9` | the same |
| Not merged | – | – | write gate prototype and staging study | web package `db2469d9`, S4-7 `e4b24052`, S4-8 `03abd7e7`: offered, not reviewed | all | – |
| Contracts | 3 | 2 | 1 | gateway reports `contracts.fp31 = 2` | does not apply | 3 |
| Port ownership | passes, managed and direct | passes | opens no port | passes | opens no port | opens no port |
| Open findings | none | F1, F4, before a revision is written to a radio | S3-3, S3-6: decisions | S4-7, S4-8, tests only, fixed on its branch; the radio page can stay "Busy" | none known | S6-5, 7, 8, 9, 11, before field use |
| Hardware evidence | none | none | none | none | none | none |

Hardware: all six are HOST, SIMULATION, SYNTHETIC or BUILD. No FP3.1 code has run on a radio. What the owner reported about the installed FP3 firmware stays an owner report ([BASELINE_AUDIT](BASELINE_AUDIT.md)).

## Red runs since Phase 2, by class

| Run | Cause | Class |
|---|---|---|
| `fp31-s2-studio`, `37bbd3e2` ([51782926195](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51782926195)) | the demonstration waited for a word that a new panel also shows, so an import was sent during a read. Reproduced with answers 0.4 s late | product weakness and test race; both fixed in `ba09049e`: the page is locked while a change is in flight |
| `gateway-ci` job `browser`, `026cba7d` | S4-7: the test sends while the simulated call before it is still on the channel; the same workflow passed at `1c8de324` and `71864327` | intermittent, test |
| `gateway-ci` job `backend`, S2 `80c98c56` ([51777343953](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51777343953)) | S4-8: an answer later than 0.15 s during the start is counted as "the radio sends by itself". The failure was reproduced with late answers; the simulator's own count of writes during the call was 0 | intermittent, test |
| `gateway-ci`, S1 `f12df7af` | the pinned flasher was not in that workflow | missing dependency, S7's; fixed with the updater's merge |
| `lease`, first local round at `4f96ed84` | S7's harness did not know `updater/`, so the updater against the gateway was skipped, and a skip is a failure | harness, fixed; the test is now a gate in `gateway-ci` too |

Nothing was reverted.

## Order from here

1. S4's package `03abd7e7`: S4-7, S4-8 and the web work. With it the update page gets its menu entry.
2. S6: S6-5, 7, 8, 9, 11. 3. S3: the write gate (`3ae19d5c`), prototype profile only; no write to a real radio's data flash.
4. Decisions of the coordinator: S3-3, S3-6 ([CANDIDATE](CANDIDATE.md#decisions-asked-for)).

## CI of the integration branch

[CI_COVERAGE](CI_COVERAGE.md#runs-of-the-integration-branch).
