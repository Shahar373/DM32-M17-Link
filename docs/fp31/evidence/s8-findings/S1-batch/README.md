<!-- SPDX-License-Identifier: MIT -->
# S1's corrections: Session 8's own scripts, before and after

SIMULATION: simulated radios and boot ROM, the pinned flasher, no real port. Session 8's scripts from [`docs/fp31/s8/evidence/updater`](../../../s8/evidence/README.md), started by S7:
**old** = candidate 2 `08b38923`, unchanged; **new** = the merge of S1 `aa071515`. `C` and `S` in the output stand for the checkout and S7's scratch folder.

**One change for "new":** the helper `finish()` in `common.py` answers the new question "is the radio off" with yes (one line). Without an answer nothing starts, which is the correction of S8-41.
Each script had a `/run/m17link` of its own: the corrected updater locks in that shared folder, so scripts that run at once refuse each other. A first round without that is not used.

| Finding | Script | Old | New |
|---|---|---|---|
| **S8-41 (P1)** | `p7` | [port opened, then the question](old/p7_port_before_poweroff.txt) | [question, answer, port opened, `power_on`, first byte](new/p7_port_before_poweroff.txt). **DTR and RTS still go up when the port is opened**; the radio is then off by the operator's word. HW-G2 stays |
| S8-42 clock | `p2` | [an interrupted write is forgotten, the next update runs](old/p2_clock.txt) | [remembered; the update is refused](new/p2_clock.txt) |
| S8-43 journal | `p3` | [damaged = nothing open](old/p3_corrupt_journal.txt) | [damaged = recovery needed](new/p3_corrupt_journal.txt) |
| S8-44 two computers | `p8` | [no warning, garbage kept as the way back](old/p8_two_machines.txt) | [the update runs](new/p8_two_machines.txt), as the rule allows; S7 looked at the job: `unknown_program`, a Hebrew warning on the screen. It could still become the way back: see the second round below |
| S8-45 full disk | `p4` | [thread dead, lock held, "writing"](old/p4_disk_full.txt) | [lock given back, result "unknown", recovery works](new/p4_disk_full.txt) |
| S8-47 one bad package | `p6`, `p17` | [the status breaks](old/p6_manifest_dos.txt), [the agent does not start](old/p17_agent_inbox.txt) | [refused when it is added](new/p6_manifest_dos.txt) (the script ends there); [the agent keeps running](new/p17_agent_inbox.txt) (the script waits for it to end, and times out) |
| S8-48 profiles | `p9` | [two refused](old/p9_build_profile.txt) | [all accepted](new/p9_build_profile.txt) |
| S8-49 window | `p12` | [closes during a write](old/p12_window_closed.txt) | [stays open](new/p12_window_closed.txt); the script expects it to close, and times out |
| S8-50 backup | `p5` | [100 bytes announced as saved](old/p5_backup_not_verified.txt) | [901,120 bytes, read back; going back works](new/p5_backup_not_verified.txt) (the script then looks for an error that is not there) |
| S8-51, 52 approval, texts | `p10` | [an edited manifest keeps its approval; "identified" with nobody asked](old/p10_success_text.txt) | [asked again; the text says that nobody was asked](new/p10_success_text.txt) |
| S8-57, S8-40 texts | `p1`, `p1b`, `p13` | ["the radio was not written"](old/p13_window_text.txt) | ["in this action nothing was written"](new/p13_window_text.txt), and what is still open |
| every point of a write | `p14`, `p15` | [76 cases, 0 violations](old/p14_every_write_point.txt) | [76 cases, 0 violations](new/p14_every_write_point.txt); the addresses written are the same |

## Still open

- Closed since: S8-46 and S1-15 (from Session 8's `p11`: a check credited a version that never started), S1 `15261d51`, `249c60d3`; closed by Session 8.
- S8-37: the installer's part is tested with every system command replaced. Not run on a Pi.

## S8-44, second round

Session 8 opened it again and S7 reproduced it on the merge of S1 `c2225e1a`: on a computer that has no earlier way back, the half-written program became the way back, while the screen said that it did not; after a second interrupted
write the plain recovery wrote it to the radio. S7 had closed it after looking at the warning and not at the record.

S1 `03061077`, Session 8's two scripts: [`updater_n1b`](new/updater_n1b.txt): no way back is set, "before" is refused. [`updater_n1c`](new/updater_n1c.txt): the plain recovery offers nothing (the script then ends on the missing value); the screen
says that a version has to be chosen from the list. "The last version that worked" is only one that was seen to work.
**What this costs:** the first update of a radio by a computer that does not know its program has no way back to that program, also when it was a good one. The file is kept.

S8-58, `updater_n2_lost_check`: [a good check ends the recovery state](new/updater_n2_lost_check.txt). S8-59: three tests in `tests/fp31_updater/test_way_back.py`.

## S8-60

S1 `9b044443`. Session 8's script [before](old/updater_n5.txt) and [after](new/updater_n5.txt) prints the same lines, because it asks only for the three older offers. S7 added questions to it, [`updater_n5b`](new/updater_n5b.txt): the program that
was there is offered under its own name with the warning, wrong digits are refused, and its recovery ends DONE with the old program in the simulated radio. The step to add the running version first is said before the first update. `n1b`, `n1c`
and every write point stay as they were. SIMULATION; the page was not opened in a browser.
