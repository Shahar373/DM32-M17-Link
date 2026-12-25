<!-- SPDX-License-Identifier: MIT -->
# State of the six sessions

2026-12-25, 00:25 UTC. Owner: S7. Refresh the heads before you rely on a line: work goes on. "Reviewed" means read and tested by S7 up to that commit, **not** the later commits on the branch.

| | S1 updater | S2 Studio, CPS | S3 firmware | S4 Gateway | S5 adaptive | S6 maps, analytics |
|---|---|---|---|---|---|---|
| Branch | `feature/fp31-quick-updater` | `feature/fp31-studio-cps` | `feature/fp31-firmware-experience` | `feature/fp31-gateway-operations` | `research/fp31-adaptive-link` | `feature/fp31-mapping-analytics` |
| Reviewed | `80938598a8a1f55843910b492742ef430a783a89`: lease, facts, engine | `87011072bf26f2d0a2250cfe0261264aaa32e0e6`; of the head only the lease | `6ddb12e0b774596c2c88b85584265b12bcb61ee4` | `8dfc8063`, `c9f316e5`; of the head only the lease fixes | none | none |
| Latest seen | `80938598a8a1f55843910b492742ef430a783a89` | `0afd59d59a1e4b356cb153f86e666eebe75a17be` | `94806081ddeafdafeb779a8ebe1754a6bcf93a62` | `ed4997a2a9c412708482806f7657322881aeca6e` | `5717b79a990b26d0aa73198cd71162886b280f7b` | `cf20563e3f047b508816efc0f90affb2188c3523` |
| Enabling commit | none; the whole updater waits | **merged** `4c255c83` | **merged** `a3e9b352` | **merged** `29f77959`, `c86ad617` | none needed | none needed |
| Contracts used | 2 | 2 | 1 | 2 at the head, **1 on the integration branch** | does not apply | 1 |
| CI, latest seen | `80938598`: own workflow passed, `ci` waiting; `68babbfc`: `ci` failed, its Windows launcher broke a test, removed since | `0afd59d5`: `sdr-modem` passed, rest waiting; `95d1688f`: own workflow passed | `94806081`: `ci` running, 1 job failed already (allow-lists, below); `e700aa73`: `ci` **failed**, S3-1 and allow-lists | `ed4997a2`: waiting; `0c8fda0c`: **`gateway-ci` failed**, S4-5 | `5717b79a`: own workflow passed, `ci` waiting; `ea23da82`: `ci` passed | `cf20563e`: `gateway-ci`, `sdr-modem` passed, `ci` waiting; `b127bc80`: all passed |
| Files outside its area | none | none | none | none | none | none |
| Port ownership | passes, both ways, except S1-11 | passes, both ways | opens no port | passes | opens no port | not reviewed |
| Blocking findings | **S1-11**, S1-12 | none for the next review; F1, F4 before any write to a radio | **S3-1**: `m17link-fp3-base` does not build | **S4-5**, still at the head; then OW-1 | none known | none known; [request 001](s7/requests/001-s6-ack-race.md) |
| Integration | not merged | later work not reviewed | later work not reviewed; its request 001 comes with it | next: the lease fixes as a package | isolated, research | not reviewed |
| Hardware evidence | none | none | none | none | none | none |

Hardware: all six are HOST, SIMULATION or SYNTHETIC. No FP3.1 code has run on a radio. What the owner reported about the installed FP3 firmware stays an owner report ([BASELINE_AUDIT](BASELINE_AUDIT.md)).

## Red runs, by class

| Run | Cause | Class |
|---|---|---|
| S4 `gateway-ci`, `f124ec99` and `0c8fda0c` | S4-5: Python 3.11 cannot read `telegram/service.py` | product regression on S4's branch |
| S3 `ci`, `firmware`, `e700aa73` | S3-1: the language table of `m17link-fp3-base` is not made. The job passed at `55b3ba4b`; no firmware file changed after `e700aa73`. Seen once; S7 did not find the exact cause | product regression on S3's branch |
| S3 `ci` (`messenger-ui`, `audio-lab`, `windows-labs`) and `hddata` | closed lists in S7's tests do not know the new profiles; S3's request 001 has the patch | expected; S7 applies it with the merge |
| S1 `ci`, `68babbfc` | `windows/FP31_UPDATE.bat` was not in the shared launcher | product regression, fixed at `853a842a` |
| S2 own workflow, `5a444a66` | the native library was not built | missing dependency, fixed at `95d1688f` |
| S6's tests, `gateway-integration` | [race](s7/requests/001-s6-ack-race.md) | intermittent, in the baseline |

None of these is on the integration branch, except the last. Nothing was reverted.

## Order from here

1. S4: the lease fixes as one package (contracts 2 at the gateway). Without it no managed update and no managed CPS can start.
2. S1: the updater, after S1-11 and S1-12 (the 14 scenarios [pass](UPDATER_REVIEW.md)). 3. S4's later work, after S4-5. 4. S2's Studio (closes OW-2). 5. S3's profiles, after S3-1, together with its request 001. 6. S6.

## CI of the integration branch

[CI_COVERAGE](CI_COVERAGE.md#runs-of-the-integration-branch).
