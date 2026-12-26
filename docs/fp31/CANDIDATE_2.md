<!-- SPDX-License-Identifier: MIT -->
# FP3.1: second integrated host candidate

2026-12-25. Owner: S7. **Source: `08b389239e9d8e097c8372f0bfbeaf17540edb17`** on `integration/field-preview-3.1`. Commits after it are not a part of it; since 2026-12-26 they hold corrections of product files too.
Three earlier tries were rejected by their own checks ([below](#rejected-tries)).

**This is a candidate for tests on a computer. It is not a release, not approved for a radio, and nothing in it has run on a radio or a Raspberry Pi.**

**Session 8 has reviewed this source: [report](s8/INDEPENDENT_REVIEW.md), 47 findings, five P1.** Good for work on a computer. **For this source:**
no firmware write and no port opened with the updater (S8-40, 41); no diagnostic tool and no direct update on the Pi (S8-30, 31); not to be installed. State of each correction: [CANDIDATE_3_DELTA](CANDIDATE_3_DELTA.md).

**S8-20, P1:** with live Telegram, messages of an Internet gap are marked "uncertain" and not sent again by themselves. Reproduced by S7. Do not rely on
live Telegram for a message that matters; look at the uncertain rows and press Retry. [Details](evidence/s8-findings/S8-20/README.md).

## Features

| Feature | Source | Evidence | Not shown |
|---|---|---|---|
| Firmware updater: engine, Windows window, Pi agent; now with its menu entry | S1 `c4346a12`, S4 | HOST, SIMULATION | a real write, a real Pi or Windows PC |
| Operations view in Hebrew: both radios, role, mode, why nothing can be sent, cable lent out | S4 | HOST, browser tests | on the Pi |
| Radio page follows the channel back to free (S4-9); silence filled into a call is shown (S4-10) | S4 | HOST, browser tests | – |
| Receipts: a refused one is dropped, a repeated text is stored once, ownership is asked again at the hand-over | S4 | SIMULATION | two real radios |
| A stream that the radio ended is not written on | S4 | SIMULATION | the timing of the cable |
| **Radio's own receipt after the operator's PTT (S3-3)** | S3 `6729c7ae` | SIMULATION | two real radios |
| **"עצמאי עד להפעלה מחדש" (S3-6)** | S3 `6729c7ae` | SIMULATION | the page on the real panel |
| Automatic role on the radio | S3 | SIMULATION | **does not become Gateway with today's gateway** (below) |
| Saved configurations are verified whole at every read (F1); limits of DMR IDs (F4, S2-18) | S2 | HOST | – |
| Codeplug reading | S2, S3 | HOST | a real radio |
| RF lab: running totals (S6-5) and checked imports (S6-9) | S6 `bf31b844` | SYNTHETIC | field use: S6-7, 8, 11 are open |
| Write gate: **prototype image only**, `m17link-dedicated-gate` | S3 `3ae19d5c` | HOST, SIMULATION | no production image has it; no image here may write on request |
| Staged writes: a study | S3 | SIMULATION | five open gaps; **not atomic**; no storage allocated |

Left out: the adaptive link (S5, research) and remote privileged configuration (design work).

## Changes since the first candidate

| Merge | What |
|---|---|
| `fb8eca3b` S4 `9355b692` | web package: menu entry of the updater, S4-9, S4-10, transmitter indicator, times and cable lent out in Hebrew |
| `00cd4182` S6 `bf31b844` | RF lab: running totals (S6-5), checked imports (S6-9); the SDR's records name their session |
| `143a8cdf` S3 `3ae19d5c` | write gate as a prototype profile, staging study. No change to any other image |
| `9ff54336` S7 | the closed test lists know the prototype |
| `97ac3695` S7 | PTT timing: document and 18 tests in CI; contracts revision 5; the decisions as ID-5 and ID-6 |
| `4ad1741c` S2 `bab2d4af` | F1, F4 |
| `944eac80` S4 `185962e9` | role from the radio's own record, text on the PTT, receipt tests (S4-12, S4-13) |
| `423f492d` S4 `d5d06bb3` | four corrections of receipts and streams |
| `8faf5c8f` S3 `6729c7ae` | S3-3 and S3-6 in the firmware |
| `aa5aa223` S7 | S3's pages: the measured time instead of 0.7 s. First try |
| `96ac0f48` S3 `6615e7d4` | tests and documents: a program that never attached; the held key as a design note |
| `00eeb8c1` S2 `ebc65d65` | S2-18: station and private contact to 16,776,415, talkgroup to 16,777,214, all call only as its own type |
| `f9d26ebf` S4 `ec6c902e` | S4-16, tests only |
| `8ad3d2e9` S4 `90b34bf6` | S4-17: a service stop is recorded as one, not as a disarm |
| `df859f2b` S4 `151c2aff` | S4-18: events are numbered in the order of delivery; S4-19: the endurance kill with a full queue. Second try |
| `f3a4cf64` S2 `9872eea1` | the wording that a tool's test expects; S2-19, tests only. Third try |
| `5fc4bb21` S7 | S7-3, S7-4: a system scenario and the system suite's harness |
| `08b38923` S4 `13bdbdc1` | S4-20: the two-hour run sends and counts real heartbeats; `sim` has an option for their interval. The service's 60 minutes and its text are unchanged. **The candidate** |

Against `4f96ed84`: `git diff 4f96ed84 08b38923`, 185 files; in the products (firmware, gateway, SDK, Studio, SDR, maps) 72 files, +2452 and -252 lines, tests in those folders included.

### Rejected tries

| Source | Rejected because | Now |
|---|---|---|
| `aa5aa223` | 30 minutes in CI ([51820912715](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51820912715)): `gateway` **failed**, the other four suites passed. While the service stopped, the watcher of the autonomous session saw the transmitter already disarmed and recorded "disarmed" instead of "service stopped". Nothing was sent; the record and the Telegram text were wrong. The first candidate has it too | S4-17 |
| `df859f2b` | `tests/integration` failed: S2-18 had changed a message that a test of the command line tool reads. And `tests/fp31_studio` could not start beside a prepared firmware tree. S7 had not run these two on that merge before it was pushed | fixed in `f3a4cf64`; since then every suite runs **before** the source is pushed |
| `f3a4cf64` | two hours in CI ([51836079532](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51836079532)): `gateway` **failed** on the heartbeat check, a fault of the harness ([VALIDATION](VALIDATION.md#two-hours-after-the-first-candidate)). Everything else was green | S4-20 |

Their runs say nothing about this source and are not counted for it.

Contracts: `fp31-contracts 5` ([SHARED_CONTRACTS](SHARED_CONTRACTS.md)), additive. Nothing on the wire changed; the gateway still reports `contracts.fp31 = 2`.

## Firmware

BUILD VERIFIED. Two clean builds of each on one computer gave equal bytes. CI made the same bytes: two computers, two fresh trees on each ([51859754487](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859754487)). Nothing was flashed or uploaded, and no image contains a codec.

| Profile | SHA-256 | Flash, of 901,120 | RAM, of 211,456 | Free stack: ui, input, host | Since the first candidate |
|---|---|---|---|---|---|
| `m17link-fp3-full` | `2fd1f116dd0fb9130ee0465a056937162d4ddfeb21905e4eff33dfdbb45b2bce` | 764,152 (84.80 %) | 177,280 (83.84 %) | 636, 396, 1,252 | **same program** |
| `m17link-dedicated` | `455085ed453713be2c25518b231dfce5a17a30d5ccdc12f84ba404999ea5a2d5` | 688,940 (76.45 %) | 170,736 (80.74 %) | 1,148, 396, 1,256 | +184 / +24 bytes, stack the same |
| `m17link-engineering` | `1e2df7acd818107e48b5e8a32ebdccabcc025a38bd754b2580193af257b1e8de` | 713,976 (79.23 %) | 172,224 (81.45 %) | 1,148, 396, 1,256 | +180 / +24 bytes, stack the same |
| `m17link-fp3-base` | `0601f3c01b9f9fed998b8983dc4fc2da52a55185d4c0369cba114687c44c10b4` | 710,828 (78.88 %) | 173,320 (81.97 %) | 640, 396, 1,252 | **same program** |

- The stack gate passes for the four. The numbers are static estimates.
- "Same program": built with one fixed time stamp (1798155877), `full` (`51ced300…8d80`), `base` (`2d501647…d84e`) and `m17link-preview-reliable` (`48959bf0…7282`) have the bytes of the first
  candidate; the real builds differ by the commit's time only. In CI, 39 of 41 profiles are compared byte for byte ([run](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51820746259) at `aa5aa223`, green; no firmware file changed after it).
- The prototype `m17link-dedicated-gate` has 691,508 bytes. It is not part of the candidate.

## Differences from the installed FP3

| Image | Against the installed `b880de69…62be` |
|---|---|
| `m17link-fp3-full` | **the same program.** Built with one fixed time stamp, the bytes are equal (`51ced300…8d80`); the real build differs only by the commit's time. It is the way back |
| `m17link-dedicated` | Hebrew only, four-entry menu, automatic role with the operator's PTT first, more free stack for the screen task (1,148 instead of 636 bytes), about 75 KB less flash. **Removed:** English, crash report over DMR, DMR text and IP buffers, signalling tones, broadcast FM, satellite page, HD self-test, audio test, memory writes over the debug link |
| `m17link-engineering` | as dedicated, with audio test, HD self-test, satellite page and memory writes for the bench |

Programs on the computer: the updater, the operations view, leases of the port, the RF lab and the Studio's reader are new. They work with the installed FP3 firmware (host contract revision 4), which sees nothing new on the line.

## Regression

HOST, SIMULATION, SYNTHETIC. One container, Python 3.13; CI uses 3.11 and 3.12.

| Suite | Passed | Skipped |
|---|---|---|
| `gateway/tests` | 1,296 | 1 (a) |
| `tests/sdk` · `tools` · `integration` | 558 · 175 · 168 | 0 · 0 · 3 (b) |
| `tests/station_map` · `home_station` · `system` · `gateway` | 177 · 145 · 50 · 105 | 0 |
| `tests/sdr` · `device_diagnostics` · `firmware_validation` | 175 · 83 · 34 | 1 (b) · 0 · 0 |
| `tests/fp31_integration`: updater scenarios, one program at a time | 85 | **0** |
| `tests/fp31_updater` | 233 | 1 (c) |
| `tests/fp31` · `fp31_studio`, with a prepared firmware tree | 66 · 167 | 0 · 3 (d) |
| `tests/fp31_firmware`, with a prepared firmware tree | 229 | **0** |
| `tests/fp31_timing`, local PTT in time | 18 | **0** |
| `tests/fp3`, a whole radio in one process: `dedicated` · `full` | 275 · 230 | 1 · 2 (b) |
| `tests/hddata` | 311 | 2 (b) |
| S7's own run of `mutate_receipts.py`: each of 17 receipt rules taken out | 17, each noticed by its test (at `aa5aa223`; the rules did not change after it) | – |
| `tests/fp3_kit` · `preview`, with the pinned upstream | 168 · 192 | **0** |
| `tests/system_integration`: gateway, updater, SDR and simulated radios together | 206, and 1 expected failure (e) | 2 (e) |
| `tests/audio-lab`: 2 **failed** here, the Codec2 package is not installed in this container; that job of `ci` has it | 161 | 26 |
| C tests (`ctest`) | 39 | 0 |

- (a) An older receiver that this source no longer has. (b) The IMBE codec library is private and not here: **voice through the real codec was not run**; the others are for Windows or need a build that CI makes.
  (c) The test for a gateway without contracts 2. (d) Screens that CI builds. (e) A text without a message number that reaches the gateway by both of its inner routes is shown twice (G-5d): a known gap with its own strict test.
  The two skips need trees of older firmware. The suite's guard, which fails on an unexpected skip, passed. No mandatory case is left unrun.
- S4-16, found on the way: an HD test failed on a loaded computer, at the first candidate too. The HD receiver behind the SDR drops samples on purpose when the computer is too slow, and counts them
  (497 blocks at the failure); the test's source ran faster than real time and now waits. For the Pi it means: **HD through the SDR can miss calls on a loaded computer; the page shows the count.**

**CI on `08b38923`:** every job green: [`ci`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859745569) with `system-integration`, [`gateway-ci`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859745514), [`fp31-s1-updater`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859745542). The SDR and Studio workflows did not start for this
commit, which changes none of their files; both were green at `f3a4cf64` ([sdr-modem](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51836069195), [fp31-s2-studio](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51836069114)). The later documents-only head `ece644e2`: [`ci`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51860174330), green.

## Endurance

SIMULATION and SYNTHETIC, on GitHub runners; not Raspberry Pi numbers. Both runs are new, complete and clean, on exactly `08b38923`; job ids and artifacts are in [VALIDATION](VALIDATION.md#the-second-candidate-08b38923).

| Length | Suites | Result |
|---|---|---|
| **two hours**, [51859747816](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859747816) | `gateway`, `apps` | **pass**. Gateway: 28 of 28 expectations, 102 heartbeats and none missing in 9 sessions; 200 texts waited at the kill and **none was sent by itself**; no gap in 58,845 events; memory +2.1 MB/h |
| 30 minutes, [51859754487](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859754487) | `gateway`, `lease`, `apps`, `storage`, `sdr` | **pass**, nothing skipped or left unchecked; SDR 839 of 839 texts, 154 of 154 voice |

`lease` and `sdr` ran for two hours on the first candidate only. In the two-hour run the heartbeat interval is two minutes; the service's 60 minutes were not run through.

No two-hour `gateway` run had passed on an earlier source. Earlier runs, each with its cause: [VALIDATION](VALIDATION.md#two-hours-after-the-first-candidate).

## Known limits

- **Automatic does not become Gateway with today's gateway.** The gateway does not send the attach, and the two sides' rules do not meet yet ([C12](SHARED_CONTRACTS.md#c12-delivery-status)). "שער" chosen on the radio works as before.
- **Local PTT:** first while nothing is being sent. During a computer's call the radio does not see the key; the call ends for lack of data, 0.9 to 1.1 s later in simulation, a burst goes on to its
  end, and the key may have to be released and pressed again ([PTT_TIMING](PTT_TIMING.md)). **Not immediate.**
- **M17 stream refused at its start:** the gateway still writes it to the end of its segment. Nothing of it goes on the air.
- **HD LIVE:** a program that fills all 32 units of the radio's buffer gets no more news of its level and the call ends "too late" (S4-11). The gateway keeps 8 and does not reach it.
- **Codeplug:** reading only. The limits of IDs are those of the radio's menus; its storage takes more, so a writer must check them itself. Before a write: ST-02, the gate in a production image with the notice about qdmr, and the gaps of [STAGING](s3/STAGING.md).
- **Updater, port, Pi:** as in the [first report](CANDIDATE.md#known-limits).
- **RF lab:** S6-7 (clock comparison), S6-8 (narrow intervals for few calls), S6-11 (bad map files) are open. No field use before they are closed.
- **Range, voice quality, battery, heat:** no statement.

What hardware must still show: the list in the [first report](CANDIDATE.md#still-to-be-accepted-on-hardware), plus PT-1 to PT-8. The package for the independent review: [REVIEW_PACKAGE](REVIEW_PACKAGE.md).

## Decisions asked for

| | Question | S7 recommends |
|---|---|---|
| D-1 | May the radio own the receipts whenever the program has no permission to transmit? Then the gateway can attach while it is not armed, and Automatic can work with it. Needs S3 and S4 | yes, after Session 8 has looked at it |

**2026-12-26:** approved by the coordinator as a direction, pending Session 8. Not implemented, not part of this candidate: [D1_DIRECTION](D1_DIRECTION.md).
