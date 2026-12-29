<!-- SPDX-License-Identifier: MIT -->
# The two bench packages, HW-G2 and ST-02 by reading

Session 8, 2026-12-29, on `7d1973f3`. Outside `docs/` only `STATUS.md` differs from the candidate `83e6afc93886c21ca086c97ae0d1b973089e3027`.
Labels: SOURCE, BUILD, SIMULATION. **HARDWARE: none. This page authorises nothing.** Evidence: [`evidence/bench_packages/`](evidence/bench_packages/result.txt).

## Third look: the ZIPs to use, `3b270045`

2026-12-29. **S8-90 and S8-91 are closed, and so are the three small points.** SIMULATION, BUILD, SOURCE.

**The verdicts of the second look move to these two ZIPs, and hold for no others:**

```
a1a45cf823478d459388783a6aa83e119aaf4805020e6b7609f727a4be48e1f8  M17Link-FP31-HWG2-Cable-Check.zip
c0265e1a037c38fc9ce3d50d32d089dfd3269f0cbd6aa050955eb4539daeea6a  M17Link-FP31-ST02-Read.zip
```

| | Subject | Verdict |
|---|---|---|
| a | Demonstration and preflight, both ZIPs, everything unplugged | **GO** |
| b | The real HW-G2 run on radio A | **CONDITIONAL GO** |
| c | The real ST-02 run on radio A: `idle`, `hd_selftest`, `soft_reset` | **CONDITIONAL GO** |

The conditions are those of the second look, without the word about S8-90: the window and the guide now say it right. **The first installation stays NO-GO.**

Checked: digests; run 52621915644, 86 passed on Windows Server 2022 (its log); the whole difference read; all listed hashes; Python, pyserial, scripts and the four reviewed programs against their sources; 82 tests here; my probes again, among them the way of S8-91, which now stops. Not done: Windows by me, a CH340, a radio.

## Second look: the corrected ZIPs, `827d5d9c`

2026-12-29. **S8-86, S8-87, S8-88 and S8-89 are closed.** SIMULATION, BUILD, SOURCE.

| | Subject | Verdict |
|---|---|---|
| a | Demonstration and preflight, both ZIPs, everything unplugged | **GO** |
| b | The real HW-G2 run on radio A, ZIP `43d853fd…` | **CONDITIONAL GO** |
| c | The real ST-02 run on radio A, ZIP `7e6bb01a…` | **CONDITIONAL GO**, for `idle`, `hd_selftest`, `soft_reset` |

```
43d853fd87563eac1d114e79ea8176642562054f9b2430d9ed59e16d0e3c0f8f  M17Link-FP31-HWG2-Cable-Check.zip
7e6bb01aaad9e09cf747f2f9377193636abd63f0f918cd7cbf8dedfe318a6d9f  M17Link-FP31-ST02-Read.zip
```

The verdicts for `4da6a746…` and `875b5e56…` below are replaced: use the new ZIPs only. **The first installation stays NO-GO.**

**Conditions for b:** digest compared; demonstrations done; dummy load; TX inhibit on and seen; radio A alone; lamp filmed with sound; the owner's own written yes for this step on that day. The report goes to review before the next step.
**Conditions for c:** the same, and HW-G2's full PASS looked at by the review, then the fresh backup by the [guide](../bench-packages/st02/BACKUP_RADIO_A_HE.html) (a step with its own yes), then an own yes for ST-02. And the operator knows S8-90.

**S7's choice, NOT COMPLETE and not FAIL for a bad self-test: agreed.** FAIL keeps one meaning, memory that changed. A bad self-test blocks the next run and the installation all the same, until the review has looked.

### S8-90

**P3. "100 %" never stands on the radio's screen.**

- **Observed:** the percentage is drawn only while the self-test runs, and then it goes no further than 90 %. At the end it disappears and the four rows show their results (SOURCE, `5ea1b0df`, `m17hd_self.c`, `m17link_hd_ui.c`)
- **Impact:** the window asks how many runs came to "100 %", and the guide says the same. An honest answer could be 0: an hour for nothing
- **Correction:** "a run is finished when all four rows show a result again". **Blocks:** no, if the operator is told before

