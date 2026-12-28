<!-- SPDX-License-Identifier: MIT -->
# FP3.1: third integrated host candidate

2026-12-28. Owner: S7. **Source: `bc210b37b2465fcbeb29774a0993a89e472ce5f1`** on `integration/field-preview-3.1`. Commits after it up to `22931d00` hold documents and evidence only; later ones begin the corrections of S8-74 to 76 and are **not** part of this candidate.

**This is a candidate for tests on a computer and for Session 8's delta review. It is not a release, not approved for a radio, and nothing in it has run on a radio or a Raspberry Pi.**
Candidate 2, `08b389239e9d8e097c8372f0bfbeaf17540edb17`, stays as it is ([report](CANDIDATE_2.md)).

## State: accepted as a host candidate, one finding named as open

Session 8, 2026-12-28: "The source can be accepted as host candidate, with S8-74 named as open. No P0 and no P1 is open" ([review, part 2](s8/CANDIDATE_3_REVIEW_2.md)). **That is not an approval for a radio or the Pi**; the first installation stays NO-GO.
Session 8 read every job of CI, both long runs and the image hashes itself. S8-62 to S8-73 are closed, S8-71 with a remainder.

New in this look:

| | | What it means | State |
|---|---|---|---|
| **[S8-74](evidence/s8-findings/S8-74/README.md)** | P2 | a complete voice message is reported as "delivery unknown"; with the daily image the gateway loses its permission after each one, and what waits is held; more than about 10 s never goes out whole. Safe side | correction ready on S3's branch, not merged. **To be in before any image is written to a radio** |
| [S8-75](s8/CANDIDATE_3_REVIEW_2.md#s8-75) | P3 | `dedicated`: a short key at the very end of a call is not remembered, waiting texts go out | corrected after this source |
| [S8-76](s8/CANDIDATE_3_REVIEW_2.md#s8-76) | P3 | five small remainders | corrected after this source |

Before it, `66282144` was candidate 3's source. Session 8 found S8-62 to S8-73 in it ([part 1](s8/CANDIDATE_3_REVIEW.md)); its runs are not counted for this source ([its report](https://github.com/Shahar373/DM32-M17-Link/blob/5f45b0c074f10207e3423eac32c9168d48238257/docs/fp31/CANDIDATE_3.md)).

## What it is

Candidate 2 with corrections, and the coordinator's decision about locations. No new feature. **D-1 is not in it**, nor writing the codeplug, a staging area, the write gate or S5's research. [What was allowed in](CANDIDATE_3_DELTA.md#allowed-in).

| Part | What changed | Findings |
|---|---|---|
| Radio, `dedicated` and `engineering` only | a computer's call that ends for lack of data also ends that computer's permission to send | S8-01 |
| Gateway | the same on its side; Telegram in an Internet gap; consent taken back; port and lock rules; the permission also ends after a short key with the daily radio | S8-01, 20, 21, 23, 24, 32 to 38, 53, 62 |
| Updater | locks, the question before the port is opened, journal, second computer, full disk, packages, way back | S8-30, 40 to 52, 57 to 61 |
| Tools on the port | none writes to a port that another program holds; `st02.py` is excluded in writing | S8-31, 54, 55 |
| Studio, codeplug reader | timeslot, DCS, secrets, damaged tags; reading only | S8-10 (without the digest), 11, 14, 15, 16 |
| RF lab, maps | clocks, intervals, double counting, bad map files, labels | S8-25 to 29, 70, 71 |
| **Locations** | four switches, each on its own ([LOCATION_POLICY](LOCATION_POLICY.md)); a station's own no holds on every route, in backups and at once | S8-22, 63 to 67 |
| Research store, in no image and no program | power cuts while its header is written; foreign data is not erased | S7-7, S8-68, 69 |

**What a user will notice:** after an update, positions are shown live but **no longer stored, shared or exported** until each is switched on. Stored ones stay, are not deleted, and are shown as before while the display is on.

## Session 8's findings

S8-01 to S8-76, with gaps. **All five P1 are closed.** Open besides S8-74 to 76, on purpose:

| | Severity | Why | In the way of |
|---|---|---|---|
| S8-02, S8-04 | P2, P3 | belong to D-1 | a later candidate |
| S8-05 | P2 | the daily image cannot be checked with the project's memory test; order written into [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md) | ST-02 on hardware |
| S8-10, the digest | P2 | needs `radio_config` 2 (S2, S3) | writing the codeplug, which stays disabled |
| S8-12, S8-13 | P2 | recorded as gaps of staging | writing the codeplug |
| S8-37 | P2 | both halves are in; needs one real installation by the owner | installing on the Pi |

**Closed by S7's runs and by Session 8:** S8-62 to S8-73. S7 ran Session 8's own scripts and its surviving changes of the code again. One of those changes is still not noticed by a test: "one slowed chat delays the others to the next pass" (S8-53), a delay only.
Corrected earlier, closed by S7's runs before Session 8's review of `66282144`: S8-03, 07, 11, 14, 15, 16, 21, 22, 24 to 29, 32 to 36, 38, 53 to 56, 61. Closed by Session 8 itself: S8-20, 23, 30, 31, 40 to 52, 57 to 60.
Line by line: [table](CANDIDATE_3_DELTA.md#session-8s-findings).

## The two failures at `bbfaff93`

`gateway-ci`, `browser`: "GPX export downloads" and "geojson export", 50 passed. **A consequence of the policy, not a product regression:** the export of coordinates is off until somebody allows it, the server answered 409 with the reason, and the pages and the tests did not know that yet.
Now the page explains it and offers no file. The browser tests first check that **nothing is exported by default**, switch the export on as an administrator would, by its name, and then make the old checks, unchanged. No default was changed. The job passes on this source.

## Freezes that were rejected

| Source | Rejected because | Kind |
|---|---|---|
| `d2cd2c28` | 30 minutes, `storage` ([52146485162](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52146485162)), the other suites passed | existing defect of the research store, in candidate 2 too (S7-7) |
| `7bc02edc` | `ci` ([52150792576](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52150792576)): a receipt was read before the status that says "sent", which the product allows and the test did not. The path filters also started only one of ten workflows. **This line said "nothing failed" until Session 8 corrected it (S8-73)** | test; since then a freeze starts all workflows |
| `ff78f93d` | `gateway-ci` ([52151757415](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52151757415)): a clock was taken for a coordinate. `ci` ([52151757400](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52151757400)): a call did not start | tests (S7-8, S7-9) |
| `8ca22736` | `ci` ([52157550640](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52157550640)): the new test for S7-9 depended on the clock | test |
| `66282144` | Session 8's review: S8-62 to S8-73. Its CI and long runs had passed, except `composite`, which this report first hid (below) | product corrections |
| `5f45b0c0` | `gateway-ci` ([52198972624](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52198972624)): the job `sdr-modem` was stopped at its limit of 30 minutes, 62 % done, nothing failed; it usually needs 23 to 24. `composite` red as in every freeze before | infrastructure, and a workflow that tested the wrong tree. Limit now 45 minutes; on `integration/**` `composite` tests the pushed commit and must pass. No product file changed |

Causes and evidence: [COORDINATION](COORDINATION.md). S7-9's cause in CI is **likely, not proven**. The runs of rejected freezes are not counted for the candidate.

## CI

Every workflow of the repository on exactly `bc210b37`, **read job by job**. Every job succeeded; `sdr-modem-extended`, a weekly suite, is skipped on a push:
[`ci`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205627089),
[`gateway-ci`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205627074),
[`sdr-modem`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205627080),
[`fp31-s1-updater`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205626919),
[`fp31-s2-studio`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205626917),
[`fp31-s3-firmware`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205626927),
[`system-integration`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205626956),
[`hddata`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205627064),
[`datavoice`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205626904),
[`fp3-kit`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205627067).

**A correction of S7's own report.** For `66282144` this page said "all green", and that was wrong. Inside `system-integration` the job `composite` had failed, in seven runs in a row; it was allowed to, so the workflow showed green, and S7 had read only the workflows.
The job tested `develop`'s product with this branch's tests, and the two word one Telegram text differently: no regression of the candidate. The same suite on the source itself is a job of `ci` and passed each time. Now `composite` tests the pushed commit and must pass.

## Firmware

BUILD VERIFIED: two clean builds here and four in CI on two computers, equal bytes. Nothing was flashed or uploaded, and no image contains a codec.

| Profile | SHA-256 | Flash, of 901,120 | RAM, of 211,456 | Free stack: ui, input, host | Since candidate 2 |
|---|---|---|---|---|---|
| `m17link-fp3-full` | `398d376096c71bad08fa127fb6df3d52d19c026500582e1163283bdba66a6404` | 764,152 (84.80 %) | 177,280 (83.84 %) | 636, 396, 1,252 | **same program** |
| `m17link-fp3-base` | `71f031eab8c41c2caf628b2202dfe16bc407de6f80d538d1fb5dd8f3acdea81b` | 710,828 (78.88 %) | 173,320 (81.97 %) | 640, 396, 1,252 | **same program** |
| `m17link-dedicated` | `24274f23459ea25f6639780d9f1ef156e0e757c4468dfec7ef5935c9d6a60a3b` | 689,036 (76.46 %) | 170,736 (80.74 %) | 1,148, 396, 1,256 | S8-01: +96 bytes |
| `m17link-engineering` | `7d69a4fb47d4dd01c232825d9f27431c47cdbda1363d5d408a267ade3d3c4064` | 714,072 (79.24 %) | 172,232 (81.45 %) | 1,148, 396, 1,256 | S8-01: +96 / +8 bytes |

"Same program": with one fixed time stamp the bytes are candidate 2's (`51ced300…`, `2d501647…`); compared in `fp31-s3-firmware`. The stack numbers are static estimates. No firmware or core file changed since `66282144`; the digests differ from its digests by the time of the commit.

## Regression

HOST, SIMULATION, SYNTHETIC; S7's own run, one container, Python 3.13. The upper part ran on `5f45b0c0`, whose product files and tests are those of the source (between them: two workflows, the script that builds CI's tree, documents); the firmware suites on the source itself.

| Suite | Passed | Skipped |
|---|---|---|
| `gateway/tests` | 1,497 | 2 |
| `tests/sdk` · `tools` · `integration` | 559 · 175 · 171 | 0 |
| `tests/station_map` · `home_station` · `system` · `gateway` | 202 · 175 · 50 · 108 | 0 |
| `tests/sdr` · `hddata` · `storage` | 183 · 315 · 40 | 1 · 2 · 0 |
| `tests/fp31` · `fp31_studio` · `fp31_integration` · `fp31_updater` | 101 · 210 · 107 · 329 | 0 · 0 · 0 · 1 |
| `tests/system_integration`, the tree itself | 206, and 1 expected failure (G-5d) | 2 |
| the gateway's process with a whole radio, S8-62 | 4 with `full`, 4 with `dedicated` | 0 |
| `tests/device_diagnostics` · `firmware_validation` · `fp31_firmware` | 83 · 34 · 230 | 0 |
| `tests/fp31_timing`, a whole `full` radio | 22 | 0 |
| `tests/fp3`, a whole `dedicated` radio | 244 | 3 |

The skips are those of [candidate 2](CANDIDATE_2.md#regression): the private codec, Windows, trees of older firmware. `test_cps_writes_disabled` passes and was not edited. `mutate_receipts.py`: each of 25 rules taken out is noticed (run again on this source).

**Locations:** every GET route of the gateway in all 16 combinations of the switches, 3,520 answers, none wrong; Session 8's own location scripts find nothing any more either. [Before the change 360 of 2,384 were](evidence/s8-22/README.md). An upgrade of a real database of candidate 2 deletes nothing.

## Endurance

SIMULATION and SYNTHETIC, on GitHub runners; not Raspberry Pi numbers. Every number was read in the artifact ([kept](evidence/README.md)).

| Length | Suites | Result |
|---|---|---|
| 30 minutes, [52205670357](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205670357) | `gateway`, `lease`, `apps`, `storage`, `sdr`, `firmware` | **pass**, nothing left unchecked. Vehicle story 28 of 28, 44 heartbeats, none missing; 78 texts waiting at the kill, none sent by itself; no gap in 15,614 events; locations: 561 changes of a switch, 22 kills, 3,264 answers, 0 wrong, old points unchanged; SDR 839 of 839 texts, 154 of 154 voice |
| two hours, [52211576340](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52211576340) | `gateway`, `apps`, `sdr` | **pass**, nothing left unchecked. Vehicle story 28 of 28, 102 heartbeats, none missing; 200 texts waiting at the kill, none sent by itself; no gap in 59,274 events; locations: 2,264 changes of a switch, 89 kills, 12,864 answers, 0 wrong, old points unchanged; memory at most +2.1 MB/h; SDR 3,411 of 3,411 texts, 593 of 593 voice, no false decode |

`lease` and `storage` ran 30 minutes, not two hours. The SDR times are lengths of signal, decoded faster than real time.
GitHub shows both runs under a temporary commit that adds only the request file `.fp31-validation.json` to the candidate; each job checked out and verified `bc210b37` itself.
Positions are not stored by default now, so the vehicle and load runs store none; storing is covered by the location run (6,888 points).

## Known limits

- **Local PTT is not immediate** during a computer's transmission: 0.9 to 1.1 s in simulation, and the key may have to be pressed again ([PTT_TIMING](PTT_TIMING.md)). S8-01 does not cover a packet or an HD DATA burst.
- A call for which the radio does not answer for about a second before it starts is not sent and not repeated by itself; a person sends it again. Right, and new only as a test (S7-9).
- Automatic does not become Gateway with today's gateway; that is D-1.
- The other limits are [candidate 2's](CANDIDATE_2.md#known-limits), except the RF lab's S6-7, 8 and 11, which are closed.
- Locations: events that are still in memory can reach a reconnecting page after a station has said no, and coordinates that a person types into free text in an unusual form are not recognized ([LOCATION_POLICY](LOCATION_POLICY.md)). Session 8: P3, does not stop the candidate.
- S6's half of S8-22, and its S8-70 and 71, were written by S7, because S6's session is stopped with four commits of its own that are not pushed.

## What stands between this and a radio

Each needs the owner; no session can do it. None was started.

1. **ST-02** on the owner's radio: who else writes the modem's memory. Until then nothing is written.
2. **HW-G2**: what DTR and RTS do on the real cable when a program opens the port.
3. **Fresh backups** of both radios, and the way back rehearsed.
4. **S8-37**: one real installation on the Pi.
5. **S8-74 corrected**, in a source with its own runs and Session 8's look; otherwise the radios are written twice.

First installation: **NO-GO** ([HARDWARE_READINESS](s8/HARDWARE_READINESS.md), [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md)).
