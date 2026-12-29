<!-- SPDX-License-Identifier: MIT -->
# Radio A (SHAHAR-1): plan for the first FP3.1 installation

S7, 2026-12-29. **The owner approved this plan in principle on 2026-12-29: the plan only. No connection, flashing or transmission is approved.** Radio B (SHAHARG1) stays the vehicle gateway on FP3 and is not touched.
Source: `83e6afc93886c21ca086c97ae0d1b973089e3027`. Session 8's answers: [GATES_RADIO_A_REVIEW](s8/GATES_RADIO_A_REVIEW.md).

## The owner's conditions for the first installation

Decision of 2026-12-29: one controlled installation of `m17link-engineering` on radio A may come before the parts of ST-02 that need a signal. **All of these first:**

| | Condition | Shown by |
|---|---|---|
| 1 | the way back's image verified, `b880de69…` | `5_FIND_RECOVERY_FILE.bat` |
| 2 | two independent copies of it | the owner; the same tool on both |
| 3 | HW-G2 passed | the report of the [HW-G2 package](bench-packages/README.md) |
| 4 | a suitable dummy load | the owner |
| 5 | TX inhibit on and verified | the radio's screen, and control 1 of HW-G2 |
| 6 | it is radio A | label, call sign, calibration page at `0x0B3000`, serial number |
| 7 | both memories read twice, equal and fresh | the FP3 kit's backup in a **new** folder ([below](#radio-as-fresh-backup)); the ST-02 package checks it again |
| 8 | ST-02 by reading: `idle`, `hd_selftest`, `soft_reset` all PASS | the report of the [ST-02 package](bench-packages/README.md) |
| 9 | no failed or contradictory memory observation | the same reports, and review |
| 10 | the exact frozen image, `94be9319…` | the updater's check of the full digest |
| 11 | a separate written yes right before the installation | the owner |

**This is stricter than Session 8's minimum**, which does not ask for ST-02 before the install. The owner's condition holds: 5 below comes before 7, and is not optional.
The rehearsal of the way back and the second installation (step 8) need their own approval. Full ST-02 stays required before daily use, channel edits, codeplug writes and `m17link-dedicated`. Radio B is not touched.

## Order

| | Step | Dummy load | Written to the radio | Can start |
|---|---|---|---|---|
| 1 | `b880de69…` found, read, in two places | no | – | **now** |
| 2 | Look at the radio's own screens: version, call sign, role, TX inhibit. No cable, no PTT | no | one setting, if the inhibit has to be switched on | with the owner's yes |
| 3 | The cable's check ([gates](GATES_REASSESSMENT.md)) | **yes** | – | own approval, and a dummy load. Program packed |
| 4 | Identity (JEDEC `852018`, calibration page, codec 049), both memories twice and equal, channels through CPS | yes | – | after 3 |
| 5 | ST-02 by reading, on today's image: **a condition for 7**. A FAIL stops everything | yes | – | after 4, own approval. Program packed |
| 6 | `import-fp3` of the installed package and its approval (S8-60); update to the same version | yes | 0 sectors | after 4 |
| 7 | **Install `m17link-engineering`**, check | yes | 187 of 220 sectors | all eleven conditions, the last one right before |
| 8 | Back to `b880de69…`, check, forward again | yes | twice 187 | own approval |
| 9 | ST-02 by reading with signals; then `m17link-dedicated` | yes | | own approval |

**In every step on a radio that is on: a red and green flash of the lamp that nobody caused stops the work.** Step 7: updater and its data both on `C:`, started once before that day (S8-82).

TX inhibit stays on from 3 to the end of 8. No channel edit and no CPS write in that time. "No settings write" cannot be promised: the radio saves channel, zone and volume by itself.
Record first, by the owner: which cable and PC installed FP3 on A, and what changed on it since.

## Radio A's fresh backup

Step 4, after HW-G2 has passed and with its own yes. The FP3 kit never writes over a read, and `C:\dm32\backup` should hold A's backup from before FP3, the only one with the maker's firmware. **It is not moved, renamed or deleted.** The new reads go into a new folder that first gets a copy of the kit's `RadioFoundry`:

```bash
robocopy C:\dm32\RadioFoundry C:\dm32-a-fp31\RadioFoundry /E /NFL /NDL /NJH
```

