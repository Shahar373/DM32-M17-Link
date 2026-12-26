<!-- SPDX-License-Identifier: MIT -->
# Is the validation worth what it says?

Session 8, 2026-12-26. Revision `08b389239e9d8e097c8372f0bfbeaf17540edb17`.

## Verdict

**Yes, for what it covers.** CI ran on the exact candidate, the numbers in the documents are the numbers of the runs, and the four firmware images were reproduced here byte for byte. Its blind spots are not hidden
failures; they are places where a test hands the product something that the product has to find by itself. Four of the five P1 are in such places.

## Reproduced here

| Claim | Result | Label |
|---|---|---|
| `08b38923` and `3ce8886b` differ in documents only | true: 4 files | SOURCE |
| Four images | equal: `dedicated 455085ed…a2d5`, `engineering 1e2df7ac…e8de`, `fp3-full 2fd1f116…2bce`, `fp3-base 0601f3c0…10b4` | BUILD |
| C tests | 39 of 39 | HOST |
| `fp31_firmware`, `fp3`, `fp31_timing` | 229; 219 and 3 skipped; 18 on each of two images | SIMULATION |
| The project's receipt mutations | 17 of 17 caught | SIMULATION |

## CI on the candidate

| Run | Content | Result |
|---|---|---|
| `ci` 51859745569 | 19 jobs, with the automatic role on a whole radio and `system-integration` | success |
| `gateway-ci` 51859745514 | 1,279 passed and 14 skipped, + 105 + 80 + 25 + 5, x86 and ARM; browser 52 | success |
| `s1-updater` 51859745542 | the updater | success |
| `fp31-validation` 51859754487 | all suites, 30 minutes; 4 images built twice | success |
| `fp31-validation` 51859747816 | gateway and apps, 2 hours | success |

| Asked | Found |
|---|---|
| Workflows that run only for some paths | Seven did not run on the candidate. Since their last green commit only gateway CLI and autonomy code, tests and tools changed, so they still apply |
| `continue-on-error` | two, both informational; a binding job covers the same |
| `\|\| true` | on a preflight whose result a second step then checks exactly. Sound |
| Skipped tests that must run | a skip is a failure in the steps that matter. I first took the automatic-role suite for skipped; **it runs in the next step. That suspicion was wrong** |
| Never run anywhere | the updater on Windows (its CI is Linux only, although Windows is its main place); the tests with the private codec; the lab's page checks (G-16); the live Telegram class (`pragma: no cover`); anything on a real port |
| A workflow that was never green | `fp31-composite`, 0 of 2 (S8-07) |

## Endurance: what "two hours" was

| Suite | Reality |
|---|---|
| gateway | 2 h with time ×10 in a simulated world. 508 posted: 190 acknowledged, 92 expired, 200 still waiting, 26 sent. The generator floods a budget of 120 an hour, so half of the 26 waited more than 51 minutes. 0 sent after a kill; memory +2.1 MB/h |
| lease | **8 rounds**, 15 minutes at most (S8-06) |
| SDR | 839 of 839 texts, 154 of 154 voice, synthetic signal |
| Where | GitHub's x86 runners. **No hour on a Pi** |

## Mutations

Wrong behaviour was put in on purpose, in private copies that were deleted or never committed.

| Area | Caught | Survived |
|---|---|---|
| Role, permission, PTT, receipts (S8-M1 to M12) | 11 of 12 | M2: attach keeps an older permission (S8-03). A test for it is in `evidence/` |
| Receipts, the project's own | 17 of 17 | – |
| CPS | 21 of 24 | 3, small |
| Gateway, consent, lab | 15 of 16 | 1, small |
| Port ownership | 8 of 15 | exclusive open of gateway and updater, DTR and RTS, folder rights, unit's folder ([list](SERIAL_OWNERSHIP_REVIEW.md#tests)) |
| Updater | 11 of 22 | 11 safety checks (S8-46) |

## Why the P1 passed

| Finding | The test gave the product… |
|---|---|
| S8-20 | a mock that says itself whether a message may have been sent; the class that decides it for real is never run |
| S8-30 | the lock folders, which it has to find |
| S8-31 | nothing: the tools are not in the ownership matrix |
| S8-40 | a check that a text exists |
| S8-41 | a simulated port that has no lines and a radio that is always in the right state |

**Recommendation:** for every place where a test injects a folder, a transport or a check, one more test with the product's own default.

## Not checked

Whether the private codec sounds right; Windows by hand; the installed radios' own bytes.
