<!-- SPDX-License-Identifier: MIT -->
# M17Link FP3: independent release readiness review

2026-12-23. Every result here is **HOST, SIMULATION, SYNTHETIC or BUILD**. No radio, SDR, Raspberry Pi or real Telegram was used; nothing was flashed, transmitted, deployed or merged into a branch.
**HARDWARE: not verified, anywhere.** Production files are unchanged.

## 1. Verdict

**The pair that was validated:**

| | Branch | Commit |
|---|---|---|
| **Firmware** | `integration/fp3-full-duplex-features` | `0ba656008e9afa424c0648b2565cc780dcfacdc4` |
| **Gateway** | `integration/fp3-gateway` | `699900170b754ffcd172631d36b9fa2b49f03082` |
| **Installation kit** | `release/fp3-rc1-preparation` | `8da6050e73d78cbf5b54841d11b943f4074e0543` |
| **Image** `m17link-fp3-full` | built twice, identical | SHA-256 `220911207756bf1d6d0172b1085e46c4c2705b2b69dfea846179c197310bd7bf` |

Firmware and Gateway were merged in a temporary worktree (no conflict; local commit `c5f3be1`) and never pushed. **No official integration commit exists.** Later commits on the two branches, up to `0385751` and `88f6c44`, change documents only (checked). Anything after those is not reviewed.

**GW-13, FW-09 and INT-03 are closed.** Every test that failed because of them passes on this pair as an ordinary test; `tests/combined` has no expected failure left. P0: none found. P1 in the code: none open.

| Question | Verdict | Conditions |
|---|---|---|
| **Installation**, bidirectional FP3 | **ACCEPTED IN SOFTWARE; not released yet** | FW-01 and FW-02 are resolved, now without the remainder FW-09. Three formal conditions are left: CI green on the final commit, one official integration commit, and the kit pinned to it and approved by the owner (section 5, rows 7 and 8). Until then the kit refuses, rightly: `NOT INSTALLATION-READY` |
| **RX evaluation**, standard M17, HD LIVE, HD DATA | **GO after the installation**, TX inhibit on | Hardware plan: transmitter silent (A2), real timing (A4), modem SRAM (step 1.5, before any setting is changed). FP2.1 (144fffb) may be evaluated now, as before |
| **Standard M17 TX, from the radio's own keys** | **GO into a dummy load, after the installation** | Lowest power, time-out timer set, one operator per radio. On air only after that passed |
| **Standard M17 TX, from the Gateway** | **GO into a dummy load, after the keys passed there** (was NO-GO) | Repeat GW-13 there first: steps F1 to F9 of the Gateway's `HARDWARE_ACCEPTANCE.md`. Keep a hand at the radio's own TX inhibit: it is the stop that needs no cable |
| **Experimental HD TX, from the radio's own keys** | **CONDITIONAL, dummy load only** | After standard M17 passed there, the encoder's and Viterbi's times were measured on the radio, and the owner decided in writing on the IMBE patents and on this emission |
| **Experimental HD TX, from the Gateway** | **CONDITIONAL, dummy load only, last of all** (was NO-GO) | Everything above first. Keep `real_transmit = false` until then |

"Full duplex" can only mean both directions in turn: the DM32 has one RF chain.

## 2. The three findings: acceptance

Before: firmware `7c142aa` with Gateway `a7d1d22`; 15 of the 17 expected failures of `tests/combined` were these three (review commit `dadb58a` has the tests in that state). After: the validated pair.

