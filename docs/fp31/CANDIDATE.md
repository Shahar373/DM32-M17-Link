<!-- SPDX-License-Identifier: MIT -->
# FP3.1: first integrated host candidate

2026-12-25. Owner: S7. **Source: `4f96ed84003a51c745efa3fafa8491527d93a10c`** on `integration/field-preview-3.1`. Commits after it change only documents, CI and the test harness.

**This is a candidate for tests on a computer. It is not a release, not approved for a radio, and nothing in it has run on a radio or a Raspberry Pi.**

## What is in it

| Part | Source | State |
|---|---|---|
| Firmware updater: engine, Windows window, Pi agent, 17 fault scenarios | S1 `c4346a12` | HOST, SIMULATION |
| Studio and CPS; read-only codeplug reader against simulated memory | S2 `ba09049e` | HOST, SYNTHETIC |
| Profiles `m17link-dedicated`, `m17link-engineering`; `m17link-fp3-base` builds again | S3 `9c7f5958` | BUILD, SIMULATION |
| One lock rule for every program on the radio's port; leases with generations | S4 `d933e808` | HOST |
| RF lab, range test, map package check | S6 `5d328533` | SYNTHETIC |

| Left out | Why |
|---|---|
| Write gate on the radio, S3 `3ae19d5c`; the staging study | separate review. **No image here can write a codeplug on request, and no storage is allocated on a radio** |
| S4's later web work, `52925811` | separate package; so the updater's page exists and has no menu entry |
| Adaptive link, S5 | research, isolated |
| Remote privileged configuration | design work; needs an authorization that can be trusted |

## Contracts

`fp31-contracts 4` ([SHARED_CONTRACTS](SHARED_CONTRACTS.md)), additive. The gateway reports `contracts.fp31 = 2`, which is what a managed update and a managed CPS need. S1 uses the outcomes of
revision 3 (`firmware_installed`, `gateway_next`, five status lines). An older gateway or an unknown answer is refused, not guessed. FP3 as installed keeps working with these programs (host contract revision 4).

## Firmware builds

BUILD VERIFIED. Two clean builds of each on one computer gave equal bytes; for the first three, two CI runners built them again and got the same SHA-256 ([run](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51793380200)). Built with the commit time of the candidate; nothing was flashed or uploaded, and no image contains the codec.

| Profile | SHA-256 | Flash, of 901,120 | RAM, of 211,456 | Free stack: ui, input, host |
|---|---|---|---|---|
| `m17link-fp3-full` | `bcaa3297d708da344687f635c8017142a08282dd1a7bd8963e3b35f9aafac4c1` | 764,152 (84.80 %) | 177,280 (83.84 %) | 636, 396, 1,252 |
| `m17link-dedicated` | `9fd097ec53233dbd3ad5599597e2f7c7162408e5acdaf9653a30733c5dda2daa` | 688,756 (76.43 %) | 170,712 (80.73 %) | 1,148, 396, 1,256 |
| `m17link-engineering` | `a40c70589982f2a85753407ba23916f9d9660a6cfa64c13edf9897123262d075` | 713,796 (79.21 %) | 172,200 (81.44 %) | 1,148, 396, 1,256 |
| `m17link-fp3-base` | `980a327995e3bbf9ca13753cfd3c6b8f43b65879d8dd40655eccc7fbd94147a9` | 710,828 (78.88 %) | 173,320 (81.97 %) | 640, 396, 1,252 |

