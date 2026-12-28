<!-- SPDX-License-Identifier: MIT -->
# Candidate 3: what may change, and the checklist

S7, 2026-12-28. **Candidate 3 is `bc210b37b2465fcbeb29774a0993a89e472ce5f1`: [report](CANDIDATE_3.md).** The marks of the checklists below are for this source; an earlier one, `66282144`, had them too and was corrected after Session 8's review. Candidate 2 stays as it is: `08b389239e9d8e097c8372f0bfbeaf17540edb17`, with its [report](CANDIDATE_2.md) and [evidence](evidence/README.md).

## Allowed in

Corrections only. A line that is not here needs the coordinator.

| # | Change | Owner | Needs first | State |
|---|---|---|---|---|
| 1 | S6-7: comparison of clocks; no match is `null` | S6 | – | in (S8-27) |
| 2 | S6-8: intervals and "met" with few calls | S6 | – | in (S8-25) |
| 3 | S6-11: damaged map files are reported, one scan for many viewers | S6 | – | in (S8-29) |
| 4 | G-16: the lab's screen check without S5's results; then S7 adds it to CI | S6, S7 | 3 | in: S6 `d88f67a2`, a step of `gateway-ci` |
| 5 | S6-13: one sentence in the RF lab's help | S6 | – | in: S6 `eac973a9` |
| 6 | Findings of Session 8, except those of D-1 and of staging | by finding | – | S8-01 to S8-76 with gaps; table below |
| 7 | **D-1** ([direction](D1_DIRECTION.md)) | S3, S4, S7 | Session 8's findings **and** the coordinator's go | **not to be started.** Session 8: conditional go for the design, no go for a build before its ten conditions. The coordinator, 2026-12-26: a separate, later candidate, after the review's conditions |
| 8 | Already on the branch after candidate 2: S7's guard test for writes, the kept evidence, documents; corrections of S8-01, 03, 10 (without the digest), 11, 14, 15, 16 (in part), 20, 21, 23, 24, 30 to 36, 38, 40 and 53 to 56 | S7, S4, S1, S3, S2 | – | merged |
| 9 | **S8-22**, the coordinator's decision of 2026-12-26: four location switches ([LOCATION_POLICY](LOCATION_POLICY.md)) | S7, S4, S6 | contract C13 (on the branch) | in. S7, S4; S6's half written by S7, because S6's session is stopped with its own unpushed. Joint test over every GET route: 360 of 2384 answers wrong [before](evidence/s8-22/README.md), none now. Changes behaviour: storing positions needs an opt-in |
| 10 | S7-7, the research store refuses its own area after a power cut in its first write | S7 | – | in. Not on the coordinator's list: a gate of the candidate found it, and the two-hour run needs green gates. No image and no program contains this library |
| 11 | The path filters of nine workflows name `CANDIDATE_REVISION`, so the frozen commit runs all of CI | S7, and one line each in S1's, S2's and S3's workflow | – | in. No product file |

**Not in:** writing the codeplug, a staging area, the gate in a production image ([CPS_WRITE_STATUS](CPS_WRITE_STATUS.md)), S5's research, remote configuration, new screens, other features, a change of the RadioFoundry pin.

**Order of proof** (coordinator, 2026-12-26): all suites, CI and the short campaigns on the frozen commit first; only when they pass, a new endurance run of two hours on that same commit, with the location switches on and off in it. A run that is interrupted or starts before is kept apart and does not count.

**Known and staying; Session 8 repeated the figures and did not ask for a change:** local PTT is not immediate during a computer's transmission, 0.9 to 1.1 s in simulation, and the key may have to be pressed again ([PTT_TIMING](PTT_TIMING.md)); S3-7, the held key; S4-15; S4-11; G-5d.

## Session 8's findings

Report: [`docs/fp31/s8`](s8/INDEPENDENT_REVIEW.md), taken over unedited from `a1b15ab5` and `b3c6261d` (the latter adds a missing helper). 47 findings: no P0, 5 P1, 29 P2, 13 P3. Titles and severities are Session 8's.
"Reproduced" is S7's own run on `08b38923`; "–" means not yet, not "no". "Closed" is on the integration branch; **candidate 2 has all of them**.
Session 8 has reviewed the first corrections at `545f104f` ([report](s8/CORRECTIONS_REVIEW.md)) and **closed S8-20, 23, 30, 31 (without `st02.py`) and 40 itself**. It added S8-53 to 57, all P3. The [second review](s8/CORRECTIONS_REVIEW_2.md), of the updater at `9b35bd87` and `c2225e1a`, closed S8-41, the last P1, opened S8-44 again and added S8-58 and 59 (P3).

