<!-- SPDX-License-Identifier: MIT -->
# FP3.1: third integrated host candidate

2026-12-27. Owner: S7. **Source: `66282144106323de48a1e575117f48908619d67c`** on `integration/field-preview-3.1`. Commits after it hold documents and evidence only.

**This is a candidate for tests on a computer and for Session 8's delta review. It is not a release, not approved for a radio, and nothing in it has run on a radio or a Raspberry Pi.**
Candidate 2, `08b389239e9d8e097c8372f0bfbeaf17540edb17`, stays as it is ([report](CANDIDATE_2.md)).

## State: a correction is needed

Session 8 has reviewed this source ([CANDIDATE_3_REVIEW](s8/CANDIDATE_3_REVIEW.md)): no P0, no P1, five new P2 (S8-62 to 66), seven P3 (S8-67 to 73). **S8-62 (P2) is confirmed by S7**: with the daily image `m17link-fp3-full` the gateway may transmit waiting texts right after the operator's key has ended its voice call ([evidence](evidence/s8-findings/S8-62/README.md)). S8-01 is therefore closed for `dedicated` and `engineering` only.
S8-22 (S8-63 to 67) and S7-7 (S8-68, 69) are not closed either. This source is **not accepted**, and its green runs stay what they are. The corrections need a new freeze with its own runs.

## What it is

