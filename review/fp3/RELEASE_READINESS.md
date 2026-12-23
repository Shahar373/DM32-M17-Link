# M17Link FP3: independent release readiness review

2026-12-23. Every result here is **HOST, SIMULATION, SYNTHETIC or BUILD**. No radio, SDR, Raspberry Pi or real Telegram was used; nothing was flashed, transmitted, deployed or merged.
**HARDWARE: not verified, anywhere.** Production files are unchanged.

Final revisions of this review: **firmware `7c142aa`, Gateway `a7d1d22`**. What the two branches got after that (`d1c2cbd`, `2fc0afe`) changes documents only. Both carry the same `hddata` library and the same host contract, so this is the first pair that belongs together.
**There is no official integration candidate yet.** What is called *candidate* here is a merge of these two commits that was made on the test computer only (no conflict) and never pushed.

## 1. Verdicts

| Question | Verdict | Conditions |
|---|---|---|
| **Installation**, bidirectional FP3 (`m17link-fp3-full`, 7c142aa) | **ACCEPTABLE IN SOFTWARE; not accepted before CI is completely green and the owner has decided on FW-09** | **FW-01 is resolved. FW-02 is resolved for every program that introduces itself** (the Gateway, everything on our SDK); the owner decides whether the documented rest, FW-09, is acceptable. CI: no job fails at 7c142aa, one was cancelled by a later push (section 6). Then the hardware plan's own conditions: two verified backups of that radio, one radio first, first connection with a dummy load. |
| **RX evaluation**, standard M17, HD LIVE, HD DATA | **GO after the installation**, TX inhibit on | First steps A2 (transmitter silent), A4 (real timing) and A6 (modem SRAM) of the hardware plan. FP2.1 (144fffb) may be evaluated now, as before. Leave `radio.dm32.voice_rx` off (INT-02). |
| **Standard M17 TX, from the radio's own keys** | **GO into a dummy load, after the installation** | Lowest power, time-out timer set, one operator per radio. On air only after that passed. |
| **Standard M17 TX, from the Gateway** | **NO-GO until GW-13 is repaired** | The operator's stop at the Gateway does not reach the radio. |
| **Experimental HD TX, from the radio's own keys** | **CONDITIONAL, dummy load only** | After standard M17 from the keys passed there, the encoder's and Viterbi's times were measured on the radio, and the owner decided in writing on the IMBE patents and on this emission. |
| **Experimental HD TX, from the Gateway** | **NO-GO until GW-13 is repaired** | HD LIVE through the cable stops correctly in every case tried; HD DATA does not. Both are off by default behind three settings and two operators' permissions. Keep `real_transmit = false`. |

**P0: none found.** This is not proof of safety: section 6 lists what no computer can show.
"Full duplex" can only mean both directions in turn: the DM32 has one RF chain.

## 2. What was reviewed

| Name | Branch | Commit |
|---|---|---|
| base | `integration/field-preview-2.1` | `7261563899cfa083bc20056a97940a7654f9b032` |
| live, data, modem, res | the four input branches | see `REVISIONS` |
| hdlab | `integration/fp3-hd-lab` | `36e44c3a6802c56bc1f2f5c2bd398425e9a44150` |
| **fulldx** | `integration/fp3-full-duplex-features` | `7c142aa` (in full in `REVISIONS`) |
| **gw** | `integration/fp3-gateway` | `a7d1d22` (contains the requested `111b8e2`) |
| **cand** | local merge of fulldx and gw | not a branch |

Both branches moved several times during the review; every finding was tested again at the commits above. **Anything later is not reviewed**, nor is `release/fp3-rc1-preparation` (not requested).
Of the code that is new since the last report, the firmware's repairs and HD LIVE over USB were read, and the Gateway's transmit paths, HD DATA and HD LIVE sessions, rollback and Telegram commands. Its browser pages were not reviewed.

## 3. Open findings, consolidated

Paths without a folder are under `gateway/vgw/m17link_vgw/`. Each has a test that fails today for exactly this reason unless "reading" is noted; to see it: `python -m pytest … -k <test> --runxfail` ([README](README.md)).
Sessions: **FW** firmware, **GW** Gateway, **LAB** `integration/fp3-hd-lab`.