| Finding | What is shown on the real Gateway and the real radio code | Before | After |
|---|---|---|---|
| **GW-13**: a stop at the Gateway did not reach the radio | A text waits in the radio for a clear channel. Disarm, inhibit, or the end of the Gateway: it is not sent, not later either. The same for an HD DATA burst | sent every time | never sent |
| | Disarm with nothing waiting: the radio itself has no permission any more | stayed armed | gone |
| | **Disarm while a call comes in**, HD LIVE or ordinary M17. The Gateway must not write then. It says "not confirmed" until the call ends; the radio leaves it 1 s to take the text back | sent | never sent |
| | Afterwards the Gateway still hears, can be armed again, and sends the next text once | yes | yes |
| **FW-09**: a crashed Gateway's permission was inherited | Another program sends a packet 1 s or 5 s later: silent, PING, GET_STATUS, or GET_INFO with a number that follows | sent (1 s) | never sent |
| | The Gateway crashes with a text in the radio and is started again after 1 s: TX_DISARM is its third request, after GET_INFO and GET_STATUS and before anything else | not tested | the text is not sent |
| **INT-03**: "transmitted" for what never went out | Channel busy for 2, 11, 12 and 35 s, clear, or cable pulled: "transmitted" is said only after it was on air. A dropped text is back in the queue and goes out once when the channel is free | claimed while it still waited, and for good after the cable was pulled | never claimed falsely |

*Each has its control in the same run*: without the stop the text is sent exactly once. One of my own INT-03 tests was corrected: it did not accept that the text went out later and was acknowledged. It failed before for the right reason, the false claim.

**Rest of FW-09**, documented by the project (K14): a program that starts within 4 s and whose number happens to be exactly the next one, or up to 8 ahead and then the next. Not worth holding anything for.
**Worth telling the operator:** a text that a Disarm took back is **queued, not cancelled**. It goes out when TX is armed again, until it expires. To be rid of it, cancel it.

## 3. Open findings

### Before the installation

| Id | Level | What | Session |
|---|---|---|---|
| **KIT-04** | P3 | Workbook, procedure R, INT-03 with the channel busy for 10 s: it expects that the text is never sent, "not even after the channel clears". The Gateway puts it back in the queue and sends it once when the channel is free; that is its design. The operator would record correct behaviour as a failure and meet a transmission they were told not to expect. [Details](reports/kit.md) | kit |
| – | – | One official commit with firmware and Gateway, CI green on it, and the kit pinned to it. Its lines in `REVISIONS` change, the tests do not | owner, all |

### Others

| Id | Level | What | Session |
|---|---|---|---|
| ST-02 | P2, hardware | Software part closed: a changed buffer is noticed and refused. Whether modem or codec 049 changes these buffers, only the radio can show: step 1.5 of `docs/fp3/TWO_RADIO_PLAN.md` | hardware |
| MD-01 | P2 | Fix 1703 costs a little far off frequency (at −1200 Hz wrong frames that look right rise from 2 to 26 of 15,000) and repairs all lost strong packets. **Keep it** | LAB |
| Older images | P2 | FP2.1, `m17link-fp3-base` and the laboratory image keep FW-01, FW-02, FW-03, FW-07 and UI-01, on purpose. The owner decides about FP2.1 (K13) | owner |
| CI-01, CI-02 | P2 | `windows-msvc` and `messenger-ui` are red on the Gateway branch alone. The merge with the firmware brings the repair | – |
| ST-04, ST-05 | P3 | In the FP2.1 kit only; gone in the FP3 kit | – |
| Room | P3 | 1,804 B of flash and 2,457 B of RAM are left below the 85 % limit. Every further repair needs a saving first | FW |

### Closed since the last report, each shown by this review's own test

| Id | Was | Now |
|---|---|---|
| INT-01 | Nobody answered HD DATA while the Gateway was armed for M17 only | the radio answers unless the computer says that it does |
| INT-02 | One M17 call became many recordings | one |
| FW-05 | "Not from GNSS" stored as a valid fix | kept apart |
| ST-01, ST-03, ST-06 | Channels lost after a failed erase; factory reset kept Gateway and role; readiness kit packed foreign images | repaired |
| KIT-01, KIT-02, KIT-03 | The kit did not ask for GW-13, FW-09 and INT-03; compared only one file of the flashing tool; a repaired build could not follow the first | repaired in `d81deec` |
| CI-06 | RadioFoundry's own `cpsTest`, `zoneEditTest` and `nandSectorsTest` failed since the repair of ST-01, and CI stopped before the stack gate | all host tests pass at `0ba6560`; the stack gate was run here |
| ST-07 | *Found and closed during this round.* The first repair of ST-01 (`3806053` to `8363e99`) refused every settings write while one sector was worn: 0 of 8 saved | 8 of 8 saved, ST-01 still closed |

