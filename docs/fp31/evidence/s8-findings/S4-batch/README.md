<!-- SPDX-License-Identifier: MIT -->
# S4's corrections of the P2 and P3 findings: Session 8's own experiments, before and after

SIMULATION: pseudo-terminals, real processes and locks, a simulated Telegram. Session 8's scripts from [`docs/fp31/s8/evidence`](../../../s8/evidence/README.md), started by S7 with the same settings on two checkouts: **old** = `545f104f`, **new** = `7ab60002`
(S4 `e194d236` merged). `C` and `S` in the output stand for the checkout and S7's scratch folder.

| Finding | Script | Old | New |
|---|---|---|---|
| S8-21 consent | `test_r_telegram` | [three messages sent after it was taken back](old/tg_telegram.txt) | [none](new/tg_telegram.txt) |
| S8-24 live location, Retry | `test_r_more`, `test_r_telegram` | [marked stopped, still live at Telegram](old/tg_more.txt); Retry of an expired message says yes | [stopped](new/tg_more.txt); says no |
| S8-32 lock missed | `e_dirs`, `e_more` | [two programs in one port](old/e_dirs.txt), [4 of the cases](old/e_more.txt) | [excluded](new/e_dirs.txt), [none](new/e_more.txt) |
| S8-33 DTR and RTS | `e_dtr` | [gateway: set, then cleared](old/e_dtr.txt) | [cleared only](new/e_dtr.txt). **The updater's flasher still sets both** (S8-41, S1). What Linux itself does while it opens a port is not shown here |
| S8-34 another's lock | `e_race_det` | [port opened without a lock](old/e_race_det.txt) | [refused](new/e_race_det.txt) (the script ends with that error) |
| S8-35 failed close | `e_close` | [lock given away](old/e_close.txt) | [kept](new/e_close.txt) |
| S8-36 new device number | `test_s8_renumber`, 3 s after the replug | [recovery refused for good](old/renumber_3s_after_the_replug.txt) | [recovery takes the port](new/renumber_3s_after_the_replug.txt). The gateway looks every 0.5 s: the unchanged script asks at once and is still refused |
| S8-38 lock folder | `test_s8_dir` | [the radio never starts](old/dir.txt) | [connected after the repair](new/dir.txt) |
| S8-38 power cut | [S7's count](s7_disk_syncs.py.txt) | [a lease change: no sync to disk](old/s7_disk_syncs.txt) | [one sync](new/s7_disk_syncs.txt). Session 8's `test_s8_powerloss` [deletes the log](new/powerloss.txt) and cannot see this correction |

For `test_s8_renumber` the helper `pty_lines` was changed in both checkouts to know a pseudo-terminal also by a link's name; the product was not changed.

**Found while reading the correction of S8-35** (S7, P3, with S4): a second `close()` after an error can close another file of the program, because Linux gives the number back also when it reports an error ([script](s7_second_close.py.txt), an injected error; no driver is known to do this). Corrected in S4 `592d7991`; with it the script leaves the other file open and the port opens again.
**S8-53** needed two steps: after `e194d236` Session 8's two cases [pass](new/tg_queue_e194d236.txt), but 20 or more messages waiting in the slowed chat still held all others (S7). `260c4eee` corrects that and has it as a test.
