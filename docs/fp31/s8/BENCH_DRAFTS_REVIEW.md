<!-- SPDX-License-Identifier: MIT -->
# Bench programs, Windows package and the new gates

Session 8, 2026-12-29, on `ae74061a`. Outside `docs/` only `STATUS.md` differs from the candidate `83e6afc93886c21ca086c97ae0d1b973089e3027`.
Labels: SOURCE, BUILD, SIMULATION. **HARDWARE: none. This page authorises nothing.** Evidence: [`evidence/bench_drafts/`](evidence/bench_drafts/result.txt).

## The corrected Windows package, `055f4c21…`

2026-12-29. **Verdict 2, demonstration on Windows, moves to this ZIP: GO**, with the cable and the radios unplugged. SHA-256 `055f4c21f1b2ce77fb6a0f00fb1a75959f7ce1b59ff2bcaccd1af0e11e5a08e6`, run 52597972635, artifact 18177916470. BUILD and SOURCE.

- I downloaded both ZIPs and compared them. Six files differ: the two guides, `MANIFEST.json`, `SHA256SUMS.txt`, and the updater demonstration's `UpdaterDemo.exe` and `base_library.zip`
- I unpacked those two programs: all 175 and 155 parts inside are byte-equal to the earlier build's. Only the packing is new. No pyserial in it
- All 348 listed hashes are right. The 19 package sources equal those of `1dda1b7d`, so the guides hold the corrected text (S8-83, S8-85)
- The job's log: 18 passed, Studio and the demonstration opened with their own windows
- Not done by me: running it on Windows

`565e0915…` is not dangerous for a demonstration, but its guides name the wrong sign for the cable's check. **Use the new one.** `line_check.py` and `st02_read.py` are not in the package.

## Third look, `1dda1b7d`

2026-12-29. **S8-85 is closed. `line_check.py`, SHA-256 `5318795a…`, is fit for its purpose.** It asks for no setting, the filmed lamp is the sign, and the report notes whether a tone was heard. I read the whole difference and ran its four tests. `st02_read.py` is unchanged and stays fit. SOURCE and SIMULATION: neither program has run on a port or on Windows.

Before radio A sees `line_check.py`: the dummy load, TX inhibit on and seen, the program packed and the package tried, and the owner's own written yes. With both controls seen, its PASS closes the cable gate for A, this cable and this PC, inhibit on. Not for the gateway.

## Second look, `bbb01bf0`

2026-12-29. SOURCE and SIMULATION; 16 of 16 tests ran here on the installed image's tree. Not run by me: anything on Windows, a real CH340.

| | Answer |
|---|---|
| `st02_read.py`, SHA-256 `3c21f6b3f6ea837a…`, with `st02.py` `fd7b9eda45c8b70e…` | **Fit for its purpose.** S8-84 is closed for it. The three corrections are right |
| `line_check.py`, SHA-256 `4b74647e80ac8fca…` | **One correction left**, S8-85. Everything else is done, and S8-83 is closed. With it, the program is fit |

**Verdict 4, ST-02, for radio A:** CONDITIONAL GO for `idle`, `hd_selftest` and `soft_reset` with `st02_read.py`. Conditions: the cable's check passed with this cable and PC, dummy load, TX inhibit on, fresh backups, and the owner's own written yes. **Still NO-GO:** the parts with a signal, `st02.py`, and radio B. The program is not a file by itself: it needs `st02.py`, the pinned debug tool and pyserial beside it, so it has to be packed, and the package tried, before the owner gets it.

### S8-85

**P3. "Switch the denied tone on" is a write of the kind we want to avoid. My own request.**

- **Observed:** the "TX denied" tone is a key in the **channel data**. Changing it rewrites a whole sector there through the sector buffer (`codeplug_kv_write`), the buffer that ST-02 is about. TX inhibit is different: it goes to the settings store. SOURCE
- **Impact:** the plan says "no channel edit", and then asks for such a write before the backup. The sector is compared afterwards, and the owner takes the same small risk with any menu setting today
- **Correction:** the tone is on unless somebody switched it off. **If it is off, leave it off.** The lamp, filmed, is the sign; the tone is a help. In `line_check.py` the promise becomes "the camera films the lamp", and the report notes whether the tone was heard in control 1. The same in `GATES_REASSESSMENT` and in the guides
- **Session:** S7. **Blocks:** the use of `line_check.py`, not the demonstration

