<!-- SPDX-License-Identifier: MIT -->
# Writing the codeplug: disabled, and what stands before it

S7, 2026-12-26. Sources: [STAGING](s3/STAGING.md), [WRITE_GATE](s3/WRITE_GATE.md), [CPS_AUDIT](s3/CPS_AUDIT.md), [ST-02](ST02_CURRENT_STATE.md). Evidence: SOURCE, HOST, SIMULATION. HARDWARE: none.

## Status

**No FP3.1 program can write a radio's codeplug.** Enabling it needs a decision of the owner of its own; none of the items below, closed or not, enables it by itself.

| Part | State | Held by |
|---|---|---|
| Studio, Web CPS, gateway | edit files. For a real radio every step of a write answers `no_write_protocol`; only the simulated radio of the demo mode can be written | [test_cps_writes_disabled](../../tests/fp31/test_cps_writes_disabled.py) |
| Both readers of the stored codeplug | can build INFO, SUMS and READ only | the same |
| The write gate | in `m17link-dedicated-gate` only, a prototype for simulation | the same |
| A staging area | in the simulated flash only; no image has one, no storage is allocated | the same |

**This does not protect the radio from other programs.** In every image of FP3.1 that a radio could get, as in the installed FP3, any program on the cable (qdmr, RadioFoundry's CPS) can still write the codeplug, and the radio does not ask.
The gate would change that, and is not in those images. The radio also stores its own settings, for example the last channel. Our rule keeps **our** programs out; it says nothing about those writes.

## The limits, classified

**Class A** blocks every write, also a direct one. **B** blocks staged writes. **C** is accepted if it is shown to the user. Severity is for the codeplug, if writing were enabled today.

| # | Limit | Class | Severity | Can it be seen afterwards? | Closed when | Who |
|---|---|---|---|---|---|---|
| ST-02 | every write passes a buffer in modem memory that was never tested on these radios | **A** | high | partly: only sectors are read back | ST-02 passes on both radios, on the image that will write | owner, S7 |
| W-gate | the gate is not in a production image | **A** | high | – | an image with the gate is decided, measured and accepted, with the notice about qdmr in Hebrew | owner, S3 |
| DIRECT | direct mode, the only one real images have: an interruption leaves old and new mixed, no rollback | **A** | high | by SUMS from the computer; not by the radio after a restart | staged mode is allowed, or the owner accepts it with a backup and a tested way back | owner, S3 |
| **G-1** | an edit on the radio between reading and COMMIT is overwritten, and both sides report success | **B**; for direct mode **A** as well | high: silent loss | **no** | COMMIT compares the old CRC of every block and refuses | S3, format |
| **G-2** | a staged block that goes bad while it is applied leaves a mixture, and the record is erased | **B** | high: hidden | **no** by the radio; by SUMS | the record stays and says "damaged" until a good write | S3, format |
| **G-4** | foreign data in the staging area is erased without a look | **B** | high: may destroy what is not ours | no | our own header; erase only what is `FF` or ours; the area proven empty on both radios (reading only) | S3, owner |
| **G-5** | after another firmware, an old record can be applied over newer edits | **B** | high: late and silent | no | G-1's check at the start too, and the record names its firmware | S3, format |
| **G-3** | a sector that cannot be written leaves a mixture until it can | **C** | medium: worn flash | yes, "restart to finish" | shown on the radio and the computer; nothing in software repairs it | S3 |
| HOST-W | a write by our programs exists for the simulated radio only | **A** | – | – | a writer with preview, backup, SUMS before and after, `unknown` for a lost answer, and the lease of the port; reviewed by S7 | S2 |
| ID-LIM | the radio's storage takes DMR IDs above the limit of its own menus | **C** | low | yes, by reading | a writer checks them itself (S2-18's limits) | S2 |
| REAL | real flash: half-programmed cells, wear, brown-out | **A** | unknown | – | a hardware plan of its own, on a radio that may be lost | owner |

G-1, G-2, G-4 and G-5 change RadioFoundry's staged record. They go upstream or into a version of our own; that choice is open. **None is started now.**

## Order, if the owner ever wants it

1. ST-02 on both radios. 2. Decide the format of the staged record. 3. G-1, G-2, G-4, G-5 in simulation, with S3's 36,954 cuts repeated. 4. The gate in a production image. 5. S2's writer against that image's own code. 6. Hardware, on one radio, with backup and way back.

Remote writing stays outside: no trustworthy authorization exists ([CPS_ARCHITECTURE](CPS_ARCHITECTURE.md#8-remote-privileged-configuration-future-work)).

## Added after Session 8 (2026-12-26)

Verdict of Session 8 on writing to a radio: **no go.** The switch-off itself was checked and holds.

| Gap | What | Class | Owner |
|---|---|---|---|
| G-6 (S8-12) | one failed read at the start, after some blocks were applied, erases the record and leaves a mixture for good | blocks staged writing; no image has a staging area | S3 |
| G-7 (S8-13) | a commit record whose erase failed is applied again at every start, over later edits | the same | S3 |
| S8-14 | a backup without its secrets looks whole | blocks any writing | S2 |
| S8-10, 11, 15 | lost timeslot, a simulated "done" without DCS, an approval that can be used again | blocks any writing; reading and simulation are corrected now | S2 |
