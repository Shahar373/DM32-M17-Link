<!-- SPDX-License-Identifier: MIT -->
# Staged codeplug writes: what survives an interruption

**SIMULATION only.** RadioFoundry's staged mode (`cps_fast.c`, unchanged) on a simulated flash whose map has a staging area at
`0xFC0000`–`0xFFFFFF`. No image has that area, no radio's storage was allocated or touched, and ST-02 still stands before every write.
Tests: [test_staged_recovery.py](../../../tests/fp31_firmware/test_staged_recovery.py).

## Verdict

**Do not call it atomic.** It holds against loss of power at every single flash operation. It does **not** hold against damaged or worn flash
while applying, a change made on the radio in between, or a change of firmware. Five gaps, listed below.

## Holds

| Case | Tried | Result |
|---|---|---|
| Power lost while staging, validating, committing, applying | **after each of all 36,954** programmed bytes and erases of a three-block write | all old before the record is complete, all new after it. Never a mixture |
| Power lost again, twice, during the recovery | 16,765 double cuts | all new |
| Next start | every case above | finishes or discards without the host; the area is free again; the radio can save settings again |
| Incomplete commit record | cut at every byte | ignored |
| Damaged commit record | one bit wrong in every byte | ignored |
| Staged block damaged before applying | first, second, middle and last byte of each block | nothing applied |
| Block damaged or incomplete on the wire | CRC, a missing piece, ended early | refused, nothing applied |
| Worn staging area | write failure in a block or in the record | refused, nothing applied |
| Host silent before COMMIT, then a restart | after every request | nothing applied, the area and the window are free |
| Window closes, restart before COMMIT | after a spread of requests | nothing applied |
| Window closes after COMMIT | cancel and clock | applied whole |
| The last answer is lost | cut on both sides of the record | the host reads again; the fingerprint is the old or the new one |
| M17 channel: base record and tag | in different blocks of every test write | always together |
| A patch against another version of a block | | refused, reason 10 |

"Every operation" was run once with `STAGED_ALL=1` (65 s). The normal run takes a spread and every operation near a step's border.

## Gaps

| # | Gap | Seen | Proposed remedy (not built) |
|---|---|---|---|
| **G-1** | **An edit on the radio between the host's read and COMMIT is overwritten, and both sides report success.** Whole blocks carry no version; a patch is checked only when it is staged | HOST | the record holds the old CRC of each block; COMMIT compares and refuses |
| **G-2** | **A staged block that goes bad after applying began leaves a mixture**, and the record is erased, so nothing shows it | HOST | keep the record and report "damaged"; the host writes again |
| **G-3** | A codeplug sector that cannot be written leaves a mixture until it can. The radio tries again at each start | HOST | none in software. Show it; the prototype says "restart to finish" |
| **G-4** | **Foreign data in the staging area is erased**: the start erases a sector with an unknown first word, and a write erases its slots without looking. S7's condition is not met | HOST | a header of our own, and "all `FF` or ours" before any erase |
| **G-5** | Another firmware installed between COMMIT and the end of applying does not finish. **If ours comes back later, it applies the old record over newer edits** | HOST | G-1's check at the start as well |

The host can shrink G-1 today by comparing SUMS just before COMMIT; it cannot close it. Direct mode, the only one real images have, has none of
these protections: an interruption leaves a mixture ([CPS_AUDIT](CPS_AUDIT.md) section 7).

G-1, G-2, G-4 and G-5 change the staged record, which is RadioFoundry's format. They should be proposed upstream, or need a version of our own.

## Not covered

Real flash behaviour (partly programmed cells, wear, brown-out below the logic level), and the buffer question of
[ST-02](../ST02_CURRENT_STATE.md). A simulated cut stops cleanly between two operations; a real one may not. There is no rollback in any mode.