### S8-91

**P3. A flash that the owner reported can still end as PASS.**

- **Sequence (SIMULATION):** a run to its end → RUN started again instead of `AFTER_PC_RESTART.bat` → "did the lamp flash?" yes, kept as FLASH → `AFTER_PC_RESTART.bat`, answered "none" → PASS, and ST-02 takes it
- **Impact:** needs two answers that contradict each other. The note `.why.txt` stays beside the report, and the review sees the folder
- **Correction:** `after_restart` and `check_cable_report` refuse a report with a FLASH note beside it. **Blocks:** no, because the review looks at the whole folder before the next step

Small: `C:COM4` is still taken as a path; times typed with a decimal comma count as "not good" and stop everything until review, so type points; no test sees that the stop after a bad self-test is gone. All three for the next build, if there is one.

**Checked:** both digests; run 52619810514, 80 passed on Windows Server 2022 (its log); all listed hashes; Python, pyserial, scripts and the four reviewed programs against their sources; 76 tests here; my first probes again; 22 deliberately wrong versions, 21 seen. The guide's backup commands ran here on the kit's own simulated radio A: the old folder is refused and stays unchanged, both reads and BACKUP PASS, and the ST-02 package accepts the new one and refuses the old one. **Not done:** Windows by me, a CH340, a radio.

---

# The first look, `7d1973f3`

## Verdicts

| | Subject | Verdict |
|---|---|---|
| a | Demonstration and preflight, both ZIPs, **everything unplugged** | **GO** |
| b | The real HW-G2 run on radio A, ZIP `4da6a746…` | **CONDITIONAL GO**, conditions below |
| c | The real ST-02 run on radio A, ZIP `875b5e56…` | **NO-GO for this ZIP** until S8-88 is corrected. After that CONDITIONAL GO |

No other verdict moves. The first installation stays NO-GO.

**Conditions for b:** the ZIP's digest compared; the demonstrations done first; dummy load on; TX inhibit on and seen; radio A alone, radio B not in the room; the lamp filmed with sound; the owner's own written yes for this step on that day. A PASS holds for this cable, PC, USB socket and radio with the inhibit on. Not for the gateway.

**Conditions for c, with a corrected ZIP that was looked at:** the same, and a full PASS of HW-G2, then fresh backups, then an own written yes.

The digests:

```
4da6a746cf12e12ee5c13a30731c815073b2c4a1e2c15ba7df7a3922caeb590c  M17Link-FP31-HWG2-Cable-Check.zip
875b5e56ad5463eae87ace4da709add3fa6b3392cb55c6dc48fc058afa864b78  M17Link-FP31-ST02-Read.zip
```

## Session 7's five questions

**1. Can demonstration or preflight reach a port? Can a real run start without the sentence?**
The demonstrations cannot: no serial library is loaded, and none can be found. The preflight can in one way, S8-86: a port's name typed where a file is asked for. With everything unplugged there is nothing to reach. A real run does not start without the whole sentence with today's date: a wrong day, a changed file and another system were all refused.

**2. The filter in front of the port.**
Right. A memory write, crash, probe, hold, ping, storage and second-receiver command were tried: none was sent. Everything the tool sends passes the one function that is filtered. `GET_VIEW` blocked is right too: `frames()` becomes "none", and only the M17 parts use it.

**3. HW-G2 ends at the first unwanted sign.**
I agree with it. For saying FAIL nothing is lost. One thing is lost for judging it: whether the line is low **only while the cable has no power**. That may well be the first result with a normal adapter. The later steps would have told. So a FAIL at "cable without power" says nothing about the openings, and a second run is needed after the review. The package refuses that second run, rightly, and nobody wrote down how it is allowed again. Write it down: the review says so in writing, and names the report that it cleared. No switch for the owner to go round it.

**4. The files that ST-02 demands.**
No false refusal found for a backup of radio A made by the FP3 kit: folders, names, sizes, and the rule for the calibration page are the kit's own (SOURCE; no real backup was read). But two things are accepted that should not be, and the way to a fresh backup is not described: S8-89.

