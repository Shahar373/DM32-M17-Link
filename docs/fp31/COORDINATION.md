<!-- SPDX-License-Identifier: MIT -->
# State of the six sessions

2026-12-24, 23:34 UTC. Owner: S7. Refresh the heads before you rely on a line: work goes on. "Reviewed" means read and tested by S7 up to that commit, **not** the later commits on the branch.

| | S1 updater | S2 Studio, CPS | S3 firmware | S4 Gateway | S5 adaptive | S6 maps, analytics |
|---|---|---|---|---|---|---|
| Branch | `feature/fp31-quick-updater` | `feature/fp31-studio-cps` | `feature/fp31-firmware-experience` | `feature/fp31-gateway-operations` | `research/fp31-adaptive-link` | `feature/fp31-mapping-analytics` |
| Reviewed | `68babbfc2f4d6e4711162d66578cca093ec2aba5` | `87011072bf26f2d0a2250cfe0261264aaa32e0e6`; of the head only the lease | `6ddb12e0b774596c2c88b85584265b12bcb61ee4` | `8dfc8063`, `c9f316e5`; of `0c8fda0c` only the lease fixes | none | none |
| Latest seen | `68babbfc2f4d6e4711162d66578cca093ec2aba5` | `5a444a66929c71c43509ba1c94800499936e6602` | `2410c05e78611827400e8bd7f8b7ea28d3c3338e` | `0c8fda0ca4d4834f28adb3fd310e8591f9707cce` | `18ac26507921e4332dcc20313bb4b42b5a031f18` | `cf20563e3f047b508816efc0f90affb2188c3523` |
| Enabling commit | none; the whole updater waits | **merged** `4c255c83` | **merged** `a3e9b352` | **merged** `29f77959`, `c86ad617` | none needed | none needed |
| Contracts used | 1 | 2 | 1 | 2 at the head, **1 on the integration branch** | does not apply | 1 |
| CI, latest seen | `68babbfc`: own workflow passed, `ci` waiting | `5a444a66`: waiting, `ci` cancelled; `87011072`: `sdr-modem` passed, `ci` cancelled | `2410c05e`: `ci` waiting; [builds of `e700aa73`](VALIDATION.md#firmware-builds) reproducible | `0c8fda0c`: waiting; `f124ec99`: **`gateway-ci` failed** (S4-5, still in the code) | `18ac2650`: own workflow passed, `ci` waiting | `cf20563e`: waiting; `b127bc80`: all four passed |
| Files outside its area | none | none | none | none | none | none |
| Port ownership | direct passes, **managed fails** | passes, both ways | opens no port | passes | opens no port | not reviewed |
| Blocking findings | S1-1 to S1-10 | none for the next review; F1, F4 before any write to a radio | none | S4-5; then OW-1 | none known | none known; [request 001](s7/requests/001-s6-ack-race.md) |
| Integration | not merged | later work not reviewed | later work not reviewed; its request 001 comes with it | next: the lease fixes as a package | isolated, research | not reviewed |
| Hardware evidence | none | none | none | none | none | none |

Hardware: all six are HOST, SIMULATION or SYNTHETIC. No FP3.1 code has run on a radio. What the owner reported about the installed FP3 firmware stays an owner report ([BASELINE_AUDIT](BASELINE_AUDIT.md)).

## Order from here

1. S4: the lease fixes as one package (contracts 2 at the gateway). Without it no managed update and no managed CPS can start.
2. S1: the corrected updater, with the 14 scenarios. 3. S4's later work, after S4-5. 4. S2's Studio (closes OW-2). 5. S3's profiles. 6. S6.

## CI of the integration branch

[CI_COVERAGE](CI_COVERAGE.md#runs-of-the-integration-branch).