- The stack gate passes for the four. The numbers are static estimates.
- **`full` is the installed firmware:** built with the same fixed time stamp, its bytes are those of the tree before S3's change (`51ced300…8d80`). It differs from the installed `b880de69…` by the time stamp of the
  commit; the installed one was reproduced from its own source `5ea1b0df` ([VALIDATION](VALIDATION.md#firmware-builds)).
- **S3-1 is closed at its cause.** All 41 profiles were built at `910c6d51`; for the 39 outside FP3.1's two, a byte check now runs in CI. S7 compared 5 of them again here.

## Regression

HOST, SIMULATION, SYNTHETIC. On the candidate, in one container (Python 3.13); CI uses 3.11 and 3.12.

| Suite | Passed | Skipped |
|---|---|---|
| `gateway/tests` | 1,192 | 12 (a) |
| `tests/sdk` · `tools` · `integration` | 557 · 174 · 168 | 0 · 1 · 3 (b) |
| `tests/station_map` · `home_station` · `system` · `gateway` | 177 · 145 · 50 · 105 | 0 |
| `tests/sdr` · `hddata` · `device_diagnostics` · `firmware_validation` | 174 · 311 · 83 · 33 | 1 · 2 · 0 · 1 (b) |
| `tests/fp31_integration`: 17 updater scenarios, one program at a time | 80 | **0** |
| `tests/fp31_updater` | 233 | 1 (c) |
| `tests/fp31` · `fp31_studio` | 66 · 139 | 0 |
| `tests/fp31_firmware`, with a prepared firmware tree | 154 | **0** |
| `tests/fp3`, a whole radio in one process: `dedicated` · `full` | 251 · 230 | 1 · 2 (b) |
| `tests/fp3_kit` · `preview`, with the pinned upstream | 168 · 192 | **0** |
| S2's reader against the firmware's own codeplug code | 5 | **0** |
| SDR against the real gateway (`c3ac711f`, no later change there) | 73 | **0** |
| C tests (`ctest`) | 38 | 0 |

## Skipped tests

No mandatory case is left unrun:

- (a) Eleven need a firmware tree and passed when run with one (both files: 36 of 36). The last covers an older receiver that this commit no longer has.
- (b) The IMBE codec library is private and is not here (`fp3`, `hddata`): **voice through the real codec was not run**. The others are for Windows, or a Codec 2 build that CI makes.
- (c) The test for a gateway without contracts 2; this one has them. The scenario "old gateway is refused" runs in `fp31_integration`.

## Endurance

SIMULATION; not Raspberry Pi numbers. Numbers in [VALIDATION](VALIDATION.md).

| Run | Result |
|---|---|
| 30 minutes, five suites, clean | **pass**, in S7's container and in [CI](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51793380200) |
| two hours, `sdr` and `lease` | **pass**, in S7's container |
| two hours, `gateway` and `apps` | **no result yet**. The first run was stopped by S7's own time limit before its reports; a new one [runs in CI](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51812876332) |

## CI

`ci` and `gateway-ci` passed at `8d52d25e`, which has the candidate's product code and later test and document changes. At `622a01de` (before S3's last merge) also `sdr-modem`, `fp31-s1-updater` and
`fp31-s2-studio`; at `4f96ed84` also `fp31-s3-firmware` and `hddata`.

## Known limits

- **Port:** the rights on the lock folders were not tested on a Pi. The `com5`/`COM5` spelling is not folded everywhere.
- **Updater:** the radio, the gateway's radio and the answer to GET_INFO are separate simulations. Interrupting a real write stays deferred. Its write was never made to a real radio.
- **Local PTT:** it comes first while nothing is being sent. It does **not** stop a computer's transmission at once: the call ends about 0.9 to 1.1 s later (simulation; this report first said 0.7 s, which was too low: [PTT_TIMING](PTT_TIMING.md)).
- **Codeplug:** reading only. Before a revision is written to a radio: F1 (`ext_digest` is not checked), F4 (limit of DMR IDs), ST-02, and the approval on the radio ([CPS_ARCHITECTURE](CPS_ARCHITECTURE.md)).
- **Compatibility:** qdmr and RadioFoundry's own programs write without asking. With the gate they will need a person's approval on the radio; in this candidate nothing changes for them.
- **Radio page:** it can keep showing "Busy" after the channel is free, because no event tells the page (found by S4). The programming interface gives the right state, and that decides about sending.
- **HD LIVE from a recording:** if the computer stops for longer than about 0.3 s, the radio fills in silence. The call still ends as sent; the count exists and is not shown (S4-10).
- **RF lab:** S6-5, 7, 8, 9, 11 are open: event counts, clock comparison, narrow intervals for few calls, bad import files, bad map files. No field use before they are closed.
- **Range, voice quality, battery, heat:** no statement.

## Still to be accepted on hardware

Nothing here is approved. The plan is [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md); the order:

1. A current backup of each radio, read twice; the installed image equal to its recorded hash.
2. **ST-02**, the modem memory, before any setting or codeplug is written.
3. Three starts, stack and heap at run time, HD self-test, timing of the codec.
4. The cable: which line keys the radio, local PTT while idle and while a computer sends, pulled cable, killed gateway,
   and how late the first answers come (the gateway takes an answer later than 0.15 s for the radio sending by itself).
5. The automatic role and the new menu of `dedicated` on radio B with a dummy load.
6. The updater's write, one radio, with recovery at hand; time against the 180 s target.
7. On the Pi: lock folders and their group, start under Python 3.11, memory over a day.
8. RF and field tests, each with the owner's approval.

## Decisions asked for

Both were approved. This source does not have them yet; [the second candidate](CANDIDATE_2.md) does.

| | Question | S7 recommends |
|---|---|---|
| S3-3, **approved 2026-12-25** | May the radio send the receipt of a standard M17 message after the operator's own PTT took the priority from the computer? | yes; it is the radio's own answer and is short |
| S3-6, **approved 2026-12-25** | "Standalone" returns to "Automatic" at a restart, which C5 does not say. Keep it, and correct the contract? | yes; the menu should say so |