**5. `common.cables()`.**
The right place to look, and every failure ends in "no cable", which stops. Tried by S7 on made-up keys on Windows. A cable with another maker's chip is refused; that is fine, the plan names the CH340.

## Findings

### S8-88

**P3, blocks c. `hd_selftest` can PASS although nobody ran the self-test.**

- **Observed:** in the demonstration nobody touches the made-up radio, and the part says PASS. The program asks for confirmation only in parts that need a signal. It has been so in `st02_read.py`, and **I missed it when I called that program fit**
- **Impact:** by the owner's condition 8 this PASS now opens the way to the installation. Ten quiet minutes would count as a self-test
- **Correction:** the package asks, after the run: how many times did the self-test run to its end, and what did the radio show? The answers go into the report. Fewer than ten, or anything but a good result, is NOT COMPLETE. The reviewed program can stay as it is
- **Test:** ten minutes with no self-test must not end in ALL PASS

### S8-86

**P3. The ST-02 preflight can open a port, if a port's name is typed as a file.**

- **Observed:** `COM7` typed at question 1, 2 or 3 is handed to the system as a path. Question 2 opens it for reading (SOURCE, SIMULATION). On Windows such a name is the port itself. **Not tried on Windows**
- **Impact:** with everything unplugged, none. In the real run the questions come before the radio is connected. But the page says "opens no port", and the other package has just taught the owner to type `COM4`
- **Correction:** refuse a name like `COM4`, also with a folder or an ending, and anything that begins with `\\.\`, before the system sees it. **Blocks:** no; do it together with S8-88

### S8-87

**P3. HW-G2: a wrong last sentence, and an interrupted run.**

- **Observed, 1:** a flash in the last step, "PC asleep", gives FAIL, and then the window says "the last step is: restart the PC". `AFTER_PC_RESTART.bat` refuses afterwards, so no wrong PASS can come of it
- **Observed, 2:** Ctrl+C at the question after a flash leaves NOT FINISHED, and the next run starts as if nothing had been. The flash is then in no report
- **Correction:** after FAIL say "the work stops", nothing else. Before a new run, name an unfinished report and ask why it was stopped; keep the answer. Until then: **send every report, unfinished ones too.** **Blocks:** no

### S8-89

**P3. ST-02's proof is weaker than it looks in two places, and one instruction is missing.**

- **An old PASS beside a newer FAIL is accepted.** Only the dropped report is read. Look at the other `line-A-*.json` files in its folder and stop if a newer one is not a PASS
- **One read, copied, passes as two.** Only "the same file" is noticed. The FP3 kit writes a `read.json` with start and end in each read, and its own rule is that read2 starts after read1 ended. Use the same rule, and "started after the cable's check"
- **How radio A's fresh backup is made is written nowhere.** The kit refuses to write into a folder that has a `read1`, and A's usual folder should have one from before FP3. It needs a new folder (`--root`) with the kit's RadioFoundry copy in it, as the guide for radio B shows. Without that the owner is stuck at step 4, or is tempted to move the old backup, which must not happen
- **Blocks:** no; the last point has to be written before step 4

Radio B may carry the same FP3 program. ST-02 with the bare file would then run on B as "A": the package cannot tell, and the README says so. Therefore B is not in the room, and the serial number in the report is compared by the review.

## What was checked

- Both ZIPs downloaded, digests as reported; run 52617404787 green, 45 passed on Windows Server 2022 (its log)
- 81 and 84 listed hashes right. Python and pyserial equal the pinned originals, which I downloaded myself from python.org and PyPI. The scripts equal the source; the four reviewed programs have their reviewed digests
- 41 tests passed here, 4 are for Windows only
- 16 deliberately wrong versions, with the hash list made to fit: 14 were seen by the tests. Not seen: "one file given twice" (no test), and radio B's calibration page without the first of its two checks (the second still refuses it)
- The block on sending works with the real pyserial, on a pseudo terminal
- Both guides read; the pages lie right in a browser
- **Not done:** anything on Windows by me, a CH340, a radio