### P1: before an integrated evaluation

| Id | Defect | Where | Session |
|---|---|---|---|
| **GW-13** | **Disarm, inhibit and stop at the Gateway do not reach the radio.** They close the Gateway's own gate only; it never sends TX_DISARM or ABORT. (1) A text or an HD DATA burst that the radio already holds is still transmitted when the channel clears, after the operator pressed Disarm and Inhibit, and after the Gateway has ended. (2) The radio stays armed for up to 30 s, and a program that opens the port then can transmit | `core/gateway.py:369` (`disarm_tx`), `:375` (`set_inhibit`); `radio/dm32/__init__.py:610` (`stop`); `radio/scheduler.py:350`. The SDK has the calls (`host/sdk/python/m17link/client.py:472, 475`), nobody uses them | GW |

*Evidence:* `tests/combined`: `test_the_operator_s_stop_at_the_gateway_reaches_the_radio[disarm, stopped]`, `test_the_operator_s_stop_also_ends_an_hd_burst[disarm, stopped]`, `test_also_one_that_does_not_introduce_itself`. In each the control (no stop) sends once,
and with the stop it is also sent once instead of never.
*Repair:* send TX_DISARM on disarm, inhibit, an orderly stop and the end of autonomy. The firmware then takes everything back (FW-01). Drop bursts that wait in `radio/dm32/hdraw.py` (`_bursts`, up to 3 s) at the same moment.
*Until then* only TX inhibit on the radio itself is a stop.

**This makes FW-01 and FW-02 useful end to end.** The firmware does its part now; the Gateway does not ask for it yet.

### P2: significant functional defects