Candidate 2 with corrections, and the coordinator's decision about locations. No new feature. **D-1 is not in it**, nor writing the codeplug, a staging area, the write gate or S5's research. [What was allowed in](CANDIDATE_3_DELTA.md#allowed-in).

| Part | What changed | Findings |
|---|---|---|
| Radio, `dedicated` and `engineering` only | a computer's call that ends for lack of data also ends that computer's permission to send | S8-01 |
| Gateway | the same on its side; Telegram in an Internet gap; consent taken back; port and lock rules | S8-01, 20, 21, 23, 24, 32 to 38, 53 |
| Updater | locks, the question before the port is opened, journal, second computer, full disk, packages, way back | S8-30, 40 to 52, 57 to 61 |
| Tools on the port | none writes to a port that another program holds; `st02.py` is excluded in writing | S8-31, 54, 55 |
| Studio, codeplug reader | timeslot, DCS, secrets, damaged tags; reading only | S8-10 (without the digest), 11, 14, 15, 16 |
| RF lab, maps | clocks, intervals, double counting, bad map files, labels | S8-25 to 29 |
| **Locations** | four switches, each on its own ([LOCATION_POLICY](LOCATION_POLICY.md)) | S8-22 |
| Research store, in no image and no program | a power cut in the first write of a new area | S7-7 |

**What a user will notice:** after an update, positions are shown live but **no longer stored, shared or exported** until each is switched on. Stored ones stay, are not deleted, and are shown as before while the display is on.

## Session 8's findings

56 findings, S8-01 to S8-61 with gaps. **All five P1 are closed.** Not closed:

| | Severity | Why | In the way of |
|---|---|---|---|
| **S8-62**, the rest of S8-01 | P2 | with `full` and `base` the permission can outlive the operator's key | the first computer transmission on hardware; corrected after this source, `8559bd0d` |
| S8-02, S8-04 | P2, P3 | belong to D-1 | a later candidate |
| S8-05 | P2 | the daily image cannot be checked with the project's memory test; order written into [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md) | ST-02 on hardware |
| S8-10, the digest | P2 | needs `radio_config` 2 (S2, S3) | writing the codeplug, which stays disabled |
| S8-12, S8-13 | P2 | recorded as gaps of staging | writing the codeplug |
| S8-37 | P2 | both halves are in; needs one real installation by the owner | installing on the Pi |

Closed by S7's own runs, **not yet looked at by Session 8 when this was written:** S8-03, 07, 11, 14, 15, 16, 21, 22, 24 to 29, 32 to 36, 38, 53 to 56, 61. Closed by Session 8 itself: S8-20, 23, 30, 31, 40 to 52, 57 to 60.
Line by line: [table](CANDIDATE_3_DELTA.md#session-8s-findings).

## The two failures at `bbfaff93`

`gateway-ci`, `browser`: "GPX export downloads" and "geojson export", 50 passed. **A consequence of the policy, not a product regression:** the export of coordinates is off until somebody allows it, the server answered 409 with the reason, and the pages and the tests did not know that yet.
Now the page explains it and offers no file. The browser tests first check that **nothing is exported by default**, switch the export on as an administrator would, by its name, and then make the old checks, unchanged. No default was changed. The job passes on this source, 52 of 52.

## Freezes that were rejected

| Source | Rejected because | Kind |
|---|---|---|
| `d2cd2c28` | 30 minutes, `storage` ([52146485162](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52146485162)), the other suites passed | existing defect of the research store, in candidate 2 too (S7-7) |
| `7bc02edc` | `ci` ([52150792576](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52150792576)): a receipt was read before the status that says "sent", which the product allows and the test did not. The path filters also started only one of ten workflows. **This line said "nothing failed" until Session 8 corrected it (S8-73)** | test; since then a freeze starts all workflows |
| `ff78f93d` | `gateway-ci` ([52151757415](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52151757415)): a clock was taken for a coordinate. `ci` ([52151757400](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52151757400)): a call did not start | tests (S7-8, S7-9) |
| `8ca22736` | `ci` ([52157550640](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52157550640)): the new test for S7-9 depended on the clock | test |
| `5f45b0c0` | `gateway-ci` ([52198972624](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52198972624)): the job `sdr-modem` was stopped at its limit of 30 minutes, 62 % done, nothing failed; it usually needs 23 to 24. `composite` red as in every freeze before | infrastructure, and a workflow that tested the wrong tree. Limit now 45 minutes; on `integration/**` `composite` tests the pushed commit and must pass. No product file changed |

Causes and evidence: [COORDINATION](COORDINATION.md). S7-9's cause in CI is **likely, not proven**. From `7bc02edc` to the candidate no product file changed. Their runs are not counted for it.

## CI

Every workflow of the repository on exactly `66282144`. **This line said "all green" until 2026-12-28, and that was wrong:** inside `system-integration` the job `composite` had failed; it was allowed to, so the workflow showed green.
It tested the product of `develop`, not this source: `develop` tells the Telegram user in other words that a text was acknowledged. The same suite on this source itself is a job of `ci` that must pass, and it did, 206 of 206. All other jobs are green:
[`ci`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162507259),
[`gateway-ci`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162507290) with the browser job,
[`sdr-modem`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162507249),
[`fp31-s1-updater`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162507321),
[`fp31-s2-studio`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162507438),
[`fp31-s3-firmware`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162507271),
[`system-integration`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162507324),
[`hddata`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162507250),
[`datavoice`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162507261),
[`fp3-kit`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162507275).

## Firmware

BUILD VERIFIED: two clean builds here and four in CI on two computers, equal bytes. Nothing was flashed or uploaded, and no image contains a codec.

| Profile | SHA-256 | Flash, of 901,120 | RAM, of 211,456 | Free stack: ui, input, host | Since candidate 2 |
|---|---|---|---|---|---|
| `m17link-fp3-full` | `3fcdfd5453da406bd2b0539162fcedc387c197d981772bf14354b44bcdcd5eee` | 764,152 (84.80 %) | 177,280 (83.84 %) | 636, 396, 1,252 | **same program** |
| `m17link-fp3-base` | `4b14b8a26ba4d5679b5889c01d94d00af7771bf85089861c8c2ff002cd73b7df` | 710,828 (78.88 %) | 173,320 (81.97 %) | 640, 396, 1,252 | **same program** |
| `m17link-dedicated` | `ae20002982203d6f067cbdced4254c83acd8bfaa5c0a1c144133d059b83065e8` | 689,036 (76.46 %) | 170,736 (80.74 %) | 1,148, 396, 1,256 | S8-01: +96 bytes |
| `m17link-engineering` | `77b17341f725449195b378f4458d2833827bcc4f64c30d7bb600715b878e1acf` | 714,072 (79.24 %) | 172,232 (81.45 %) | 1,148, 396, 1,256 | S8-01: +96 / +8 bytes |

"Same program": with one fixed time stamp the bytes are candidate 2's (`51ced300…`, `2d501647…`); compared in `fp31-s3-firmware`. The stack numbers are static estimates.

## Regression

HOST, SIMULATION, SYNTHETIC; S7's own run on `66282144`, one container, Python 3.13.

| Suite | Passed | Skipped |
|---|---|---|
| `gateway/tests` | 1,450 | 2 |
| `tests/sdk` · `tools` · `integration` | 558 · 175 · 171 | 0 |
| `tests/station_map` · `home_station` · `system` · `gateway` | 196 · 175 · 50 · 105 | 0 |
| `tests/sdr` · `hddata` | 182 · 315 | 1 · 2 |
| `tests/device_diagnostics` · `firmware_validation` | 83 · 34 | 0 |
| `tests/fp31` · `fp31_studio` · `fp31_firmware` · `fp31_timing` | 101 · 207 · 230 · 20 | 0 |
| `tests/fp31_integration` · `fp31_updater` | 107 · 329 | 0 · 1 |
| `tests/fp3`, a whole `dedicated` radio | 244 | 3 |
| `tests/system_integration` | 206, and 1 expected failure (G-5d) | 2 |

The skips are those of [candidate 2](CANDIDATE_2.md#regression): the private codec, Windows, trees of older firmware. `test_cps_writes_disabled` passes and was not edited. `mutate_receipts.py`: each of 25 rules taken out is noticed (run again on this source).

**Locations:** every GET route of the gateway in all 16 combinations of the switches, 3,520 answers, none wrong; [before the change 360 of 2,384 were](evidence/s8-22/README.md). An upgrade of a real database of candidate 2 deletes nothing.

## Endurance

SIMULATION and SYNTHETIC, on GitHub runners; not Raspberry Pi numbers. Every number was read in the artifact ([kept](evidence/README.md)).

| Length | Suites | Result |
|---|---|---|
| 30 minutes, [52162511192](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162511192) | `gateway`, `lease`, `apps`, `storage`, `sdr`, `firmware` | **pass**, nothing left unchecked. Vehicle story 28 of 28; 78 texts waiting at the kill, none sent by itself; no gap in 15,716 events; locations: 561 changes of a switch, 22 kills, 3,264 answers, 0 wrong, old points unchanged; SDR 839 of 839 texts, 154 of 154 voice |
| two hours, [52167652358](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52167652358) | `gateway`, `apps`, `sdr` | **pass**, nothing left unchecked. Vehicle story 28 of 28, 102 heartbeats, none missing; 200 texts waiting at the kill, none sent by itself; no gap in 59,073 events; locations: 2,252 changes of a switch, 88 kills, 12,804 answers, 0 wrong, old points unchanged; memory at most +0.9 MB/h; SDR 3,411 of 3,411 texts, 593 of 593 voice |

`lease` and `storage` ran 30 minutes, not two hours. The SDR times are lengths of signal, decoded faster than real time.
GitHub shows both runs under a temporary commit that adds only the request file `.fp31-validation.json` to the candidate; each job checked out and verified `66282144` itself.
Positions are not stored by default now, so the vehicle and load runs store none; storing is covered by the location run (6,864 points).

## Known limits

- **Local PTT is not immediate** during a computer's transmission: 0.9 to 1.1 s in simulation, and the key may have to be pressed again ([PTT_TIMING](PTT_TIMING.md)). S8-01 does not cover a packet or an HD DATA burst.
- A call for which the radio does not answer for about a second before it starts is not sent and not repeated by itself; a person sends it again. Right, and new only as a test (S7-9).
- Automatic does not become Gateway with today's gateway; that is D-1.
- The other limits are [candidate 2's](CANDIDATE_2.md#known-limits), except the RF lab's S6-7, 8 and 11, which are closed.
- S6's half of S8-22 was written by S7, because S6's session is stopped with four commits of its own that are not pushed.

## What stands between this and a radio

Each needs the owner; no session can do it. None was started.

1. **ST-02** on the owner's radio: who else writes the modem's memory. Until then nothing is written.
2. **HW-G2**: what DTR and RTS do on the real cable when a program opens the port.
3. **Fresh backups** of both radios, and the way back rehearsed.
4. **S8-37**: one real installation on the Pi.
5. Session 8's delta review of this source.

First installation: **NO-GO** ([HARDWARE_READINESS](s8/HARDWARE_READINESS.md), [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md)).
