<!-- SPDX-License-Identifier: MIT -->
# Evidence package for the independent technical review (Session 8)

Owner: S7. The reviewer should be fresh: read the source and run the checks **before** you read S7's conclusions, and disagree in writing.
Everything here is HOST, SIMULATION, SYNTHETIC or BUILD. **A successful host integration is not a hardware acceptance**, and the review cannot give one either.

## 0. The delta: candidate 3 against candidate 2

Sections 1 to 8 are the package of candidate 2, which was reviewed. For candidate 3:

| | |
|---|---|
| Source | `66282144106323de48a1e575117f48908619d67c`. Review exactly this commit |
| Against | `08b389239e9d8e097c8372f0bfbeaf17540edb17`: `git diff 08b38923 66282144`; the products without documents and tests: `git diff 08b38923 66282144 -- . ':!docs' ':!tests' ':!gateway/tests'` |
| Report, limits, rejected freezes | [CANDIDATE_3](CANDIDATE_3.md) |
| Allowed changes, findings line by line, checklist | [CANDIDATE_3_DELTA](CANDIDATE_3_DELTA.md) |
| Runs and digests | [VALIDATION](VALIDATION.md#the-third-candidate-66282144), originals in [evidence/66282144](evidence/README.md) |
| Before and after of each finding | [evidence/s8-findings](evidence/s8-findings/), [evidence/s8-22](evidence/s8-22/README.md) |

Asked of Session 8:

1. **The findings that only S7 has closed:** S8-01, 03, 07, 11, 14, 15, 16, 21, 22, 24 to 29, 32 to 36, 38, 53 to 56, 61.
2. **S8-22, and most of all S6's half of it** (`6bdb6981`): S7 wrote it, S7 tested it, and nobody else has read it. Find a view, a file, a log or a backup that shows or keeps a coordinate against its switch; or a switch that deletes.
3. **S8-01 with both halves:** an order of events in which the computer keeps its permission after the operator's key. Known as not covered: a packet, an HD DATA burst.
4. **S7's own test changes** `8ca22736` and `66282144`: is a weaker check in them? The location search now ignores the seconds of a time. The break-in test lets a person send again once, only after a named refusal with nothing on the air.
5. **S7-7** (`7bc02edc`): can someone else's data be taken for a torn header of ours, and be erased?
6. Is D-1, or any CPS writer, in it?

**S7 does not answer these for Session 8.** What S7 already doubts: the cause of S7-9 in CI is likely, not proven.

## 1. What is reviewed

| | |
|---|---|
| Source | `08b389239e9d8e097c8372f0bfbeaf17540edb17`, branch `integration/field-preview-3.1` |
| Report | [CANDIDATE_2](CANDIDATE_2.md) |
| Compared with | the first candidate `4f96ed84003a51c745efa3fafa8491527d93a10c` ([CANDIDATE](CANDIDATE.md)), kept as it was |
| Installed on both radios (owner's report) | `m17link-fp3-full`, source `5ea1b0df090e7ae4c049b717ee045ec7cbd926d8`, SHA-256 `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be` |
| Pins | RadioFoundry `56417e3e` and its toolchain ([upstream.lock](../../firmware/upstream.lock)); flashing program `a8941a69` |

```bash
git fetch origin integration/field-preview-3.1 && git checkout --detach 08b389239e9d8e097c8372f0bfbeaf17540edb17
```

## 2. Build it

Core library and programs (Python 3.11 or 3.12 in CI):

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j
```

Firmware. It only builds; nothing is flashed. Do not commit in between: the image carries the commit time of `HEAD`.

```bash
firmware/scripts/fetch_radiofoundry.sh && firmware/scripts/fetch_toolchain.sh
```

```bash
firmware/scripts/build_profiles.sh m17link-fp3-full m17link-dedicated m17link-engineering
```

```bash
sha256sum firmware/_work/pr/build/m17link-m17link-*/rfoundry_dm32.bin
```

The image contains no codec; the private codec files are not in the repository and are not needed for the review. Python packages per suite: `.github/workflows/ci.yml` and `gateway-ci.yml`.

## 3. Evidence, and where it is

| Question | Where |
|---|---|
| Feature matrix, builds, resources, regression, endurance, limits | [CANDIDATE_2](CANDIDATE_2.md) |
| Changes since the first candidate, commit by commit | [CANDIDATE_2](CANDIDATE_2.md#changes-since-the-first-candidate) |
| Endurance runs, clean and interrupted ones apart | [VALIDATION](VALIDATION.md) |
| Interfaces | [SHARED_CONTRACTS](SHARED_CONTRACTS.md), revision 5 |
| Local PTT in time | [PTT_TIMING](PTT_TIMING.md) |
| Resources of the firmware, step by step | [RESOURCE_BUDGET](RESOURCE_BUDGET.md), [s3/OPTIMIZATION](s3/OPTIMIZATION.md) |
| Updater: what can be recovered | [s1/FAILURE_MATRIX](s1/FAILURE_MATRIX.md), [UPDATER_REVIEW](UPDATER_REVIEW.md) |
| Write gate and staged writes | [s3/WRITE_GATE](s3/WRITE_GATE.md), [s3/STAGING](s3/STAGING.md) |
| Hardware plan | [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md), [ST02_CURRENT_STATE](ST02_CURRENT_STATE.md) |

## 4. Regression suites

Each folder in its own pytest process. Results of S7's run are in the candidate's report; a skip there has its reason.

| Suite | Needs besides the core library |
|---|---|
| `gateway/tests`, `tests/gateway`, `home_station`, `station_map`, `system`, `sdk`, `tools`, `sdr`, `hddata`, `integration` | Python packages; `integration`: Codec 2 (`tools/scripts/build_codec2.sh`) |
| `tests/system_integration` | `SI_TREE` = the checkout; then `tools/system_integration/guard.py`, which fails on an unexpected skip |
| `tests/fp31`, `fp31_studio`, `fp31_updater`, `fp31_integration`, `fp3_kit` | `M17LINK_RF_TOOL` = the pinned flashing program (simulated radio) |
| `tests/fp31_firmware`, `preview`, `fp31_timing`, `fp3` | `M17LINK_FW_TREE` = `firmware/_work/pr` after a build; `fp3` and `fp31_timing` also `tests/fp3/build_radio.sh` |
| 41 profiles, 39 of them byte for byte | workflow `fp31-s3-firmware` |

## 5. What depends on hardware

Assumptions that the code makes and that no simulation can show:

1. The PTT and the computer's data share one line, and a press during a computer's call ends it only for lack of data ([PTT_TIMING](PTT_TIMING.md), PT-1 to PT-8).
2. Opening the port does not key the radio; which of DTR, RTS and TXD do is not measured (HW-G1, HW-G2).
3. The codec keeps its time, and the stack margins, which are static estimates, hold at run time.
4. The modem memory that ST-02 is about is written by nobody else. Until it is measured, **no setting and no codeplug is written**.
5. The updater's timing and its write: the write was made to a simulated radio only. The 180 s target is not measured.
6. On the Pi: rights on the lock folders, start of the services, memory over a day.
7. Everything about range, voice quality, battery and heat.

## 6. Limits of recovery

| Case | What holds |
|---|---|
| Update stopped while writing | simulated only, and **deferred** on hardware. The job ends `recovery_required`, the gateway stays off, and a recovery is a new job with the known image |
| Written but not confirmed | `UNKNOWN`, never "done". A job that only reads can settle it |
| Radio does not start | needs the radio's own boot mode, a person and the cable; no wireless way |
| Gateway not back after a verified installation | says "firmware installed"; never advises to flash again |
| Codeplug write cut off | the installed way of writing leaves a mixture. The prototype says so while it has power; after a restart nothing remembers it |
| Staged writes | **not atomic**: five open gaps, no storage allocated |
| Going back to FP3 | `m17link-fp3-full` is the way back. The rollback on a real radio with this updater was not run |

## 7. Not verified

- Nothing of FP3.1 has run on a radio or a Raspberry Pi. What works in the installed FP3 is an owner's report.
- **Voice through the real codec was not run here**; the library is private. Two paths are simulated with units, not with speech.
- The radio, the gateway's radio and the updater's radio are separate simulations. No single simulation has all three.
- Automatic does not become Gateway with today's gateway (section 8, question 2).
- Endurance numbers are from a computer and GitHub runners, not from a Pi.
- S6-7, S6-8, S6-11 are open: RF lab results are not field evidence.

## 8. Questions for the reviewer

1. **Receipts** (C12): find an order of events in which both sides answer, or in which the radio answers although a condition is not met.
2. **The open rule:** should the radio own the receipts whenever the program has no permission to transmit? What would break?
3. **Restart:** can anything that waited before a restart, on the radio or the gateway, go on the air after it?
4. **Ownership of the port:** a program or an order of crashes by which two programs have the port open.
5. **Updater:** a path to "done" without a full read-back and a positive answer after the restart.
6. **Write gate** (prototype): a way to write the codeplug without the operator's own key. S7 found one that S3 had missed; look for the next.
7. **Tests:** which of them would still pass if the product were wrong? Remove a check and see. S7 found one late: the two-hour heartbeat check
   had passed on the text of a restart notice (S4-20 in [VALIDATION](VALIDATION.md#two-hours-after-the-first-candidate)).
8. **PTT_TIMING:** is the model of the line fair, and is the conclusion on the held key right?

Findings go to S7 with a file, a line, an order of events and a severity. Do not push to the integration branch.
**Outside the review:** flashing, transmitting, a real port, the Pi, a release, `main`.
