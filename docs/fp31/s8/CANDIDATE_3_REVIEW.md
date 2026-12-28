<!-- SPDX-License-Identifier: MIT -->
# Review of candidate 3

Session 8, 2026-12-27. **Reviewed: `66282144106323de48a1e575117f48908619d67c`**, the corrections since `08b389239e9d8e097c8372f0bfbeaf17540edb17`, and the test changes `8ca22736` and `66282144`.
Labels: HOST, SIMULATION, SYNTHETIC, BUILD, SOURCE. **HARDWARE: none.** No radio, port, Pi, Telegram or transmission was used, and no product code was changed.
Earlier parts: [CORRECTIONS_REVIEW](CORRECTIONS_REVIEW.md), [part 2](CORRECTIONS_REVIEW_2.md) (the updater). Evidence: [`evidence/candidate3/`](evidence/README.md).

**The corrected source `bc210b37` is in [part 2](CANDIDATE_3_REVIEW_2.md).** This page stays as it was for `66282144`, except for one marked correction.

## Result

**Candidate 3 is better than candidate 2 in every corrected area, and it is what it says it is. The nine verdicts do not change.** No P0 and no P1 is open. Three corrections are not complete:

| | What is missing | New finding |
|---|---|---|
| **S8-01** | complete for `dedicated` and `engineering`. **With the daily image, the program that is on both radios, the computer still transmits again after the operator broke into its call** | [S8-62](#s8-62), P2 |
| **S8-22** | the four switches work; a station's own "no" and an ongoing round of sending are not respected everywhere | [S8-63 to 67](#s8-63) |
| **S7-7** | the research store can still refuse its own area, and can now erase data that is not its own. Linked into no image and no program | [S8-68, 69](#s8-68) |

New: **5 of P2, 7 of P3.** None is in the way of the inspection, the backup or ST-02 on radio B.

## The candidate and its proofs

| Statement | Checked by me | |
|---|---|---|
| Commits after `66282144` hold documents and evidence only | `git diff` | **true**; two lines of `STATUS.md` are among them |
| All ten workflows green on exactly this source | read through GitHub's API | ~~true~~ **wrong, my error**: the job `composite` failed and was hidden, see [part 2](CANDIDATE_3_REVIEW_2.md#a-correction-of-my-own) |
| The validation runs ran on this source | both temporary commits have `66282144` as parent and differ in `.fp31-validation.json` only | **true** |
| Image hashes | four profiles built here again; CI's eight builds read in the artifacts | **equal** |
| Firmware changed only for S8-01 | six files, +36 −5 | **true** |
| 30 minutes and two hours passed | the verdict file of each artifact read; the runs not repeated | **true** |
| `7bc02edc`: "nothing failed" | its `ci` run failed | **wrong**, [S8-73](#s8-73) |
| No D-1, no codeplug writer | source and experiment: `write_to_radio` always refuses; only the simulator has a writer | **true** |

## Closed or not

Old = `08b38923`, new = `66282144`. Every script was run on both unless it says otherwise.

| ID | Session 8 says | What was run |
|---|---|---|
| **S8-01** | **closed for `dedicated` and `engineering`, not for `m17link-fp3-full`** | whole radio with a real gateway process, key held 0 to 45 s beyond the end, recorded voice and HD LIVE. Six wrong changes in the firmware, each caught. A packet and an HD DATA burst are not covered, as the documents say |
| **S8-03** | **closed** | the rule taken out of the firmware: `test_an_attach_drops_an_older_permission_also_with_gateway_chosen_by_hand` fails |
| **S8-07** | **closed** | the workflow is gone; nothing else was lost with it |
| **S8-10** | **closed** for reading and comparing. The digest stays open, as S7 says | with the real firmware's own records |
| **S8-11, 14, 15, 16** | **closed** | the old scripts refuse or keep now what they lost before |
| **S8-20, 23** | stay closed | run again |
| **S8-21** | **closed** for the queue. The live location is [S8-64](#s8-64) | consent taken back while waiting: nothing leaves |
| **S8-22** | **not closed** | below |
| **S8-24** | **closed** | the log of hook errors by reading only |
| **S8-25** | **closed** | 300 combinations of loss and bursts, 95 % interval: lowest coverage 92.1 % (before 70 to 87 %) |
| **S8-26** | **closed**, remainder [S8-70](#s8-70) | a call heard by two receivers counts once |
| **S8-27** | **closed**, remainder [S8-70](#s8-70) | one or two late messages no longer set a clock |
| **S8-28, 29** | **closed**, remainder [S8-71](#s8-71) | |
| **S8-32, 33, 34, 35** | **closed** | S8-34: 21 double openings before, 0 of about 15,000 now. S8-33 in the gateway only: the updater's flasher still raises the lines, so HW-G2 stays |
| **S8-36** | **closed** | the lease follows the cable about half a second after the replug; asked at once it still refuses, which is the safe side and is documented |
| **S8-38** | **closed** | see the note below |
| **S8-53, 54, 55, 56, 61** | **closed** | |

Not touched by this candidate and open as before: S8-02, 04 (D-1), S8-05, S8-10 (digest), S8-12, S8-13, S8-37.

**A correction of my own, S8-38.** My first test for a power cut deleted the whole WAL file. It could never have seen this repair, and Session 7 was right to say so. The new one keeps exactly what was synced (`port/disk.c`).
Old: after the cut the gateway resumes over the updater and writes 50 bytes. New: the state is "returned" and 0 bytes are written.

## Session 7's changes to tests

- **S7-8**, the search for coordinates no longer starts inside a time stamp: only digits directly after eight digits or after a clock time are excluded, and a test holds eight forms that must still be found. **Not weaker.**
- **S7-9**, the call that did not start: one manual repeat is allowed, only after the named refusal and only when nothing was transmitted; then the same assertions apply. **Not weaker**, and the new test in one process holds that nothing goes out later by itself. That this is what happened in CI stays unproven, as S7 writes.
- `ff78f93d` adds one path to the filters of each workflow and removes nothing.

## New findings

"Checked": *S8 twice* = found by an area reviewer of this session and run again by the lead; *S8* = found and run by the lead. The first line of each names severity, place and session.

### S8-62

**P2. With the daily image the computer transmits again after the operator broke into its call.** `gateway/vgw/m17link_vgw/radio/dm32/__init__.py`, `_judge_unclean`, `_ended_unclean`; S4 (S3 and S7 for the documents).

- **Sequence:** `m17link-fp3-full`, permission given, a recorded M17 voice message goes out, two texts wait. The operator presses PTT during the call and lets go up to 0.5 s after its end.
- **Expected:** the permission is over and the texts are held, as PTT_TIMING says without restriction in "After the call has ended".
- **Observed:** gateway and radio stay armed and **both waiting texts are transmitted**. Every run, at least six. The gateway of candidate 2 does the same. With 1 s or more the link is lost and the permission does end; HD LIVE is right too.
- **Why:** the stream's result is lost, so the gateway asks the radio for its next status. The radio's half of S8-01 exists only with `CONFIG_M17LINK_ROLE_AUTO`; this image has none and still says "armed".
- **Evidence:** `break_in/joint_probe.py`, `result_fp3_full`. SIMULATION, whole radio and real gateway process.
- **Impact:** a transmission that the operator meant to stop, on the image that is installed today and stays the daily one. CANDIDATE_3 names the two profiles of the radio's half, but not this consequence, and counts S8-01 as closed.
- **Correction:** an unclean end without a result ends the permission by itself, at least on a radio that does not declare that it does so. Until then say the limit in PTT_TIMING and CANDIDATE_3.
- **Regression test:** the joint test of S8-01 with the `fp3-full` radio, key held 0, 0.2 and 0.5 s beyond the end.
- **Blocks:** the first transmission from a computer on hardware with this image. **Checked:** S8.

### S8-63

**P2. A station that says "do not store or share my location" is still shown from the store on four routes.** Rule 8. `rc23.py:294` and `:278`, `core/hddata.py:365`, `telegram/live.py:153` in `gateway/vgw/m17link_vgw/`; S4, S6's part with S7.

- **Sequence:** storing on, positions arrive, then `allow_location = false` for the station. **Expected:** what was stored of it is not shown.
- **Observed:** `/stations/{id}/telemetry/reports` gives the coordinates and the raw report, `/hddata` and `/telegram` the coordinates, `/telemetry/alerts` the distance. `/positions`, `/tracks` and the history are right. For `/hddata` one could argue that the newest position is live; it is answered from the store all the same.
- **Evidence:** `location/s14_rule8.py`; candidate 2 too, on more routes. **Impact:** a person's own refusal is not honoured inside the station's pages. Nothing goes outside this way.
- **Correction:** one question, `shows_stored(id)`, in these four, and an empty `raw`. **Test:** the joint route test once more with a station that says no.
- **Blocks:** no radio step; before real people's positions are stored. **Checked:** S8 twice.

### S8-64

**P2. Live locations continue to leave for a while after sharing is switched off.** `telegram/live.py:81`; S4.

- **Sequence:** 25 pairs of station and chat, a slow Telegram, the switch goes off during a round. **Expected:** nothing new after it. **Observed:** 23 more positions were sent, one every 0.3 s; the same when a station says no. The round asks only at its start.
- **Evidence:** `location/s6_race.py`, mock Telegram; candidate 2 too. **Impact:** positions leave after consent was taken back. The number depends on how many pairs there are and how slow the network is: with one or two pairs it is at most one or two.
- **Correction:** ask for the switch, the station and the chat before each sending. **Test:** this sequence. **Blocks:** no radio step; before live use of this feature. **Checked:** S8 twice.

### S8-65

**P2. With the display off, two answers to a change still carry the coordinates.** Rule 6. `home_station/m17link_home/station.py:555` (S7), `gateway/m17link_gateway/web/server.py:319` (S4).

- **Sequence:** the display is off, which is the Home Station's default; somebody edits a station's name or a contact. **Observed:** the answer is the whole database row, latitude and longitude included. Every GET that was tried is clean.
- **Evidence:** `location/s7_home.py`, `s12_p10http.py`. **Impact:** only a user who may edit sees it, and only in the answer, not on the page.
- **Correction:** return the same form as the GET. **Test:** writing routes in the joint test too. **Blocks:** no. **Checked:** S8 twice.

### S8-66

**P2. A backup with locations contains the stations that said no.** Rule 8. `gateway/vgw/m17link_vgw/locbackup.py:47`; S4.

- **Sequence:** export on, one station says no, an admin asks for a backup with positions. **Observed:** its points and reports are in the file. A GPX of the same station is refused with 409.
- **Evidence:** `location/s3_backup.py`, `s14_rule8.py`. **Impact:** the file leaves the computer with what was refused.
- **Correction:** leave these stations out unless the backup is the computer's own whole one, and say so in it. **Blocks:** no; before such a file is given to anybody. **Checked:** S8 twice.

### S8-67

**P3. Four small location points.** S4.

1. The answer to `/stations` in Telegram contains a distance ("50.8 km"). With storing off it stays in `tg_outbox` after it was sent, for up to seven days, and is in a backup that says `contains_coordinates: false`. Rule 9. `s1_disk.py 0 1`, `s3_backup.py`.
2. The bytes of a sent position stay in the database's files until the next checkpoint. Gone after a clean stop. `s11_residue.py`.
3. The older `POST /api/v1/settings {"location_sharing": true}` switches sharing on without the confirmation that rule 1 asks for. Admin only; no page uses it. `s5_damage.py`.
4. If the clock is behind at the first start after the upgrade, `policy_since` is too early, and **old points that must never be removed are removed by age later**. 3 of 3 in the script. A Raspberry Pi has no clock of its own. **Correction:** not before the newest stored point. `s13_misc.py`. New in this candidate.

**Blocks:** no. **Checked:** S8 twice.

### S8-68

**P3. The research store still refuses its own area after two power cuts.** `research/storage/lib/m17s.c:1575,1687`; S7 for the correction, S3 for the store. S7-7 is not closed.

- **Sequence:** the first write of a new area is cut, and then the erase that repairs it is cut. **Expected:** ours, repaired. **Observed:** "foreign data in the area" until a format.
- **Evidence:** `lab_storage/two.c`. The project's own campaign fails with 6 of 2,000 seeds: 575, 993, 1426, 1516, 1726, 1798. The green runs used seeds 18 and 23. Seed 575 run again by me: 22,829 failures.
- **Impact:** none today, it is in no image and no program. Nothing stored is lost. **Correction:** decide what a half-erased first sector may look like. **Test:** these six seeds. **Blocks:** any use of the store. **Checked:** S8 twice.

### S8-69

**P3. The repair for S7-7 erases data that is not the store's.** `m17s.c:1592`; S7.

- **Sequence:** a sector begins with eight blank bytes and then has text, or text at bytes 20 to 23, or a header of a newer format with one flipped bit. **Expected:** foreign, untouched. **Observed:** mounted as ours and **erased**. Candidate 2 left all of them alone.
- **Why:** of the torn header only bytes 0 to 7 and 16 to 19 are compared. KNOWN_ISSUES K18 says "one wrong bit or one other byte is foreign as before"; that is not so.
- **Evidence:** `lab_storage/mine.c`, 8 of the 12 contents tried are erased. **Impact:** none today. In a radio's data flash this would be the wrong direction: refusing is safe, erasing is not.
- **Correction:** every byte of the header has to be explained, or do not erase without a person. **Blocks:** any use of the store. **Checked:** S8 twice.

### S8-70

**P3. RF lab: two wrong results that remain.** S6.

1. Two logs of one receiver, and the one **without** frame counts comes first: the one with counts is ignored and the result is "none" instead of 0.6. The order of the files decides. `telemetry/labstats.py:139`, `lab_new.py`. New in this candidate.
2. A message that was tried three times under one number and heard the first time: the clock is set 19.7 s wrong, and the uncertainty says 1.0 s. `telemetry/reconcile.py:120`, `clk.py`. Candidate 2 too.

**Blocks:** no; repair before conclusions from the field. **Checked:** S8 twice.

### S8-71

**P3. Station Map: two points about map files.** S6. `station_map/m17link_station_map/mbtiles.py`

1. A file that could not be opened for a moment stays "cannot read" after it can be; the answer is kept until the file changes. `:341`, `mbt_cache.py`. New in this candidate.
2. A prepared file with an endless view stops the registry: no answer in 20 s. `:152`, `maps_hang.py`. Candidate 2 too. Only a file that a person puts there.

**Blocks:** no. **Checked:** S8 twice.

### S8-72

**P3. Corrections that no test holds.** Each was taken out alone, with a green control, and the named suites stayed green. The product is right in all of them.

| Area | Can be removed unnoticed | Session |
|---|---|---|
| **Locations** | the event socket's filter, live **and** replay; the switch of the lab's store; the live message's place in a backup; the raw report with the display off; the alert's distance and latitude on disk; parts of an HD position on disk | S4, S7 |
| Codeplug | an approval bound to the whole content and not only the codeplug; a left-out settings area makes a backup incomplete | S2 |
| Lab, map | effective number of bursts (Kish); one transmission in two logs of a receiver; label of a mixed track; origin claimed by an imported file; size limit of a tile | S6 |
| Research store | a second torn sector is accepted | S7 |
| Gateway | the lease does not follow while the old lock is held; nothing is written on a status older than the unclean end | S4 |

Four more survived and are nearly without effect. Of 25, 27, 24 and 6 wrong changes, 16, 17, 21 and 6 were caught. The event socket and the lab's store come first. `mutations/`. **Blocks:** no. **Checked:** S8 twice, the storage group by its reviewer only.

### S8-73

**P3. The report says that nothing failed at `7bc02edc`; its `ci` failed.** `CANDIDATE_3.md`, "Freezes that were rejected"; S7.

- **Observed:** run [52150792576](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52150792576), job `linux`: `tests/sdk/test_messenger.py::test_receipt_rides_back_on_the_peers_voice`, 1 failed, 1,078 passed. It is not in COORDINATION's list of failures either.
- **Cause, by reading:** the receipt came before the status poll, so "delivered" followed "sending" without "sent". `messenger.py:498` allows that on purpose; the test does not. **The product is right.** Not reproduced here: 0 of 45 runs, 20 of them under load.
- **Impact:** none on the candidate, whose own `ci` is green. The same test is in it and can fail again.
- **Correction:** name the run; let the test accept the order that the product allows. **Blocks:** no. **Checked:** S8.

## Locations: what holds

Runs of this session's area reviewer.
Storing off and sharing off: no trace in any file, running or stopped, over every way in; the same search finds it with storing on. Display and export off: 346 answers each, errors, files and headers included, and the event socket: clean.
The upgrade from candidate 2 lost no position, report, lab or HD record in 16 combinations, and candidate 2 opens the database again. Fifteen damaged policy files, a full disk and a restore switched nothing on.

## Nine verdicts

| # | Subject | Verdict | Since candidate 2 |
|---|---|---|---|
| 1 | Further development on a computer | **GO** | same |
| 2 | Demonstration on Windows | **CONDITIONAL GO** | same; the codeplug simulation no longer calls a loss "done" (S8-11). The windows were not looked at by hand |
| 3 | Read-only inspection of the radios | **CONDITIONAL GO** | the tools respect the lock now; same rules: gateway stopped, dummy load, TX inhibit, the kit's tools and not the updater |
| 4 | ST-02 | **CONDITIONAL GO for radio B, NO-GO for radio A** | same |
| 5 | First controlled install | **NO-GO** | the software reasons are gone. What is left needs the owner: ST-02, HW-G2, fresh backups, the way back rehearsed |
| 6 | Gateway on the Raspberry Pi | **NO-GO** | S8-20 and 30 are closed; left: S8-37 (one real installation), HW-G2, and S8-62 before it may transmit |
| 7 | Production CPS writing | **NO-GO** | same: S8-10 (digest), 12, 13. It is switched off, checked again |
| 8 | RF experiments in the field | **NO-GO** | the statistics are sound now apart from S8-70; nothing has transmitted with this firmware |
| 9 | D-1 | **CONDITIONAL GO as a design, NO-GO for a build** | not part of this candidate |

**Before the first transmission from a computer on hardware:** S8-62 repaired, or that step only with `dedicated` or `engineering`, or a written rule for it: no text waits while a recorded voice message is sent, and the permission is ended by hand after every break-in.

## What was run

On `66282144`, Python 3.11, one suite after another. HOST and SIMULATION.

| Suite | Result |
|---|---|
| `tests/fp31` · `fp31_firmware` · `fp31_timing` | 101 · 229 and 1 skipped · 20 passed |
| `tests/fp31_studio` | 202 passed, 3 skipped, 1 failed: a graphics library is missing on this computer; the same on candidate 2 |
| `tests/fp31_updater` · `fp31_integration` | 329 and 1 skipped · 107 passed |
| `tests/fp3`, whole `dedicated` radio | 244 passed, 3 skipped |
| `tests/station_map` · `home_station` · `system` · `gateway` | 196 · 175 · 50 · 105 passed |
| `tests/tools` | 175 passed |
| `tests/sdk` · `hddata` · `sdr` | 557 and 1 skipped · 315 and 2 skipped · 182 and 1 skipped passed |
| `gateway/tests` without endurance | 1,454 passed, 1 skipped, 1 failed: `test_install_switch_and_roll_back`. **My environment, not the product:** the test starts a program that needs the SDK installed, as CI has it. With the SDK installed all 4 tests of that file pass |

**Not checked:** hardware of any kind; real Telegram; browser pages and what a browser keeps; the updater's page and window; S8-37; the endurance runs were read and not repeated; `tests/integration` and `tests/system_integration` were not run here, CI is green on them.
