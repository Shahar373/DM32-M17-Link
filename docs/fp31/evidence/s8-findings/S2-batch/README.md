<!-- SPDX-License-Identifier: MIT -->
# S2's corrections: Session 8's own scripts, before and after

HOST and SIMULATION: the firmware's codeplug code on a simulated flash, simulated radios. Scripts: [`docs/fp31/s8/evidence/cps`](../../../s8/evidence/README.md), started by S7. **old** = the integration branch before S2's merge, **new** = `b7cf4166` (S2 `f08d9b7f` merged).
Production writes stay off: `test_cps_writes_disabled.py` passes unedited, 8 of 8; no writer and no new operation came with this.

| Finding | Script | Old | New |
|---|---|---|---|
| S8-10 timeslot of a contact | `digest_cov`, last two lines | [comparison empty, timeslot lost](old/digest_cov.txt) | [the change is listed, timeslot 2 read](new/digest_cov.txt). **The digest is still equal**: it needs version 2 of `radio_config` (S2 with S3), and is a condition for writing |
| S8-11 dropped tones | `svc` | [an approval was given, no issue](old/svc.txt) | [refused, both tones named](new/svc.txt); the script ends there, because the function it forges with is gone |
| S8-15 approval | `tok` | [forged and used twice](old/tok.txt) | [refused each time](new/tok.txt) |
| S8-14 backup without its secrets | S2's tests | – | a type of its own without blocks to write (`RedactedImage`) |
| S8-16 small points | S2's tests | – | done: CTCSS 30 to 300 Hz, length of an alias, formula cells in CSV. **Open:** a note about the DTMF kill and wake codes; a malformed M17 tag read as transmit (the rule is S3's). Left as it is: viewers see and export contacts (C15) |
