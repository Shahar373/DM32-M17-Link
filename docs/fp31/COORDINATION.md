<!-- SPDX-License-Identifier: MIT -->
# State of the six sessions

2026-12-27. Owner: S7. Refresh the heads before you rely on a line. "Merged" means read, tested by S7 up to that commit and on `integration/field-preview-3.1`, **not** the later commits on the branch.
The current candidate is `08b38923`: [CANDIDATE_2](CANDIDATE_2.md). Session 8 has reviewed it (`review/fp31-independent-s8`, `a1b15ab5`); the state of its 61 findings: [CANDIDATE_3_DELTA](CANDIDATE_3_DELTA.md).

| | S1 updater | S2 Studio, CPS | S3 firmware | S4 Gateway | S5 adaptive | S6 maps, analytics |
|---|---|---|---|---|---|---|
| Branch | `feature/fp31-quick-updater` | `feature/fp31-studio-cps` | `feature/fp31-firmware-experience` | `feature/fp31-gateway-operations` | `research/fp31-adaptive-link` | `feature/fp31-mapping-analytics` |
| Merged | `f2aa5b399e81bf5307d0221c4a446deeeba619a7` | `25270b4d5c661137308e6286abb91556889d31d0` | `3f7bdc349a23934dd0b855e6355ba8b69f0a1d66` | `e469dd9bca907a94902590eb73110d0346fc7465` | nothing, on purpose | `bf31b84455d6e63f228e46da80be83e56b346087` |
| Merge commit | `dcb58809` | `b7cf4166` | `3d66860d` | `97e8e9c5` | – | `00cd4182` |
| Latest seen | the same | the same | the same | the same | `da3c59d9` | the same |
| Not merged | – | – | – | – | all | – |
| Contracts | 3 | 2 | 1 | gateway reports `contracts.fp31 = 2` | does not apply | 3 |
| Port ownership | passes, managed and direct | passes | opens no port | passes | opens no port | opens no port |
| Open findings | S8-37 needs a real installation. S8-40 to 52, 57 to 59, S1-15 closed. S8-60 and 61 closed | S8-10 (the digest, with format 2) | none of its own; with D-1: S8-02, 04; S3-7 | S4-14: no attach, so Automatic stays "עצמאי" (D-1: approved as a direction, not started); S4-15: a refused stream is written to its end; S8-22 done | none known | S8-25 to 29 closed by S7's runs. **Its session was stopped by its user with four local commits, its own half of S8-22, unpushed.** S7 wrote that half on the integration branch; nobody has read those commits. What becomes of them is the user's word, in S6's window |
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
| `gateway/tests`, local at `aa5aa223` | S4-16: one HD test on a loaded computer; the first candidate too | intermittent, existing; fixed `ec6c902e` |
| `fp31-validation` 30 min, `gateway`, `aa5aa223` ([51820912715](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51820912715)) | S4-17: a service stop recorded as a disarm, when the watcher ticks in between. The wait that opened the gap came with the lease of the cable (`8dfc8063`) | product regression of FP3.1, minor, nothing on the air; fixed `90b34bf6` |
| `fp31-validation` 2 h, `gateway`, `4f96ed84` ([51812876332](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51812876332)) | S4-19: the harness had filled the queue itself, so its kill check had nothing to watch | harness; fixed `151c2aff` |
| `tests/integration`, `df859f2b` and S2 `ebc65d65` ([51821964954](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51821964954)) | a reworded message that a tool's test reads | test regression; fixed `808f3f34` |
| `system-integration`, `df859f2b` ([51831319376](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51831319376)) | S7-3: the late receipt scenario restarted the gateway before it knew that its own transmission had ended (a gap of 6 to 16 ms); "unknown" is right there. It now starts from "sent" | intermittent test, existing; fixed after the candidate |
| the same scenario, six processes started at once, local | S7-4: they compiled one library into one file and one loaded it half written. Now built aside and moved | harness, existing; fixed after the candidate, 36 of 36 |
| `fp31-validation` 2 h, `gateway`, `df859f2b` ([51832001067](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51832001067)) and `f3a4cf64` ([51836079532](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51836079532)) | S4-20: the heartbeat check counted a restart notice and passed for it; since the texts are Hebrew it counts none. In two hours none is due | harness, existing; earlier passes of this one check were false; fixed `13bdbdc1` |