Then `FP3.bat read --radio A --root C:\dm32-a-fp31 --port COM4 --what read1 --run`, the radio off and on, the same with `read2`, and `FP3.bat backup --radio A --root C:\dm32-a-fp31`: BACKUP PASS. The kit's `identify` looks for the maker's firmware and fails on this backup, which holds FP3; the ST-02 package checks image and calibration page instead. In Hebrew, step by step: [guide](bench-packages/st02/BACKUP_RADIO_A_HE.html). Tried on the kit's simulator only.

**A FAIL of HW-G2 or ST-02 is cleared by the review only, in writing, naming the report.**

## ST-02 for radio A

**Eligible in principle, on its own approval. `st02.py` can run on neither radio** ([S8-81](s8/GATES_RADIO_A_REVIEW.md#s8-81)): `CONFIG_M17LINK_TX_GUARD` refuses every memory write from the cable, in the installed image and in every FP3.1 image. S7 confirmed it in the source of `5ea1b0df` and against its C code. **The guard stays.** The replacement only reads and compares: [bench-drafts/st02_read.py](bench-drafts/README.md). Session 8 finds it fit: CONDITIONAL GO for A's three parts without a signal, after the cable's check, on a dummy load, inhibit on, with fresh backups and the owner's own written yes.

| Parts | Nature |
|---|---|
| `idle`, `hd_selftest`, `soft_reset` | no signal, no transmission; the last restarts the radio once. In `hd_selftest` the operator runs the self-test ten times: a run is finished when all four rows show a result again, the percentage never comes to 100 (S8-90) |
| `fm_rx`, `dmr_rx` | receive only, a signal that is on the air. With the dummy load on they will hardly receive; an antenna only after the cable's check and with its own yes |
| `m17_3200_rx`, `m17_1600_rx`, `hd_live_rx`, `hd_data_rx` | radio A receives, but **another station has to transmit**: a transmit approval |
| `after_tx` | radio A transmits: the transmit stage |

`st02.py` was never "read-only": it wrote a pattern into RAM. The draft writes nothing.

**PARTIAL: the owner's decision, 2026-12-29**

> The three parts without a signal have to PASS before the one engineering installation on radio A. The parts with a signal may still be open then.
> A PARTIAL ST-02 is **not** enough for daily use, channel edits, CPS writes, radio B, or a release. There all receiving parts are needed.
> A FAIL in any part stops everything.

Reason: the installation runs from the boot ROM's stub in ordinary RAM, compares each sector and reads everything back; it does not use the memory that ST-02 looks at. Session 8 has withdrawn "ST-02 before the install" as a necessity; the owner keeps its three parts without a signal as a condition.

## Which image

**`m17link-engineering` first, `m17link-dedicated` afterwards on the same radio.** Session 8 agrees.

| | `engineering` | `dedicated` | new `fp3-full` |
|---|---|---|---|
| SHA-256 | `94be9319e5532a4fb8fbaf59fac1957b36eb023aeea3e217d8b1ac54268041b2` | `210b4403eeaf18e6514046808ddf3e8acd092a4f3704e7c7093a8c6adfc9e0fe` | `612b76f27b3d307e0c0e3950698e150b2ce665079c62b28f4b1eacdfa7ce11cf` |
| Bytes | 714,160 | 689,124 | 764,240 |
| HD voice (IMBE), HD DATA, M17 voice, messages, DMR voice | kept | kept | kept |
| GPS and position | kept, with the satellite page | kept, without that page | kept, with the page |
| Gateway | automatic role, operator's PTT first | the same | FP3's manual role |
| Menus | Hebrew, four entries | the same | as today, with English |
| Lost against today | English, broadcast FM, signalling tones, crash report over DMR, DMR data (a position sent by DMR) | the same, and the satellite page, Audio Test, HD self-test, memory reads | nothing; none of FP3.1's gains either |
| Diagnostics | HD self-test, Audio Test, memory **reads** | counters | as `engineering` |
| Free under the 85 % line | 51,792 bytes | 76,828 bytes | 1,712 bytes |
| For | first installation, bench | daily use after acceptance | not proposed |

- The losses need the owner's written yes. DMR texts were off in FP3 already.
- "Handheld" becomes "automatic": a computer on the cable may take the gateway role, without any permission to transmit.
- A stored "English" shows as Hebrew and is English again after going back (SOURCE, not seen on a screen).
- FP3's stored settings are read by `engineering`, and back (SIMULATION, S8).
- **Correction:** earlier pages say `engineering` has memory writes. It has reads only.
- `fp3-full` of candidate 4 is **not** the way back. That is `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be` alone.

## The approval to write, when its time comes

One radio (A), one step, one day, one PC, the image's full SHA-256, and "I accept the losses listed". An approval for step 7 does not cover step 8.
