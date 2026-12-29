<!-- SPDX-License-Identifier: MIT -->
# FP3.1: fourth integrated host candidate

2026-12-28. Owner: S7. **The source is `83e6afc93886c21ca086c97ae0d1b973089e3027`**, the second freeze. Commits after it on the branch are documents and evidence. What it means for the owner, on one page: [CANDIDATE_4_READINESS](CANDIDATE_4_READINESS.md).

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
| **S8-77** | P2 | gateway: the radio's answer counts only for the stream, or text packet, for which its number moved by exactly one. Before, a stream whose start the radio had missed took the "sent" of the one before | S4 |
| **S8-80** | P2 | Studio and the gateway: a text is "sent" only when the radio's packet number moved by exactly one **and** the radio says that this packet went out. Before, the SDK's messenger took any counted burst for its own | S4, for the owner |
| S8-78 | P3 | the manual says what "sent" means: transmitted through the last frame; single frames may be missing; no delivery receipt. No image changed | S3 |
| S4-23 | test | `test_search_and_conversations` sent while the simulated call before it was still on the air; seen on arm64 | S4 |

**`m17link-fp3-full` is no longer the same program as in candidates 1 to 3.** The way back is the image that is installed on the radios now (`5ea1b0d`), not what this profile builds today. `m17link-fp3-base` and every other profile outside the four build the same bytes as before.

**Not in it:** D-1, writing the codeplug, S5's research, and everything of Long Range Data. No LRD firmware or modem code is on this branch; only [its plan](lrd/README.md), as documents.

## Freezes that were rejected

| Source | Rejected because | Kind |
|---|---|---|
| `116966c2` | Session 8, during its review: **S8-77**. A voice message, or the second part of a long one, that never went on the air was "sent", the permission stayed and waiting texts went out; 4 of 4 again by S7, with both images. All ten workflows had passed: no test cut the start of a *second* stream. The gateway's fault is older; it could not show while the radio never said "sent" | product, S4 |

## Proof of S8-74

The real gateway process against the whole radio's own code, once with each image: `tests/fp31_timing/test_break_in_gateway.py`, 17 cases, HOST and SIMULATION. The order is that of the owner's request.

| | Asked for | Shown by |
|---|---|---|
| 1 | complete voice messages | one message of 2 s, one of 6 s and one of 20 s in three parts: `TRANSMITTED`. The image without the correction fails all three cases |
| 2 | the permission after a normal end | stays, and the gateway does not ask for it again |
| 3 | texts that wait | go out after a whole call. After every end that takes the permission they are held |
| 4 | the operator's key | at 0, 0.2, 0.5 and 3 s: not sent, permission ended, texts held |
| 5 | cable, starvation | cable pulled, the program stopped for a second, the program killed and started again: "delivery unknown" |
| 6 | cancel and time-out | "stop" and "inhibit" on the page, inhibit at the radio, the radio's time limit: "delivery unknown" |
| 7 | nothing by itself | in every case of 4 to 6 the gateway never asks for the permission; a call that was cut is not repeated, also not after a restart |
| – | S8-77 | the start of a second message, or of a long one's second part, is lost: "delivery unknown", permission ended, texts held, no third part. Fails without the correction |
| 8 | HD voice | a recorded message as HD LIVE is sent whole, the permission stays. The codec is a stand-in in this test: its licence is open. The radio's own HD tests are unchanged |
| 9 | both profiles | every case above with both |
| 10 | S8-62 | its cases are unchanged and pass |

**One difference between the images, as designed:** when the radio's own time limit or its operator's *inhibit* ends a call, `dedicated` keeps the permission, because it reports for itself, and a text that waited may follow once the radio allows sending again. With `fp3-full` the gateway ends the permission. Neither repeats the call that was cut.

In the radio alone, S3's `tests/fp3/test_stream_end.py`: whole, taken back, refused, starved, too long, cut at the last frame.
S3's four mutations of the new rule are noticed in both images, and the 24 others in `dedicated`.

**S7's check of S3's change before the merge** (`27d6167d`, `db68b74a`): read line by line; only one switch moves, to the line of `fp3-full`; S7's own build has the bytes S3 states; `fp3-base`, `preview-reliable` and `hd-ref` are byte for byte as before (the other frozen images: in CI); no limit, floor or test was lowered.
S3's old doubt, a new stream cancelled by the end of the old one, is closed by reading the source: the radio task outranks the host task and does not wait in between. **Not shown by a test with two real tasks.**

## Proof of S8-80: what Studio says about a text

