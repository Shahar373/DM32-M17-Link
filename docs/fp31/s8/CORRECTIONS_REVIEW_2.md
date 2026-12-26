<!-- SPDX-License-Identifier: MIT -->
# Review of the corrections, second part: the updater

Session 8, 2026-12-26. **Reviewed: the updater at `9b35bd87fccf8dc517574dddfb89809d5e018e0d`**, S1's corrections since `545f104f`, **and S8-46 and S1-15 at `c2225e1ab3e0a5e589a8bb74924cc525c1fdd6df`** on S1's branch, not yet in the integration branch. SIMULATION and HOST; HARDWARE: none.
**Not reviewed yet:** everything else that changed there: S8-01, 14, 16, 22, 25 to 29, 33, 35 and 53 to 56. Session 7's "closed" for those is Session 7's. First part: [CORRECTIONS_REVIEW](CORRECTIONS_REVIEW.md).

## Result

| ID | Severity | Session 8 says | Evidence |
|---|---|---|---|
| **S8-41** | P1 | **CLOSED** in software. That makes all five P1 | `p7`, `updater_n3_kill_wait` |
| **S8-42** clock | P2 | **CLOSED** | `p2` |
| **S8-43** damaged journal | P2 | **CLOSED**, remainder S8-58 | `p3`, `updater_n2_lost_check` |
| **S8-44** second computer | P2 | **OPEN**: the warning says something that is not so, see below | `updater_n1b`, `updater_n1c` |
| **S8-45** full disk | P2 | **CLOSED** | `p4` |
| **S8-47** bad package | P2 | **CLOSED** | `p6`, `p17`; 349 broken manifests of my own: 245 refused, 104 harmless, none stops the status |
| **S8-48** packages of FP3.1 | P2 | **CLOSED** for the package. The capability bits agree with the firmware's source by reading. **No firmware was built through it** | `p9` |
| **S8-49** window | P2 | **CLOSED**. Ending the program from outside is not covered | `p12` |
| **S8-50** backup | P2 | **CLOSED** | `p5` |
| **S8-51, 52, 57** | P3 | **CLOSED** | `p10`, `p13` |
| **S8-37** `oldsdr` Pi | P2 | **not closed**: read, and its test replaces every system command. It needs one real installation | – |
| **S8-46** tests | P2 | **CLOSED** at `c2225e1a`: my eleven mutations one at a time, each caught by a test about it | `updater_eleven` |
| **S1-15** | P3 | **CLOSED** at `c2225e1a` | `p11` |

