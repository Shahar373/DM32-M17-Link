<!-- SPDX-License-Identifier: MIT -->
# FP3.1: second integrated host candidate

2026-12-25. Owner: S7. **Source: `aa5aa223dcb06b06be005a89dc545f68541f6323`** on `integration/field-preview-3.1`. Commits after it change only documents and two test files of the radio simulation (`tests/fp3`, S3 `6615e7d4`).
The first one, `4f96ed84003a51c745efa3fafa8491527d93a10c`, stays as it was, with its own [report](CANDIDATE.md) and endurance runs. Neither replaces the other's evidence.

**This is a candidate for tests on a computer. It is not a release, not approved for a radio, and nothing in it has run on a radio or a Raspberry Pi.**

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
| Saved configurations are verified whole at every read (F1); DMR ID limit (F4) | S2 | HOST | – |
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
| `aa5aa223` S7 | S3's pages: the measured time instead of 0.7 s. **The candidate** |

Against `4f96ed84`: `git diff 4f96ed84 aa5aa223`, 171 files; in the products (firmware, gateway, SDK, Studio, SDR, maps) 69 files, +2,419 and -241 lines, tests in those folders included.

**Reviewed, but later than this source:** S2 `ebc65d65` (S2-18, limit of talkgroup IDs) and the test correction S4-16. They are the first merges after this candidate.

Contracts: `fp31-contracts 5` ([SHARED_CONTRACTS](SHARED_CONTRACTS.md)), additive. Nothing on the wire changed; the gateway still reports `contracts.fp31 = 2`.

## Firmware

BUILD VERIFIED. Two clean builds of each on one computer gave equal bytes. @@CIFW@@ Nothing was flashed or uploaded, and no image contains a codec.

| Profile | SHA-256 | Flash, of 901,120 | RAM, of 211,456 | Free stack: ui, input, host | Since the first candidate |
|---|---|---|---|---|---|
| `m17link-fp3-full` | `5a1430b1c97446af8842b94cce7a0a5e1fe5dd7909798ccbf8cdc17e51074901` | 764,152 (84.80 %) | 177,280 (83.84 %) | 636, 396, 1,252 | **same program** |
| `m17link-dedicated` | `8f99dc69b1840d088ad341e66d3cc48c843127a2d65d53123d615cc8c06aeb5b` | 688,940 (76.45 %) | 170,736 (80.74 %) | 1,148, 396, 1,256 | +184 / +24 bytes, stack the same |
| `m17link-engineering` | `cd8d6de4caf2f70e43d489ea8cae15f1da59c399ecf2cd7d192f136f203b2b4c` | 713,976 (79.23 %) | 172,224 (81.45 %) | 1,148, 396, 1,256 | +180 / +24 bytes, stack the same |
| `m17link-fp3-base` | `491965dc2aa6f29826f376cf6c9c04b62d136adee747c26781402b9e33ec9576` | 710,828 (78.88 %) | 173,320 (81.97 %) | 640, 396, 1,252 | **same program** |

- The stack gate passes for the four. The numbers are static estimates.
- "Same program": built with one fixed time stamp (1798155877), `full` (`51ced300…8d80`), `base` (`2d501647…d84e`) and `m17link-preview-reliable` (`48959bf0…7282`) have the bytes of the first
  candidate; the real builds differ by the commit's time only. In CI, 39 of 41 profiles are compared byte for byte ([run](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51820746259), green).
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
| `gateway/tests`, on a quiet computer · first run, with other suites beside it | 1,291 · 1,290 and **1 failed** (S4-16, below) | 1 (a) |
| `tests/sdk` · `tools` · `integration` | 558 · 175 · 168 | 0 · 0 · 3 (b) |
| `tests/station_map` · `home_station` · `system` · `gateway` | 177 · 145 · 50 · 105 | 0 |
| `tests/sdr` · `device_diagnostics` · `firmware_validation` | 175 · 83 · 34 | 1 (b) · 0 · 0 |
| `tests/fp31_integration`: updater scenarios, one program at a time | 85 | **0** |
| `tests/fp31_updater` | 233 | 1 (c) |
| `tests/fp31` · `fp31_studio` | 66 · 155 | 0 · 3 (d) |
| `tests/fp31_firmware`, with a prepared firmware tree | 229 | **0** |
| `tests/fp31_timing`, local PTT in time | 18 | **0** |
| `tests/fp3`, a whole radio in one process: `dedicated` · `full` | 272 · 230 | 1 · 2 (b) |
| `test_role_radio.py` after S3 `6615e7d4`, `dedicated` | 45 | **0** |
| `tests/hddata` | 311 | 2 (b) |
| S7's own run of `mutate_receipts.py`: each of 17 receipt rules taken out | 17, each noticed by its test | – |
| `tests/fp3_kit` · `preview`, with the pinned upstream | 168 · 192 | **0** |
| `tests/system_integration`: gateway, updater, SDR and simulated radios together | 206, and 1 expected failure (e) | 2 (e) |
| C tests (`ctest`) | 39 | 0 |