FW-04, FW-06, FW-07 and FW-10 are repaired in the firmware with tests of its own (run here, green), not with one of mine. Earlier closures (FW-01 to FW-03, UI-01, GW-01 to GW-12, HD-01 to HD-04, CT-01, CT-02, APL-01, CI-03 to CI-05) are still guarded and still pass.

## 4. The questions asked before

**The eighteen priorities of the first request**, judged on the earlier commits and updated where something changed:

| # | Area | Result |
|---|---|---|
| 1 | Memory and stacks | **Sound (BUILD).** Every image passes the stack gate. `m17link-fp3-full`: 764,148 B flash (84.80 %), 177,280 B RAM (83.84 %). **Nothing more can be added** |
| 2 | Modem SRAM | 11 buffers, 11,200 of 12,128 B, placed and aligned. A changed sector buffer is refused now, not stored. Whether the modem writes there with codec 049: **hardware** (ST-02) |
| 3 | Audio concurrency | The shared block is sound by reading. PTT against HD voice: repaired in fulldx (HD-04) |
| 4 | Small printf | **Sound**: same as glibc on 32-bit Arm; every format in use is supported |
| 5 | Compact Hebrew | Drawing is right; ready-made replies too since fulldx f5e7ef3 (UI-01) |
| 6 | IMBE deadlines | Estimate only: longest step in an HD call 19.4–24.6 ms of 20 ms, saved by a 64 ms ring. The new encoder has 20 ms for each block and counts what takes 10 ms or more; it does not run together with the decoder. **Hardware** |
| 7 | HD framing beside M17 | **Sound**: no confusion of sync words; 1,882 random raw frames and 301 objects correct under ASan and UBSan |
| 8 | HD DATA storage | Bounded, never a damaged or false object in 400 random transfers. HD-01 is repaired |
| 9 | Unwanted transmission, stale queues | Closed on both sides (FW-01, FW-02, FW-09, HD-02, GW-13). The radio core itself: about 36,000 random operations per tree, **no transmission without a cause, none that outlived it** |
| 10 | USB loss | Dead streams end within 100 ms, HD LIVE calls within 0.8 s; waiting packets are taken back at the end of the session. A real cable: hardware |
| 11 | ACK and duplicates | No false "delivered", no double, no false "transmitted" (INT-03 is closed) |
| 12 | GPS, telemetry | Privacy on the radio is sound. The Gateway's old positions shown as current are repaired (GW-04, GW-05), and so is FW-05 |
| 13 | Codeplug, calibration, bootloader | **Sound**: no write outside our areas, no code that writes program flash, kit refuses damaged images |
| 14 | Power loss | **Sound**: more than 20,000 cuts, always the whole old or the whole new settings. A failed write is finished before the next one (ST-01) |
| 15 | Gateway upgrade, rollback | GW-03 and GW-12 are repaired: the way back is checked before anything stops |
| 16 | Interfaces between branches | fulldx and gw merge without conflict and share one library and contract. INT-01 to INT-03 are closed |
| 17 | ±1000 Hz | Confirmed, small, MD-01 |
| 18 | CI and missing evidence | Section 6 |


Also shown on whole simulated radios: PTT never adds voice to a packet and never leaves the transmitter on; PTT takes a computer's waiting burst away; random keys, modes, permissions, inhibits and carriers (12 runs) and random HD LIVE traffic (8 runs) broke no rule, and the radio worked afterwards.

**Authorization boundary, worth the owner's knowledge:** sending HD from a computer through a real radio used to be impossible by a constant. It is now `real_transmit` in `[hddata]` and `[hdlive]`: false by default, reachable only through the configuration file, and it needs
`transmit`, `radio.tx_enabled`, an administrator's arming and the operator's yes on the radio besides. The preflight warns when it is on.


## 5. Entry checks for the installation candidate