| Id | Defect | Where | Session |
|---|---|---|---|
| INT-01 | While the Gateway is armed for M17 but may not send HD DATA (the default), **nobody answers HD DATA**: the radio leaves the answer to the computer, the computer is locked. The object arrives, its sender gets "unknown" after three questions. With `real_transmit = true`, or unarmed, it is answered | `firmware/rf_tree/core/m17link/m17link_rf.c:306` (`m17link_hd_host_answers`). Let the computer say that it will answer; armed and listening is not enough | FW with GW |
| INT-02 | With `radio.dm32.voice_rx` on (off by default) one standard M17 call becomes many recordings of 0.24 s. The radio repeats the LSF after every six frames; the Gateway takes each for a new call. The project's simulator sends one LSF, so its tests cannot see this | `radio/dm32/voice_rx.py:124` (`_lsf`), and the simulator | GW |
| INT-03 | A text that the radio dropped after 5 s of busy channel is shown as TRANSMITTED, "radio reported". The radio counts it when it is queued and never reports the end; the SDK takes that count for "sent" | `firmware/host_interface/m17_tnc.c:254-256`; `host/sdk/python/m17link/messenger.py:493-499` | FW, then GW |
| ST-02 | *Conditional.* The buffer behind each codeplug sector write is in the modem's SRAM. If the modem or codec changes a byte there, it is written and reported as good. No such writer was found; the measurement was made with codec 047, these radios have 049 | `core/storage/storage.c:33, 192-200` | FW, and hardware step A6 |
| MD-01 | Fix 1703 costs a little far off frequency. At −1200 Hz wrong frames that look right rise from 2 to 26 of 15,000; at ±1000 Hz 2 → 6 of 30,000. It repairs all lost strong packets (6 → 0 of 1,200). **Keep it** | `core/air/air_softmodem.c`, overlay 1703 | LAB |
| FW-01, FW-02, FW-03 and UI-01 in the **older images** | FP2.1, `m17link-fp3-base` and the laboratory image keep these defects, on purpose; the repairs are switched on in `m17link-fp3-full` only. The owner decides whether FP2.1 gets them (the project's risk K13) | `firmware/host_interface/m17_tnc.h` (`M17L_TX_WITHDRAW`) | FW, owner |
| CI-01, CI-02 | Still red on hdlab, res and in the Gateway's own base (jobs `windows-msvc`, `messenger-ui`). Fixed on fulldx, so a merge fixes the Gateway | `tests/unit/test_m17link_libc.c`; `.github/workflows/ci.yml` | LAB |

### P3: improvements

| Id | What | Session |
|---|---|---|
| **FW-09** | The rest of FW-02: a program that never sends GET_INFO, or whose request number happens to follow within 1 to 8, inherits the operator's permission for up to 30 s. The host contract says so openly. In practice closed when GW-13 is. **The owner decides whether this is acceptable for the installation** | FW |
| FW-05 | A position "not from GNSS" is stored as a valid fix ([details](reports/fw_host.md)) | GW |
| FW-04, FW-06, FW-07 | Nobody acknowledges for 30 s after a Gateway died. Its screen stands still without a host (reading). TX inhibit set during the operator's own voice call does not end that call; releasing PTT or the time-out does | FW |
| FW-10 | A refused HD LIVE call overwrites the radio's memory of the last call number, so the number before it could be sent again (reading; the contract promises "the last" only) | FW |
| ST-01, ST-03 to ST-06 | [Details](reports/storage.md). ST-05 before the first installation | FW, kit |

### Closed, and how that was shown

The same test that failed at the older commit passes now and is an ordinary regression test; at the older commit it still fails.

| Id | Was | Closed at |
|---|---|---|
| **FW-01** | A waiting packet from a computer went out after Abort, Disarm, a role change or the computer's end | fulldx f5e7ef3 (4 cases in `tests/fw_host`, 3 on whole radios in `tests/tx`). A packet on air is cut as well |
| **FW-02** | The permission passed to whatever opened the port | fulldx f5e7ef3: a GET_INFO out of sequence disarms. Shown with the real Gateway too. Rest: FW-09 |
| FW-03, UI-01 | Control link muted by a burst of requests; ready-made Hebrew replies unreadable | fulldx 67348b9, f5e7ef3 |
| HD-01, HD-02, HD-03 | Dead transfers filled every slot; objects sent hours later; questions without end | fulldx f87f9d1; gw 5050cc6 |
| CT-02 | A radio with 64 frames a burst ended the HD DATA thread | gw fcaf8ac |
| APL-01 | False "delivered" after a sender's restart | gw fcaf8ac (SDK). A restart within 60 s that hits the same number remains, documented |
| GW-01 to GW-10, GW-12 | Old Telegram commands, text limit, rollback, positions, locked database, database replaced under a running service | gw fcaf8ac, 1847905 |
| CI-04, CI-05 | CI red on both branches at 493a719 and 5050cc6: a simulator test met the new 30-minute limit, and a menu script did not know the new receipts row | fulldx ceab1bd, gw 24b9b95 and a7d1d22. Repeated here |
| CT-01, HD-04, FW-08, GW-11, CI-03 | See the earlier report in this branch's history | earlier |

## 4. The questions asked

| Topic | Answer | Evidence |
|---|---|---|
| Standard M17, pending transmissions | The radio takes them back on Abort, Disarm, role change, new program and the end of the session. The operator's own message is never touched by a computer's commands. **The Gateway does not ask: GW-13** | HOST, SIMULATION |
| HD DATA, interrupted transfers | Lost cable, restarted Gateway, silent partner, busy channel: never a false "delivered", never twice, nothing by itself after a restart. The state is "unknown" or "interrupted" and the operator resumes or sends again | SIMULATION |
| USB session ownership, permission inheritance | A second program that introduces itself must ask the operator again (0 sent). A silent one inherits: FW-09 through GW-13 | SIMULATION |
| Automatic retry cancellation | At most three transmissions. TX inhibit and a channel change end them for good, and lifting the inhibit does not revive them. The Gateway repeats nothing through a handheld | SIMULATION |
| TX inhibit | The radio's own: holds the Gateway's texts (0 attempts), ends an HD LIVE call at once. The Gateway's: ends an HD LIVE call in about 0.3 s, but not a waiting packet or burst: GW-13 | SIMULATION |
| Status negotiation | Versions, capabilities, own callsign and the limit of 64 frames agree; no protocol violation in any scenario. Before each HD burst or call the Gateway asks the radio afresh | SIMULATION |
| HD LIVE over USB | **Compatible.** With the real IMBE codec at both ends: a received call is one recording, push-to-talk is heard at the other radio, a recorded message goes out once. Refused unarmed, in another mode, or without `real_transmit`. After disarm, inhibit, a lost browser, a Gateway stop or a pulled cable the transmitter is off in 0.3 to 0.8 s | SIMULATION |
| Protocol mismatches | INT-01, INT-02, INT-03. Nothing else was found between the two halves | SIMULATION |

**The transmitting image** (BUILD): `m17link-fp3-full` at 7c142aa, built twice from two fresh trees with the project's own `tools/fp3/clean_build.sh`: identical, preflight and stack gate passed, and the same hash that the firmware session published on its own. SHA-256
`fbaa30344d6d3b53bd174ae2a1d7d1740d075cc9f558c39273b8c76bcf4c9e08`. RAM 177,232 B (83.82 %), every task fits, least 120 B (idle). The 18 checked menu scenes passed.

**The eighteen priorities of the first request**, judged on the earlier commits and updated where something changed:

| # | Area | Result |
|---|---|---|
| 1 | Memory and stacks | **Sound (BUILD).** Every image passes the stack gate. `m17link-fp3-full`: 762,608 B flash (84.63 %), 177,232 B RAM (83.82 %). About 3 KB of flash and 2.5 KB of RAM are left below the 85 % limit: **nothing more can be added** |
| 2 | Modem SRAM | 11 buffers, 11,200 of 12,128 B, placed and aligned. Whether the modem writes there with codec 049: **hardware** (ST-02) |
| 3 | Audio concurrency | The shared block is sound by reading. PTT against HD voice: repaired in fulldx (HD-04) |
| 4 | Small printf | **Sound**: same as glibc on 32-bit Arm; every format in use is supported |
| 5 | Compact Hebrew | Drawing is right; ready-made replies too since fulldx f5e7ef3 (UI-01) |
| 6 | IMBE deadlines | Estimate only: longest step in an HD call 19.4–24.6 ms of 20 ms, saved by a 64 ms ring. The new encoder has 20 ms for each block and counts what takes 10 ms or more; it does not run together with the decoder. **Hardware** |
| 7 | HD framing beside M17 | **Sound**: no confusion of sync words; 1,882 random raw frames and 301 objects correct under ASan and UBSan |
| 8 | HD DATA storage | Bounded, never a damaged or false object in 400 random transfers. HD-01 is repaired |
| 9 | Unwanted transmission, stale queues | Firmware: closed (FW-01, FW-02, HD-02). Gateway: **GW-13**. The radio core itself: about 36,000 random operations per tree, **no transmission without a cause, none that outlived it** |
| 10 | USB loss | Dead streams end within 100 ms, HD LIVE calls within 0.8 s; waiting packets are taken back at the end of the session. A real cable: hardware |
| 11 | ACK and duplicates | No false "delivered", no double, APL now included. A wrong "transmitted": INT-03 |
| 12 | GPS, telemetry | Privacy on the radio is sound. The Gateway's old positions shown as current are repaired (GW-04, GW-05). FW-05 is open |
| 13 | Codeplug, calibration, bootloader | **Sound**: no write outside our areas, no code that writes program flash, kit refuses damaged images |
| 14 | Power loss | **Sound**: more than 20,000 cuts, always the whole old or the whole new settings |
| 15 | Gateway upgrade, rollback | GW-03 and GW-12 are repaired: the way back is checked before anything stops |
| 16 | Interfaces between branches | fulldx and gw merge without conflict and share one library and contract. Left: INT-01 to INT-03 |
| 17 | ±1000 Hz | Confirmed, small, MD-01 |
| 18 | CI and missing evidence | Red on older branches: CI-01, CI-02. The final commits: section 6 |


Also shown on whole simulated radios: PTT never adds voice to a packet and never leaves the transmitter on; PTT takes a computer's waiting burst away; random keys, modes, permissions, inhibits and carriers (12 runs) and random HD LIVE traffic (8 runs) broke no rule, and the radio worked afterwards.

**Authorization boundary, worth the owner's knowledge:** sending HD from a computer through a real radio used to be impossible by a constant. It is now `real_transmit` in `[hddata]` and `[hdlive]`: false by default, reachable only through the configuration file, and it needs
`transmit`, `radio.tx_enabled`, an administrator's arming and the operator's yes on the radio besides. The preflight warns when it is on.

## 5. Entry checks for the installation candidate

| # | Check | State |
|---|---|---|
| 1 | FW-01 and FW-02 closed, tests turned from expected failure to pass | **met**; the owner's word on FW-09 is missing |
| 2 | HD goes through the same gate as M17 | met |
| 3 | PTT, abort, disarm, disconnect and mode changes leave the radio working | met |
| 4 | Automatic HD receipts off until the operator allows them | met: an option of their own, off at every start |
| 5 | Flash and RAM under 85 %, stack gate unchanged, reproducible | met (BUILD) |
| 6 | CI green on exactly the candidate commit | **nearly met**: 18 of 19 jobs green at 7c142aa, `system-integration` cancelled by the next push; wait for the run at d1c2cbd |
| 7 | One official commit with firmware and Gateway, reviewed again | **open**: it does not exist yet |
| 8 | GW-13 closed, before the Gateway is allowed to transmit through a real radio | **open** |
| 9 | Encoder, decoder and Viterbi times; whether opening the port moves the PTT line | **open, hardware** |

## 6. Not verified

- **Everything on hardware:** keying, spectrum, deviation, power; modem SRAM with codec 049; IMBE and Viterbi times; soft values of the real receiver; interrupted flash erases.
- **The cable.** On the DM32 the serial data line is next to PTT. The Gateway now sets the control lines before it opens the port, but Linux may still move them for an instant: make the **first connection of every radio with a dummy load** and watch the transmit light. A press of
  PTT during a computer's transmission is not seen by the radio (the contract says so).
- The simulated radios are the project's own simulator (`tests/fp3`): a fault in it would be shared. The combined runs are in real time on one computer, without a Raspberry Pi's load.
- The Gateway's browser pages, reception with two receivers, `release/fp3-rc1-preparation`.
- CI at the end: firmware 7c142aa: `ci` 18 of 19 green, `system-integration` cancelled by a push that changed documents only (run 51363903380 for d1c2cbd had not finished); `hddata` was green at ceab1bd. Gateway a7d1d22: `gateway-ci` and `hddata` green, `ci` red in `windows-msvc` and `messenger-ui` only (CI-01, CI-02).

## 7. Order of work

1. **GW:** GW-13. It is small.
2. **Owner:** a word on FW-09. Then one official candidate commit; run `setup.sh` and the suite on it: only its lines in `REVISIONS` change.
3. **Radio, receive only**, then **dummy load from the keys**, standard M17 first.
4. **GW with FW:** INT-03, INT-01, INT-02. Then the Gateway into a dummy load; HD LIVE and HD DATA last.

## 8. Tests

**This review:** 406 cases. 342 pass, 57 are findings that fail as expected (many of them on older commits, as the proof that the test sees the defect), 7 are skipped (6 for want of an older branch's image). Run in full with firmware ceab1bd; the firmware's own and the combined tests again at 7c142aa, with the
same result. The combined part: 30 cases, 22 pass, 8 are GW-13 (5), INT-01, INT-02, INT-03.

**The projects' own suites on the merged candidate** (firmware ceab1bd with Gateway a7d1d22): `tests/hddata` 310 passed; `tests/fp3` 129, 3 skipped; `tests/gateway` 105; `tests/sdk` 548, 5 skipped; `gateway/tests` 930 passed, 12 skipped, **6 failed because of the test computer, not the code**:
three expect that no IMBE library is installed (it was, for the HD LIVE runs), one needs the SDK installed with pip as CI does, two are real-time limits under load and passed three times in three on a quiet machine. The same suite is green in CI at a7d1d22.

The older branches were not run again by hand beyond the review's own tests; their numbers are in this file's history.

## 9. Hand-off

- Branch: `review/fp3-release-readiness`, from `integration/field-preview-2.1` @ 7261563. No PR. Only `review/fp3/` was added; no production, test or CI file of the project was changed.
- FW-01, FW-02 and the other findings open at the time were sent to the firmware session. GW-13, INT-01 to INT-03 and FW-09 are new in this report.
- Contracts changed: none. Hot files touched: none.
