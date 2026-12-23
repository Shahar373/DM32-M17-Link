<!-- SPDX-License-Identifier: MIT -->
# M17Link Field Preview 3 RC1: final independent acceptance

2026-12-23. Results are **HOST, SIMULATION, SYNTHETIC or BUILD** unless marked as the owner's report. **HARDWARE: FP3 has never run on a
radio.** This review flashed, transmitted and connected nothing, and changed no production file. A verdict here is a review result, not
an approval and not an instruction to operate anything: approval is the owner's.

## 1. What was accepted

| | Value |
|---|---|
| Integration head = firmware source | `integration/field-preview-3` @ `5ea1b0df090e7ae4c049b717ee045ec7cbd926d8` |
| Gateway | the same commit, `gateway/vgw` version 0.1.0; host contract revision 4, SHA-256 `893282d96897b71f63413c33013303920d899e2c6d91b2ed873b373e05b423ae`; HDRAW 1 |
| Installation kit | the files at that commit (equal to `release/fp3-rc1-preparation` @ `48779bb`); `release_pins.py --kit-revision`: `6f5e2dda4500022c030c5379340d3c71dad3b370b14354c3e1e6c3e4179dc566` |
| **Image to install**, `m17link-fp3-full` | SHA-256 **`b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`**, 764,152 B (84.80 %), RAM 177,280 B (83.84 %) |
| Receive-only image, `m17link-fp3-hd-lab` (not in the owner's kit) | SHA-256 `c7f3eb4e3cc34b2f5a55a61d1f5380b18bf90f0c578036e986ca5d636e219fcf` |

The full image was built twice from fresh trees, and again by `owner_build.sh` from a fresh clone with its own download: the same hash as
the integration and kit sessions report. The receive-only image: twice, identical; only this review built it.

**P0: none found. P1: none open.**

## 2. Verdicts

| # | Question | Verdict | Conditions |
|---|---|---|---|
| 1 | **Installation on Radio B** | **CONDITIONAL** | (a) The owner's approval and the pins at `APPROVED`: a `BUILT` kit makes no image for a real radio (section 3). (b) The owner's build prints the hash above. (c) Verified backups and `FP3.bat storage --radio B` shows no claim needed. (d) Dummy load on from the first connection |
| 2 | **RX-only evaluation** | **GO, once installed** | A radio with nothing saved starts with TX inhibit on; see it on in the menu, and leave it on. Dummy load while the cable is used: the data line is next to PTT |
| 3 | **Installation on Radio A** | **CONDITIONAL** | As 1(a)-(d), with a **new** backup first (FP2 has run since the old one) and `storage --radio A` on it. **Expect TX inhibit to be OFF after the install** if FP2 ever saved a radio setting: a saved choice is kept. Switch it on before anything else. Better after Radio B has passed |
| 4 | **Standard M17, bench transmission** | **CONDITIONAL** | Dummy load only, after 2 passed on that radio. TX inhibit off at the radio's keys, lowest power, time-out timer set |
| 5 | **HD LIVE, bench transmission** | **CONDITIONAL** | Dummy load only, after 4. IMBE and Viterbi times seen on the radio (estimate 19.4-24.6 ms of 20 ms, buffered by 64 ms). The owner's written decision on the IMBE patents and on this emission |
| 6 | **HD DATA, bench transmission** | **CONDITIONAL** | Dummy load only, after 4. Step 1.5 of `docs/fp3/TWO_RADIO_PLAN.md` (modem SRAM, ST-02) passed. The owner's written decision on this emission |
| 7 | **Gateway-controlled transmission** | **CONDITIONAL, last** | Dummy load only, after 4-6 from the keys. `real_transmit` stays `false` until then. First repeat GW-13 on the real cable (steps F1-F9 of the Gateway's `HARDWARE_ACCEPTANCE.md`). The Raspberry Pi deployment itself is not verified |

Nothing here is GO for transmission on air. "Full duplex" means both directions in turn: the radio has one RF chain.

## 3. Before installation: what is still missing

1. **The pins.** `candidate.json` and `release_manifest.json` are `PENDING` at `5ea1b0d`. `BUILT` gives an `UNVERIFIED` kit. `fp3_kit.py prepare` then
   makes no merged image (`r.simulated or approved(man)`; the simulation passes only because its radios are simulated). `APPROVED` needs every
   verification entry `PASS` with evidence and `approved_by_operator` from the owner's own word (`docs/fp3-kit/PACKAGING.md` step 5).
2. **Two entries are the owner's decisions**, not test results: the licence question and transmit permission/emission. No session should fill them.

### Proposed entries for the pin commit

`candidate.json` `bidirectional.verification`, evidence = this report:

| Entry | Result |
|---|---|
| `reproducible_build` | PASS |
| `combined_regression_tests` | PASS |
| `hd_and_standard_m17_tests` | PASS |
| `gateway_with_this_firmware_simulated` | PASS |
| `kit_simulation_with_this_image` | PASS |
| `transmit_refusals_and_time_limits` | PASS |
| `silent_after_start_and_receipts_off` | PASS |
| `licence_decision_recorded` | **owner** |
| `transmit_permission_and_emission_decision` | **owner** |

`release_manifest.json` `findings`: all nine **closed**; each `closed_in` below is an ancestor of `5ea1b0d`, and the tests that failed on the
defect pass on it.

| Finding | `closed_in` | Evidence |
|---|---|---|
| FW-01, FW-02 | `f5e7ef3` | `tests/tx` (FW-01/02 scenarios) |
| FW-09 | `0ba6560` | `tests/combined`, `tests/tx` not_asked |
| INT-03 | `0ba6560` | `tests/combined` busy-channel cases |
| GW-01, CT-02 | `fcaf8ac` | `tests/gateway`; CT-02 also `tests/hddata` |
| HD-02 | `5050cc6` | `tests/gateway`, `tests/hddata` |
| GW-13 | `d14b546` | `tests/combined` stop cases |
| INT-03-GW | `6999001` | `tests/combined` |

The full forty-character IDs: `git rev-parse <short>`. With `source_branch`, `must_contain.bidirectional` and these values `release_pins.py`
reports nothing missing and no disagreement (tried on a local, never pushed, trial pin).

## 4. Tests on `5ea1b0d`

| What | Result |
|---|---|
| `tests/combined`: the real Gateway on the real radio code, real time | **54 passed**, no expected failure |
| Review: fw_host and integration; storage; HD data set; gateway set; TX; kit | 111 (9 skipped, 11 xfail); 31 (11 xfail); 57 (8 xfail); 89 (19 xfail); 60 (1 xfail); 12 |
| Project: fp3 (two whole radios); sdk; hddata; gateway; datavoice; preview; fp3_kit | 174 (3 skipped); 548 (5 skipped); 313; 105; 162 (1 skipped); 192; 156 |
| Gateway's own: unit; all other | 568; 426 (12 skipped) |
| K19: the firmware's host test; a new radio under a computer's commands | 5 checks pass; nothing keys until the operator switches the inhibit off |
| `owner_build.sh` with a trial pin: two builds, preflight, stack gate, kit, simulated install and rollback of both radios | passes, every step as expected |
| CI on `5ea1b0d` | all 19 jobs success (run 51409955217); the kit workflow did not run on this commit, it passed on `48779bb`, whose kit files are the same |

The expected failures are findings on older images that keep their defects on purpose, MD-01, and FW-11.

**Features, as software** (simulation): HD LIVE, HD DATA and DATA ONLY (M17) are reachable from the radio's menu (`docs/fp3/img/full-menu-*.png`,
`docs/fp3/FULL.md`). Over USB: HD LIVE voice both directions (`tests/fp3` "a computer speaks in HD live" and "hears a call as frames"; combined);
HD DATA text, file, position, telemetry and recorded voice both directions; standard M17 packets and recordings both directions.
**Not there, by design:** the handheld does not send DATA ONLY; the Gateway has no DATA ONLY transport to a radio; live browser PTT is HD LIVE
only; files and recorded voice only from or on a computer; HD text up to 80 bytes from the keypad; no HD encryption; a computer's
transmission does not stop at once on the operator's PTT.

## 5. Findings

| Id | Level | State |
|---|---|---|
| ST-02 | P2, hardware | Software part closed. Whether the modem or codec 049 changes the buffers: step 1.5 |
| FW-11 | P3 | The receive-only image lacks the storage repairs; documented (K17). Do not use it on a radio whose settings matter |
| K20 | P3 | A codeplug area that holds data but no channel records counts as blank: the first edit writes over it without asking. The owner reports the checked sectors erased on both dumps |
| MD-01 | P2 | Accepted: keep the fix |
| Older images | P2 | FP2.1 and the laboratory images keep earlier defects on purpose (owner, K13) |
| Room | P3 | 84.80 % flash, 83.84 % RAM: nothing further fits without a saving |

Closed in this round: KIT-04 (workbook), KIT-05 (storage check, install text, workbook rows), K19 (TX inhibit on when nothing is saved),
the backup kit's `KeyError: 'merged'`, the one-command build stopping at packing, the candidate's two test failures (`tests/fp3` did not
compile; the K19 host test was in no run group). CI-01 and CI-02 are gone on the integration head. GW-13, FW-09 and INT-03 stay closed.

## 6. Owner's hardware evidence (reported, not seen by this review)

Radio A: factory backup from before FP2; calibration 0x0B3000. Radio B: stock DM32.NRF.01.049, calibration 0x0A7000, two identical reads.
Both `q128.bin` dumps pass the start-up check (settings region usable, codeplug not foreign, preferences empty); the backup kit works on their
Windows. **None of this shows that FP3 boots, saves or keeps anything.** [Details](reports/radio_b_k18.md).

## 7. Only hardware can show this

1. First boot; a changed setting and channel still there after switching off and on; TX inhibit's state after the first start.
2. The install and both ways back (to stock; Radio A also to FP2). A rollback writes the program flash only: what FP3 wrote to the data flash
   stays, and how the maker's firmware reads it afterwards is not known.
3. Modem SRAM with codec 049 (step 1.5).
4. IMBE and Viterbi times; reception with the real receiver.
5. Keying, power, deviation, spectrum, time-out timer, into a dummy load. The transmit light while the serial port is opened.
6. GW-13 on the real cable: waiting text, nothing waiting, during a call, cable pulled, Gateway killed.
7. The Raspberry Pi under real load; interrupted flash erases.

Also not covered: the simulated radios are the project's own simulator; the Gateway's browser pages (CI only); the private DM32-Trunking
front end.

## 8. Hand-off

Branch `review/fp3-release-readiness`; only `review/fp3/` changed; no pull request. `REVISIONS` names the accepted commits.
