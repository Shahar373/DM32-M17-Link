<!-- SPDX-License-Identifier: MIT -->
# The mutations of Session 8

HOST and SIMULATION, against `08b389239e9d8e097c8372f0bfbeaf17540edb17`. **Wrong code on purpose: apply it to a throw-away copy only, never commit the result.** The scripts are as they were run; each entry has the file,
the exact original text and its replacement. They were missing from the first version of the evidence.

| File | What | Survived on `08b38923` |
|---|---|---|
| `updater.py.txt` | M1 to M22; run from a folder that holds the copy as `mut/` | M2, 3, 6, 9, 13, 14, 15, 16, 17, 20, 22 (S8-46) |
| `updater_together.py.txt` | those eleven at once | all tests passed |
| `serial.py.txt` | 0 to 14, port ownership; `C` = the copy | 5, 6, 7, 8, 9, 13, 14 |
| `role_and_ptt.py.txt` | S8-M1 to M12 | M2 (S8-03) |
| `gateway_*.txt`, `cps_*.txt` | gateway, consent, lab; CPS | one; three |

**A mutation counts as caught only if a control run without it passes and the failing test is about it.** Two false catches happened here:

- serial 7 was first "caught" by `test_data_folder_inside_the_repository_is_refused`, which fails in any copy without `.git`. Without that test it survives.
- an early updater run had the same cause and a time limit that was too short. The table is from the later run.

M2, M3, M6, M14, M16 and M22 take away a second line of defence: the normal result stays right. A test for them has to produce the fault itself (another boot loader in the read-back, a damaged file, a cut write), or see
the call.

When the product's text changes, the original text no longer matches and the script says `PATTERN 0`. Then the **meaning** in the name counts, not the letters.
