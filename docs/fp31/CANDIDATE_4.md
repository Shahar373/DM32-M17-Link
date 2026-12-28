<!-- SPDX-License-Identifier: MIT -->
# FP3.1: fourth integrated host candidate

2026-12-28. Owner: S7. The source is the commit on `integration/field-preview-3.1` that carries "candidate 4" in [`CANDIDATE_REVISION`](CANDIDATE_REVISION). Its exact hash, CI and long runs are entered here after they have ended.

**A candidate for tests on a computer. Not a release, not approved for a radio; nothing in it has run on a radio or a Raspberry Pi.**
Candidate 3, `bc210b37b2465fcbeb29774a0993a89e472ce5f1`, stays as it is ([report](CANDIDATE_3.md)).

## Why there is a fourth

Session 8 accepted candidate 3 with S8-74 open. The owner approved its correction on 2026-12-28 for **both** firmware profiles, `m17link-fp3-full` and `m17link-dedicated`. A changed image needs its own source, runs and review.

## What changed since candidate 3

Corrections only. No new feature, no new contract revision (6), no new setting.

| Finding | | Correction | Owner |
|---|---|---|---|
| [S8-74](evidence/s8-findings/S8-74/README.md) | P2 | the radio says "sent" for a computer's M17 stream that went out to its last frame, and only for that ([STREAM_END](s3/STREAM_END.md)). In `fp3-full` and what derives from it: `dedicated`, `engineering`, `dedicated-gate` | S3 |
| [S8-75](s8/CANDIDATE_3_REVIEW_2.md#s8-75) | P3 | gateway: with no result at all from the radio the permission ends with every radio, `dedicated` too | S4 |
| [S8-76](s8/CANDIDATE_3_REVIEW_2.md#s8-76) | P3 | five small remainders | S4, S7 |
| S4-23 | test | `test_search_and_conversations` sent while the simulated call before it was still on the air; seen on arm64 | S4 |

**`m17link-fp3-full` is no longer the same program as in candidates 1 to 3.** The way back is the image that is installed on the radios now (`5ea1b0d`), not what this profile builds today. `m17link-fp3-base` and every other profile outside the four build the same bytes as before.

**Not in it:** D-1, writing the codeplug, S5's research, and everything of Long Range Data. No LRD firmware or modem code is on this branch; only [its plan](lrd/README.md), as documents.

## Proof of S8-74

The real gateway process against the whole radio's own code, once with each image: `tests/fp31_timing/test_break_in_gateway.py`, 15 cases, HOST and SIMULATION. The order is that of the owner's request.

| | Asked for | Shown by |
|---|---|---|
| 1 | complete voice messages | one message of 2 s, one of 6 s and one of 20 s in three parts: `TRANSMITTED`. The image without the correction fails all three cases |
| 2 | the permission after a normal end | stays, and the gateway does not ask for it again |
| 3 | texts that wait | go out after a whole call. After every end that takes the permission they are held |
| 4 | the operator's key | at 0, 0.2, 0.5 and 3 s: not sent, permission ended, texts held |
| 5 | cable, starvation | cable pulled, the program stopped for a second, the program killed and started again: "delivery unknown" |
| 6 | cancel and time-out | "stop" and "inhibit" on the page, inhibit at the radio, the radio's time limit: "delivery unknown" |
| 7 | nothing by itself | in every case of 4 to 6 the gateway never asks for the permission; a call that was cut is not repeated, also not after a restart |
| 8 | HD voice | a recorded message as HD LIVE is sent whole, the permission stays. The codec is a stand-in in this test: its licence is open. The radio's own HD tests are unchanged |
| 9 | both profiles | every case above with both |
| 10 | S8-62 | its cases are unchanged and pass |

**One difference between the images, as designed:** when the radio's own time limit or its operator's *inhibit* ends a call, `dedicated` keeps the permission, because it reports for itself, and a text that waited may follow once the radio allows sending again. With `fp3-full` the gateway ends the permission. Neither repeats the call that was cut.

In the radio alone, S3's `tests/fp3/test_stream_end.py`: whole, taken back, refused, starved, too long, cut at the last frame.