**"Sent" is this radio's own transmission of this text. "Delivered" is the other station's receipt, and nothing else.** What cannot be known is "unknown whether it went out"; nothing is sent again by itself.
Two suites: S4's `tests/sdk/test_messenger_packet_result.py` with a made-up radio, and S7's `tests/fp31_timing/test_studio_messenger.py`, 10 cases, where Studio's real messenger talks to the whole radio's own code, once with each image. HOST and SIMULATION.

| The owner asked for | Shown by |
|---|---|
| unrelated transmissions | S7: the operator's own call; an earlier packet that waited in the radio for a free channel. S4: bursts of somebody else, one and five |
| counter progression | S4: number moved by one, by two, by forty, not at all. S7: three texts submitted at once go out one after the other |
| wraparound | S4: packet number 255 to 0, 32-bit counters |
| missed start | S7: the text never reaches the radio, with nothing, a call or another packet on the air meanwhile |
| concurrent activity | S4: another program on the same connection. S7: as above |
| disconnects | S7: cable pulled while it is sent; not repeated after it is back. S4: link lost and found, restart of the radio |
| stale responses | S4: a status read long ago; the result of the packet before |
| sent is not delivered | S7: without the receipt it stays "sent"; with it "delivered" |
| cut on the air | S7: at its start and in the middle not sent; after its end sent |

Without the correction 4 of S7's 10 cases fail with each image.
**Rest:** a radio whose firmware does not number its packets is never told "sent". Older firmware that numbers them but does not report their end (not the installed one, and none of FP3.1) is believed when it has taken the packet and counted a burst.

## Runs of the frozen source

`83e6afc93886c21ca086c97ae0d1b973089e3027`. Each run read job by job, not only by the state of its workflow.

| | Result |
|---|---|
| CI | **ten of ten workflows success**: [ci](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888276), [gateway-ci](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888172), [system-integration](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888270), [sdr-modem](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888320), [hddata](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888514), [datavoice](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888272), [fp3-kit](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888381), [fp31-s1-updater](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888239), [fp31-s2-studio](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888367), [fp31-s3-firmware](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888214) |
| 30 minutes | [52393921865](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393921865): success, 82 of 82 checks |
| Two hours | [52402911549](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52402911549): success, 48 of 48 checks |
| Firmware | four profiles, four equal CI builds each, equal to S7's two and to Session 8's own ([hashes](VALIDATION.md#firmware-builds)) |

**`gateway-ci` needed a second attempt.** In the first, job `sdr-modem` ([162065044670](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888172/job/162065044670)) was **cancelled** at its limit of 45 minutes: `actions/checkout` alone took 22 minutes. Its tests stood at 66 % without a failure. That is an interrupted run and not a pass. The owner re-ran this one job on the same source: [162104227699](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393888172/job/162104227699), success, 1,503 passed, 15 skipped, checkout 5 s. The other eight jobs are those of the first attempt. The skips: eleven need the firmware's source, one another job's set-up, one root, one a whole radio, one is covered by another file; the joint tests with the radio ran in `ci`, 17 of 17 and 10 of 10 with each image.

**Not in it:** S4's `c231f2c0`, which came after the freeze. It ends the rest named under S8-80 for older firmware. It goes in with the next change, if there is one.

## Firmware

| Profile | Flash, of 901,120 | RAM, of 211,456 | Since candidate 3 |
|---|---|---|---|
| `m17link-fp3-full` | 764,240 (84.81 %) | 177,280 (83.84 %) | S8-74: +88 / 0. **1,712 bytes left** under the 85 % line |
| `m17link-dedicated` | 689,124 (76.47 %) | 170,744 (80.75 %) | S8-74: +88 / +8 |
| `m17link-engineering` | 714,160 (79.25 %) | 172,240 (81.45 %) | S8-74: +88 / +8 |
| `m17link-fp3-base` | 710,828 (78.88 %) | 173,320 (81.97 %) | same program |

Free stack is the same as in candidate 3 for every task. SHA-256 of the frozen source: [VALIDATION](VALIDATION.md#firmware-builds).

## What stands between this and a radio

Unchanged, each needs the owner, none was started: **ST-02** on the owner's radio, **HW-G2** (DTR and RTS on the real cable), **fresh backups** of both radios and a rehearsed way back, **S8-37** (one real installation on the Pi). First installation: **NO-GO**.

Open, P3, none stops the candidate (S8): [S8-79](s8/CANDIDATE_4_REVIEW.md#s8-79) (one very expensive step in a map file; the computer's own clock far ahead at the first start; three missing tests), and counting a frame that was lost inside a stream as "sent with gaps" (S8-78), which would change the images.

Open on purpose: S8-02 and 04 (D-1), S8-05 (order in [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md)), S8-10's digest, S8-12 and 13 (writing the codeplug, which stays disabled). Known limits: [candidate 3's](CANDIDATE_3.md#known-limits).
