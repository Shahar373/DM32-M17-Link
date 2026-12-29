<!-- SPDX-License-Identifier: MIT -->
# Which hardware step may come next

Session 8, 2026-12-26. Revision `08b389239e9d8e097c8372f0bfbeaf17540edb17`. **A recommendation. It authorises nothing**; each step needs the owner's own yes. Nothing of FP3.1 has run on a radio.

Radio A: handheld, data flash `852018`. Radio B: vehicle base, `ef4018`, on the Pi's CH340 cable. Both run FP3 from `5ea1b0d` by the owner's report.

**For candidate 3, `66282144`:** the order and the verdicts below stay. The software reasons named in steps 5 to 7 are closed, see [CANDIDATE_3_REVIEW](CANDIDATE_3_REVIEW.md#nine-verdicts). New: S8-62 before a computer transmits with the daily image.

**For the corrected source, `bc210b37`:** the same order and verdicts, see [part 2](CANDIDATE_3_REVIEW_2.md#nine-verdicts). S8-62 is closed. New: correct [S8-74](CANDIDATE_3_REVIEW_2.md#s8-74) before step 7, or the radio is written twice; no voice message through the gateway before that.

**For candidate 4, `116966c2`, and its correction `3f6d8c5f`:** the same order and verdicts, see [CANDIDATE_4_REVIEW](CANDIDATE_4_REVIEW.md#nine-verdicts). S8-74 is closed and no longer stands before step 7. `116966c2` itself is rejected for S8-77. **Use the second freeze, `83e6afc9`: accepted as the host candidate on 2026-12-29**; what stands before the first install is [listed there](CANDIDATE_4_REVIEW.md#before-the-first-install). Keep the image of source `5ea1b0d` with its hash: it is the way back, and an `fp3-full` built from the new source is not.

**Session 7's `docs/fp31/HARDWARE_ORDER.md`** (`5ca82c05`) puts the electrical check of the cable, my step 4, before the inspection. **I agree:** it is the safer order, because every later step opens that cable. The verdicts and conditions below stay.

**2026-12-29, radio A: [GATES_RADIO_A_REVIEW](GATES_RADIO_A_REVIEW.md) goes before this page.** ST-02 as written cannot run on any image (S8-81), and the first install no longer waits for it. Steps 3, 6 and 7 and the paragraph below the table are outdated by it.

## Order

| Step | What | Verdict | Before it |
|---|---|---|---|
| **1** | Read-only inspection | **CONDITIONAL GO** | the rules below |
| **2** | Fresh backup, checked | **CONDITIONAL GO**, with step 1 | the same, and a disk with room |
| **3** | ST-02 | **Radio B: CONDITIONAL GO** after step 2. **Radio A: NO-GO** until the owner approves A | below |
| **4** | Electrical check of cable and PTT | **CONDITIONAL GO** | dummy load; approval if anything may key |
| **5** | Gateway connection | **NO-GO** until step 4 | S8-33 repaired, or HW-G1 and G2 passed |
| **6** | Recovery rehearsal | **NO-GO** now | S8-40 to 43, 46, 48, 50; `m17link-fp3-full` written over itself and read back. A real interruption stays deferred, as the project decided |
| **7** | First controlled install | **NO-GO** now | steps 1 to 4 and 6; S8-48 |
| **8** | Audio | **NO-GO** until 7 | transmit approval, dummy loads |
| **9** | Pi acceptance | **NO-GO** until 5 | which deployment is on it; S8-20, 30, 31, 36, 37, 45, 47 |
| **10** | Field | **NO-GO** until 8 and 9 | S8-25 to 27 for any conclusion |

**ST-02 comes before the install.** It accepts the installed image only (`b880de69…`), and the daily FP3.1 image has no memory test at all (S8-05). Skipped now, it cannot be made up for on that image.

## 1. Read-only inspection

1. Gateway stopped, system unit **and** user unit; the cable **moved to a PC**. The tools take no lock (S8-31).
2. TX inhibit on and seen; antenna replaced by a dummy load. No step so far shows that opening the port does not key.
3. Tools: the kit's reads and `fw_identify`. **Not the updater**, not even `identify` (S8-41).
4. Radio idle. A read uses a buffer in modem memory, so it is read-only for the flash and not for the RAM: listen to the audio afterwards.
5. One radio at a time; one computer.

Record: application SHA-256 against `b880de69…`, both JEDEC numbers, calibration hash, capabilities, codec, role, TX inhibit, crash record.
**Stop** when the hash differs, two reads differ, or the transmit light comes on.

## 2. Backup

| Item | Good when |
|---|---|
| Configuration through CPS | opens again and lists what the radio shows |
| Data flash | two full reads, equal |
| Program flash | equals the image named |
| Copies | two places, neither in the repository: they hold keys and contacts |

The older dumps predate FP3's own writes. **A backup of the data flash cannot be written back by any tool of this project.** It is a record, not a way back.

## 3. ST-02

- The recorded condition "no setting written since install" is no longer true; the document says so. The result is then about today's state.
- FP3 already saves settings through the memory in question. ST-02 may find a fault that the radios have had all along: decide beforehand what follows from it.
- `st02.py` does not check which radio is connected, nor TX inhibit, and takes no lock: a person checks all three.
- It was run on a simulator only, 12 tests. It stays PARTIAL until the parts with a signal, which need transmit approval.

## 4. Cable and PTT

HW-G1 and G2, then PT-1 to PT-8. First with the radio **off**, measuring DTR, RTS and TXD at the plug, with three ways of opening: SDK (lowered before), gateway (raised, then lowered), flasher (left raised).
Add one case to HW-G5: operator holds PTT through a computer's call and releases **once**. By S8-01 the computer may then transmit again at once.

## 6 and 7. Recovery and first install

| Missing today | |
|---|---|
| A tested way back | `m17link-fp3-full` was reproduced and has the same program as the installed image. The way back was never run on a radio |
| Upgrade of settings | tested in simulation for `83e6afc9`, [both ways](CANDIDATE_4_REVIEW.md#the-settings-of-fp3-at-the-first-start), not on a radio; FP3's "handheld" becomes "automatic" |
| Which image | propose `engineering` first: same memory layout, and it can test itself |
| Which radio | the one whose loss hurts less. Not the vehicle base while it is the only gateway |
| Which computer | one PC, always the same (S8-44), its clock right (S8-42), not the Pi (S8-36) |
| A package | the updater cannot make one for FP3.1 (S8-48) |

Using the pinned flasher by hand avoids most of S8-40 to 50, but also gives up the updater's identity check, backup and journal. It was not reviewed as a procedure here, and it raises the same lines when it opens the port.

## Before any radio transmits

Stack and heap measured; decode under 32 ms blocks measured at least once under traffic, since K8's margin after an HD call is thin; PT-4 with a held key; approval for each radio, frequency and power.

## Prerequisites still missing

- [ ] Owner's yes for each step, for each radio
- [ ] Answer to "what is installed": hash, date, what was changed since
- [ ] Answer to "what runs on the Pi": system unit, or the `oldsdr` user unit
- [ ] Fresh backups of A and B
- [ ] Measured cable, or a three-wire one
- [ ] Dummy loads for both
- [ ] ST-02 on B, then on A
- [ ] S8-40 to 43, 46, 48 and 50 closed, with tests
- [ ] A rehearsed recovery
- [ ] For the Pi: S8-20 and S8-30 closed, or no Telegram duty and no direct updates