- (a) An older receiver that this source no longer has. (b) The IMBE codec library is private and not here: **voice through the real codec was not run**; the others are for Windows or need a build that CI makes.
  (c) The test for a gateway without contracts 2. (d) Screens that CI builds. (e) A text without a message number that reaches the gateway by both of its inner routes is shown twice (G-5d): a known gap with its own strict test.
  The two skips need trees of older firmware. The suite's guard, which fails on an unexpected skip, passed. No mandatory case is left unrun.
- **The failure (S4-16): test weakness on a loaded computer, no regression.** `test_an_hd_live_call_heard_by_both_is_one_recording` failed while S7 ran other suites beside it. Alone it passes 4 of 4. Under eight busy loops it
  fails here and also at the first candidate (1 of 5). At the failure the HD receiver's counters show 497 dropped blocks and a full 4 s queue: it drops samples on purpose when the computer is too slow, and
  counts them, and the test's source runs faster than real time. S4 has it. For the Pi it means: **HD through the SDR can miss calls on a loaded computer; the page shows the count.**

**CI on `aa5aa223`:** @@CI@@

## Endurance

@@END@@

## Known limits

- **Automatic does not become Gateway with today's gateway.** The gateway does not send the attach, and the two sides' rules do not meet yet ([C12](SHARED_CONTRACTS.md#c12-delivery-status)). "שער" chosen on the radio works as before.
- **Local PTT:** first while nothing is being sent. During a computer's call the radio does not see the key; the call ends for lack of data, 0.9 to 1.1 s later in simulation, a burst goes on to its
  end, and the key may have to be released and pressed again ([PTT_TIMING](PTT_TIMING.md)). **Not immediate.**
- **M17 stream refused at its start:** the gateway still writes it to the end of its segment. Nothing of it goes on the air.
- **HD LIVE:** a program that fills all 32 units of the radio's buffer gets no more news of its level and the call ends "too late" (S4-11). The gateway keeps 8 and does not reach it.
- **Codeplug:** reading only. Before a write: S2-18 (the limit of talkgroup IDs is too strict), ST-02, the gate in a production image with the notice about qdmr, and the gaps of [STAGING](s3/STAGING.md).
- **Updater, port, Pi:** as in the [first report](CANDIDATE.md#known-limits).
- **RF lab:** S6-7 (clock comparison), S6-8 (narrow intervals for few calls), S6-11 (bad map files) are open. No field use before they are closed.
- **Range, voice quality, battery, heat:** no statement.

What hardware must still show: the list in the [first report](CANDIDATE.md#still-to-be-accepted-on-hardware), plus PT-1 to PT-8. The package for the independent review: [REVIEW_PACKAGE](REVIEW_PACKAGE.md).

## Decisions asked for

| | Question | S7 recommends |
|---|---|---|
| D-1 | May the radio own the receipts whenever the program has no permission to transmit? Then the gateway can attach while it is not armed, and Automatic can work with it. Needs S3 and S4 | yes, after Session 8 has looked at it |