### How to read a FAIL of the cable's check

An adapter without power may well pull the line low. Then "cable without power" says *stuck* and "USB pulled" says *press*, while every opening is quiet. The program is right to say FAIL, and the report shows which step it was. **The work stops and the report comes to review.** For A with the inhibit on, such a FAIL can perhaps be answered by a rule (USB stays in while the radio is on). For the gateway it cannot.

**The new ZIP:** see [above](#the-corrected-windows-package-055f4c21). S1's correction of S8-82 (`8e5b0d27`) is not reviewed.

## Result

The first look, `ae74061a`:

| | Answer |
|---|---|
| `line_check.py` | **Not yet.** Right in its order and its stops, but it asks about the wrong sign (S8-83). Four corrections |
| `st02_read.py` | **Not yet.** The method is right and nothing is written. Three corrections |
| Windows package `565e0915…` | **Accepted for the demonstration.** Verdict 2 becomes **GO, for this ZIP only** |
| Gates, plan for A, order | **They say what I decided**, with three corrections |
| S7-C4-1 | **S8-82, P3.** Candidate 4 stays as it is |

The other verdicts do not change: ST-02 and the first install stay **NO-GO**.

## S8-83

**P2 for the check, before anything is connected. The refusal is not on the screen long enough to be seen; the lamp and the tone show it.** This was **my own mistake**, in [GATES_RADIO_A_REVIEW](GATES_RADIO_A_REVIEW.md), and Session 7 took it over.

- **Observed:** the screen says "no TX" only **while** the line is low. After a pulse of 60 ms it was gone at the next look. The lamp flashes red and green for 600 ms however short the press was, and there is one tone of 0.4 s, unless the "TX denied tone" is switched off. SIMULATION of the lamp and the state on the installed source and on `engineering`; the tone by SOURCE.
- **Impact:** a person who watches the screen, as the program and the guides ask, would answer "no" to a real short press. The check would pass a bad cable. The control of 200 ms does not reveal it.
- **Good side:** the lamp makes the control valid for short pulses as well, since its flash does not depend on the length.
- **Correction:** ask for the **lamp and the tone**, in both controls and in every step. Film the lamp, with sound. Tone on, volume up. Correct `line_check.py`, `GATES_REASSESSMENT`, `HARDWARE_ORDER`, `CANDIDATE_4_READINESS` and the package's `HARDWARE_HE.html` and `RADIO_A_HE.html`.
- **A second lamp sign must not be mixed up with it:** a line that is low from power-on is not a press, but after 2 s the lamp changes red and green **without end** ("line stuck"). An adapter without power may cause exactly this in the step "leave its USB end out". It is to be written down as its own answer.

**Lengths, measured on the firmware's own code:** on a quiet line a pulse of up to 30 ms is never a press, one of 40 ms always is. Within 50 ms after received data it takes 75 to 85 ms. My "20 to 40 ms" was too low.

## `line_check.py`

Right: no byte is sent; the promises come before the port; without the refusal by hand the cable stays out; without the refusal by cable nothing is judged; one refusal fails.

| | To correct before use |
|---|---|
| 1 | S8-83: lamp and tone, and "stuck" as its own answer |
| 2 | **The vendor's CPS is a fourth way to open the port.** Step 4 of the plan reads the channels with it on a running radio, and nobody knows what it does with the lines. Add a step by hand: CPS connects and reads, somebody watches the lamp |
| 3 | The restart and the sleep of the PC are part of the gate, but they are only printed. They need questions and a place in the report |
| 4 | Windows only, or take the project's port lock. On the Pi a second program could hold the port |

- When the control by cable shows nothing, the report says "FAIL". It should say "cannot judge".
- **Whether a CH340 under Windows can send a "break" is not known to me.** If it cannot, the program stops, which is right. A second way: the byte `0x00` at 110 baud holds the line low for 82 ms. Then the promise "sends no byte" has to change.
- **Are 20 openings enough? For A with the inhibit on: yes**, if the lamp is watched in all later steps too, and a flash there stops the work. None in 20 still allows about one in seven. For the gateway: no.

## `st02_read.py`

Right: only read, arm and disarm reach the memory; I ran the 12 tests on both images' trees. Codec, image and radio are checked, and results are not mixed.

| | To correct before use |
|---|---|
| 1 | **S8-84, P3: `soft_reset` passes when the radio did not restart.** It never looks at the uptime afterwards. `st02.py` has the same gap |
| 2 | **A setting stored by the operator looks like a stray write.** Selecting another HD mode writes through the sector buffer, and the self-test is in the same menu. Say so in the part's text. A FAIL in the sector buffer alone stops the work and comes to review; it is not repeated until it passes |
| 3 | **For `engineering` there is no file to give it.** It asks for a `MERGED-RADIO` file, which the FP3 kit makes for FP3. The bare application passes if it is renamed; then the codec's bytes are not compared, only its number. Accept the application by its own option, and write that into the report |

**The open questions**

- *A longer watch between start and first reading?* **No.** What matters is a stray write while the buffer is in use, and that comes later. The gap belongs into the report as a limit, as it is in the README.
- *Is the serial number unique?* It is the data flash's own number (SOURCE). By design it is unique; for these two radios it is not shown. Write it down in step 4 beside call sign and calibration hash, and compare it with B's when B's turn comes. That is enough for A.

## The Windows package

Checked by me: the ZIP's digest; all 348 listed files; scripts and guides against the repository; Studio and its setup program byte for byte against the frozen candidate's artifact; the packed modules of the updater's demonstration: **no serial library**; no firmware image; no private data beyond what the repository already shows. I read every script: they read only, and write one report. The CI's record says 18 passed, and I looked at its pictures of both windows. The updater's demonstration ran here too, with and without the fault. I did **not** run the PowerShell scripts or anything on Windows.

**Verdict 2: GO for this ZIP**, with the radios and the cable unplugged, as its start page asks. Not tested, as Session 7 says: Windows 11, the warning for unsigned programs, 125 and 150 %.

- **Before the cable's check** (not before the demonstration): the two guides, S8-83.
- Nit: a folder with `&` in its name, dropped on `5_FIND_RECOVERY_FILE.bat`, may not be searched. Then move the file, or use another folder.

## Gates, plan and order

The classes, the equipment, the PARTIAL decision and the place of "back and forward again" are what I meant. **DMR texts: you are right**, they are off in both images (`CONFIG_DMR_SMS=0`); "DMR data, a position by DMR" is the right loss. To correct:

1. S8-83 wherever "refusal on the screen" stands.
2. `HARDWARE_ORDER` row 7: "then steps 5 and 6 on B". For B **all** steps from 0 apply again: its own backups, its own cable check. For the gateway's cable the stricter gate holds, since the inhibit is off there.
3. In every later step on a radio that is on, a flash of the lamp that nobody caused stops the work. One line in the plan.

## S8-82

**P3. The updater does not start on Windows when program and data lie on two drives.** Found by Session 7 as S7-C4-1.

- **Where:** `updater/m17link_updater/service.py`, `Controller.__init__`; the same call in `build.py`
- **Observed:** `os.path.commonpath` raises `ValueError` for `C:` and `D:`, and for a network share. It is no `UpdateError`, so a raw error is shown instead of a sentence. Checked with `ntpath`
- **Impact:** no port, no write. A program that never started cannot leave a half-written radio. So P3, and no reason to touch candidate 4
- **Until then:** the instructions for the first install say: program **and** data on `C:`, started once before that day. Moving the program to a USB stick or to `D:` later would block the way back
- **Correction:** two drives mean "not inside the repository". **Test:** with `ntpath`, both drives different, and a data folder that is inside
- **Session:** S1. **Blocks:** nothing