| # | Check | State |
|---|---|---|
| 1 | FW-01, FW-02, FW-09 closed | **met** |
| 2 | GW-13 and INT-03 closed | **met** |
| 3 | HD goes through the same gate as M17; automatic HD receipts off until the operator allows them | met |
| 4 | PTT, abort, disarm, disconnect and mode changes leave the radio working | met |
| 5 | Flash and RAM under 85 %, stack gate unchanged, reproducible | met: 84.80 % and 83.84 %, two identical images from fresh trees, the same SHA-256 as the firmware session reports |
| 6 | The kit accepts the image and passes its simulated procedure on two radios | met for this image, SHA-256 above, with kit `d81deec` (`8da6050` differs in one test only) |
| 7 | CI green on exactly the candidate commit | **open**: the run for `0385751` (code of `0ba6560`) was still going |
| 8 | One official commit with firmware and Gateway; kit pinned to it | **open** |

## 6. Only hardware can show this

1. **First connection of every radio with a dummy load**, watching the transmit light: the cable's data line is next to PTT, and opening the port may move the control lines for an instant.
2. Two verified backups of each radio, one radio first, and the way back tried. Radio B may be `DM32.NRFB.01.050`: **the kit refuses to install on it, rightly.**
3. Modem SRAM with codec 049 (ST-02, step 1.5) before any setting is changed.
4. IMBE decoder and encoder and Viterbi times on the real processor.
5. Reception with the real receiver's soft values: M17, HD LIVE, HD DATA, both radios.
6. Keying, power, deviation, spectrum and time-out timer, into a dummy load.
7. GW-13 again on the real cable: Disarm with a text waiting, with nothing waiting, during a received call, with the cable pulled, and after `kill -9` of the Gateway. TX inhibit on the radio each time as the control.
8. Interrupted flash erases, and the Raspberry Pi under its real load.
9. Not hardware, but the owner's before any HD emission: IMBE patents, and whether this emission is allowed.

Also not covered: the simulated radios are the project's own simulator, so a fault in it would be shared; the Gateway's browser pages; the private DM32-Trunking front end; Windows by hand.
CI: firmware `0385751` (code of `0ba6560`) still running; the run before it, `0716e5f`, failed only in `cpsTest`, repaired since. Gateway `6999001`: all green, system integration too, except `windows-msvc` and `messenger-ui` (CI-01, CI-02: the merge repairs them). Kit `8da6050`: its own job green, on Windows and Linux.

## 7. Order of work

1. **FW, kit, owner:** section 3, "before the installation". One official commit, CI green, kit pinned.
2. **Radio, receive only**, TX inhibit on. Then **dummy load from the keys**, standard M17.
3. **Gateway into the dummy load:** GW-13 first, then texts. HD from the keys, then HD from the Gateway, last.

## 8. Tests on the validated pair

| What | Result |
|---|---|
| `tests/combined`: the real Gateway on the real radio code | **54 passed, no expected failure** (before: 28 passed, 17 expected failures) |
| The review's other suites | 344 passed, 9 skipped, 47 expected failures: all on older commits, which keep their defects, except MD-01 |
| The Gateway's own suite, clean clone of the merge | integration and rest 426 passed, 12 skipped. Unit 568 passed |
| `tests/sdk`, `tests/hddata`, `tests/gateway`, `tests/fp3` on the merge | 548, 313, 105 and 173 passed; 8 skipped |
| RadioFoundry's host tests with the overlays | all pass |
| Image: two fresh builds, preflight, stack gate, modem SRAM | identical, all pass |
| Kit: its own tests here; this review's `tests/kit` | 141 of 141 pass; 12 passed |
| Kit with the real image, `tests/kit/real_image.py` | the whole simulated procedure passes on both radios |

The Gateway's unit suite and the four `tests/` folders ran on `0716e5f` with the same Gateway; between it and `0ba6560` only one RadioFoundry test file changed. The other rows are for the exact pair.
Not run here: the browser tests, the composite of `tests/system_integration` and the endurance tests (CI has the first two).

## 9. Hand-off

- Branch: `review/fp3-release-readiness`, from `integration/field-preview-2.1` @ 7261563. No PR. Only `review/fp3/` was added; no production, test or CI file of the project was changed.
- The firmware session was told of CI-06 and ST-07, and repaired both. The Gateway and kit sessions were not written to: KIT-04 is still to be passed on.
- Contracts changed: none. Hot files touched: none.