| ID | Severity | Finding | Owner | Reproduced | State |
|---|---|---|---|---|---|
| [S8-20](evidence/s8-findings/S8-20/README.md) | P1 | In an Internet gap Telegram messages become "uncertain" at the first attempt and are never sent again | S4 | yes | **closed** by S7's run: S4 `d25106c0` |
| [S8-30](evidence/s8-findings/S8-30/README.md) | P1 | The direct updater does not lock the gateway's folder for an ordinary user | S1 | yes | **closed** by S7's run: S1 `05f12e28` |
| [S8-31](evidence/s8-findings/S8-31/README.md) | P1 | "Read-only" tools write to a port that another program holds | S7 | yes | **closed** by S7's run: `dec0bd7e`; `st02.py` excluded in writing |
| [S8-40](evidence/s8-findings/S8-40/README.md) | P1 | "The radio was not written, it will start as usual", on a half-written radio | S1 | yes | **closed** by S7's run: S1 `f2aa5b39` |
| [S8-41](evidence/s8-findings/S8-41/README.md) | P1 | The updater opens the port, lines raised, before it asks to switch the radio off | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md), in software: S1 `5fbd1621`, [before/after](evidence/s8-findings/S1-batch/README.md). Raised lines on the real cable: HW-G2 |
| [S8-01](evidence/s8-findings/S8-01/README.md) | P2 | A PTT that breaks into a computer's call is not remembered: the computer keeps its permission | S3, S4 | – | **closed for `dedicated` and `engineering` only**, open for `full` and `base`: [S8-62](evidence/s8-findings/S8-62/README.md). By S7's runs: radio S3 `02ffb1fe`, gateway S4 `f2720479` and `612dd400`, both together in `tests/fp31_timing/test_break_in_gateway.py`. A packet and an HD DATA burst stay uncovered |
| [S8-02](s8/FINDINGS.md#s8-02) | P2 | Operator chooses "עצמאי" and still nobody answers beside a program that declared the gateway role | S3 | – | with D-1, not to be started |
| [S8-05](s8/FINDINGS.md#s8-05) | P2 | The daily image cannot be checked with the project's own memory test | S3, S7 | – | order written into [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md); S3: ranges for `engineering` can be derived, not built, needs a new review |
| [S8-10](s8/FINDINGS.md#s8-10) | P2 | The timeslot of a contact is lost by the reader | S2, S3 | yes | reading and comparing corrected: S2 `f08d9b7f`, [before/after](evidence/s8-findings/S2-batch/README.md). **Open:** the digest, with `radio_config` 2 (S2, S3) |
| [S8-11](s8/FINDINGS.md#s8-11) | P2 | The simulated write says "done" after dropping a channel's DCS | S2 | yes | **closed** by S7's run of Session 8's script: S2 `96143612`, [before/after](evidence/s8-findings/S2-batch/README.md) |
| [S8-12](s8/FINDINGS.md#s8-12) | P2 | Staging: one failed read at the start leaves a mixture for good | S3 | – | recorded as G-6; writing stays disabled |
| [S8-13](s8/FINDINGS.md#s8-13) | P2 | Staging: a commit record that could not be erased is applied again later | S3 | – | recorded as G-7; writing stays disabled |
| [S8-14](s8/FINDINGS.md#s8-14) | P2 | A backup without its secrets can be written back as if whole | S2 | – | **closed** by S2's tests: `af2a625c`; documents S3 `3f7bdc34` |
| [S8-21](s8/FINDINGS.md#s8-21) | P2 | Consent taken back does not stop what waits for Telegram | S4 | yes | **closed** by S7's run of Session 8's script: S4 `4d39aab6`, [before/after](evidence/s8-findings/S4-batch/README.md) |
| [S8-22](s8/FINDINGS.md#s8-22) | P2 | The location switch says "store and share" but storing and exporting ignore it | S4, S6, S7 | – | decided: four switches ([LOCATION_POLICY](LOCATION_POLICY.md)); all parts in; [before and after](evidence/s8-22/README.md). **Closed** by S7's runs; Session 8 has not looked yet |
| [S8-23](s8/FINDINGS.md#s8-23) | P2 | An answer from Telegram that is not JSON leaves rows stuck | S4 | yes | **closed**: S4 `024ddf3b` (S7-5) |
| [S8-25](s8/FINDINGS.md#s8-25) | P2 | The "95 %" interval of voice delivery covers 70 to 87 % when losses come in bursts (S6-8) | S6 | yes | **closed** by S7's run: S6 `fa42f841`, [before/after](evidence/s8-findings/S6-batch/README.md) |
| [S8-26](s8/FINDINGS.md#s8-26) | P2 | A call heard by the radio and by the SDR counts twice as delivery | S6 | yes | **closed** by S7's run: S6 `7134a91f`, [before/after](evidence/s8-findings/S6-batch/README.md) |
| [S8-27](s8/FINDINGS.md#s8-27) | P2 | One late message sets the clock of a whole log, with an uncertainty of 0 (S6-7) | S6 | yes | **closed** by S7's run: S6 `191a67d5`, [before/after](evidence/s8-findings/S6-batch/README.md) |
| [S8-32](s8/FINDINGS.md#s8-32) | P2 | The lock can be missed: another folder, another name, a deleted file | S4 | yes | **closed** by S7's run of Session 8's script: S4 `fb686fd6`, [before/after](evidence/s8-findings/S4-batch/README.md); the flasher's own open is with S1 |
| [S8-33](s8/FINDINGS.md#s8-33) | P2 | The vehicle gateway raises DTR and RTS each time it opens the port | S4 | yes | **closed** by S7's run of Session 8's script: S4 `592c1949`, [before/after](evidence/s8-findings/S4-batch/README.md); the updater's flasher: S8-41 |
| [S8-34](s8/FINDINGS.md#s8-34) | P2 | A process can take another's lock for its own | S4 | yes | **closed** by S7's run of Session 8's script: S4 `51c2412d`, [before/after](evidence/s8-findings/S4-batch/README.md) |
| [S8-35](s8/FINDINGS.md#s8-35) | P2 | A close that fails gives the lock away | S4 | yes | **closed** by S7's run of Session 8's script: S4 `75443d08`, [before/after](evidence/s8-findings/S4-batch/README.md); the follow-up S4 `592d7991` |
| [S8-36](s8/FINDINGS.md#s8-36) | P2 | After a replug with a new number a half-written radio cannot be recovered through the updater | S4 | yes | **closed** by S7's run of Session 8's script: S4 `2d76d814`, [before/after](evidence/s8-findings/S4-batch/README.md) |
| [S8-37](s8/FINDINGS.md#s8-37) | P2 | The updater's service cannot work with the `oldsdr` user unit | S4, S1 | – | both halves are in: S4 `711d6c5b`, S1 `1c0d1d50` (HOST, commands replaced). [Session 8](s8/CORRECTIONS_REVIEW_2.md): needs one real installation, so it stays open for the owner |
| [S8-42](s8/FINDINGS.md#s8-42) | P2 | A clock set back hides an interrupted write | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md): S1 `78ff09a7`, [before/after](evidence/s8-findings/S1-batch/README.md) |
| [S8-43](s8/FINDINGS.md#s8-43) | P2 | A damaged journal file counts as "nothing open" | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md): S1 `78ff09a7`, [before/after](evidence/s8-findings/S1-batch/README.md) |
| [S8-44](s8/FINDINGS.md#s8-44) | P2 | Another computer does not know that a write was interrupted | S1, S7 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md#third-look-a520601b), after a second round: S1 `03061077`, [before/after](evidence/s8-findings/S1-batch/README.md#s8-44-second-round) |
| [S8-45](s8/FINDINGS.md#s8-45) | P2 | A full disk leaves the cable locked and the screen on "writing" | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md): S1 `78ff09a7`, [before/after](evidence/s8-findings/S1-batch/README.md) |
| [S8-46](s8/FINDINGS.md#s8-46) | P2 | Eleven safety checks can be removed and no test notices | S1 | – | **closed** by [Session 8](s8/CORRECTIONS_REVIEW_2.md): S1 `15261d51`, `249c60d3` |
| [S8-47](s8/FINDINGS.md#s8-47) | P2 | One package can stop the updater's agent | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md): S1 `ee5a3a95`, [before/after](evidence/s8-findings/S1-batch/README.md) |
| [S8-48](s8/FINDINGS.md#s8-48) | P2 | The updater cannot package FP3.1 | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md): S1 `ee5a3a95`, [before/after](evidence/s8-findings/S1-batch/README.md) |
| [S8-49](s8/FINDINGS.md#s8-49) | P2 | The window can be closed during a write without a question | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md): S1 `ee5a3a95`, [before/after](evidence/s8-findings/S1-batch/README.md) |
| [S8-50](s8/FINDINGS.md#s8-50) | P2 | A damaged backup file is announced as saved | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md): S1 `78ff09a7`, [before/after](evidence/s8-findings/S1-batch/README.md) |
| [S8-03](s8/FINDINGS.md#s8-03) | P3 | No test holds the rule that attach drops an older permission | S3 | – | **closed** by S7's run: S3 `cfdcd7c6` |
| [S8-04](s8/FINDINGS.md#s8-04) | P3 | A hand-over of the receipts can lose or double one | S3, S4 | – | with D-1, not to be started |
| [S8-06](s8/FINDINGS.md#s8-06) | P3 | The long port-hand-over run is short | S7 | – | **closed**: said in [VALIDATION](VALIDATION.md) |
| [S8-07](s8/FINDINGS.md#s8-07) | P3 | The workflow for composites was never green | S7 | – | **closed**: the workflow was never green in its two runs and is removed; every suite runs on the merged tree instead |
| [S8-09](s8/FINDINGS.md#s8-09) | P3 | A second program can inherit the permission for longer than documented | S3 (K14: S7) | – | **closed** as a document: K14 and HOST_CONTRACT give the true times, S3 `317570d2` holds them; the firmware cannot tell the two programs apart |
| [S8-15](s8/FINDINGS.md#s8-15) | P3 | The approval of a write can be computed by anyone and used again | S2 | yes | **closed** by S7's run of Session 8's script: S2 `c61d7a0a`, [before/after](evidence/s8-findings/S2-batch/README.md) |
| [S8-16](s8/FINDINGS.md#s8-16) | P3 | Small CPS points | S2 | – | **closed** by S7's run: S2 `79c7fc04`; a damaged tag is read as the radio does, S3 `c9df9943` and S2 `25270b4d`; the note about the DTMF codes: [CODEPLUG_READ](s2/CODEPLUG_READ.md) |
| [S8-24](s8/FINDINGS.md#s8-24) | P3 | Small gateway points | S4 | yes | **closed** by S7's run of Session 8's script: S4 `bce828ad`, [before/after](evidence/s8-findings/S4-batch/README.md) |
| [S8-28](s8/FINDINGS.md#s8-28) | P3 | Exports lose the label "synthetic", and records above 50,000 | S6, S4 | yes | **closed** by S7's run: S6 `bf9f45e4`, `fa562330`, [before/after](evidence/s8-findings/S6-batch/README.md) |
| [S8-29](s8/FINDINGS.md#s8-29) | P3 | Bad map files, and two labels | S6 | yes | **closed** by S7's run: S6 `58e6a9a4`, `e6811b58`, [before/after](evidence/s8-findings/S6-batch/README.md) |
| [S8-38](s8/FINDINGS.md#s8-38) | P3 | Lock folder and lease, small points | S4 | yes | **closed** by S7's run of Session 8's script: S4 `a7584855`, [before/after](evidence/s8-findings/S4-batch/README.md); two services as owners of the folder: X-32 |
| [S8-51](s8/FINDINGS.md#s8-51) | P3 | The approval covers the image and not its manifest | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md): S1 `ee5a3a95`, [before/after](evidence/s8-findings/S1-batch/README.md) |
| [S8-52](s8/FINDINGS.md#s8-52) | P3 | Texts that say more than is known | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md): S1 `ee5a3a95`, [before/after](evidence/s8-findings/S1-batch/README.md) |
| [S8-53](s8/CORRECTIONS_REVIEW.md#s8-53) | P3 | A waiting message can hold the whole Telegram queue for long | S4 | – | **closed** by S7's run, in two steps: S4 `e194d236`, `260c4eee` |
| [S8-54](s8/CORRECTIONS_REVIEW.md#s8-54) | P3 | `fw_identify` and `hw_collect` no longer start from the Phase 9 kit | S7 | – | **closed** by S7's run: `c0a7dc5f` |
| [S8-55](s8/CORRECTIONS_REVIEW.md#s8-55) | P3 | If a tool is ended from outside, its client keeps the port and the lock is gone | S7 | – | **closed** by S7's run: S4 `40b2dd8e`, S7; 7 of 8 tools lost the lock before, none now |
| [S8-56](s8/CORRECTIONS_REVIEW.md#s8-56) | P3 | Two of the corrections are not held by their tests | S4, S7 | – | **closed**: S7 `c0a7dc5f`, S4 `e194d236` (its test fails without the mark) |
| [S8-57](s8/CORRECTIONS_REVIEW.md#s8-57) | P3 | The page still shows "the radio was not written" in English | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md): S1 `ee5a3a95`, [before/after](evidence/s8-findings/S1-batch/README.md) |
| [S8-58](s8/CORRECTIONS_REVIEW_2.md#s8-58) | P3 | After a damaged journal file a good check does not end the recovery state | S1 | yes | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md#third-look-a520601b): S1 `03061077` |
| [S8-59](s8/CORRECTIONS_REVIEW_2.md#s8-59) | P3 | Three of the corrections are not held by their tests | S1 | – | **closed** by [Session 8](s8/CORRECTIONS_REVIEW_2.md#third-look-a520601b): S1 `03061077` |
| [S8-60](s8/CORRECTIONS_REVIEW_2.md#s8-60) | P2 | On the first update of a working radio no way back may be offered | S1, S7 | – | **closed** by S7's run and by [Session 8](s8/CORRECTIONS_REVIEW_2.md#fourth-look-9b044443): S1 `9b044443`, [before/after](evidence/s8-findings/S1-batch/README.md#s8-60). The page was not opened in a browser |
| [S8-61](s8/CORRECTIONS_REVIEW_2.md#s8-61) | P3 | The saved program keeps its first name and warning after it was seen to work | S1 | – | **closed** by S7's run of Session 8's `updater_n6_saved`: S1 `a0da2b9c`, the offer ends once a version was seen to work. Session 8 has not looked yet |
| [S8-62](evidence/s8-findings/S8-62/README.md) | P2 | With the daily radio, a short key after a broken voice call does not end the gateway's permission; waiting texts go out | S4 | the first computer transmission on hardware | **closed** by S7's run and by [Session 8](s8/CANDIDATE_3_REVIEW_2.md): corrected `8559bd0d`, seen by S7 with a whole daily radio (before: 3 of 5 fail; now 5 of 5 pass) and with a dedicated one. Not tried on a whole radio: a key during a packet or an HD DATA burst. In candidate 3 and in candidate 2 |
| [S8-63](s8/CANDIDATE_3_REVIEW.md#s8-63) | P2 | A station that says no is still shown from the store on four routes | S4 | real people's positions | **closed** by S7's run and by [Session 8](s8/CANDIDATE_3_REVIEW_2.md): corrected `621b7e89`, seen by S7 with Session 8's scripts |
| [S8-64](s8/CANDIDATE_3_REVIEW.md#s8-64) | P2 | Live locations go on leaving for a while after sharing is switched off | S4 | live use of the feature | **closed** by S7's run and by [Session 8](s8/CANDIDATE_3_REVIEW_2.md): corrected `6983c428`, seen by S7 with Session 8's scripts |
| [S8-65](s8/CANDIDATE_3_REVIEW.md#s8-65) | P2 | With the display off, two answers to a change carry the coordinates | S7, S4 | – | **closed** by S7's run and by [Session 8](s8/CANDIDATE_3_REVIEW_2.md): corrected: Home Station `07225815`, gateway `7199c749`, seen by S7 with Session 8's scripts |
| [S8-66](s8/CANDIDATE_3_REVIEW.md#s8-66) | P2 | A backup with locations contains stations that said no | S4 | giving such a file away | **closed** by S7's run and by [Session 8](s8/CANDIDATE_3_REVIEW_2.md): corrected `6d320a75`, seen by S7 with Session 8's scripts. The copy names the stations that it leaves out |
| [S8-67](s8/CANDIDATE_3_REVIEW.md#s8-67) | P3 | Distance in the outbox, bytes until the checkpoint, old route without confirmation, `policy_since` with a clock that is behind | S4 | – | **closed** by S7's run and by [Session 8](s8/CANDIDATE_3_REVIEW_2.md): corrected `0239dca7`, seen by S7 with Session 8's scripts. The bytes of a sent position: `e9dc70af`, because `0239dca7` relied on Debian's SQLite, which overwrites what is emptied; others do not. With it, a policy file nested without end no longer stops the start: `cf7b6f2e`, `f93fc201` |
| [S8-68](s8/CANDIDATE_3_REVIEW.md#s8-68) | P3 | The research store refuses its own area after two cuts | S7 | use of the store | **closed** by S7's run and by [Session 8](s8/CANDIDATE_3_REVIEW_2.md): corrected `8c498231`: another sector carries the header before the only one is erased |
| [S8-69](s8/CANDIDATE_3_REVIEW.md#s8-69) | P3 | The repair for S7-7 erases foreign data | S7 | use of the store | **closed** by S7's run and by [Session 8](s8/CANDIDATE_3_REVIEW_2.md): corrected `8c498231`: every byte of a torn header has to be explained. What cannot be told apart is a part of exactly this header, in a blank area |
| [S8-70](s8/CANDIDATE_3_REVIEW.md#s8-70) | P3 | RF lab: order of two logs; repeated messages set the clock wrong | S6, by S7 | field conclusions | **closed** by S7's run and by [Session 8](s8/CANDIDATE_3_REVIEW_2.md): corrected `0a3c733e` |
| [S8-71](s8/CANDIDATE_3_REVIEW.md#s8-71) | P3 | Station Map: a passing read error is kept; an endless view | S6, by S7 | – | **closed** in its first point, the second in part ([Session 8](s8/CANDIDATE_3_REVIEW_2.md); the rest is S8-76): corrected `bd19be27` |
| [S8-72](s8/CANDIDATE_3_REVIEW.md#s8-72) | P3 | Corrections that no test holds | S2, S4, S7 | – | S2 `7b6ce3e5`, lab and map `0a3c733e`, `bd19be27`, `d360716b`; the gateway's part `4be47f81`. S7 ran Session 8's surviving changes again, each against the new tests with a green control: all are caught now, except "one slowed chat delays the others to the next pass" (S8-53), which Session 8 itself calls only a delay. **Closed** by [Session 8](s8/CANDIDATE_3_REVIEW_2.md) |
| [S8-73](s8/CANDIDATE_3_REVIEW.md#s8-73) | P3 | The report said that nothing failed at `7bc02edc` | S7 | – | **closed** by S7's run and by [Session 8](s8/CANDIDATE_3_REVIEW_2.md): corrected: `ef147bf6` and the report |
| [S8-74](evidence/s8-findings/S8-74/README.md) | P2 | The radio reports every complete voice message of a computer as broken off; with the daily image the gateway then loses its permission after each one; a message longer than about 10 s is never sent whole | S3; S7 for the missing test | **writing any image to a radio**; voice messages through the gateway | **open.** Ready on S3's branch, `27d6167d`, checked by S7, not merged: S3's tests pass, S7's script and Session 8's too, and 20 s go out whole. Whether the daily images get it too is the owner's decision: they would no longer be candidate 2's program |
| [S8-75](s8/CANDIDATE_3_REVIEW_2.md#s8-75) | P3 | With the `dedicated` image a short key at the end of a call, or between two parts, brings no result; the permission stays and waiting texts go out | S4 | – | **corrected after the candidate**, S4 `59b7824e`, seen by S7 with whole radios of both kinds together with S3's `27d6167d`: 30 orders of a short key around the end of a call and the pause between two parts; waiting texts go out only after a call that was reported whole. A key of 0.15 s in the last tenths of a call that still goes out whole is noticed by nobody, like Session 8's 0.3 s during a packet. Session 8 has not looked yet |
| [S8-76](s8/CANDIDATE_3_REVIEW_2.md#s8-76) | P3 | Five small remainders | S4 (1, 3, 5), S7 (2, 4) | – | **corrected after the candidate**; Session 8 has not looked yet. 1: S4 `1abac6f2`, seen by S7 with Session 8's script; what was stored before the switches is known by its row and not by its time, because the simpler way (skip points later than now) could remove old points when the clock is behind. 2: `916e0307` (S7 in S6's place): a map file may cost only as much work as its size explains. 3: S4 `ddcae609`. 4: `ad269e95`, four steps, one more than Session 8 named. 5: S4 `ca85d12f` |

1. S7 reproduces it on `08b38923`, unchanged, and writes down the output. "Not reproduced" goes back to Session 8; it is not a closure.
2. The owner fixes it on its own branch with its own test, which fails before the fix.
3. **Session 8's own test is kept beside it, unchanged**, on its branch and with its result before and after. An owner does not edit it. If it is wrong, both versions and the reason are recorded.
4. Where an owner disagrees, both texts stay in the table and the coordinator decides. S7 does not lower a severity.
5. A finding is closed by S7's run on the merged tree, or by Session 8. Never by its owner alone.
6. A high finding on transmission, receipts, the port or the updater stops candidate 3 until it is closed.

## Checks for each change

- [x] Only the owner's files (`tools/fp31/check_ownership.py`), one commit for one finding. **Exceptions:** S6's half of S8-22 was written by S7, as one commit; one line each in S1's, S2's and S3's workflow (line 11)
- [x] A test that fails before the change; S7 has seen it fail, or Session 8's script did. S8-06, 09 and the DTMF note of S8-16 are documents
- [x] Read by S7; nothing outside the finding
- [x] No check, limit or test weakened or skipped
- [x] Contracts: unchanged, or an additive revision that both sides agreed to
- [x] FP3's installed radio and gateway behave as before, except for the locations: storing them needs an opt-in now (S8-22, decided by the coordinator)

## Checks before the source is named

Lessons of candidate 2 are in **bold**: three tries were rejected.

- [x] `git diff 08b38923..NEW` read whole, and each changed product file belongs to a line above
- [x] **Every suite on the merged tree before the push**, also `tests/integration` and `tests/fp31_studio` beside a prepared firmware tree
- [x] Firmware files unchanged → the fixed-time hashes equal candidate 2's: full `51ced300…`, base `2d501647…`, dedicated `cdc92339…`, engineering `febbb468…`. Changed → **changed since S8-01**: full and base must stay equal, dedicated and engineering get new ones; stack gate, free memory and [RESOURCE_BUDGET](RESOURCE_BUDGET.md)
- [x] Two clean real builds of the four profiles, equal
- [x] `test_cps_writes_disabled` green and not edited
- [x] `mutate_receipts.py`: each rule noticed, if a role or receipt file changed
- [x] Contracts, ownership, links

## Checks before it is called a candidate

- [x] `ci`, `gateway-ci`, `sdr-modem`, updater, Studio and firmware workflows on exactly this source; one that did not start is named, with the last source it passed on
- [x] 30 minutes: `gateway,lease,apps,storage,sdr,firmware`, new and clean, with the expected hashes
- [x] Two hours, `gateway`, if a gateway or lease file changed; `apps` if maps or home changed; `sdr` if the receiver changed. Otherwise candidate 2's run is quoted as **candidate 2's**. Two hours need the coordinator's approval
- [x] **The numbers read in the artifact, not only the colour of the job**: heartbeats, sessions, sent by itself = 0, gaps = 0, nothing left unchecked
- [x] **Every job read, not only every workflow** (new; `composite` was red and hidden in seven runs)
- [x] Red runs classified and kept apart; a red run is never read again as a pass
- [x] The artifacts kept in [evidence](evidence/README.md) with GitHub's digests
- [x] Report, review package, coordination, status; what is not verified is said

Hardware, flashing, the Pi, a release and `main` are outside this list.
