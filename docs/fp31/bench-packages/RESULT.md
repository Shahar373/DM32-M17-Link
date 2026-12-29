<!-- SPDX-License-Identifier: MIT -->
# The two bench packages: result

2026-12-29, [run 52621915644](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52621915644), from the validation commit `e6729d81ede9ca05e8796fbe56d506372a2dd02b`. Artifacts are kept until 2027-03-29. **Not approved for a radio.** These bytes carry the corrections of S8-86 to S8-91. **Session 8's verdict holds for the digests that its [review](../s8/BENCH_PACKAGES_REVIEW.md) names, and for no others.**

| | HW-G2 | ST-02 by reading |
|---|---|---|
| File | `M17Link-FP31-HWG2-Cable-Check.zip` | `M17Link-FP31-ST02-Read.zip` |
| Bytes | 22,942,590 | 23,185,972 |
| SHA-256 | `a1a45cf823478d459388783a6aa83e119aaf4805020e6b7609f727a4be48e1f8` | `c0265e1a037c38fc9ce3d50d32d089dfd3269f0cbd6aa050955eb4539daeea6a` |
| Artifact | 18187582439 | 18187582448 |

- **86 of 86 tests on Windows Server 2022**, in a folder with a Hebrew name and a space: every launcher, the packed Python, both real launchers up to their refusals. HOST, SIMULATION.
- 82 on Linux, where the four Windows tests are skipped. Linux and Windows build the same bytes.
- The real path of both ran to its end with a made-up port and a made-up radio.
- The commands of the backup guide ran with the FP3 kit's own simulator, once and by hand, on Linux without `FP3.bat`: the old folder is refused and stays as it was, the new one gives BACKUP PASS, and the ST-02 package takes it. `identify` fails there, as the guide says.
- **Not tested:** a CH340, a radio, Windows 11, dropping a file on the window by hand.

## After Session 8's review ([BENCH_PACKAGES_REVIEW](../s8/BENCH_PACKAGES_REVIEW.md))

| | Corrected |
|---|---|
| S8-86 | the name of a port or device is refused at every file question, before anything looks at it |
| S8-87 | after a FAIL in the last step only "the work stops"; an unfinished run has to be explained before the next one, and the answer is kept; if the lamp flashed in it, it counts as a FAIL |
| S8-88 | after the self-test the package asks how often it ran, what the four rows showed and the times. Fewer than ten, or not good, is NOT COMPLETE. A bad result is not repeated before a review |
| S8-89 | a cable report beside a FAIL or a newer unfinished one is refused; the kit's own `read.json` decides what two fresh reads are; [guide for A's fresh backup](st02/BACKUP_RADIO_A_HE.html) |
| S8-90 | a self-test is finished when all four rows show a result again. The radio's percentage never says 100: it stops at 90 and disappears |
| S8-91 | a run whose lamp flashed by the owner's own words can no longer become PASS: the question after the restart and the ST-02 package refuse it |
| small | `C:COM4` is refused; times with a decimal comma are read; the stop after a bad self-test has its test |

The four reviewed programs inside are unchanged.

**Earlier packages, replaced:** second look, HW-G2 `43d853fd87563eac1d114e79ea8176642562054f9b2430d9ed59e16d0e3c0f8f`, ST-02 `7e6bb01aaad9e09cf747f2f9377193636abd63f0f918cd7cbf8dedfe318a6d9f` ([run 52619810514](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52619810514)); first look, HW-G2 `4da6a746cf12e12ee5c13a30731c815073b2c4a1e2c15ba7df7a3922caeb590c`, ST-02 `875b5e56ad5463eae87ace4da709add3fa6b3392cb55c6dc48fc058afa864b78` ([run 52617404787](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52617404787)).