**The verdicts do not change.** The first install stays NO-GO: ST-02 and the measurement HW-G2. (S8-44 and S8-60 stood here too; both are closed since, see the [third](#third-look-a520601b) and [fourth look](#fourth-look-9b044443).)

**What S8-41 now allows:** the software reason against opening a port through the updater is gone. The port still opens with DTR and RTS raised, with the radio off by the operator's word. **What these lines do on this cable is not
measured**, so HW-G2 on a dummy load comes first. This page authorises no test.

## S8-41

Every kind that talks to the boot ROM asks first. Nothing was opened and no byte left before the answer; "not off", silence, a cancel, an answer for another job and an answer that is not a plain yes all end without an open port.
`check` does not ask, rightly: it needs the radio on.

## S8-44, still open

**P2. The updater says that an unknown program was not kept as the way back, and keeps it as the way back.** `updater/m17link_updater/engine.py:398`, `texts_he.py` `UNKNOWN_PROGRAM`, session S1.

- **Sequence:** a write from the PC is interrupted → the Pi, which has never updated this radio, updates it. This is the case that the finding was about.
- **Expected:** the half-written program is not offered as the way back, or the text says that it is.
- **Observed:** the text says "לא נקבעה כדרך חזרה". `previous_app` is the half-written program. "Back to what was before" then writes it to the radio, and the job ends DONE if the operator says that it started.
- **Worse, when the second write is interrupted too:** the button "שחזור לגרסה האחרונה שעבדה" writes the half-written program. Nothing says that this one ever worked: `library.recovery_image` falls back to `previous_app`.
- **Why:** `not (record.get("previous_app") and (unknown or …))` protects a way back that exists. On a computer that has none, the unknown program becomes it.
- **Why it was missed:** the test has a way back from an earlier update, and so passes. Session 7's note on `p8` says the same as the text; it does not hold for that script's case.
- **Correction:** without an earlier way back, set none; keep the file, and offer it only by its own name. "Last version that worked" only for one that was seen to work. **Test:** both cases above.
- **Blocks:** first install: by the rule of one updating computer, no. Both sentences have to be true before the updater is used for writing. Still so at `c2225e1a`.

## New points

### S8-58

**P3. After a damaged journal file a good check does not end the recovery state.** `journal.py` `_lost`, session S1.

- Damaged file → recovery written and verified, the question "did it start" not answered → `check` ends DONE → the screen still says that nobody knows whether the radio is written in full, and asks for a recovery. A second
  recovery ends it. Safe, but one write more than needed. **Correction:** a DONE check takes over what its recovery answers for. **Blocks:** no.

### S8-59

**P3. Three of the corrections are not held by their tests.** Session S1.

- D: the lease is not confirmed again after the wait for "off", which may last ten minutes. H: the saved backup is not read back after it is written. O: a write on radio A answers for a damaged file for radio B. Each one put in,
  and the tests still pass. The code is right today. Still so with the new tests of `c2225e1a`. **Blocks:** no.

### S1-15

Agreed, P3. My script `p11` showed it and my report did not name it; that was my omission. Closed at `c2225e1a`: the version that never started is no longer credited.

## Third look: `a520601b`

2026-12-26, S1's change `03061077` at `a520601b0cf96e1e6545fe1bfddadbf208c6b129`, only its updater part. SIMULATION. This section replaces what is said above about these three.

| ID | Session 8 says | Evidence |
|---|---|---|
| **S8-44** | **CLOSED**. An unknown program is never the way back, and "the last version that worked" is only one that was seen to work | `updater_n1b`, `updater_n1c` |
| **S8-58** | **CLOSED** | `updater_n2_lost_check` |
| **S8-59** | **CLOSED**: D, H and O are now caught | `updater_mut_way` |

`tests/fp31_updater` and `tests/fp31`: 425 passed, 1 skipped. Mutations of this change: 7 and a control, all 7 caught. CI had not finished and is not counted.

### S8-60

**P2. On the first update of a working radio the updater can be left with no way back that the screen offers.** `engine.py` `_back_up_current`, `texts_he.py`, `gateway/deployment/updater/README_HE.md`, session S1. New with this correction.

- **Sequence:** a radio works; the package of its program was never added to this computer → first update → the new version does not start.
- **Expected:** the screen offers the program that worked an hour ago, or the operator was told before the write to add its package.
- **Observed:** "last that worked": none. "Before": none. The only package in the list is the one that did not start. The old program **is** on the disk, read back and whole, and nothing offers it.
- **Why:** a program that is unknown because its package is missing looks the same as one that another computer left half written.
- **Instructions:** I found no document that says to add the running version first. `import-fp3` is named only in the program.
- **Impact:** the radio stays out of use until someone brings the old package. Nothing is lost, and the cable way in stays.
- **Correction:** say it **before** the write and let the operator stop, or offer the saved program by its own name with the warning; and a step in the instructions: add and approve the running version first.
- **Regression test:** `evidence/corrections/updater_n5_first_update.py.txt`. **Blocks:** **first install with this updater: yes**, at least the step in the instructions.

## Fourth look: `9b044443`

2026-12-26, S1's correction of S8-60 at `9b04444399504b2e2711529553622ddeff8758f6`, only its updater part. SIMULATION.

**S8-60: CLOSED.**

- **Before the write** both screens say to add and approve the running version first, and the instructions have the step with its commands. With the step done, a new version that does not start leaves "before" as the way
  back, and it works.
- **Without the step** the saved program is offered by its own name, with a warning, and never as "the last that worked". A damaged file is refused and nothing is written. A recovery with it that was interrupted can be repeated.
- `tests/fp31_updater` and `tests/fp31`: 428 passed, 1 skipped. Mutations: 5 and a control, all 5 caught; one of them left the test run hanging, and I saw its test fail in a run of its own. CI had not finished and is not
  counted. Scripts: `updater_n6_saved`, `updater_mut_first`.

### S8-61

**P3. The saved program keeps its first name and its warning for ever.** `engine.py`, `view.py` `saved_confirm`, session S1.

- Recovered with it and seen to start → it is "the last that worked", and beside it the same program is still offered with "this computer does not know it, it may be partial". Two updates later it is still called "the program
  that was in the radio before the update", and it is not that any more.
- **Impact:** confusing; the digits are the right ones and nothing wrong is written. **Correction:** drop the offer once the program is known to work or a later version works; or show its date. **Blocks:** no.

## Tests on `9b35bd87`

`tests/fp31_updater` and `tests/fp31`: 393 passed, 1 skipped. On `c2225e1a`, `tests/fp31_updater`: 317 passed, 1 skipped. **Mutations: 16 and a control. 13 caught, 3 survived** (S8-59). A and M ended in a hang; I ran them again and each fails its own test for the right reason. For the
survivors: D against the lease tests, H and O together against the whole updater suite.

CI on this commit: the updater's job is green. `sdr-modem` was red on both machines (`No module named 'm17link'` in `tests/sdr`, a path of the test run); `ci` was cancelled. Session 7 has pushed a correction. **This commit is not a
green candidate.**

## Not checked

A real port, cable, radio or Pi; the web page in a browser; a real FP3.1 build through the updater.
