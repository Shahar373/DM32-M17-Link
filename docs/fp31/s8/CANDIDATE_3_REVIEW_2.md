<!-- SPDX-License-Identifier: MIT -->
# Review of candidate 3, part 2: the corrected source

Session 8, 2026-12-28. **Reviewed: `bc210b37b2465fcbeb29774a0993a89e472ce5f1`**, all changes since `66282144106323de48a1e575117f48908619d67c`, which [part 1](CANDIDATE_3_REVIEW.md) covers.
Labels: HOST, SIMULATION, SYNTHETIC, BUILD, SOURCE. **HARDWARE: none.** No radio, port, Pi, Telegram or transmission was used, and no product code was changed. Evidence: [`evidence/candidate3_2/`](evidence/README.md).

## Result

**The source can be accepted as host candidate, with S8-74 named as open. No P0 and no P1 is open. The nine verdicts do not change.**

- Of S8-62 to S8-73, **eleven are closed**. S8-71 is closed in its first point and partly in its second.
- **[S8-74](#s8-74), P2, new:** the radio reports every complete voice message of a computer as broken off. The fault is in the firmware and is as old as candidate 2, and I missed it twice. Together with the correction of S8-62 it now has a visible effect: with the daily image the gateway loses its permission after each voice message. It errs to the safe side.
- **[S8-75](#s8-75) and [S8-76](#s8-76), P3, new:** one gap that is left with the `dedicated` image, and small remainders.

**My advice:** correct S8-74 before any image is written to a radio. Its correction changes all four images and their hashes, and writing first would mean writing twice. The read-only inspection, the backup and ST-02 do not depend on it.

## A correction of my own

Part 1 says that all ten workflows were green on `66282144`. **That is wrong.** The job `composite` of `system-integration` run 52162507324 failed; a job-level `continue-on-error` made the run green, and I had read the runs and not the jobs. Session 7 found it.
Its explanation is right as well: the log shows that the job built `develop` (`f79cfa1d`) and tested that product with this branch's tests. One test failed, on a Telegram text. It says nothing against `66282144`.
This time every job and every step was read.

## The candidate and its proofs

| Statement | Checked by me | |
|---|---|---|
| Ten workflows on exactly this source | every job and step, through GitHub's API | **green**; `sdr-modem-extended` is skipped, as before |
| Another hidden job? | all workflows searched for `continue-on-error` and for pipes that lose an exit code | none red. Two remarks in [S8-76](#s8-76) |
| The validation runs ran on this source | both temporary commits have `bc210b37` as parent and add `.fp31-validation.json` only | **true** |
| 30 minutes and two hours passed | the verdict file of 12 artifacts read; the runs not repeated | **true**: 0 checks failed |
| Image hashes | four profiles built here; four of CI's eight builds (`fp3-full`, `dedicated`) read | **equal** |
| Firmware unchanged since `66282144` | `git diff` | **true** |
| Commits after `bc210b37` up to `9781d687` are documents and evidence | `git diff` | **true** |
| No D-1, no codeplug writer | `git diff` | **true** |

## State of S8-62 to S8-73

Every script of part 1 was run again on the new source.

| ID | Session 8 says | What was run |
|---|---|---|
| **S8-62** | **closed** | whole `fp3-full` radio with a real gateway process, 37 runs: key at the start, in the middle, at the end and after the end of a voice call, held 0 to 3 s beyond the end, HD LIVE, a text packet; and between two parts of a long message, for which the radio needed the local change of [S8-74](#s8-74). **After a broken call no second transmission, no permission that stays, no request for a new one.** The same with the `dedicated` radio, except [S8-75](#s8-75). An ordinary HD LIVE call with nobody at the key keeps the permission |
| **S8-63** | **closed** | the seven places that showed a refused station: empty |
| **S8-64** | **closed** | switched off during a round: only the sending that had begun still arrives. A station's "no" takes only that station out |
| **S8-65** | **closed** | both answers follow the display switch |
| **S8-66** | **closed** | no point and no report of a refused station in the copy, and the copy names the stations it leaves out |
| **S8-67** | **closed**, all four | remainder of point 4 in [S8-76](#s8-76) |
| **S8-68** | **closed** | the six bad seeds pass; seeds 1 to 4,000 with 300 cuts each: 0 failures (before: 6 of 2,000) |
| **S8-69** | **closed** | 11 of 12 foreign contents are untouched. The twelfth is a part of exactly the store's own header, as the source says |
| **S8-70** | **closed** | the order of the files no longer matters; repeated messages set no clock. With two sender logs that differ there is now no clock instead of a wrong one |
| **S8-71** | **point 1 closed, point 2 in part** | a recursive view is refused. A very large view without recursion still stops the registry: [S8-76](#s8-76) |
| **S8-72** | **closed** | 16 of the earlier survivors against the new tests: all caught. The slowed chat of S8-53 stays, it is only a delay |
| **S8-73** | **closed** | the run is named; the test accepts the order that the product allows |

## Session 7's six questions

1. **Is there an order in which waiting texts still go out?** With `fp3-full`, not after a broken voice call. Two cases remain, both P3. One is [S8-75](#s8-75), with `dedicated`. The other is a key of about 0.3 s during a text packet, with both images: the packet is already whole in the radio, nobody notices the key, and the next texts follow. From 0.5 s on the link is lost and the permission ends. An HD DATA burst was not tried by me either.
2. **Locations.** The known replay of old position events over the event socket, for a station that said no meanwhile, is a P3 and **does not stop the candidate**: only a signed-in viewer inside the system gets it, for as long as the events are in memory. Coordinates that a person writes as free text in an unusual form are still not recognised in log lines of a backup; I found no place where the product itself writes such a form.
3. **Can foreign data still be erased?** Only the one documented case.
4. **Is a check weaker, is another job hidden?** No and no. The break-in test is stronger than before. It has one blind spot, which hid S8-74: it accepts any state but "transmitted" and "queued", and nothing in it runs without a key.
5. **Findings that only Session 7 had closed:** answered in part 1. Nothing here changes them.
6. **D-1 or a codeplug writer?** Neither.

## New findings

### S8-74

**P2. The radio reports every complete voice message of a computer as broken off.** `core/radio/radio_sm.c` (`air_tick`, `m17_msg_finish`) and `core/radio/radio_m17.c` (`radio_m17_host_stream_ended_well`) in the overlays; S3. The missing test: S7.

- **Sequence:** the gateway sends a recorded M17 voice message. Nobody touches the key. All frames arrive in time and go on the air.
- **Expected:** result "sent (aired to its EOS frame)", state `TRANSMITTED`.
- **Observed:** result 7, "the radio ended it before the EOS frame", state `DELIVERY_UNKNOWN`. **8 of 8 lengths and timings, both images; 3 of 3 through the gateway with each image.** The radio of candidate 2 does the same.
- **Why:** when the radio has finished, it always calls the same cancel function that a break-off uses. That sets `hs_cancel`, and "ended well" requires that it is not set. The link task asks only afterwards. With a local throw-away change that remembers the good end, the same calls answer "sent".
- **Impact:**
  - With `fp3-full` the permission ends after **every** voice message, and what waits is held. This is new in this source, because the correction of S8-62 trusts the radio's word.
  - With `dedicated` the permission stays, and the state is wrong all the same.
  - **A message that is longer than one part, about 10 s, never goes out whole:** the gateway stops after the first part. 1 of 1 with each image.
  - HD LIVE and texts are not affected.
- **Evidence:** `break_in/eos.py` (radio alone, simulated time), `control.py`, `control20.py`, `hd_control.py`. SIMULATION. On hardware the order of the two tasks was not observed; by the source the result can be right only if the link task runs in the few instructions between the two calls.
- **Correction:** keep the good end before the cancel. All four images change.
- **Regression test:** a complete stream on a whole radio ends as "sent"; the break-in test once without a key; a message of two parts.
- **Blocks:** voice messages through the gateway on hardware, because their result could not be judged. Not the inspection, ST-02, texts or HD LIVE. **Checked:** S8; seen by Session 7 too.

### S8-75

**P3. With the `dedicated` image a short key between two parts of a message is not remembered.** `gateway/vgw/m17link_vgw/radio/dm32/__init__.py`, `_no_result`; S4.

- **Sequence:** a long voice message, two texts wait. The operator presses for 0.6 s in the pause between two parts, or for 0.3 s right at the end of the call.
- **Observed:** the rest of the message is dropped, which is right, but the permission stays and both texts go out. 3 of 3. With 0.8 s it ends. With `fp3-full` it ends in all these cases.
- **Why:** the gateway gets no answer, but relies on this radio to take the permission back. The radio does so only when the key breaks a call that is on the air.
- **Impact:** small. Nothing was on the air when the key went down. **Correction:** when no result came at all, end the permission with every radio. **Test:** these two cases. **Blocks:** no. **Checked:** S8.

### S8-76

**P3. Small remainders.**

1. **S4.** One stored point with a time in the far future moves the border of S8-67.4 there, and points stored later are never removed by age. 5 of 5 stayed after 400 days. Needs a clock that was far ahead once. **Correction:** ignore points later than now. `n1.py`.
2. **S6, by S7.** A map file of 24 kB with a view that joins one table five times stops the registry as the endless view did: no answer in 20 s. Only a file that a person puts there. **Correction:** a limit of time or steps instead of a search for one word. `giant.py`.
3. **S4.** The marks `tgpos:` are never deleted. One short row for each `/stations` answer; no coordinate in it. By reading.
4. **S7.** In `gateway-ci` the step "The real datavoice engine" ends in `| tee` without `pipefail`: a failing test there would be green. Nothing was hidden: its 25 tests passed, and the whole suite before it runs them too. The same in the plan job of `fp31-validation`, where each suite checks again.
5. **S4.** No test holds that an HD LIVE call ends the permission when the radio falls silent during it (`hdvoice.py`, `silent`). The product is right: `hd_0` and `hd_3`.

**Blocks:** no. **Checked:** S8.

## Nine verdicts

| # | Subject | Verdict | Since part 1 |
|---|---|---|---|
| 1 | Further development on a computer | **GO** | same |
| 2 | Demonstration on Windows | **CONDITIONAL GO** | same; the windows were not looked at by hand |
| 3 | Read-only inspection of the radios | **CONDITIONAL GO** | same rules: gateway stopped, dummy load, TX inhibit, the kit's tools and not the updater |
| 4 | ST-02 | **CONDITIONAL GO for radio B, NO-GO for radio A** | same |
| 5 | First controlled install | **NO-GO** | ST-02, HW-G2, fresh backups and a rehearsed way back are missing. **New: correct S8-74 first**, or the radio is written twice |
| 6 | Gateway on the Raspberry Pi | **NO-GO** | S8-62 no longer stands in the way. Left: S8-37 (one real installation), HW-G2, and S8-74 before voice messages |
| 7 | Production CPS writing | **NO-GO** | same: S8-10 (digest), 12, 13. It is switched off |
| 8 | RF experiments in the field | **NO-GO** | the statistics are sound now; nothing has transmitted with this firmware |
| 9 | D-1 | **CONDITIONAL GO as a design, NO-GO for a build** | not part of this candidate |

Open as before: S8-02, 04 (D-1), S8-05, S8-10 (digest), S8-12, S8-13, S8-37.

## What was run

On `bc210b37`, Python 3.11, HOST and SIMULATION.

| Suite | Result |
|---|---|
| `tests/fp31` · `fp31_integration` | 101 · 107 passed |
| `tests/fp31_timing`, whole `fp3-full` radio · `dedicated` radio | 22 · 22 passed |
| `tests/fp31_studio` | 206 passed, 3 skipped |
| `tests/station_map` · `home_station` · `gateway` · `system` | 202 · 175 · 108 · 50 passed |
| `tests/storage` · `tools` | 40 · 175 passed |
| `tests/sdk` · `sdr` · `hddata` | 558 and 1 skipped · 183 and 1 skipped · 315 and 2 skipped passed |
| `tests/fp31_updater` | 329 passed, 1 skipped |
| `gateway/tests` | 1,501 passed, 1 skipped, 1 failed: `test_install_switch_and_roll_back`, my environment as in part 1. With the SDK installed all 4 tests of that file pass |

**Wrong changes, one at a time, with a green control:** 33 in the corrections of S8-62 to S8-71 and 16 of the earlier survivors. 47 are caught. Two survive: the HD LIVE case of S8-76, and the order in which the research store erases its sectors, for which 2,000 seeds showed no effect. `mutations/`.

**Not checked:** hardware of any kind; the order of the tasks in S8-74 on a real radio; real Telegram; browser pages; the endurance runs were read and not repeated; `tests/fp3` and `fp31_firmware` were not repeated because the firmware is unchanged; `tests/integration` and `tests/system_integration` were not run here, CI is green on them.
