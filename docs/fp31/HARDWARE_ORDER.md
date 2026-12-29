<!-- SPDX-License-Identifier: MIT -->
# The order of the hardware steps

S7, 2026-12-28. **A plan. It approves nothing:** no step has been run, and each one needs the owner's own yes, for one named radio.
It joins [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md), Session 8's [HARDWARE_READINESS](s8/HARDWARE_READINESS.md) and LRD-S1's laboratory package. Radio A is the handheld, radio B the vehicle base and the only gateway radio.

## Order

| # | Step | Radio | Writes | Why here |
|---|---|---|---|---|
| 0 | Records: what is installed, old backups, one PC that stays the same; the installed image's file (`b880de69…`) in two places | – | – | that file is the only way back to today's program |
| 1 | **HW-G2, first half: the cable alone**, plugged into the PC and into no radio. DTR, RTS and TXD at the plug, for the three ways a port is opened: lowered before (SDK, laboratory host), raised then lowered (gateway), left raised (flasher) | none | nothing | needs no radio and no image, and every later step opens this cable. Bad result: a three-wire cable, before anything else |
| 2 | **HW-G2, second half:** the radio on a dummy load, TX inhibit on. Opening the port must not key a radio that is on, nor one that is switched on while the lines are raised, as the flasher does | B, later A | nothing | before any tool talks to a radio |
| 3 | Read-only inspection and **first backup**: both memories twice, equal; channels through CPS | B, A | nothing | protects what is there before ST-02 |
| 4 | **ST-02** | B, then A (A is not approved) | RAM only | accepts today's image alone. After an install it cannot be made up for |
| 5 | Way back rehearsed: the installed image written over itself and read back | A | application area, the same bytes | the first write of all is one that changes nothing |
| 6 | **First FP3.1 install**, with the updater, which makes its own fresh backup | A | application area | A is the radio whose loss hurts less; B carries the gateway. **To be decided in writing before it:** image with full hash, radio, PC. Session 8 proposes `m17link-engineering` first. Step 4 must have been done on the radio that is written, and A is not approved for it |
| 7 | FP3.1 acceptance on A; then steps 5 and 6 on B; then the gateway | A, B | | the release's own path ends here |
| 8 | **Laboratory measurements**: two new backups, laboratory image, capture, back, compare | A, then B | application area, twice | see below |

Stop at the first step that fails. Nothing later makes it good.

**Step 4 may end as PARTIAL**, because its last parts need a transmitter. Whether the counting parts without a transmission are enough for step 6 is the owner's decision; no program makes it.

## A backup belongs to one purpose

| Backup | Good for | Outdated by |
|---|---|---|
| Step 3 | a record of today, and the application if step 4 goes wrong | normal use |
| The updater's, in step 6 | going back from FP3.1 | the next install |
| The laboratory kit's two, in step 8 | that one installation: the kit asks for **every** sector as in the backup | switching the radio on once in the normal way |

So the backups of step 3 cannot serve step 8. That costs up to about an hour of reading at that time, and nothing now.
The data memory (channels, settings, calibration) is written back by none of the tools. Its backup is a record.

## Why the laboratory comes last

- **It must not delay FP3.1.** The two share steps 0 to 5 and nothing else, and the laboratory adds no step to the release's path.
- The first write to a radio should be the one with the tested way back, not a second tool with another image.
- After FP3.1 the way back is simpler: `recover` returns the radio's **own** backup, which is then FP3.1 itself, byte for byte. The updater's records stay true.

What follows from it for LRD-S1:

1. Package 2 (as package 1) accepts a radio with today's FP3 only (`expected_installed`). For step 8 a **new package** must name the FP3.1 image that is then in the radio. That is a manifest and a build, no new image.
2. Its second recovery target, `fp31`, **stays closed**. FP3.1 is put on a radio by the updater alone; a second way would leave the updater's records wrong. S7 will not name a hash for it.
3. Gate `installed_image_test` is **not given up**: it needs step 4 on that radio.
4. While the laboratory image is in a radio, the updater, Studio and the gateway do not touch that radio.

**The one exception:** steps 0 to 5 are done on radio A and FP3.1 still has no accepted candidate. Then the owner may let radio A go to the laboratory first, with package 2 as it is; it comes back to today's FP3 byte for byte, and step 6 follows. Not with radio B.

## Who has to say yes

| Step | Approval |
|---|---|
| 1 | the owner measures; no radio |
| 2 to 4 | by radio. ST-02: B was approved earlier, A was not |
| 5, 6 | a write: radio, image hash, day |
| 8 | its own approval: one radio, the image's full hash, receive only. An approval for FP3.1 does not cover it |
