<!-- SPDX-License-Identifier: MIT -->
# State of the six sessions

2026-12-25, 18:00 UTC. Owner: S7. Refresh the heads before you rely on a line. "Merged" means read, tested by S7 up to that commit and on `integration/field-preview-3.1`, **not** the later commits on the branch.
The current candidate is `aa5aa223`: [CANDIDATE_2](CANDIDATE_2.md).

| | S1 updater | S2 Studio, CPS | S3 firmware | S4 Gateway | S5 adaptive | S6 maps, analytics |
|---|---|---|---|---|---|---|
| Branch | `feature/fp31-quick-updater` | `feature/fp31-studio-cps` | `feature/fp31-firmware-experience` | `feature/fp31-gateway-operations` | `research/fp31-adaptive-link` | `feature/fp31-mapping-analytics` |
| Merged | `c4346a12e11516f3843ec0cba192bcb84466b2ef` | `bab2d4afcc31e65cae8e49052938918a14b2ac32` | `6615e7d4d0b9063198555ca13d5d79aeab143d20` | `d5d06bb39ea7346cac39cb690ece30861fc74b28` | nothing, on purpose | `bf31b84455d6e63f228e46da80be83e56b346087` |
| Merge commit | `ca06be08` | `4ad1741c` | `8faf5c8f`; tests and documents after the candidate: `96ac0f48` | `423f492d` | – | `00cd4182` |
| Latest seen | the same | `ebc65d65e76cac646daaaeb56e1950dc24d5b50e` | the same | the same | `da3c59d9` | the same |
| Not merged | – | S2-18: reviewed, first merge after the candidate | – | – | all | – |
| Contracts | 3 | 2 | 1 | gateway reports `contracts.fp31 = 2` | does not apply | 3 |
| Port ownership | passes, managed and direct | passes | opens no port | passes | opens no port | opens no port |
| Open findings | none | S2-18 until merged | S3-7: a held key after a computer's call, design note only | S4-14: no attach, so Automatic stays "עצמאי" (needs decision D-1); S4-15: a refused stream is written to its end; S4-16: a test that fails on a loaded computer | none known | **S6-7, 8, 11, before field use.** The session waits for its user's word |
| Hardware evidence | none | none | none | none | none | none |

Hardware: all six are HOST, SIMULATION, SYNTHETIC or BUILD. No FP3.1 code has run on a radio. What the owner reported about the installed FP3 firmware stays an owner report ([BASELINE_AUDIT](BASELINE_AUDIT.md)).

## Red runs since Phase 2, by class

| Run | Cause | Class |
|---|---|---|
| `fp31-s2-studio`, `37bbd3e2` ([51782926195](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51782926195)) | the demonstration waited for a word that a new panel also shows, so an import was sent during a read. Reproduced with answers 0.4 s late | product weakness and test race; both fixed in `ba09049e`: the page is locked while a change is in flight |
| `gateway-ci` job `browser`, `026cba7d`, `c3ac711f`, S2 `ba09049e` | S4-7: the test sends while the simulated call before it is still on the channel; the same workflow passed at `1c8de324` and `71864327` | test race; fixed in `f6b5ec04`, 6 of 6 under load |
| `gateway-ci` job `backend`, S2 `80c98c56` ([51777343953](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51777343953)) | S4-8: an answer later than 0.15 s during the start is counted as "the radio sends by itself". Reproduced: with late answers the old test fails at the same line and the new one passes; the simulator's own count of writes during the call was 0 | test; fixed in `8baa4fdd` |
| `gateway-ci` job `sdr-modem`, S2 `ba09049e` ([51786833376](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51786833376)) | S4-10: `test_a_recorded_message_goes_out_as_hd_live`. The radio's buffer holds about 0.3 s; a longer stop of the runner makes the simulated radio fill in silence, as designed. Reproduced with a stop of 0.6 s; 0.1 s passes. Code older than FP3.1 | intermittent, test; open |
| `gateway-ci`, S1 `f12df7af` | the pinned flasher was not in that workflow | missing dependency, S7's; fixed with the updater's merge |
| `lease`, first local round at `4f96ed84` | S7's harness did not know `updater/`, so the updater against the gateway was skipped, and a skip is a failure | harness, fixed; the test is now a gate in `gateway-ci` too |
| `ci`, S4 `9355b692` ([51800464662](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51800464662)) | a system test of S7 read the English word for a text that S4 had put into Hebrew | test, fixed (`76eb5a4d`) |
| `ci`, S3 `3ae19d5c` and `6729c7ae` | that branch has the older closed test lists, without FP3.1's profiles and overlays | test baseline of the branch; green on the integration branch |
| `gateway/tests`, local at `aa5aa223` | S4-16: one HD test on a loaded computer; the first candidate too | intermittent, existing; with S4 |

Nothing was reverted.

## Order from here

1. After this candidate: S2 `ebc65d65` (S2-18), S4's correction of the test S4-16.
2. S6: S6-7, 8, 11, G-16 and the help note.
3. Session 8 reviews `aa5aa223` with the [REVIEW_PACKAGE](REVIEW_PACKAGE.md). Its findings go to the owners through S7.
4. The coordinator's decision D-1 ([CANDIDATE_2](CANDIDATE_2.md#decisions-asked-for)); then S3 and S4 together.
5. No write to a radio's data flash before ST-02, the write gate in a production image and the open gaps of [STAGING](s3/STAGING.md).

## CI of the integration branch

[CI_COVERAGE](CI_COVERAGE.md#runs-of-the-integration-branch).