| `gateway-ci` job `backend` x64, `545f104f` ([51942413840](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51942413840)) | S4-21: `test_simulator_arm_and_inhibit` waits for `TRANSMITTED`, which the receipt of the simulated station ends after 0.25 s. 75 of 75 messages went out; an observer that looks every 0.9 s fails with the same text, 3 of 3. The state in CI itself was not printed. ARM passed | test race, existing. **Corrected**: S4 `c76f6320`, stricter than before (sent exactly once). The run stays red |
| `ci` job `messenger-ui`, `ab20cb92` ([51957940586](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51957940586)) | S7's new step for the joint test of S8-01 installed packages without `apt-get update`; two versions were no longer on the server (404). The test did not start, and the steps after it did not run. All other jobs and workflows of this commit passed | error in the workflow, S7's own; no product result. **Corrected** in the next commit. The run stays red |
| `gateway-ci` job `backend` x64, `5362679c` ([51965955727](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51965955727)) | Cancelled by GitHub at the job's limit of 30 minutes, during the last step. No hang: gateway tests 1337 passed in 1363 s (1315 s with candidate 2), then the FP3.1 step was past 70 %. The ARM job ended 12 s before the limit | infrastructure, the job had grown to its limit. **Not a pass.** **Corrected**: S7 moved the FP3.1 step, unchanged, to the job `fp31-ownership`, on both architectures; the limit stays. The run stays cancelled |
| `gateway/tests`, local on the merge of S1 and S6 | `test_hd_live_audio_too_late` expects QUEUED and saw ACKNOWLEDGED once, with 4 suites at the same time; alone 3 of 3 pass | intermittent under load, S4-22, with S4 |
| `tests/tools`, local, same round | 5 failed: they and `tests/fp31_integration` lock the same simulated port name in `/run/m17link` at the same time; alone 175 pass | S7's way of running suites in parallel; the lock did its work |
| `gateway` unit test of the HD DATA pin, `82dd582b` to `45b30bda` | S7 changed `hddata/` without the pin | S7's omission; corrected by S4 `1497d700` |
| `sdr-modem`, `9b35bd87` ([52015503493](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52015503493)) | S6's new clock test imports the SDK; the workflow's step did not have it on its path | missing dependency, S7's workflow; fixed. 424 modem tests passed in the same run |
| `gateway-ci`, `10449e6e` ([52009316941](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52009316941)) | the HD DATA pin above, nothing else: 1336 passed | S7's omission, corrected |
| `tests/fp31_integration`, local, with S1 `aa071515` and later | all 107 passed, then the process waited up to 10 minutes before it ended: S7's `test_i14_the_router` did not answer the new question "is the radio off", and its teardown gave up without a word after 90 s | test, S7's; it answers now, over the web route, both ways, and a job that is left waiting fails the test |
| `ci` job `windows-validation`, `fa407985` ([52016495888](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52016495888)) | the same new test of S6 did not put `sdr/` on its path, as its neighbours do; the other jobs passed | test; two lines added by S7 |
| `gateway-ci` job `browser`, `a04c130d` ([52028125587](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52028125587)) | "GPX export downloads" and "geojson export": the export of coordinates is off by default since S4 `f40e3471`, and the pages do not know it yet; 50 others and all other jobs passed | expected half of S8-22. Not a product regression, not reverted. The same two failed at `bbfaff93` ([52034753882](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52034753882)). **Corrected** with S6's half: the pages say that the export is off and where to switch it on; the tests first check that it is refused, then switch it on as a person does; their old assertions are unchanged |
| `gateway/tests/browser`, local, twice, on the tree with S8-22 | "control center … HE/EN at four widths": the test itself goes over the gateway's 600 requests a minute on a fast computer; `bbfaff93` too, with luck ([measured](evidence/s8-22/README.md)) | existing weakness of the test, made likelier by this change; both corrected, the limit stays |
| `fp31-validation` 30 min, `storage`, `d2cd2c28` ([52146485162](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52146485162)) | S7-7: the run's number is the campaign's seed, and 19 was new. A power cut in the very first header of a new area left what looked like foreign data, and the store refused its own area until a format. Nothing was lost: there was nothing yet. The same with candidate 2, 744,907 lines of the same consequence. The library is research and is linked into no image and no program | existing defect of the research store. **Corrected** at its cause, with a test that fails before; seeds 1 to 60 pass. The run stays red, and `d2cd2c28` is not the candidate |
| `gateway-ci`, `backend` on arm64, `ff78f93d` ([52151757415](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52151757415)) | S7-8: the joint location test found "a coordinate" in `/telegram` and `/diagnostics` with the display off. Both carry one value, the time of Telegram's last answer, `1798397835.06…`; the search looked for `35.06`. The two routes hold no position (their fields were listed) | test regression, by chance about once in some dozens of runs. **Corrected:** the search does not start inside a time; every other form is still found, with a test of its own. The same in five more tests |
| `ci`, `messenger-ui`, `ff78f93d` ([52151757400](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52151757400)) | S7-9: "the call is on the air" did not come in the joint test of S8-01. The log does not say why. Reproduced with the same symptom by letting the simulated radio stand still for 1.3 s or more while the call starts: the gateway gets no answer before the stream, sends nothing, marks it failed and does not try again. 128 runs without that were good | intermittent, **the product is right, and that this happened in CI is likely, not proven.** The test now expects it by name and shows it, and a new test holds it: nothing on the air, not later either, until a person sends it again |

Nothing was reverted.

## Order from here

1. S1: S8-41 with a new question to the operator (C7), then what else blocks firmware writing; after its user's word. S4: S8-33, the lock, S8-21. S3: S8-01. S2: S8-10, 11, 14. S7 merges by group and runs every suite.
2. S6: after its user's word.
3. Then one commit goes to Session 8, for a review of the corrections only.
4. D-1 ([D1_DIRECTION](D1_DIRECTION.md)): only with the coordinator's go; then S3 and S4 together, in a candidate of its own.
5. No write to a radio's data flash ([CPS_WRITE_STATUS](CPS_WRITE_STATUS.md)).

## CI of the integration branch

[CI_COVERAGE](CI_COVERAGE.md#runs-of-the-integration-branch).
