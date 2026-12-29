<!-- SPDX-License-Identifier: MIT -->
# The order of the hardware steps

S7, 2026-12-28. **A plan. It approves nothing:** no step has been run, and each one needs the owner's own yes, for one named radio.
It joins [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md), Session 8's [HARDWARE_READINESS](s8/HARDWARE_READINESS.md) and LRD-S1's laboratory package. Radio A is the handheld, radio B the vehicle base and the only gateway radio.

## Order

| # | Step | Radio | Writes | Why here |
|---|---|---|---|---|
| 0 | Records: what is installed, old backups, one PC that stays the same; the installed image's file (`b880de69…`) in two places; the radio's own screens looked at without a cable | A | one setting, if TX inhibit has to be switched on | that file is the only way back to today's program |
| 1 | **HW-G2 for radio A, with the radio as detector:** dummy load, TX inhibit on and seen, both controls; the sign is the lamp, not the screen (S8-83). Ways to open: lowered before (SDK, Studio, gateway), left raised (flasher, debug tool), and the maker's CPS by hand. Measuring the cable alone is welcome if someone lends the instruments | A | nothing | before any tool talks to a radio |
| 2 | Read-only inspection and **first backup**: both memories twice, equal; channels through CPS | A | nothing | protects what is there |
| 3 | **ST-02 by reading**, three parts without a signal: all PASS before step 5 (owner, 2026-12-29). A FAIL stops everything | A | nothing | today's image is the comparison for later |
| 4 | Rehearsal: the updater with the version that is installed | A | 0 sectors: only what differs is written | start, identification, reading and comparing work |
| 5 | **First FP3.1 install**, with the updater, which makes its own fresh backup: `m17link-engineering` | A | application area, 187 of 220 sectors | A is the radio whose loss hurts less; B carries the gateway |
| 6 | **Way back proved:** to `b880de69…`, check, and forward again | A | application area, twice | only going back shows that going back works. Before `dedicated`, daily use and radio B |
| 7 | FP3.1 acceptance on A; then **all steps from 0** on B, with its own backups and cable check; then the gateway, whose cable needs the stricter gate because the inhibit is off there | A, B | | the release's own path ends here |
| 8 | **Laboratory measurements**: two new backups, laboratory image, capture, back, compare | A, then B | application area, twice | see below |

Stop at the first step that fails. Nothing later makes it good. A red and green flash of the lamp that nobody caused stops the work in any step.

**Changed on 2026-12-29** after Session 8's review of radio A's gates: ST-02 as written cannot run (S8-81) and stays a condition of daily use, channel edits, CPS writes and radio B. **By the owner's decision of the same day** its three parts without a signal, by reading, come before the first install. Reasons, classes and equipment: [GATES_REASSESSMENT](GATES_REASSESSMENT.md). Radio A step by step: [RADIO_A_PLAN](RADIO_A_PLAN.md).

## A backup belongs to one purpose

| Backup | Good for | Outdated by |
|---|---|---|
| Step 2 | a record of today, and the application | normal use |
| The updater's, in steps 5 and 6 | going back from FP3.1 | the next install |
| The laboratory kit's two, in step 8 | that one installation: the kit asks for **every** sector as in the backup | switching the radio on once in the normal way |

So the backups of step 2 cannot serve step 8. That costs up to about an hour of reading at that time, and nothing now.
The data memory (channels, settings, calibration) is written back by none of the tools. Its backup is a record.

## Why the laboratory comes last

- **It must not delay FP3.1.** The two share steps 0 to 5 and nothing else, and the laboratory adds no step to the release's path.
- The first write to a radio should be the one with the tested way back, not a second tool with another image.
- After FP3.1 the way back is simpler: `recover` returns the radio's **own** backup, which is then FP3.1 itself, byte for byte. The updater's records stay true.

What follows from it for LRD-S1:

1. Package 2 (as package 1) accepts a radio with today's FP3 only (`expected_installed`). For step 8 a **new package** must name the FP3.1 image that is then in the radio. That is a manifest and a build, no new image.
2. Its second recovery target, `fp31`, **stays closed**. FP3.1 is put on a radio by the updater alone; a second way would leave the updater's records wrong. S7 will not name a hash for it.
3. Gate `installed_image_test` is **not given up**: it needs step 3 on that radio, with the reading program (S8-81); the parts under a signal too.
4. While the laboratory image is in a radio, the updater, Studio and the gateway do not touch that radio.

**The one exception:** steps 0 to 4 are done on radio A and FP3.1 still has no accepted candidate. Then the owner may let radio A go to the laboratory first, with package 2 as it is; it comes back to today's FP3 byte for byte, and step 5 follows. Not with radio B.

## Who has to say yes

| Step | Approval |
|---|---|
| 0 | looking at the screens: a yes for radio A |
| 1 to 4 | by radio and step. The earlier approval of ST-02 for B was for a program that cannot run |
| 5, 6 | each its own: a write, with radio, image hash, PC, day |
| 8 | its own approval: one radio, the image's full hash, receive only. An approval for FP3.1 does not cover it |
