<!-- SPDX-License-Identifier: MIT -->
# S8-01, as Session 8 wrote it

From [its report](../../../s8/FINDINGS.md#s8-01):

> **P2. A PTT that breaks into a computer's call is not remembered: the computer keeps its permission**
>
> - **Where:** `drivers/input/sharedptt/shared_ptt.c` (no press accepted while `keyed`); `firmware/host_interface/m17link_autorole.c` `m17l_ar_poll` (acts on seen presses only)
> - **Sequence:** attached and armed program sends HD LIVE → operator holds PTT → call dies of hunger → operator releases, without a second press → program sends again
> - **Expected:** ROLE.md: a press ends the attach and the permission
> - **Observed:** role Gateway, armed, next packet **transmitted**. With a press the radio can see: Handheld, refused with 13
> - **Evidence:** SIMULATION, `evidence/test_break_in.py`
> - **Impact:** the operator took the channel in an emergency and the computer takes it back at once. The delay is documented, this is not
> - **Correction:** treat a computer's call that ended `audio_too_late` as a local press and drop attach and permission; gateway: stop the queue after it
> - **Session:** S3, S4
> - **Regression test:** `test_break_in.py` with the first row expecting Handheld
> - **Blocks:** first computer transmission on hardware; not the inspection
> - **Checked:** S8

# Correction (SIMULATION, whole `m17link-dedicated` radios)

S3 `f1278052` to `02ffb1fe`: a computer's call that ends because its data stopped ends the attach and the permission at once, as a local press does. HD LIVE and the 1600/3200 stream.

| Run by S7 | Old radio (`545f104f`) | New radio |
|---|---|---|
| Session 8's three files, unedited: 66 tests that **record the behaviour, faults included** | [66 pass](s8_own_tests_on_545f104f.txt) | [65 pass, one fails, as wanted](s8_own_tests_after.txt): the row "press not seen" changes from "Gateway, armed, sent again" to "Handheld, not armed, refused" |
| S3's new tests | [8 fail](s3_tests_on_old_radio.txt) | 70 of 70 pass |
| `mutate_receipts.py`, 24 rules taken out one by one | – | each noticed |

**What it does not do.** PTT is not faster: 0.9 to 1.1 s stay, and a held key may have to be pressed again. A pulled cable or a slow program also ends the permission. Not covered: a key held during a computer's
packet or HD DATA burst, or after the last frame of a stream ([ROLE](../../../s3/ROLE.md)).

# Both halves together

`tests/fp31_timing/test_break_in_gateway.py` (S7): the real gateway process, a pseudo-terminal and the whole dedicated radio, in real time. The wire is cut while a voice message is on the air, and a text message waits behind it.

| Radio | Gateway | Result |
|---|---|---|
| old (`545f104f`) | any | the radio sends for the gateway again after the release |
| S3 `02ffb1fe` | S4 `f2720479` | the radio refuses, but the gateway still counts itself allowed and what waits is not held: the held key also stops the gateway's question about the result (`TimeoutError`) |
| S3 `02ffb1fe` | S4 `612dd400` | passes, with the key up at once and 3 s later, twice: nothing is sent, nothing is asked again, what waits is held, and goes out only after a new permission and a release by a person |

**Closed on the integration branch by S7's runs.** Not in candidate 2. HARDWARE: none; the key and the cable themselves are HW-R3 to HW-R5.
