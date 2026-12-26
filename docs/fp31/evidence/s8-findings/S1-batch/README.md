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
| S8-44 two computers | `p8` | [no warning, garbage kept as the way back](old/p8_two_machines.txt) | [the update runs](new/p8_two_machines.txt), as the rule allows; S7 looked at the job: `unknown_program`, a Hebrew warning on the screen, and the unknown image is not the way back |
| S8-45 full disk | `p4` | [thread dead, lock held, "writing"](old/p4_disk_full.txt) | [lock given back, result "unknown", recovery works](new/p4_disk_full.txt) |
| S8-47 one bad package | `p6`, `p17` | [the status breaks](old/p6_manifest_dos.txt), [the agent does not start](old/p17_agent_inbox.txt) | [refused when it is added](new/p6_manifest_dos.txt) (the script ends there); [the agent keeps running](new/p17_agent_inbox.txt) (the script waits for it to end, and times out) |
| S8-48 profiles | `p9` | [two refused](old/p9_build_profile.txt) | [all accepted](new/p9_build_profile.txt) |
| S8-49 window | `p12` | [closes during a write](old/p12_window_closed.txt) | [stays open](new/p12_window_closed.txt); the script expects it to close, and times out |
| S8-50 backup | `p5` | [100 bytes announced as saved](old/p5_backup_not_verified.txt) | [901,120 bytes, read back; going back works](new/p5_backup_not_verified.txt) (the script then looks for an error that is not there) |
| S8-51, 52 approval, texts | `p10` | [an edited manifest keeps its approval; "identified" with nobody asked](old/p10_success_text.txt) | [asked again; the text says that nobody was asked](new/p10_success_text.txt) |
| S8-57, S8-40 texts | `p1`, `p1b`, `p13` | ["the radio was not written"](old/p13_window_text.txt) | ["in this action nothing was written"](new/p13_window_text.txt), and what is still open |
| every point of a write | `p14`, `p15` | [76 cases, 0 violations](old/p14_every_write_point.txt) | [76 cases, 0 violations](new/p14_every_write_point.txt); the addresses written are the same |

## Still open

- **S8-46**: eleven checks without a test. S1 works on it.
- **S1-15, P3, from Session 8's `p11`, which its report does not name:** if a recovery to v1 is written and verified but filing it fails, a later check that says "started" [credits v2](new/p11_lib_attrib.txt), which never started, as the last version that worked. It needs a disk error at that moment. With S1.
- S8-37: the installer's part is tested with every system command replaced. Not run on a Pi.
